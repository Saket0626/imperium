#Requires -Version 7.2
<#
.SYNOPSIS
Run explicit owner-local Notion OAuth setup with protected local credentials.
.DESCRIPTION
Loads only the configured Notion client ID/secret and independent Fernet key
from this process or CurrentUser DPAPI provider-secret files. No provider
request is made by the launcher itself. The child requires two interactive
reviews before consent and local grant publication. Initializing/saving
credentials is explicit; no replacement or rotation is implicit.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidateNotNullOrEmpty()] [string[]]$PageId,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [ValidateRange(1,168)] [int]$Hours = 24,
    [switch]$ReplaceExisting,
    [switch]$InitializeEncryptionKey,
    [switch]$SaveClientCredentials,
    [string]$SecretDirectory
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceProcess = $null
$vanceChild = $null
$vanceKeyBytes = $null
$vanceSecure = $null
$vanceValues = @{}
$vanceFailure = 'invalid-notion-setup-configuration'
$vanceExitCode = 1

function Assert-NotReparse([IO.FileSystemInfo]$Info) {
    $vanceAncestor = $Info
    while ($vanceAncestor) {
        if ($vanceAncestor.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Protected path has a reparse point'
        }
        $vanceAncestor = if ($vanceAncestor -is [IO.FileInfo]) { $vanceAncestor.Directory } else { $vanceAncestor.Parent }
    }
}
function Get-NotionProtectedValue([string]$Name, [string]$Root) {
    $vanceExisting = [Environment]::GetEnvironmentVariable($Name, 'Process')
    if ($vanceExisting) { return $vanceExisting }
    $vancePath = Join-Path $Root ($Name.ToLowerInvariant() + '.dpapi')
    $vanceFile = Get-Item -LiteralPath $vancePath -Force
    if ($vanceFile -isnot [IO.FileInfo] -or $vanceFile.Length -lt 1 -or $vanceFile.Length -gt 16384) {
        throw 'Protected value file invalid'
    }
    Assert-NotReparse $vanceFile
    $vanceRaw = $null
    try {
        $vanceRaw = [Security.Cryptography.ProtectedData]::Unprotect(
            [IO.File]::ReadAllBytes($vanceFile.FullName),
            [Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),
            [Security.Cryptography.DataProtectionScope]::CurrentUser)
        if ($vanceRaw.Length -lt 1 -or $vanceRaw.Length -gt 8192) { throw 'Protected value invalid' }
        $vanceResult = [Text.UTF8Encoding]::new($false,$true).GetString($vanceRaw)
        if ($vanceResult -match '[\x00-\x1f\x7f]') { throw 'Protected value invalid' }
        return $vanceResult
    } finally {
        if ($vanceRaw) { [Array]::Clear($vanceRaw,0,$vanceRaw.Length) }
    }
}
try {
    if (-not $IsWindows) { throw 'Windows required' }
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vancePath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    $vanceConfig = Get-Content -LiteralPath $vancePath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceConfig.version -ne 1 -or $vanceConfig['notion'] -isnot [Collections.IDictionary]) { throw 'Notion profile required' }
    $vanceProfile = $vanceConfig['notion']
    if ($vanceProfile['enabled'] -ne $true -or @($vanceProfile['operations']).Count -ne 1 -or $vanceProfile['operations'][0] -cne 'notion.page.read') {
        throw 'Narrow Notion read profile required'
    }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    $vanceIdRef = $vanceProfile['oauth_client_id_env']
    $vanceSecretRef = $vanceProfile['oauth_client_secret_env']
    if ($vanceKeyRef -cnotmatch '^VANCE_NOTION_[A-Z0-9_]*ENCRYPTION_KEY$' -or
        $vanceIdRef -cnotmatch '^VANCE_NOTION_[A-Z0-9_]*CLIENT_ID$' -or
        $vanceSecretRef -cnotmatch '^VANCE_NOTION_[A-Z0-9_]*CLIENT_SECRET$') { throw 'Invalid Notion protected refs' }
    if ($PageId.Count -lt 1 -or $PageId.Count -gt 20 -or @($PageId | Where-Object { $_ -cnotmatch '^(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$' }).Count) { throw 'Exact page IDs required' }
    $vanceState = [IO.Path]::GetFullPath([string]$vanceConfig['state_directory'],[IO.Path]::GetDirectoryName($vancePath))
    if (-not (Test-Path -LiteralPath (Join-Path $vanceState 'pilot.sqlite3') -PathType Leaf)) { throw 'Existing owner store required' }
    Assert-NotReparse (Get-Item -LiteralPath $vanceState -Force)

    $vanceDefaultRoot = [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    $vanceRoot = if ($SecretDirectory) { [IO.Path]::GetFullPath($SecretDirectory) } else { $vanceDefaultRoot }
    $vanceRepoPrefix = $vanceRepo.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
    if ($vanceRoot.Equals($vanceRepo,[StringComparison]::OrdinalIgnoreCase) -or $vanceRoot.StartsWith($vanceRepoPrefix,[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Protect secrets outside checkout'
    }
    if (($InitializeEncryptionKey -or $SaveClientCredentials) -and -not $vanceRoot.Equals($vanceDefaultRoot,[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Existing provider helper uses the default protected directory'
    }
    if (Test-Path -LiteralPath $vanceRoot) { Assert-NotReparse (Get-Item -LiteralPath $vanceRoot -Force) }
    $vanceHelper = Join-Path $PSScriptRoot 'vance-provider-secrets.ps1'
    if (($InitializeEncryptionKey -or $SaveClientCredentials) -and -not (Test-Path -LiteralPath $vanceHelper -PathType Leaf)) { throw 'Existing protected secret helper unavailable' }

    if ($InitializeEncryptionKey) {
        $vanceFailure = 'notion-key-initialization-refused'
        $vanceKeyPath = Join-Path $vanceRoot ($vanceKeyRef.ToLowerInvariant() + '.dpapi')
        $vanceNotionState = Join-Path $vanceState 'notion'
        # Never replace a key or regenerate one beside an existing grant store.
        if ([Environment]::GetEnvironmentVariable($vanceKeyRef,'Process') -or (Test-Path -LiteralPath $vanceKeyPath) -or
            ((Test-Path -LiteralPath $vanceNotionState) -and (Get-ChildItem -LiteralPath $vanceNotionState -Force | Select-Object -First 1))) {
            throw 'Existing key or Notion state; refuse initialization'
        }
        $vanceKeyBytes = [byte[]]::new(32)
        [Security.Cryptography.RandomNumberGenerator]::Fill($vanceKeyBytes)
        $vanceKeyText = [Convert]::ToBase64String($vanceKeyBytes).Replace('+','-').Replace('/','_')
        $vanceSecure = ConvertTo-SecureString $vanceKeyText -AsPlainText -Force
        $vanceKeyText = $null
        & $vanceHelper -Name $vanceKeyRef -Secret $vanceSecure | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Protected key initialization failed' }
        $vanceSecure.Dispose(); $vanceSecure = $null
        [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length)
        $vanceKeyBytes = $null
    }
    if ($SaveClientCredentials) {
        $vanceFailure = 'notion-client-credential-save-failed'
        foreach ($vanceRef in @($vanceIdRef,$vanceSecretRef)) {
            $vanceSecretPath = Join-Path $vanceRoot ($vanceRef.ToLowerInvariant() + '.dpapi')
            if (-not [Environment]::GetEnvironmentVariable($vanceRef,'Process') -and -not (Test-Path -LiteralPath $vanceSecretPath)) {
                & $vanceHelper -Name $vanceRef | Out-Null
                if ($LASTEXITCODE -ne 0) { throw 'Protected client value unavailable' }
            }
        }
    }
    $vanceFailure = 'notion-protected-values-unavailable'
    foreach ($vanceRef in @($vanceKeyRef,$vanceIdRef,$vanceSecretRef)) {
        $vanceValues[$vanceRef] = Get-NotionProtectedValue $vanceRef $vanceRoot
    }
    if ($vanceValues[$vanceKeyRef] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Fernet key invalid' }

    $vanceFailure = 'notion-setup-launch-failed'
    $vancePython = Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) {
        $vancePython = Join-Path $vanceRepo '.venv\Scripts\python.exe'
    }
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Existing VANCE Python unavailable' }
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
    foreach ($vanceRef in $vanceValues.Keys) { $vanceChild.Environment[$vanceRef] = $vanceValues[$vanceRef] }
    $vanceArgs = @('-m','imperium.pilot.notion_setup','--config',$vancePath,'--account',$Account,'--hours',[string]$Hours)
    foreach ($vancePage in $PageId) { $vanceArgs += @('--page-id',$vancePage) }
    if ($ReplaceExisting) { $vanceArgs += '--replace-existing' }
    foreach ($vanceArg in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArg) }
    $vanceProcess = [Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-notion-setup: ' + $vanceFailure)
} finally {
    if ($vanceProcess) {
        if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }
        $vanceProcess.Dispose()
    }
    if ($vanceChild) {
        foreach ($vanceRef in $vanceValues.Keys) { [void]$vanceChild.Environment.Remove($vanceRef) }
    }
    if ($vanceKeyBytes) { [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length) }
    if ($vanceSecure) { $vanceSecure.Dispose() }
    $vanceValues.Clear()
    $vanceValue = $null
}
exit $vanceExitCode
