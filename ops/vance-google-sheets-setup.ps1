#Requires -Version 7.2
<# Explicit owner-local separate Sheets OAuth. No network or secret output in this launcher. #>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,128}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidateNotNullOrEmpty()] [string[]]$SpreadsheetId,
    [Parameter(Mandatory)] [ValidateNotNullOrEmpty()] [string]$ExpectedEmail,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [switch]$ReplaceExisting,
    [switch]$InitializeEncryptionKey
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceProcess = $null
$vanceChild = $null
$vanceRaw = $null
$vanceSecure = $null
$vanceKey = $null
$vanceKeyRef = $null
$vanceFailure = 'invalid-sheets-setup-configuration'
$vanceExitCode = 1
function Assert-NotReparse([IO.FileSystemInfo]$Info) {
    $vanceAncestor = $Info
    while ($vanceAncestor) {
        if ($vanceAncestor.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Protected path has a reparse point' }
        $vanceAncestor = if ($vanceAncestor -is [IO.FileInfo]) { $vanceAncestor.Directory } else { $vanceAncestor.Parent }
    }
}
try {
    if (-not $IsWindows) { throw 'Windows required' }
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vanceConfigPath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    $vanceConfig = Get-Content -LiteralPath $vanceConfigPath -Raw | ConvertFrom-Json -AsHashtable
    $vanceProfile = $vanceConfig['google_sheets']
    if ($vanceConfig['version'] -ne 1 -or $vanceProfile -isnot [Collections.IDictionary] -or $vanceProfile['enabled'] -ne $true -or
        @($vanceProfile['operations']).Count -lt 1 -or @($vanceProfile['operations']).Count -gt 2 -or
        @($vanceProfile['operations'] | Where-Object { $_ -cnotin @('sheets.metadata.get','sheets.range.read') }).Count -or
        @($vanceProfile['operations'] | Sort-Object -Unique).Count -ne @($vanceProfile['operations']).Count) { throw 'Narrow Sheets profile required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -cnotmatch '^VANCE_GOOGLE_SHEETS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Separate Sheets key reference required' }
    if ($SpreadsheetId.Count -lt 1 -or $SpreadsheetId.Count -gt 20 -or @($SpreadsheetId | Where-Object { $_ -cnotmatch '^[A-Za-z0-9_-]{1,256}$' }).Count -or $ExpectedEmail.Length -gt 254 -or $ExpectedEmail -notmatch '^[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+$') { throw 'Exact spreadsheet IDs and intended email required' }
    $vanceClient = [string]$vanceProfile['client_secrets_file']
    if (-not [IO.Path]::IsPathFullyQualified($vanceClient)) { throw 'Explicit absolute local desktop client required' }
    $vanceClient = [IO.Path]::GetFullPath($vanceClient)
    $vanceRepoPrefix = $vanceRepo.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
    if ($vanceClient.StartsWith($vanceRepoPrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Keep desktop client outside checkout' }
    Assert-NotReparse (Get-Item -LiteralPath $vanceClient -Force)
    foreach ($vancePeer in @('google','google_workspace','google_contacts','google_tasks','google_slides','google_classroom','google_forms','google_chat')) {
        $vancePeerProfile = $vanceConfig[$vancePeer]
        if ($vancePeerProfile -is [Collections.IDictionary] -and $vancePeerProfile['client_secrets_file']) {
            $vancePeerClient = [IO.Path]::GetFullPath([string]$vancePeerProfile['client_secrets_file'],[IO.Path]::GetDirectoryName($vanceConfigPath))
            if ($vancePeerClient.Equals($vanceClient,[StringComparison]::OrdinalIgnoreCase)) { throw 'Separate desktop client required' }
        }
    }
    $vanceClassroomPeer = $vanceConfig['google_classroom']
    if ($vanceClassroomPeer -is [Collections.IDictionary]) {
        $vanceClassroomRef = $vanceClassroomPeer['encryption_key_env']
        if ($vanceClassroomRef -is [string] -and ($vanceClassroomRef -ieq $vanceKeyRef -or
            ($vanceClassroomRef -match '^[A-Za-z_][A-Za-z0-9_]{0,127}$' -and
             [Environment]::GetEnvironmentVariable($vanceKeyRef,'Process') -and
             [Environment]::GetEnvironmentVariable($vanceClassroomRef,'Process') -ceq [Environment]::GetEnvironmentVariable($vanceKeyRef,'Process')))) { throw 'Separate Classroom key required' }
        if ($vanceProfile['client_id'] -and $vanceClassroomPeer['client_id'] -ceq $vanceProfile['client_id']) { throw 'Separate Classroom client required' }
    }
    $vanceFormsPeer = $vanceConfig['google_forms']
    if ($vanceFormsPeer -is [Collections.IDictionary]) {
        $vanceFormsRef = $vanceFormsPeer['encryption_key_env']
        if ($vanceFormsRef -is [string] -and ($vanceFormsRef -ieq $vanceKeyRef -or
            ($vanceFormsRef -match '^[A-Za-z_][A-Za-z0-9_]{0,127}$' -and
             [Environment]::GetEnvironmentVariable($vanceKeyRef,'Process') -and
             [Environment]::GetEnvironmentVariable($vanceFormsRef,'Process') -ceq [Environment]::GetEnvironmentVariable($vanceKeyRef,'Process')))) { throw 'Separate Forms key required' }
        if ($vanceProfile['client_id'] -and $vanceFormsPeer['client_id'] -ceq $vanceProfile['client_id']) { throw 'Separate Forms client required' }
    }
    $vanceChatPeer = $vanceConfig['google_chat']
    if ($vanceChatPeer -is [Collections.IDictionary]) {
        $vanceChatRef = $vanceChatPeer['encryption_key_env']
        if ($vanceChatRef -is [string] -and ($vanceChatRef -ieq $vanceKeyRef -or
            ($vanceChatRef -match '^[A-Za-z_][A-Za-z0-9_]{0,127}$' -and
             [Environment]::GetEnvironmentVariable($vanceKeyRef,'Process') -and
             [Environment]::GetEnvironmentVariable($vanceChatRef,'Process') -ceq [Environment]::GetEnvironmentVariable($vanceKeyRef,'Process')))) { throw 'Separate Chat key required' }
        if ($vanceProfile['client_id'] -and $vanceChatPeer['client_id'] -ceq $vanceProfile['client_id']) { throw 'Separate Chat client required' }
    }
    $vanceState = [IO.Path]::GetFullPath([string]$vanceConfig['state_directory'],[IO.Path]::GetDirectoryName($vanceConfigPath))
    if (-not (Test-Path -LiteralPath (Join-Path $vanceState 'pilot.sqlite3') -PathType Leaf)) { throw 'Existing owner store required' }
    Assert-NotReparse (Get-Item -LiteralPath $vanceState -Force)
    $vanceRoot = [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    if (Test-Path -LiteralPath $vanceRoot) { Assert-NotReparse (Get-Item -LiteralPath $vanceRoot -Force) }
    $vanceKeyPath = Join-Path $vanceRoot ($vanceKeyRef.ToLowerInvariant() + '.dpapi')
    $vanceKey = [Environment]::GetEnvironmentVariable($vanceKeyRef,'Process')
    if ($InitializeEncryptionKey) {
        if ($vanceClassroomPeer -is [Collections.IDictionary]) {
        $vanceClassroomRef = $vanceClassroomPeer['encryption_key_env']
        if ($vanceClassroomRef -is [string] -and $vanceClassroomRef -cmatch '^VANCE_GOOGLE_CLASSROOM_[A-Z0-9_]*ENCRYPTION_KEY$' -and [Environment]::GetEnvironmentVariable($vanceClassroomRef,'Process') -ceq $vanceKey) { throw 'Separate Classroom key required' }
    }
    $vanceFailure = 'sheets-key-initialization-refused'
        $vanceSheetsState = Join-Path $vanceState 'google-sheets'
        if ($vanceKey -or (Test-Path -LiteralPath $vanceKeyPath) -or ((Test-Path -LiteralPath $vanceSheetsState) -and (Get-ChildItem -LiteralPath $vanceSheetsState -Force | Select-Object -First 1))) { throw 'Existing key or Sheets state' }
        $vanceRaw = [byte[]]::new(32)
        [Security.Cryptography.RandomNumberGenerator]::Fill($vanceRaw)
        $vanceKeyText = [Convert]::ToBase64String($vanceRaw).Replace('+','-').Replace('/','_')
        $vanceSecure = ConvertTo-SecureString $vanceKeyText -AsPlainText -Force
        $vanceKeyText = $null
        & (Join-Path $PSScriptRoot 'vance-provider-secrets.ps1') -Name $vanceKeyRef -Secret $vanceSecure | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Key initialization failed' }
        $vanceSecure.Dispose(); $vanceSecure = $null
        [Array]::Clear($vanceRaw,0,$vanceRaw.Length); $vanceRaw = $null
    }
    $vanceFailure = 'sheets-protected-key-unavailable'
    if (-not $vanceKey) {
        $vanceFile = Get-Item -LiteralPath $vanceKeyPath -Force
        if ($vanceFile -isnot [IO.FileInfo] -or $vanceFile.Length -lt 1 -or $vanceFile.Length -gt 16384) { throw 'Protected key invalid' }
        Assert-NotReparse $vanceFile
        $vanceRaw = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($vanceFile.FullName),[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser)
        $vanceKey = [Text.UTF8Encoding]::new($false,$true).GetString($vanceRaw)
        [Array]::Clear($vanceRaw,0,$vanceRaw.Length); $vanceRaw = $null
    }
    if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid key' }
    if ($vanceFormsPeer -is [Collections.IDictionary]) {
        $vanceFormsRef = $vanceFormsPeer['encryption_key_env']
        if ($vanceFormsRef -is [string] -and $vanceFormsRef -cmatch '^VANCE_GOOGLE_FORMS_[A-Z0-9_]*ENCRYPTION_KEY$' -and [Environment]::GetEnvironmentVariable($vanceFormsRef,'Process') -ceq $vanceKey) { throw 'Separate Forms key required' }
    }
    if ($vanceChatPeer -is [Collections.IDictionary]) {
        $vanceChatRef = $vanceChatPeer['encryption_key_env']
        if ($vanceChatRef -is [string] -and $vanceChatRef -cmatch '^VANCE_GOOGLE_CHAT_[A-Z0-9_]*ENCRYPTION_KEY$' -and [Environment]::GetEnvironmentVariable($vanceChatRef,'Process') -ceq $vanceKey) { throw 'Separate Chat key required' }
    }
    $vanceFailure = 'sheets-setup-launch-failed'
    $vancePython = Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { $vancePython = Join-Path $vanceRepo '.venv\Scripts\python.exe' }
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Existing Python required' }
    $vanceChild = [Diagnostics.ProcessStartInfo]::new($vancePython)
    $vanceChild.UseShellExecute = $false
    $vanceChild.CreateNoWindow = $false
    $vanceChild.WorkingDirectory = $vanceRepo
    $vanceChild.Environment.Clear()
    foreach ($vanceName in @('SystemRoot','WINDIR','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMDATA','PATHEXT')) {
        $vanceValue = [Environment]::GetEnvironmentVariable($vanceName,'Process')
        if ($vanceValue) { $vanceChild.Environment[$vanceName] = $vanceValue }
    }
    $vanceChild.Environment['PYTHONPATH'] = Join-Path $vanceRepo 'prototype'
    $vanceChild.Environment['PYTHONNOUSERSITE'] = '1'
    $vanceChild.Environment[$vanceKeyRef] = $vanceKey
    $vanceArgs = @('-m','imperium.pilot.google_sheets_setup','--config',$vanceConfigPath,'--account',$Account,'--expected-email',$ExpectedEmail)
    foreach ($vanceId in $SpreadsheetId) { $vanceArgs += @('--spreadsheet-id',$vanceId) }
    if ($ReplaceExisting) { $vanceArgs += '--replace-existing' }
    foreach ($vanceArg in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArg) }
    $vanceProcess = [Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-google-sheets-setup: ' + $vanceFailure)
} finally {
    if ($vanceProcess) { if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }; $vanceProcess.Dispose() }
    if ($vanceChild -and $vanceKeyRef) { [void]$vanceChild.Environment.Remove($vanceKeyRef) }
    if ($vanceRaw) { [Array]::Clear($vanceRaw,0,$vanceRaw.Length) }
    if ($vanceSecure) { $vanceSecure.Dispose() }
    $vanceKey = $null
    $vanceValue = $null
}
exit $vanceExitCode
