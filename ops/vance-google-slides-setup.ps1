#Requires -Version 7.2
<# Explicit owner-local separate Slides OAuth. No network or secret output in this launcher. #>
[CmdletBinding(DefaultParameterSetName='Exact')]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,128}$')] [string]$Account,
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,256}$')] [string]$PresentationId,
    [Parameter(Mandatory,ParameterSetName='Exact')] [ValidateNotNullOrEmpty()] [string[]]$PageId,
    [Parameter(Mandatory,ParameterSetName='Picker')] [switch]$PickPages,
    [Parameter(Mandatory,ParameterSetName='Metadata')] [switch]$MetadataOnly,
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
$vanceFailure = 'invalid-slides-setup-configuration'
$vanceExitCode = 1
try {
    if (-not $IsWindows) { throw 'Windows required' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vanceConfigPath = [IO.Path]::GetFullPath($Config,$vanceRepo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceConfigPath -Force)
    $vanceConfig = Get-Content -LiteralPath $vanceConfigPath -Raw | ConvertFrom-Json -AsHashtable
    $vanceProfile = $vanceConfig['google_slides']
    if ($vanceConfig['version'] -ne 1 -or $vanceProfile -isnot [Collections.IDictionary] -or $vanceProfile['enabled'] -ne $true -or
        $vanceProfile['operations'] -isnot [Array] -or @($vanceProfile['operations']).Count -lt 1 -or @($vanceProfile['operations']).Count -gt 2 -or
        @($vanceProfile['operations'] | Where-Object { $_ -cnotin @('slides.presentation.get','slides.page.read') }).Count -or
        @($vanceProfile['operations'] | Sort-Object -Unique).Count -ne @($vanceProfile['operations']).Count) { throw 'Narrow Slides profile required' }
    $vanceKeyRef = $vanceProfile['encryption_key_env']
    if ($vanceKeyRef -cnotmatch '^VANCE_GOOGLE_SLIDES_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Separate Slides key reference required' }
    if ($ExpectedEmail.Length -gt 254 -or $ExpectedEmail -notmatch '^[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+$') { throw 'Intended email required' }
    if ($PSCmdlet.ParameterSetName -eq 'Picker') {
        if (-not $PickPages -or 'slides.page.read' -cnotin $vanceProfile['operations']) { throw 'Explicit page picker mode required' }
    } elseif ($PSCmdlet.ParameterSetName -eq 'Metadata') {
        if (-not $MetadataOnly -or 'slides.presentation.get' -cnotin $vanceProfile['operations']) { throw 'Explicit metadata mode required' }
    } else {
        if ('slides.page.read' -cnotin $vanceProfile['operations'] -or $PageId.Count -lt 1 -or $PageId.Count -gt 20 -or @($PageId | Where-Object { $_ -cnotmatch '^[A-Za-z0-9_][A-Za-z0-9_:-]{4,127}$' }).Count) { throw 'Exact slide IDs required' }
        $vanceResources = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        foreach ($vanceBinding in $PageId) {
            if (-not $vanceResources.Add($vanceBinding)) { throw 'Duplicate slide admission' }
        }
    }
    $vanceClient = [string]$vanceProfile['client_secrets_file']
    if (-not [IO.Path]::IsPathFullyQualified($vanceClient)) { throw 'Explicit absolute local desktop client required' }
    $vanceClient = [IO.Path]::GetFullPath($vanceClient)
    $vanceRepoPrefix = $vanceRepo.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
    if ($vanceClient.StartsWith($vanceRepoPrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Keep desktop client outside checkout' }
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceClient -Force)
    foreach ($vancePeer in @('google','google_workspace','google_sheets','google_contacts','google_tasks','google_classroom','google_forms','google_chat')) {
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
    $vanceJournal = Join-Path $vanceState 'pilot.sqlite3'
    if (-not (Test-Path -LiteralPath $vanceJournal -PathType Leaf)) { throw 'Existing owner store required' }
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceJournal -Force)
    $vanceRoot = [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    if (Test-Path -LiteralPath $vanceRoot) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceRoot -Force) }
    $vanceKeyPath = Join-Path $vanceRoot ($vanceKeyRef.ToLowerInvariant() + '.dpapi')
    $vanceSlidesState = Join-Path $vanceState 'google-slides'
    if (Test-Path -LiteralPath $vanceSlidesState) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceSlidesState -Force) }
    if ($InitializeEncryptionKey) {
        $vanceFailure = 'slides-key-initialization-refused'
        if ([Environment]::GetEnvironmentVariable($vanceKeyRef,'Process') -or (Test-Path -LiteralPath $vanceKeyPath) -or ((Test-Path -LiteralPath $vanceSlidesState) -and (Get-ChildItem -LiteralPath $vanceSlidesState -Force | Select-Object -First 1))) { throw 'Existing key or Slides state' }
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
    $vanceFailure = 'slides-protected-key-unavailable'
    $vanceKey = Get-VanceProviderSecret $vanceKeyRef $vanceRoot
    if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid key' }
    if ($vanceFormsPeer -is [Collections.IDictionary]) {
        $vanceFormsRef = $vanceFormsPeer['encryption_key_env']
        if ($vanceFormsRef -is [string] -and $vanceFormsRef -cmatch '^VANCE_GOOGLE_FORMS_[A-Z0-9_]*ENCRYPTION_KEY$' -and [Environment]::GetEnvironmentVariable($vanceFormsRef,'Process') -ceq $vanceKey) { throw 'Separate Forms key required' }
    }
    if ($vanceChatPeer -is [Collections.IDictionary]) {
        $vanceChatRef = $vanceChatPeer['encryption_key_env']
        if ($vanceChatRef -is [string] -and $vanceChatRef -cmatch '^VANCE_GOOGLE_CHAT_[A-Z0-9_]*ENCRYPTION_KEY$' -and [Environment]::GetEnvironmentVariable($vanceChatRef,'Process') -ceq $vanceKey) { throw 'Separate Chat key required' }
    }
    if ($vanceClassroomPeer -is [Collections.IDictionary]) {
        $vanceClassroomRef = $vanceClassroomPeer['encryption_key_env']
        if ($vanceClassroomRef -is [string] -and $vanceClassroomRef -cmatch '^VANCE_GOOGLE_CLASSROOM_[A-Z0-9_]*ENCRYPTION_KEY$' -and [Environment]::GetEnvironmentVariable($vanceClassroomRef,'Process') -ceq $vanceKey) { throw 'Separate Classroom key required' }
    }
    $vanceFailure = 'slides-setup-launch-failed'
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
    $vanceArgs = @('-m','imperium.pilot.google_slides_setup','--config',$vanceConfigPath,'--account',$Account,'--expected-email',$ExpectedEmail,'--presentation-id',$PresentationId)
    if ($PSCmdlet.ParameterSetName -eq 'Picker') { $vanceArgs += '--pick-pages' }
    elseif ($PSCmdlet.ParameterSetName -eq 'Metadata') { $vanceArgs += '--metadata-only' }
    else { foreach ($vanceBinding in $PageId) { $vanceArgs += @('--page-id',$vanceBinding) } }
    if ($ReplaceExisting) { $vanceArgs += '--replace-existing' }
    foreach ($vanceArg in $vanceArgs) { $vanceChild.ArgumentList.Add($vanceArg) }
    $vanceProcess = [Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-google-slides-setup: ' + $vanceFailure)
} finally {
    if ($vanceProcess) { if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }; $vanceProcess.Dispose() }
    if ($vanceChild -and $vanceKeyRef) { [void]$vanceChild.Environment.Remove($vanceKeyRef) }
    if ($vanceRaw) { [Array]::Clear($vanceRaw,0,$vanceRaw.Length) }
    if ($vanceSecure) { $vanceSecure.Dispose() }
    $vanceKey = $null
    $vanceValue = $null
}
exit $vanceExitCode
