#Requires -Version 7.2
<#
.SYNOPSIS
Explicit private owner-local Calendly confidential Sandbox PKCE setup. Existing protected key and app secret only.
.DESCRIPTION
PlanOnly validates non-secret configuration and shows the exact registered
loopback URI. It never loads a key, launches the child/browser or contacts a
provider. Actual setup requires an existing eligible independent registered Sandbox
OAuth app, exact owner subject and protected key. No account/key initialization,
refresh or automatic consent is performed by the launcher.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9._~-]{3,256}$')] [string]$ClientId,
    [ValidateRange(1024,65535)] [int]$CallbackPort = 8797,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [Parameter(Mandatory)] [switch]$ExactEventTypes,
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
$vanceSecretRef = $null
$vanceAppSecret = $null
$vanceKeyBytes = $null
$vanceFailure = 'invalid-calendly-setup-configuration'
$vanceExitCode = 1
try {
    if (-not $IsWindows -or -not $ExactEventTypes) { throw 'Explicit existing Windows owner setup required' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vancePath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $vancePath -Force)
    $vanceConfig = Get-Content -LiteralPath $vancePath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceConfig['version'] -ne 1 -or $vanceConfig['calendly'] -isnot [Collections.IDictionary]) { throw 'Calendly profile required' }
    $vanceProfile = $vanceConfig['calendly']
    if ($vanceProfile['enabled'] -isnot [bool] -or -not $vanceProfile['enabled'] -or
        $vanceProfile['client_id'] -cne $ClientId -or $vanceProfile['expected_subject'] -isnot [string] -or $vanceProfile['expected_subject'] -cnotmatch '^[A-Za-z0-9_-]{8,128}$' -or
        $vanceProfile['expected_organization_id'] -isnot [string] -or $vanceProfile['expected_organization_id'] -cnotmatch '^[A-Za-z0-9_-]{8,128}$' -or
        $vanceProfile['account_context'] -cne 'scoped-oauth' -or
        $vanceProfile['oauth_environment'] -cne 'sandbox' -or
        $vanceProfile['registered_redirect_uri'] -cne "http://localhost:$CallbackPort/vance-calendly" -or
        ($vanceProfile['callback_port'] -isnot [int] -and $vanceProfile['callback_port'] -isnot [long]) -or
        $vanceProfile['callback_port'] -ne $CallbackPort -or $vanceProfile['metadata_retention'] -cne 'transient-only' -or $vanceProfile['oauth_local_test'] -isnot [bool] -or -not $vanceProfile['oauth_local_test']) { throw 'Configured exact owner, client and callback required' }
    foreach ($vanceRaw in @('token','access_token','refresh_token','client_secret','client_secret_env','encryption_key','personal_access_token')) {
        if ($vanceProfile.Contains($vanceRaw)) { throw 'Existing protected references only' }
    }
    $vanceOperations = @($vanceProfile['operations'])
    if ($vanceOperations.Count -ne 1 -or $vanceOperations[0] -cne 'calendly.event_type.get') { throw 'Exact read operation required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -cnotmatch '^VANCE_CALENDLY_[A-Z0-9_]*ENCRYPTION_KEY$' -or $vanceKeyRef.Length -gt 102) { throw 'Invalid dedicated key reference' }
    $vanceSecretRef = $vanceProfile['oauth_client_secret_env']
    if ($vanceSecretRef -cnotmatch '^VANCE_CALENDLY_[A-Z0-9_]*CLIENT_SECRET$' -or $vanceSecretRef.Length -gt 102) { throw 'Independent protected app secret reference required' }
    foreach ($vanceOther in $vanceConfig.Keys) {
        if ($vanceOther -ceq 'calendly' -or $vanceConfig[$vanceOther] -isnot [Collections.IDictionary]) { continue }
        $vancePeer = $vanceConfig[$vanceOther]
        if ($vancePeer['client_id'] -ceq $ClientId -or $vancePeer['public_client_id'] -ceq $ClientId) { throw 'Provider client applications must be independent' }
        foreach ($vanceField in $vancePeer.Keys) {
            if ($vanceField -like '*_env' -and $vancePeer[$vanceField] -iin @($vanceKeyRef,$vanceSecretRef)) { throw 'Provider key reference must be independent' }
        }
    }
    $vanceState = [IO.Path]::GetFullPath([string]$vanceConfig['state_directory'],[IO.Path]::GetDirectoryName($vancePath))
    $vanceDatabase = Join-Path $vanceState 'pilot.sqlite3'
    if (-not (Test-Path -LiteralPath $vanceDatabase -PathType Leaf)) { throw 'Existing owner database required' }
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceDatabase -Force)
    $vanceCalendlyState = Join-Path $vanceState 'calendly'
    if (Test-Path -LiteralPath $vanceCalendlyState) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceCalendlyState -Force) }
    $vanceDefaultRoot = [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    $vanceRoot = if ($SecretDirectory) { [IO.Path]::GetFullPath($SecretDirectory) } else { $vanceDefaultRoot }
    foreach ($vanceBase in @($vanceRepo,$vanceState)) {
        $vancePrefix = $vanceBase.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
        if ($vanceRoot.Equals($vanceBase,[StringComparison]::OrdinalIgnoreCase) -or $vanceRoot.StartsWith($vancePrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Protected keys must be outside checkout and state' }
    }
    if ($PlanOnly) {
        [ordered]@{provider='calendly';operation='calendly.event_type.get';scopes=@('event_types:read','users:read');metadata_retention='transient-only';callback_uri="http://localhost:$CallbackPort/vance-calendly";exact_event_types=$true;local_test_only=$true;pkce=$true;confidential_client=$true;protected_dpapi_secret=$true;token_endpoint_auth_method='client_secret_basic';grant_types=@('authorization_code');refresh_retained=$false;registration_performed=$false;replace_existing=$ReplaceExisting.IsPresent;credentials_loaded=$false;browser_started=$false;provider_contacted=$false} | ConvertTo-Json -Compress
        $vanceExitCode=0
    } else {
        $vanceFailure = 'existing-protected-calendly-client-secret-unavailable'
        if (Test-Path -LiteralPath $vanceRoot) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceRoot -Force) }
        if ([Environment]::GetEnvironmentVariable($vanceSecretRef,'Process')) { throw 'App secret must be provided through protected DPAPI file' }
        $vanceSecretFile = Join-Path $vanceRoot ($vanceSecretRef.ToLowerInvariant()+'.dpapi')
        Assert-VanceNotReparse (Get-Item -LiteralPath $vanceSecretFile -Force)
        $vanceAppSecret = Get-VanceProviderSecret $vanceSecretRef $vanceRoot
        if ($vanceAppSecret -cnotmatch '^[A-Za-z0-9._~+/-]{8,8192}={0,2}$' -or $vanceAppSecret -ceq $ClientId) { throw 'Protected client secret invalid' }
        $vanceFailure = 'existing-protected-calendly-key-unavailable'
        $vanceKey = Get-VanceProviderSecret $vanceKeyRef $vanceRoot
        if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$' -or $vanceKey -ceq $vanceAppSecret) { throw 'Invalid Fernet key' }
        $vanceKeyBytes=[Convert]::FromBase64String($vanceKey.Replace('-','+').Replace('_','/'))
        if ($vanceKeyBytes.Length -ne 32) { throw 'Invalid Fernet key length' }
        $vanceCanonical=[Convert]::ToBase64String($vanceKeyBytes)
        # Compare only configured enabled peer keys that are already present.
        # No peer material enters the child or output; disabled/unconfigured
        # peers are never inspected by this setup launcher.
        $vanceFailure = 'calendly-key-not-independent'
        foreach ($vanceOther in $vanceConfig.Keys) {
            if ($vanceOther -ceq 'calendly' -or $vanceConfig[$vanceOther] -isnot [Collections.IDictionary]) { continue }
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
        $vanceFailure='calendly-setup-launch-failed'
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
        $vanceChild.Environment[$vanceSecretRef]=$vanceAppSecret
        $vanceArgs=@('-m','imperium.pilot.calendly_setup','--owner-config',$vancePath,'--owner-account',$Account,'--client-id',$ClientId,'--callback-port',([string]$CallbackPort),'--exact-event-types')
        if ($ReplaceExisting) { $vanceArgs+='--replace-existing' }
        foreach ($vanceArgument in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArgument) }
        $vanceProcess=[Diagnostics.Process]::Start($vanceChild)
        $vanceProcess.WaitForExit()
        $vanceExitCode=$vanceProcess.ExitCode
    }
} catch {
    [Console]::Error.WriteLine('vance-calendly-setup: '+$vanceFailure)
} finally {
    if ($vanceProcess) {
        if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }
        $vanceProcess.Dispose()
    }
    if ($vanceChild -and $vanceKeyRef) { [void]$vanceChild.Environment.Remove($vanceKeyRef) }
    if ($vanceChild -and $vanceSecretRef) { [void]$vanceChild.Environment.Remove($vanceSecretRef) }
    $vanceAppSecret=$null
    if ($vanceKeyBytes) { [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length) }
    $vanceKey=$null
}
exit $vanceExitCode
