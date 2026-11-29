#Requires -Version 7.2
<#
.SYNOPSIS
Explicit owner-local Google Tasks create grant setup or local removal.
.DESCRIPTION
Uses a separate registered desktop app and existing independent protected key.
No key creation, task mutation, automatic consent, provider token revocation,
or paid service. The Python operator CLI requires private interactive review.
#>
[CmdletBinding(DefaultParameterSetName='Connect')]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,128}$')] [string]$Account,
    [Parameter(Mandatory,ParameterSetName='Connect')] [string[]]$TaskListId,
    [Parameter(Mandatory,ParameterSetName='Connect')] [string]$ExpectedEmail,
    [Parameter(ParameterSetName='Connect')] [string]$ExpectedSubject,
    [Parameter(ParameterSetName='Connect')] [switch]$ReplaceExisting,
    [Parameter(Mandatory,ParameterSetName='Revoke')] [switch]$Revoke,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [string]$ProviderSecretDirectory
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceChild = $null
$vanceProcess = $null
$vanceKey = $null
$vanceKeyRef = $null
$vanceFailure = 'invalid-tasks-create-setup-configuration'
$vanceExit = 1
try {
    if (-not $IsWindows) { throw 'Windows required' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vanceConfigPath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceConfigPath -Force)
    $vanceConfig = Get-Content -LiteralPath $vanceConfigPath -Raw | ConvertFrom-Json -AsHashtable
    $vanceProfile = $vanceConfig['google_tasks_create']
    $vanceRemoval = $PSCmdlet.ParameterSetName -eq 'Revoke'
    if ($vanceRemoval -and -not $Revoke) { throw 'Explicit local removal required' }
    if ($vanceConfig['version'] -ne 1 -or $vanceProfile -isnot [Collections.IDictionary] -or $vanceProfile['enabled'] -isnot [bool] -or (-not $vanceRemoval -and -not $vanceProfile['enabled']) -or
        $vanceProfile.Count -ne 5 -or @($vanceProfile.Keys | Where-Object { $_ -cnotin @('enabled','operations','client_id','client_secrets_file','encryption_key_env') }).Count -or
        $vanceProfile['operations'] -isnot [Collections.IList] -or $vanceProfile['operations'].Count -ne 1 -or $vanceProfile['operations'][0] -cne 'tasks.task.create') { throw 'Exact independent Tasks create profile required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -isnot [string] -or $vanceKeyRef -cnotmatch '^VANCE_GOOGLE_TASKS_CREATE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Separate create key reference required' }
    if ($vanceProfile['client_id'] -isnot [string] -or $vanceProfile['client_id'] -cnotmatch '^[A-Za-z0-9_-]{1,200}\.apps\.googleusercontent\.com$') { throw 'Explicit separate desktop client required' }
    if (-not $vanceRemoval) {
        if ($ExpectedEmail.Length -gt 254 -or $ExpectedEmail -notmatch '^[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+$' -or ($ExpectedSubject -and $ExpectedSubject -cnotmatch '^[A-Za-z0-9_-]{1,255}$')) { throw 'Exact intended account required' }
        if ($TaskListId.Count -lt 1 -or $TaskListId.Count -gt 20 -or @($TaskListId | Where-Object { $_ -cnotmatch '^[A-Za-z0-9_-]{1,254}={0,2}$' }).Count) { throw 'Exact task list IDs required' }
        $vanceIds = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        foreach ($vanceList in $TaskListId) { if (-not $vanceIds.Add($vanceList)) { throw 'Duplicate list ID' } }
    }
    $vanceConfigDirectory = [IO.Path]::GetDirectoryName($vanceConfigPath)
    $vanceStateValue = if ($vanceConfig['state_directory']) { [string]$vanceConfig['state_directory'] } else { '.vance' }
    $vanceState = [IO.Path]::GetFullPath($vanceStateValue,$vanceConfigDirectory)
    $vanceJournal = Join-Path $vanceState 'pilot.sqlite3'
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceJournal -Force)
    if (-not (Test-Path -LiteralPath $vanceJournal -PathType Leaf)) { throw 'Existing owner journal required' }
    $vanceClient = $vanceProfile['client_secrets_file']
    if ($vanceClient -isnot [string] -or -not [IO.Path]::IsPathFullyQualified($vanceClient)) { throw 'Absolute separate client file required' }
    $vanceClient = [IO.Path]::GetFullPath($vanceClient)
    $vanceRoot = if ($ProviderSecretDirectory) { [IO.Path]::GetFullPath($ProviderSecretDirectory) } else { [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets')) }
    foreach ($vanceBase in @($vanceRepo,$vanceState)) {
        $vancePrefix = $vanceBase.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
        if ($vanceClient.Equals($vanceBase,[StringComparison]::OrdinalIgnoreCase) -or $vanceClient.StartsWith($vancePrefix,[StringComparison]::OrdinalIgnoreCase) -or
            $vanceRoot.Equals($vanceBase,[StringComparison]::OrdinalIgnoreCase) -or $vanceRoot.StartsWith($vancePrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Private client and secret root must be outside checkout and state' }
    }
    if (-not $vanceRemoval) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceClient -Force) }
    $vanceTasksState = Join-Path $vanceState 'google-tasks-create'
    if (Test-Path -LiteralPath $vanceTasksState) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceTasksState -Force) }
    foreach ($vancePeerName in $vanceConfig.Keys) {
        $vancePeer = $vanceConfig[$vancePeerName]
        if ($vancePeerName -ceq 'google_tasks_create' -or $vancePeer -isnot [Collections.IDictionary]) { continue }
        if ($vancePeer['client_id'] -ceq $vanceProfile['client_id']) { throw 'Independent Tasks create client required' }
        if ($vancePeer['client_secrets_file'] -is [string]) {
            $vancePeerClient = [IO.Path]::GetFullPath($vancePeer['client_secrets_file'],$vanceConfigDirectory)
            if ($vancePeerClient.Equals($vanceClient,[StringComparison]::OrdinalIgnoreCase)) { throw 'Independent Tasks create client required' }
        }
        if ($vancePeer['encryption_key_env'] -is [string] -and $vancePeer['encryption_key_env'] -match '^VANCE_GOOGLE_TASKS_CREATE_') { throw 'Independent Tasks create key required' }
    }
    $vanceFailure = 'tasks-create-protected-key-unavailable'
    $vanceKey = Get-VanceProviderSecret $vanceKeyRef $vanceRoot
    if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing protected create key required' }
    # Compare only already-present peer process keys; no unselected DPAPI
    # file or OAuth token read. Normal Studio independently checks all
    # selected protected keys before enabling use.
    $vanceFailure = 'tasks-create-key-not-independent'
    $vanceCreateBytes = [Convert]::FromBase64String($vanceKey.Replace('-','+').Replace('_','/'))
    try {
        $vanceCanonical = [Convert]::ToBase64String($vanceCreateBytes)
        foreach ($vancePeerName in $vanceConfig.Keys) {
            $vancePeer = $vanceConfig[$vancePeerName]
            if ($vancePeerName -ceq 'google_tasks_create' -or $vancePeer -isnot [Collections.IDictionary]) { continue }
            $vancePeerRef = $vancePeer['encryption_key_env']
            if ($vancePeerRef -isnot [string] -or $vancePeerRef -cnotmatch '^[A-Za-z_][A-Za-z0-9_]{0,127}$') { continue }
            $vancePeerValue = [Environment]::GetEnvironmentVariable($vancePeerRef,'Process')
            if ($vancePeerValue -cmatch '^[A-Za-z0-9_-]{43}=$') {
                $vancePeerBytes = [Convert]::FromBase64String($vancePeerValue.Replace('-','+').Replace('_','/'))
                try { if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCanonical) { throw 'Independent create key material required' } }
                finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
            $vancePeerValue = $null
        }
    } finally { [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length); $vanceCanonical = $null }
    $vanceFailure = 'tasks-create-setup-launch-failed'
    $vancePython = Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { $vancePython = Join-Path $vanceRepo '.venv\Scripts\python.exe' }
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Existing Python required' }
    $vanceChild = [Diagnostics.ProcessStartInfo]::new($vancePython)
    $vanceChild.UseShellExecute = $false
    $vanceChild.CreateNoWindow = $false
    $vanceChild.WorkingDirectory = $vanceRepo
    $vanceChild.Environment.Clear()
    foreach ($vanceName in @('SystemRoot','WINDIR','SYSTEMDRIVE','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMDATA','PATHEXT')) {
        $vanceValue = [Environment]::GetEnvironmentVariable($vanceName,'Process')
        if ($vanceValue) { $vanceChild.Environment[$vanceName] = $vanceValue }
    }
    $vanceChild.Environment['PYTHONPATH'] = Join-Path $vanceRepo 'prototype'
    $vanceChild.Environment['PYTHONNOUSERSITE'] = '1'
    $vanceChild.Environment[$vanceKeyRef] = $vanceKey
    $vanceArgs = @('-m','imperium.pilot.google_tasks_create_setup','--config',$vanceConfigPath,'--account',$Account)
    if ($vanceRemoval) { $vanceArgs += '--revoke' }
    else {
        $vanceArgs += @('--expected-email',$ExpectedEmail)
        if ($ExpectedSubject) { $vanceArgs += @('--expected-subject',$ExpectedSubject) }
        foreach ($vanceList in $TaskListId) { $vanceArgs += @('--tasklist-id',$vanceList) }
        if ($ReplaceExisting) { $vanceArgs += '--replace-existing' }
    }
    foreach ($vanceArg in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArg) }
    $vanceProcess = [Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExit = $vanceProcess.ExitCode
} catch { [Console]::Error.WriteLine('vance-google-tasks-create-setup: ' + $vanceFailure) }
finally {
    if ($vanceProcess) { if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }; $vanceProcess.Dispose() }
    if ($vanceChild -and $vanceKeyRef) { [void]$vanceChild.Environment.Remove($vanceKeyRef) }
    $vanceKey = $null
    $vancePeerValue = $null
    $vanceValue = $null
}
exit $vanceExit
