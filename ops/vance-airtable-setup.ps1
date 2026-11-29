#Requires -Version 7.2
<#
.SYNOPSIS
Explicit private owner-local Airtable public-client setup. Existing key only.
.DESCRIPTION
PlanOnly validates non-secret configuration and shows the exact registered
loopback URI. It never loads a key, launches the child/browser or contacts a
provider. Actual setup requires an existing eligible independent public-client
OAuth app, exact owner subject and protected key. No account/key initialization,
refresh or automatic consent is performed by the launcher.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{6,128}$')] [string]$ClientId,
    [ValidateRange(1024,65535)] [int]$CallbackPort = 8795,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [Parameter(Mandatory)] [switch]$ExactTableFields,
    [switch]$ReplaceExisting,
    [switch]$PlanOnly,
    [string]$SecretDirectory
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceProcess = $null
$vanceChild = $null
$vanceKey = $null
$vanceKeyRef = $null
$vanceKeyBytes = $null
$vanceFailure = 'invalid-airtable-setup-configuration'
$vanceExitCode = 1
try {
    if (-not $IsWindows -or -not $ExactTableFields) { throw 'Explicit existing Windows owner setup required' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vancePath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $vancePath -Force)
    $vanceConfig = Get-Content -LiteralPath $vancePath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceConfig['version'] -ne 1 -or $vanceConfig['airtable'] -isnot [Collections.IDictionary]) { throw 'Airtable profile required' }
    $vanceProfile = $vanceConfig['airtable']
    if ($vanceProfile['enabled'] -isnot [bool] -or -not $vanceProfile['enabled'] -or
        $vanceProfile['client_id'] -cne $ClientId -or $vanceProfile['expected_subject'] -cnotmatch '^usr[A-Za-z0-9]{14}$' -or
        ($vanceProfile['callback_port'] -isnot [int] -and $vanceProfile['callback_port'] -isnot [long]) -or
        $vanceProfile['callback_port'] -ne $CallbackPort -or $vanceProfile['metadata_retention'] -cne 'transient-only') { throw 'Configured exact owner, client and callback required' }
    foreach ($vanceRaw in @('token','access_token','refresh_token','client_secret','client_secret_env','encryption_key')) {
        if ($vanceProfile.Contains($vanceRaw)) { throw 'Existing protected references only' }
    }
    $vanceOperations = @($vanceProfile['operations'])
    if ($vanceOperations.Count -ne 1 -or $vanceOperations[0] -cne 'airtable.records.list') { throw 'Exact read operation required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -cnotmatch '^VANCE_AIRTABLE_[A-Z0-9_]*ENCRYPTION_KEY$' -or $vanceKeyRef.Length -gt 102) { throw 'Invalid dedicated key reference' }
    foreach ($vanceOther in $vanceConfig.Keys) {
        if ($vanceOther -ceq 'airtable' -or $vanceConfig[$vanceOther] -isnot [Collections.IDictionary]) { continue }
        $vancePeer = $vanceConfig[$vanceOther]
        if ($vancePeer['client_id'] -ceq $ClientId) { throw 'Provider client applications must be independent' }
        foreach ($vanceField in $vancePeer.Keys) {
            if ($vanceField -like '*_env' -and $vancePeer[$vanceField] -ieq $vanceKeyRef) { throw 'Provider key reference must be independent' }
        }
    }
    $vanceState = [IO.Path]::GetFullPath([string]$vanceConfig['state_directory'],[IO.Path]::GetDirectoryName($vancePath))
    $vanceDatabase = Join-Path $vanceState 'pilot.sqlite3'
    if (-not (Test-Path -LiteralPath $vanceDatabase -PathType Leaf)) { throw 'Existing owner database required' }
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceDatabase -Force)
    $vanceAirtableState = Join-Path $vanceState 'airtable'
    if (Test-Path -LiteralPath $vanceAirtableState) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceAirtableState -Force) }
    $vanceDefaultRoot = [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    $vanceRoot = if ($SecretDirectory) { [IO.Path]::GetFullPath($SecretDirectory) } else { $vanceDefaultRoot }
    foreach ($vanceBase in @($vanceRepo,$vanceState)) {
        $vancePrefix = $vanceBase.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
        if ($vanceRoot.Equals($vanceBase,[StringComparison]::OrdinalIgnoreCase) -or $vanceRoot.StartsWith($vancePrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Protected keys must be outside checkout and state' }
    }
    if ($PlanOnly) {
        [ordered]@{provider='airtable';operation='airtable.records.list';scope='data.records:read';metadata_retention='transient-only';callback_uri="http://127.0.0.1:$CallbackPort/vance-airtable";exact_table_fields=$true;replace_existing=$ReplaceExisting.IsPresent;credentials_loaded=$false;browser_started=$false;provider_contacted=$false} | ConvertTo-Json -Compress
        $vanceExitCode=0
    } else {
        $vanceFailure = 'existing-protected-airtable-key-unavailable'
        if (Test-Path -LiteralPath $vanceRoot) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceRoot -Force) }
        $vanceKey = Get-VanceProviderSecret $vanceKeyRef $vanceRoot
        if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid Fernet key' }
        $vanceKeyBytes=[Convert]::FromBase64String($vanceKey.Replace('-','+').Replace('_','/'))
        if ($vanceKeyBytes.Length -ne 32) { throw 'Invalid Fernet key length' }
        $vanceCanonical=[Convert]::ToBase64String($vanceKeyBytes)
        # Compare only configured enabled peer keys that are already present.
        # No peer material enters the child or output; disabled/unconfigured
        # peers are never inspected by this setup launcher.
        $vanceFailure = 'airtable-key-not-independent'
        foreach ($vanceOther in $vanceConfig.Keys) {
            if ($vanceOther -ceq 'airtable' -or $vanceConfig[$vanceOther] -isnot [Collections.IDictionary]) { continue }
            $vancePeer=$vanceConfig[$vanceOther]
            if ($vancePeer['enabled'] -ne $true) { continue }
            $vancePeerRef=$vancePeer['encryption_key_env']
            if ($vancePeerRef -isnot [string] -or $vancePeerRef -cnotmatch '^VANCE_[A-Z0-9_]{1,96}$') { continue }
            if (-not [Environment]::GetEnvironmentVariable($vancePeerRef,'Process') -and -not (Test-Path -LiteralPath (Join-Path $vanceRoot ($vancePeerRef.ToLowerInvariant()+'.dpapi')) -PathType Leaf)) { continue }
            $vancePeerKey=$null; $vancePeerBytes=$null
            try {
                $vancePeerKey=Get-VanceProviderSecret $vancePeerRef $vanceRoot
                if ($vancePeerKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid enabled peer key' }
                $vancePeerBytes=[Convert]::FromBase64String($vancePeerKey.Replace('-','+').Replace('_','/'))
                if ($vancePeerBytes.Length -ne 32 -or [Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCanonical) { throw 'Provider key material must be independent' }
            } finally {
                if ($vancePeerBytes) { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
                $vancePeerKey=$null
            }
        }
        $vanceCanonical=$null
        $vanceFailure='airtable-setup-launch-failed'
        $vancePython=Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { $vancePython=Join-Path $vanceRepo '.venv\Scripts\python.exe' }
        if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Existing VANCE Python required' }
        $vanceChild=[Diagnostics.ProcessStartInfo]::new($vancePython)
        $vanceChild.UseShellExecute=$false
        $vanceChild.CreateNoWindow=$false
        $vanceChild.WorkingDirectory=$vanceRepo
        $vanceChild.Environment.Clear()
        foreach ($vanceName in @('SystemRoot','WINDIR','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMDATA','PATHEXT')) {
            $vanceValue=[Environment]::GetEnvironmentVariable($vanceName,'Process')
            if ($vanceValue) { $vanceChild.Environment[$vanceName]=$vanceValue }
        }
        $vanceChild.Environment['PYTHONPATH']=Join-Path $vanceRepo 'prototype'
        $vanceChild.Environment['PYTHONNOUSERSITE']='1'
        $vanceChild.Environment[$vanceKeyRef]=$vanceKey
        $vanceArgs=@('-m','imperium.pilot.airtable_setup','--owner-config',$vancePath,'--owner-account',$Account,'--client-id',$ClientId,'--callback-port',([string]$CallbackPort),'--exact-table-fields')
        if ($ReplaceExisting) { $vanceArgs+='--replace-existing' }
        foreach ($vanceArgument in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArgument) }
        $vanceProcess=[Diagnostics.Process]::Start($vanceChild)
        $vanceProcess.WaitForExit()
        $vanceExitCode=$vanceProcess.ExitCode
    }
} catch {
    [Console]::Error.WriteLine('vance-airtable-setup: '+$vanceFailure)
} finally {
    if ($vanceProcess) {
        if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }
        $vanceProcess.Dispose()
    }
    if ($vanceChild -and $vanceKeyRef) { [void]$vanceChild.Environment.Remove($vanceKeyRef) }
    if ($vanceKeyBytes) { [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length) }
    $vanceKey=$null
}
exit $vanceExitCode
