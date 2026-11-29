#Requires -Version 7.2
<#
.SYNOPSIS
Erase one encrypted local Google Tasks create receipt, retaining replay tombstones.
.DESCRIPTION
Requires private interactive exact action confirmation. No grant or OAuth client
is accessed; no Google task is changed. Central history and owner form remain.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,128}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidatePattern('^[a-f0-9]{32}$')] [string]$ActionId,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [string]$ProviderSecretDirectory
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceChild = $null
$vanceProcess = $null
$vanceKey = $null
$vanceKeyRef = $null
$vanceFailure = 'invalid-local-receipt-erase-configuration'
$vanceExit = 1
try {
    if (-not $IsWindows) { throw 'Windows required' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vanceConfigPath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceConfigPath -Force)
    $vanceConfig = Get-Content -LiteralPath $vanceConfigPath -Raw | ConvertFrom-Json -AsHashtable
    $vanceProfile = $vanceConfig['google_tasks_create']
    if ($vanceConfig['version'] -ne 1 -or $vanceProfile -isnot [Collections.IDictionary] -or $vanceProfile['enabled'] -isnot [bool] -or
        @($vanceProfile.Keys | Where-Object { $_ -cnotin @('enabled','operations','client_id','client_secrets_file','encryption_key_env') }).Count -or
        $vanceProfile['operations'] -isnot [Collections.IList] -or $vanceProfile['operations'].Count -ne 1 -or $vanceProfile['operations'][0] -cne 'tasks.task.create') { throw 'Exact independent Tasks create profile required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -isnot [string] -or $vanceKeyRef -cnotmatch '^VANCE_GOOGLE_TASKS_CREATE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Separate create key reference required' }
    foreach ($vancePeerName in $vanceConfig.Keys) {
        $vancePeer = $vanceConfig[$vancePeerName]
        if ($vancePeerName -ceq 'google_tasks_create' -or $vancePeer -isnot [Collections.IDictionary]) { continue }
        if ($vancePeer['encryption_key_env'] -is [string] -and $vancePeer['encryption_key_env'] -match '^VANCE_GOOGLE_TASKS_CREATE_') { throw 'Independent Tasks create key required' }
    }
    $vanceStateValue = if ($vanceConfig['state_directory']) { [string]$vanceConfig['state_directory'] } else { '.vance' }
    $vanceState = [IO.Path]::GetFullPath($vanceStateValue,[IO.Path]::GetDirectoryName($vanceConfigPath))
    foreach ($vanceJournalPath in @((Join-Path $vanceState 'pilot.sqlite3'), (Join-Path $vanceState 'google-tasks-create\google-tasks-create-operations.sqlite3'))) {
        Assert-VanceNotReparse (Get-Item -LiteralPath $vanceJournalPath -Force)
        if (-not (Test-Path -LiteralPath $vanceJournalPath -PathType Leaf)) { throw 'Existing central and protected journals required' }
    }
    $vanceRoot = if ($ProviderSecretDirectory) { [IO.Path]::GetFullPath($ProviderSecretDirectory) } else { [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets')) }
    foreach ($vanceBase in @($vanceRepo,$vanceState)) {
        $vancePrefix = $vanceBase.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
        if ($vanceRoot.Equals($vanceBase,[StringComparison]::OrdinalIgnoreCase) -or $vanceRoot.StartsWith($vancePrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Private secret root must be outside checkout and state' }
    }
    $vanceFailure = 'tasks-create-protected-key-unavailable'
    $vanceKey = Get-VanceProviderSecret $vanceKeyRef $vanceRoot
    if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing protected create key required' }
    $vanceFailure = 'tasks-create-receipt-erase-launch-failed'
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
    foreach ($vanceArg in @('-m','imperium.pilot.tasks_create_receipt_erase','--config',$vanceConfigPath,'--account',$Account,'--action-id',$ActionId)) { $vanceChild.ArgumentList.Add($vanceArg) }
    $vanceProcess = [Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExit = $vanceProcess.ExitCode
} catch { [Console]::Error.WriteLine('vance-google-tasks-create-receipt-erase: ' + $vanceFailure) }
finally {
    if ($vanceProcess) { if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }; $vanceProcess.Dispose() }
    if ($vanceChild -and $vanceKeyRef) { [void]$vanceChild.Environment.Remove($vanceKeyRef) }
    $vanceKey = $null
    $vanceValue = $null
}
exit $vanceExit
