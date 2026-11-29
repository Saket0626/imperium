#Requires -Version 7.2
<#
.SYNOPSIS
Run explicit private owner-local Microsoft Teams setup using a public client.
.DESCRIPTION
Loads only the configured independent Microsoft Teams encryption key into the
interactive child. No provider request is made by this launcher, no existing
credential is rotated, and no carrier or model worker is started. The child
requires Microsoft consent and exact local team/channel/identity review. Use explicit
-InitializeEncryptionKey only for a new empty provider state.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidatePattern('^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$')] [string]$ClientId,
    [Parameter(Mandatory)] [ValidatePattern('^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$')] [string]$TenantId,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [Parameter(Mandatory)] [switch]$ExactChannelPairs,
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
$vanceFailure = 'invalid-microsoft-teams-setup-configuration'
$vanceExitCode = 1
try {
    if (-not $IsWindows) { throw 'Windows required' }
    if (-not $ExactChannelPairs) { throw 'Explicit team/channel pairs required' }
    if ($ClientId -eq [Guid]::Empty.ToString() -or $TenantId -eq [Guid]::Empty.ToString() -or $TenantId -eq '9188040d-6c67-4c5b-b112-36a304b66dad') { throw 'Nonzero ID required' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vancePath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $vancePath -Force)
    $vanceConfig = Get-Content -LiteralPath $vancePath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceConfig.version -ne 1 -or $vanceConfig['microsoft_teams'] -isnot [Collections.IDictionary]) { throw 'Microsoft Teams profile required' }
    $vanceProfile = $vanceConfig['microsoft_teams']
    if (-not $vanceProfile['client_id'] -or $vanceProfile['client_id'] -ne $ClientId) { throw 'Configured client application must match' }
    foreach ($vancePeer in @('microsoft_todo','outlook_mail','outlook_calendar','onedrive','microsoft_onenote','outlook_contacts','microsoft_todo_create')) {
        $vancePeerProfile = $vanceConfig[$vancePeer]
        if ($vancePeerProfile -is [Collections.IDictionary]) {
            $vancePeerClient = $vancePeerProfile['client_id']
            if (($vancePeerProfile['enabled'] -and -not $vancePeerClient) -or
                ($vancePeerClient -and ($vancePeerClient -notmatch '^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$' -or $vancePeerClient -eq [Guid]::Empty.ToString() -or $vancePeerClient -eq $ClientId))) { throw 'Provider client applications must be independent' }
        }
    }
    $vanceOperations = @($vanceProfile['operations'])
    $vanceExpectedTenant = $TenantId
    if ($vanceProfile['enabled'] -isnot [bool] -or -not $vanceProfile['enabled'] -or $vanceProfile['metadata_retention'] -cne 'transient-only' -or
        $vanceProfile['operations'] -isnot [Array] -or $vanceOperations.Count -ne 1 -or $vanceOperations[0] -cne 'microsoft-teams.channel.get' -or
        $vanceProfile['tenant_id'] -ne $vanceExpectedTenant -or $vanceProfile['expected_subject'] -notmatch '^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$' -or
        $vanceProfile['expected_subject'] -eq [Guid]::Empty.ToString() -or @($vanceProfile.Keys | Where-Object { $_ -in @('access_token','refresh_token','token','client_secret','encryption_key') }).Count) { throw 'Exact independent transient Teams profile required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -cnotmatch '^VANCE_MICROSOFT_TEAMS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid dedicated key reference' }
    foreach ($vanceOther in $vanceConfig.Keys) {
        if ($vanceOther -eq 'microsoft_teams') { continue }
        if ($vanceConfig[$vanceOther] -is [Collections.IDictionary] -and $vanceConfig[$vanceOther]['encryption_key_env'] -ieq $vanceKeyRef) { throw 'Provider key reference must be independent' }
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
    $vanceTeamsState = Join-Path $vanceState 'microsoft-teams'
    if (Test-Path -LiteralPath $vanceTeamsState) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceTeamsState -Force) }
    if ($InitializeEncryptionKey) {
        $vanceFailure = 'microsoft-teams-key-initialization-refused'
        if (-not $vanceRoot.Equals($vanceDefaultRoot,[StringComparison]::OrdinalIgnoreCase)) { throw 'Provider helper uses default protected directory' }
        $vanceHelper = Join-Path $PSScriptRoot 'vance-provider-secrets.ps1'
        $vanceKeyPath = Join-Path $vanceRoot ($vanceKeyRef.ToLowerInvariant() + '.dpapi')
        if ([Environment]::GetEnvironmentVariable($vanceKeyRef,'Process') -or (Test-Path -LiteralPath $vanceKeyPath) -or
            ((Test-Path -LiteralPath $vanceTeamsState) -and (Get-ChildItem -LiteralPath $vanceTeamsState -Force | Select-Object -First 1))) { throw 'Existing key or state, refuse initialization' }
        if (-not (Test-Path -LiteralPath $vanceHelper -PathType Leaf)) { throw 'Protected helper unavailable' }
        $vanceKeyBytes = [byte[]]::new(32)
        [Security.Cryptography.RandomNumberGenerator]::Fill($vanceKeyBytes)
        $vanceSecure = ConvertTo-SecureString ([Convert]::ToBase64String($vanceKeyBytes).Replace('+','-').Replace('/','_')) -AsPlainText -Force
        & $vanceHelper -Name $vanceKeyRef -Secret $vanceSecure | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Protected key initialization failed' }
        $vanceSecure.Dispose(); $vanceSecure = $null
        [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length); $vanceKeyBytes = $null
    }
    $vanceFailure = 'existing-protected-microsoft-teams-key-unavailable'
    $vanceKey = Get-VanceProviderSecret $vanceKeyRef $vanceRoot
    if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid Fernet key' }
    foreach ($vanceOther in $vanceConfig.Keys) {
        if ($vanceOther -eq 'microsoft_teams') { continue }
        if ($vanceConfig[$vanceOther] -is [Collections.IDictionary]) {
            $vanceOtherRef = $vanceConfig[$vanceOther]['encryption_key_env']
            if ($vanceOtherRef -and [Environment]::GetEnvironmentVariable([string]$vanceOtherRef,'Process') -ceq $vanceKey) { throw 'Provider key must be independent' }
        }
    }
    $vanceFailure = 'microsoft-teams-setup-launch-failed'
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
    $vanceArgs = @('-m','imperium.pilot.microsoft_teams_setup','--owner-config',$vancePath,'--owner-account',$Account,'--client-id',$ClientId,'--tenant-id',$TenantId)
    $vanceArgs += '--exact-channel-pairs'
    if ($ReplaceExisting) { $vanceArgs += '--replace-existing' }
    foreach ($vanceArgument in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArgument) }
    $vanceProcess = [Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-microsoft-teams-setup: ' + $vanceFailure)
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
