#Requires -Version 7.2
<#
.SYNOPSIS
Run explicit private owner-local Linear setup using a public client.
.DESCRIPTION
Loads only the configured independent Linear encryption key into the
interactive child. No provider request is made by this launcher, no existing
credential is rotated, and no carrier or model worker is started. The child
requires Linear user-actor read-only PKCE consent and exact local account/project review. Use explicit
-InitializeEncryptionKey only for a new empty provider state.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{6,128}$')] [string]$ClientId,
    [ValidateRange(1024,65535)] [int]$CallbackPort = 8798,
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
$vanceFailure = 'invalid-linear-setup-configuration'
$vanceExitCode = 1
try {
    if (-not $IsWindows) { throw 'Windows required' }
    if ($DiscoverProjects.IsPresent -eq $ExactProjectIds.IsPresent) { throw 'Select exactly one local project selection mode' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vancePath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $vancePath -Force)
    $vanceConfig = Get-Content -LiteralPath $vancePath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceConfig.version -ne 1 -or $vanceConfig['linear'] -isnot [Collections.IDictionary]) { throw 'Linear profile required' }
    $vanceProfile = $vanceConfig['linear']
    if ($vanceProfile['client_id'] -cne $ClientId -or
        ($vanceProfile['callback_port'] -isnot [int] -and $vanceProfile['callback_port'] -isnot [long]) -or
        $vanceProfile['callback_port'] -ne $CallbackPort) { throw 'Configured client and exact registered callback port required' }
    foreach ($vanceRaw in @('token','access_token','refresh_token','client_secret','encryption_key')) {
        if ($vanceProfile.Contains($vanceRaw)) { throw 'Protected references only' }
    }

    foreach ($vanceExpected in @('expected_subject','expected_organization_id')) {
        $vanceExpectedId = $vanceProfile[$vanceExpected]
        if ($null -ne $vanceExpectedId -and ($vanceExpectedId -isnot [string] -or $vanceExpectedId -cnotmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' -or $vanceExpectedId -eq [Guid]::Empty.ToString())) { throw 'Invalid expected user or workspace UUID' }
    }
    $vanceOperations = @($vanceProfile['operations'])
    if ($vanceProfile['enabled'] -isnot [bool] -or -not $vanceProfile['enabled'] -or $vanceProfile['operations'] -isnot [Array] -or $vanceOperations.Count -lt 1 -or $vanceOperations.Count -gt 2 -or
        @($vanceOperations | Where-Object { $_ -cnotin @('linear.project.get','linear.issues.list') }).Count -or
        @($vanceOperations | Select-Object -Unique).Count -ne $vanceOperations.Count) { throw 'Narrow read profile required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -cnotmatch '^VANCE_LINEAR_[A-Z0-9_]*ENCRYPTION_KEY$' -or $vanceKeyRef.Length -gt 102) { throw 'Invalid dedicated key reference' }
    foreach ($vanceOther in $vanceConfig.Keys) {
        if ($vanceOther -eq 'linear' -or $vanceConfig[$vanceOther] -isnot [Collections.IDictionary]) { continue }
        $vanceOtherProfile = $vanceConfig[$vanceOther]
        if ($vanceOtherProfile['client_id'] -ceq $ClientId) { throw 'Provider client applications must be independent' }
        foreach ($vanceOtherField in $vanceOtherProfile.Keys) {
            if ($vanceOtherField -like '*_env' -and $vanceOtherProfile[$vanceOtherField] -ieq $vanceKeyRef) { throw 'Provider key reference must be independent' }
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
    $vanceLinearState = Join-Path $vanceState 'linear'
    if (Test-Path -LiteralPath $vanceLinearState) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceLinearState -Force) }
    if ($InitializeEncryptionKey) {
        $vanceFailure = 'linear-key-initialization-refused'
        if (-not $vanceRoot.Equals($vanceDefaultRoot,[StringComparison]::OrdinalIgnoreCase)) { throw 'Provider helper uses default protected directory' }
        $vanceHelper = Join-Path $PSScriptRoot 'vance-provider-secrets.ps1'
        $vanceKeyPath = Join-Path $vanceRoot ($vanceKeyRef.ToLowerInvariant() + '.dpapi')
        if ([Environment]::GetEnvironmentVariable($vanceKeyRef,'Process') -or (Test-Path -LiteralPath $vanceKeyPath) -or
            ((Test-Path -LiteralPath $vanceLinearState) -and (Get-ChildItem -LiteralPath $vanceLinearState -Force | Select-Object -First 1))) { throw 'Existing key or state, refuse initialization' }
        if (-not (Test-Path -LiteralPath $vanceHelper -PathType Leaf)) { throw 'Protected helper unavailable' }
        $vanceKeyBytes = [byte[]]::new(32)
        [Security.Cryptography.RandomNumberGenerator]::Fill($vanceKeyBytes)
        $vanceSecure = ConvertTo-SecureString ([Convert]::ToBase64String($vanceKeyBytes).Replace('+','-').Replace('/','_')) -AsPlainText -Force
        & $vanceHelper -Name $vanceKeyRef -Secret $vanceSecure | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Protected key initialization failed' }
        $vanceSecure.Dispose(); $vanceSecure = $null
        [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length); $vanceKeyBytes = $null
    }
    $vanceFailure = 'existing-protected-linear-key-unavailable'
    $vanceKey = Get-VanceProviderSecret $vanceKeyRef $vanceRoot
    if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid Fernet key' }
    foreach ($vanceOther in $vanceConfig.Keys) {
        if ($vanceOther -ne 'linear' -and $vanceConfig[$vanceOther] -is [Collections.IDictionary]) {
            foreach ($vanceOtherField in $vanceConfig[$vanceOther].Keys) {
                $vanceOtherRef = $vanceConfig[$vanceOther][$vanceOtherField]
                if ($vanceOtherField -like '*_env' -and $vanceOtherRef -is [string] -and $vanceOtherRef -match '^[A-Za-z_][A-Za-z0-9_]{0,127}$' -and [Environment]::GetEnvironmentVariable($vanceOtherRef,'Process') -ceq $vanceKey) { throw 'Provider key must be independent' }
            }
        }
    }
    $vanceFailure = 'linear-setup-launch-failed'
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
    $vanceArgs = @('-m','imperium.pilot.linear_setup','--owner-config',$vancePath,'--owner-account',$Account,'--client-id',$ClientId,'--callback-port',([string]$CallbackPort))
    if ($DiscoverProjects) { $vanceArgs += '--discover-projects' } else { $vanceArgs += '--exact-project-ids' }
    if ($ReplaceExisting) { $vanceArgs += '--replace-existing' }
    foreach ($vanceArgument in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArgument) }
    $vanceProcess = [Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-linear-setup: ' + $vanceFailure)
} finally {
    if ($vanceProcess) {
        if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }
        $vanceProcess.Dispose()
    }
    if ($vanceChild -and $vanceKeyRef) { [void]$vanceChild.Environment.Remove($vanceKeyRef) }
    if ($vanceSecure) { $vanceSecure.Dispose() }
    if ($vanceKeyBytes) { [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length) }
    $vanceKey = $null
}
exit $vanceExitCode
