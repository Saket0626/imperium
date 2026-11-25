#Requires -Version 7.2
<#
.SYNOPSIS
Start the private shared VANCE Studio with exact owner-local Google reviews.
.DESCRIPTION
Unlocks only the existing CurrentUser-protected Google encryption key. Does
not initialize a key, enable an account, load carrier secrets, run a provider
worker or approve an external action. The private local link is shown by the
launcher; keep it private. Close the session using its displayed stop file.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [ValidateRange(1,30)] [int]$Minutes = 30,
    [ValidateRange(1,16)] [int]$Threads = 6,
    [ValidateSet(2048,4096,8192)] [int]$ContextSize = 4096,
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
    if ($vanceConfig.version -ne 1 -or $vanceConfig['google'] -isnot [Collections.IDictionary]) {
        throw 'Owner Google configuration required'
    }
    $vanceKeyEnv = $vanceConfig['google']['encryption_key_env']
    if ($vanceKeyEnv -cnotmatch '^VANCE_GOOGLE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid key reference' }
    $vancePython = Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Voice environment missing' }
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
    $vanceFailure = 'owner-studio-launch-failed'
    $vanceStart = [Diagnostics.ProcessStartInfo]::new($vancePython)
    $vanceStart.UseShellExecute = $false
    $vanceStart.CreateNoWindow = $true
    $vanceStart.WorkingDirectory = $vanceRepo
    $vanceArguments = @('ops/run_shared_voice_studio.py','--owner-config',$vanceConfigPath,
        '--owner-account',$Account,'--owner-local-review','--minutes',[string]$Minutes,
        '--threads',[string]$Threads,'--context-size',[string]$ContextSize)
    if ($ReportFile) { $vanceArguments += @('--report-file',$ReportFile) }
    if ($UrlFile) { $vanceArguments += @('--url-file',$UrlFile) }
    if ($StopFile) { $vanceArguments += @('--stop-file',$StopFile) }
    foreach ($vanceArgument in $vanceArguments) { $vanceStart.ArgumentList.Add($vanceArgument) }
    $vanceStart.Environment[$vanceKeyEnv] = $vanceKey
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
