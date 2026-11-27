#Requires -Version 7.2
<#
.SYNOPSIS
Start private shared VANCE Studio with exact local owner reviews or offline mode.
.DESCRIPTION
Unlocks the existing CurrentUser-protected Google encryption key when configured.
An optional expressly configured Canvas profile uses its own already-provided
protected encryption-key environment. Does not initialize keys or grants, enable
an account, load carrier secrets, run a provider worker or approve external work.
Keep the private local link private; use the displayed stop file to close it.
WarmModel explicitly leases an already-running matching local model host.
It does not start, stop or change that model-only supervisor.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [ValidateRange(1,30)] [int]$Minutes = 30,
    [ValidateRange(1,16)] [int]$Threads = 6,
    [ValidateSet(2048,4096,8192)] [int]$ContextSize = 4096,
    [ValidateSet('cpu','vulkan')] [string]$Device = 'cpu',
    [switch]$OpenBrowser,
    [switch]$ReconnectGoogle,
    [switch]$Offline,
    [switch]$RecognitionReview,
    [switch]$WarmModel,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')] [string]$KeyName = 'google-token-key',
    [string]$ReportFile,
    [string]$UrlFile,
    [string]$StopFile
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceKeyBytes = $null
$vanceKey = $null
$vanceKeyEnv = $null
$vanceStart = $null
$vanceProcess = $null
$vanceFailure = 'invalid-owner-studio-configuration'
$vanceExitCode = 1
try {
    if (-not $IsWindows) { throw 'Windows required' }
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vanceConfigPath = [IO.Path]::GetFullPath($Config, $vanceRepo)
    $vanceConfig = Get-Content -LiteralPath $vanceConfigPath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceConfig.version -ne 1) { throw 'Owner configuration required' }
    if ($Offline -and $ReconnectGoogle) { throw 'Offline and provider reconnect are mutually exclusive' }
    $vanceGoogleConfigured = -not $Offline -and $vanceConfig['google'] -is [Collections.IDictionary] -and $vanceConfig['google'].Count -gt 0
    $vanceCanvasConfigured = -not $Offline -and $vanceConfig['canvas'] -is [Collections.IDictionary] -and $vanceConfig['canvas']['enabled'] -eq $true
    $vanceWorkspaceConfigured = -not $Offline -and $vanceConfig['google_workspace'] -is [Collections.IDictionary] -and $vanceConfig['google_workspace']['enabled'] -eq $true
    $vanceGitHubConfigured = -not $Offline -and $vanceConfig['github'] -is [Collections.IDictionary] -and $vanceConfig['github']['enabled'] -eq $true
    $vanceNotionConfigured = -not $Offline -and $vanceConfig['notion'] -is [Collections.IDictionary] -and $vanceConfig['notion']['enabled'] -eq $true
    $vanceTodoConfigured = -not $Offline -and $vanceConfig['microsoft_todo'] -is [Collections.IDictionary] -and $vanceConfig['microsoft_todo']['enabled'] -eq $true
    if (-not $Offline -and -not $vanceGoogleConfigured -and -not $vanceCanvasConfigured -and -not $vanceWorkspaceConfigured -and -not $vanceGitHubConfigured -and -not $vanceNotionConfigured -and -not $vanceTodoConfigured) { throw 'Owner provider configuration required' }
    if ($vanceNotionConfigured) {
        $vanceNotionEnv = $vanceConfig['notion']['encryption_key_env']
        if ($vanceNotionEnv -cnotmatch '^VANCE_NOTION_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Notion key reference' }
        $vanceFailure = 'existing-protected-notion-key-unavailable'
        if ([Environment]::GetEnvironmentVariable($vanceNotionEnv,'Process') -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Notion key required' }
    }
    if ($vanceTodoConfigured) {
        $vanceTodoEnv = $vanceConfig['microsoft_todo']['encryption_key_env']
        if ($vanceTodoEnv -cnotmatch '^VANCE_MICROSOFT_TODO_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Microsoft To Do key reference' }
        $vanceFailure = 'existing-protected-microsoft-todo-key-unavailable'
        if ([Environment]::GetEnvironmentVariable($vanceTodoEnv,'Process') -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Microsoft To Do key required' }
    }
    if ($vanceGitHubConfigured) {
        $vanceGitHubEnv = $vanceConfig['github']['encryption_key_env']
        if ($vanceGitHubEnv -cnotmatch '^VANCE_GITHUB_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid GitHub key reference' }
        $vanceFailure = 'existing-protected-github-key-unavailable'
        if ([Environment]::GetEnvironmentVariable($vanceGitHubEnv,'Process') -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing GitHub key required' }
    }
    if ($vanceWorkspaceConfigured) {
        $vanceWorkspaceEnv = $vanceConfig['google_workspace']['encryption_key_env']
        if ($vanceWorkspaceEnv -cnotmatch '^VANCE_WORKSPACE_[A-Z0-9_]*(?:ENCRYPTION_KEY|KEY)$') { throw 'Invalid Workspace key reference' }
        $vanceFailure='existing-protected-workspace-key-unavailable'
        if ([Environment]::GetEnvironmentVariable($vanceWorkspaceEnv,'Process') -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Workspace key required' }
    }
    if ($vanceCanvasConfigured) {
        $vanceCanvasEnv = $vanceConfig['canvas']['encryption_key_env']
        if ($vanceCanvasEnv -cnotmatch '^VANCE_CANVAS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Canvas key reference' }
        $vanceFailure = 'existing-protected-canvas-key-unavailable'
        if ([Environment]::GetEnvironmentVariable($vanceCanvasEnv, 'Process') -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Canvas key required' }
    }
    if ($vanceGoogleConfigured) {
        $vanceKeyEnv = $vanceConfig['google']['encryption_key_env']
        if ($vanceKeyEnv -cnotmatch '^VANCE_GOOGLE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid key reference' }
    }
    $vancePython = Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Voice environment missing' }
    if ($vanceGoogleConfigured) {
      $vanceFailure = 'existing-protected-google-key-unavailable'
      $vanceKey = [Environment]::GetEnvironmentVariable($vanceKeyEnv, 'Process')
      if (-not $vanceKey) {
        $vanceRoot = Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'
        $vanceInfo = Get-Item -LiteralPath (Join-Path $vanceRoot ($KeyName + '.dpapi')) -Force
        if ($vanceInfo.PSIsContainer -or $vanceInfo.Length -lt 1 -or $vanceInfo.Length -gt 16384) { throw 'Invalid key file' }
        $vanceAncestor = $vanceInfo
        while ($vanceAncestor) {
            if ($vanceAncestor.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unsafe key path' }
            $vanceAncestor = if ($vanceAncestor -is [IO.FileInfo]) { $vanceAncestor.Directory } else { $vanceAncestor.Parent }
        }
        $vanceKeyBytes = [Security.Cryptography.ProtectedData]::Unprotect(
            [IO.File]::ReadAllBytes($vanceInfo.FullName),
            [Text.Encoding]::UTF8.GetBytes('VANCE Google token encryption key v1'),
            [Security.Cryptography.DataProtectionScope]::CurrentUser)
        if ($vanceKeyBytes.Length -ne 32) { throw 'Invalid key length' }
        $vanceKey = [Convert]::ToBase64String($vanceKeyBytes).Replace('+', '-').Replace('/', '_')
      } elseif ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid encryption key' }
    }
    $vanceFailure = 'owner-studio-launch-failed'
    $vanceStart = [Diagnostics.ProcessStartInfo]::new($vancePython)
    $vanceStart.UseShellExecute = $false
    $vanceStart.CreateNoWindow = $true
    $vanceStart.WorkingDirectory = $vanceRepo
    $vanceArguments = @('ops/run_shared_voice_studio.py','--owner-config',$vanceConfigPath,
        '--owner-account',$Account,'--owner-local-review','--minutes',[string]$Minutes,
        '--threads',[string]$Threads,'--context-size',[string]$ContextSize,'--device',$Device)
    if ($ReportFile) { $vanceArguments += @('--report-file',$ReportFile) }
    if ($UrlFile) { $vanceArguments += @('--url-file',$UrlFile) }
    if ($StopFile) { $vanceArguments += @('--stop-file',$StopFile) }
    if ($OpenBrowser) { $vanceArguments += '--open-browser' }
    if ($ReconnectGoogle) { $vanceArguments += '--reconnect-google' }
    if ($Offline) { $vanceArguments += '--owner-offline' }
    if ($RecognitionReview) { $vanceArguments += '--asr-final-review' }
    if ($WarmModel) { $vanceArguments += '--warm-model' }
    foreach ($vanceArgument in $vanceArguments) { $vanceStart.ArgumentList.Add($vanceArgument) }
    if ($vanceKeyEnv) { $vanceStart.Environment[$vanceKeyEnv] = $vanceKey }
    $vanceProcess = [Diagnostics.Process]::Start($vanceStart)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-owner-studio: ' + $vanceFailure)
} finally {
    if ($vanceProcess) {
        if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }
        $vanceProcess.Dispose()
    }
    if ($vanceStart -and $vanceKeyEnv) { [void]$vanceStart.Environment.Remove($vanceKeyEnv) }
    if ($vanceKeyBytes) { [Array]::Clear($vanceKeyBytes, 0, $vanceKeyBytes.Length) }
    $vanceKey = $null
}
exit $vanceExitCode
