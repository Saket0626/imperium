#Requires -Version 7.2
<#
.SYNOPSIS
Run explicit private owner-local Asana setup using a separately registered app.
.DESCRIPTION
Loads only the configured independent Asana encryption key and protected app secret into the
interactive child. No provider request is made by this launcher, no existing
credential is rotated, and no carrier or model worker is started. The child
requires Asana delegated user read-only OAuth/PKCE consent and exact local account/project review. Use explicit
-InitializeEncryptionKey only for a new empty provider state.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidatePattern('^[1-9][0-9]{0,63}$')] [string]$ClientId,
    [ValidateSet(3334)] [int]$CallbackPort = 3334,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [switch]$DiscoverProjects,
    [switch]$ExactProjectIds,
    [switch]$ReplaceExisting,
    [switch]$InitializeEncryptionKey,
    [string]$SecretDirectory
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceProcess = $null
$vanceChild = $null
$vanceKey = $null
$vanceKeyBytes = $null
$vanceSecure = $null
$vanceKeyRef = $null
$vanceSecretRef = $null
$vanceAppSecret = $null
$vanceFailure = 'invalid-asana-setup-configuration'
$vanceExitCode = 1
try {
    if (-not $IsWindows) { throw 'Windows required' }
    if ($DiscoverProjects.IsPresent -eq $ExactProjectIds.IsPresent) { throw 'Select exactly one local project selection mode' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vancePath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $vancePath -Force)
    $vanceConfig = Get-Content -LiteralPath $vancePath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceConfig.version -ne 1 -or $vanceConfig['asana'] -isnot [Collections.IDictionary]) { throw 'Asana profile required' }
    $vanceProfile = $vanceConfig['asana']
    if ($vanceProfile['client_id'] -cne $ClientId -or
        ($vanceProfile['callback_port'] -isnot [int] -and $vanceProfile['callback_port'] -isnot [long]) -or
        $vanceProfile['callback_port'] -ne $CallbackPort) { throw 'Configured client and exact registered callback port required' }
    foreach ($vanceRaw in @('token','access_token','refresh_token','client_secret','encryption_key')) {
        if ($vanceProfile.Contains($vanceRaw)) { throw 'Protected references only' }
    }

    if ($vanceProfile['expected_workspace_id'] -isnot [string] -or $vanceProfile['expected_workspace_id'] -cnotmatch '^[1-9][0-9]{0,63}$') { throw 'Exact expected workspace GID required' }
    $vanceExpected = $vanceProfile['expected_subject']
    if ($null -ne $vanceExpected -and ($vanceExpected -isnot [string] -or $vanceExpected -cnotmatch '^[1-9][0-9]{0,63}$')) { throw 'Invalid expected user GID' }
    $vanceOperations = @($vanceProfile['operations'])
    if ($vanceProfile['enabled'] -isnot [bool] -or -not $vanceProfile['enabled'] -or $vanceProfile['operations'] -isnot [Array] -or $vanceOperations.Count -lt 1 -or $vanceOperations.Count -gt 2 -or
        @($vanceOperations | Where-Object { $_ -cnotin @('asana.project.get','asana.tasks.list') }).Count -or
        @($vanceOperations | Select-Object -Unique).Count -ne $vanceOperations.Count) { throw 'Narrow read profile required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -cnotmatch '^VANCE_ASANA_[A-Z0-9_]*ENCRYPTION_KEY$' -or $vanceKeyRef.Length -gt 102) { throw 'Invalid dedicated key reference' }
    $vanceSecretRef = $vanceProfile['oauth_client_secret_env']
    if ($vanceSecretRef -cnotmatch '^VANCE_ASANA_[A-Z0-9_]*CLIENT_SECRET$' -or $vanceSecretRef.Length -gt 102) { throw 'Independent protected app secret required' }
    foreach ($vanceOther in $vanceConfig.Keys) {
        if ($vanceOther -eq 'asana' -or $vanceConfig[$vanceOther] -isnot [Collections.IDictionary]) { continue }
        $vanceOtherProfile = $vanceConfig[$vanceOther]
        if ($vanceOtherProfile['client_id'] -ceq $ClientId) { throw 'Provider client applications must be independent' }
        foreach ($vanceOtherField in $vanceOtherProfile.Keys) {
            if ($vanceOtherField -like '*_env' -and $vanceOtherProfile[$vanceOtherField] -iin @($vanceKeyRef,$vanceSecretRef)) { throw 'Provider key reference must be independent' }
        }
    }
    $vanceState = [IO.Path]::GetFullPath([string]$vanceConfig['state_directory'],[IO.Path]::GetDirectoryName($vancePath))
    $vanceDatabase = Join-Path $vanceState 'pilot.sqlite3'
    if (-not (Test-Path -LiteralPath $vanceDatabase -PathType Leaf)) { throw 'Existing owner database required' }
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceDatabase -Force)
    $vanceDefaultRoot = [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    $vanceRoot = if ($SecretDirectory) { [IO.Path]::GetFullPath($SecretDirectory) } else { $vanceDefaultRoot }
    foreach ($vanceBase in @($vanceRepo,$vanceState)) {
        $vanceBasePrefix = $vanceBase.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
        if ($vanceRoot.Equals($vanceBase,[StringComparison]::OrdinalIgnoreCase) -or $vanceRoot.StartsWith($vanceBasePrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Protected secrets must be outside checkout and state' }
    }
    if (Test-Path -LiteralPath $vanceRoot) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceRoot -Force) }
    $vanceFailure = 'protected-asana-client-secret-unavailable'
    if ([Environment]::GetEnvironmentVariable($vanceSecretRef,'Process')) { throw 'Client secret must come from protected DPAPI file, not parent environment' }
    $vanceSecretPath = Join-Path $vanceRoot ($vanceSecretRef.ToLowerInvariant() + '.dpapi')
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceSecretPath -Force)
    $vanceAppSecret = Get-VanceProviderSecret $vanceSecretRef $vanceRoot
    if ($vanceAppSecret -cnotmatch '^[!-~]{8,4096}$' -or $vanceAppSecret -ceq $ClientId) { throw 'Invalid protected app secret' }
    $vanceAsanaState = Join-Path $vanceState 'asana'
    if (Test-Path -LiteralPath $vanceAsanaState) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceAsanaState -Force) }
    if ($InitializeEncryptionKey) {
        $vanceFailure = 'asana-key-initialization-refused'
        if (-not $vanceRoot.Equals($vanceDefaultRoot,[StringComparison]::OrdinalIgnoreCase)) { throw 'Provider helper uses default protected directory' }
        $vanceHelper = Join-Path $PSScriptRoot 'vance-provider-secrets.ps1'
        $vanceKeyPath = Join-Path $vanceRoot ($vanceKeyRef.ToLowerInvariant() + '.dpapi')
        if ([Environment]::GetEnvironmentVariable($vanceKeyRef,'Process') -or (Test-Path -LiteralPath $vanceKeyPath) -or
            ((Test-Path -LiteralPath $vanceAsanaState) -and (Get-ChildItem -LiteralPath $vanceAsanaState -Force | Select-Object -First 1))) { throw 'Existing key or state, refuse initialization' }
        if (-not (Test-Path -LiteralPath $vanceHelper -PathType Leaf)) { throw 'Protected helper unavailable' }
        $vanceKeyBytes = [byte[]]::new(32)
        [Security.Cryptography.RandomNumberGenerator]::Fill($vanceKeyBytes)
        $vanceSecure = ConvertTo-SecureString ([Convert]::ToBase64String($vanceKeyBytes).Replace('+','-').Replace('/','_')) -AsPlainText -Force
        & $vanceHelper -Name $vanceKeyRef -Secret $vanceSecure | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Protected key initialization failed' }
        $vanceSecure.Dispose(); $vanceSecure = $null
        [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length); $vanceKeyBytes = $null
    }
    $vanceFailure = 'existing-protected-asana-key-unavailable'
    $vanceKey = Get-VanceProviderSecret $vanceKeyRef $vanceRoot
    if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$' -or $vanceKey -ceq $vanceAppSecret) { throw 'Invalid Fernet key' }
    foreach ($vanceOther in $vanceConfig.Keys) {
        if ($vanceOther -ne 'asana' -and $vanceConfig[$vanceOther] -is [Collections.IDictionary]) {
            foreach ($vanceOtherField in $vanceConfig[$vanceOther].Keys) {
                $vanceOtherRef = $vanceConfig[$vanceOther][$vanceOtherField]
                if ($vanceOtherField -like '*_env' -and $vanceOtherRef -is [string] -and $vanceOtherRef -match '^[A-Za-z_][A-Za-z0-9_]{0,127}$' -and [Environment]::GetEnvironmentVariable($vanceOtherRef,'Process') -cin @($vanceKey,$vanceAppSecret)) { throw 'Provider key must be independent' }
            }
        }
    }
    $vanceFailure = 'asana-setup-launch-failed'
    $vancePython = Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { $vancePython = Join-Path $vanceRepo '.venv\Scripts\python.exe' }
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Existing VANCE Python required' }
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
    $vanceChild.Environment[$vanceSecretRef] = $vanceAppSecret
    $vanceArgs = @('-m','imperium.pilot.asana_setup','--owner-config',$vancePath,'--owner-account',$Account,'--client-id',$ClientId,'--callback-port',([string]$CallbackPort))
    if ($DiscoverProjects) { $vanceArgs += '--discover-projects' } else { $vanceArgs += '--exact-project-ids' }
    if ($ReplaceExisting) { $vanceArgs += '--replace-existing' }
    foreach ($vanceArgument in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArgument) }
    $vanceProcess = [Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-asana-setup: ' + $vanceFailure)
} finally {
    if ($vanceProcess) {
        if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }
        $vanceProcess.Dispose()
    }
    if ($vanceChild -and $vanceKeyRef) { [void]$vanceChild.Environment.Remove($vanceKeyRef) }
    if ($vanceChild -and $vanceSecretRef) { [void]$vanceChild.Environment.Remove($vanceSecretRef) }
    $vanceAppSecret = $null
    if ($vanceSecure) { $vanceSecure.Dispose() }
    if ($vanceKeyBytes) { [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length) }
    $vanceKey = $null
}
exit $vanceExitCode
