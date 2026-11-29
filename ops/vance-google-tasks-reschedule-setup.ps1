#Requires -Version 7.2
<#
.SYNOPSIS
Validate an independent Google Tasks date-correction setup plan without secrets.
.DESCRIPTION
Fixture-only capability. Non-plan invocation is blocked before any file access,
credential, browser, or provider request. PlanOnly does not imply availability.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,128}$')] [string]$Account,
    [Parameter(Mandatory)] [string]$Config,
    [Parameter(Mandatory)] [string[]]$TaskListId,
    [Parameter(Mandatory)] [string]$ExpectedEmail,
    [string]$ExpectedSubject,
    [switch]$ReplaceExisting,
    [string]$ProviderSecretDirectory,
    [switch]$PlanOnly
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $PlanOnly) {
    [Console]::Error.WriteLine('tasks-reschedule-live-setup-gated')
    exit 1
}
try {
    if (-not $IsWindows) { throw 'Windows required' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $configPath = [IO.Path]::GetFullPath($Config,$repo)
    Assert-VanceNotReparse (Get-Item -LiteralPath $configPath -Force)
    $data = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json -AsHashtable
    $own = $data['google_tasks_reschedule']
    if ($data['version'] -ne 1 -or $own -isnot [Collections.IDictionary] -or
        $own['enabled'] -isnot [bool] -or -not $own['enabled'] -or $own.Count -ne 5 -or
        @($own.Keys | Where-Object { $_ -cnotin @('enabled','operations','client_id','client_secrets_file','encryption_key_env') }).Count -or
        $own['operations'] -isnot [Collections.IList] -or $own['operations'].Count -ne 1 -or $own['operations'][0] -cne 'tasks.task.reschedule') { throw 'Exact separate profile required' }
    $keyRef = $own['encryption_key_env']
    if ($keyRef -isnot [string] -or $keyRef.Length -gt 102 -or $keyRef -cnotmatch '^VANCE_GOOGLE_TASKS_RESCHEDULE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Separate key reference required' }
    if ($own['client_id'] -isnot [string] -or $own['client_id'] -cnotmatch '^[A-Za-z0-9_-]{1,200}\.apps\.googleusercontent\.com$') { throw 'Separate desktop client required' }
    if ($ExpectedEmail.Length -gt 254 -or $ExpectedEmail -notmatch '^[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+$' -or ($ExpectedSubject -and $ExpectedSubject -cnotmatch '^[A-Za-z0-9_-]{1,255}$')) { throw 'Intended Google identity required' }
    if ($TaskListId.Count -lt 1 -or $TaskListId.Count -gt 20 -or @($TaskListId | Where-Object { $_ -cnotmatch '^[A-Za-z0-9_-]{1,254}={0,2}$' }).Count) { throw 'Exact task list IDs required' }
    $ids = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($id in $TaskListId) { if (-not $ids.Add($id)) { throw 'Duplicate list' } }
    $dir = [IO.Path]::GetDirectoryName($configPath)
    if ($data['state_directory'] -isnot [string] -or -not $data['state_directory']) { throw 'Exact owner state required' }
    $state = [IO.Path]::GetFullPath($data['state_directory'],$dir)
    $client = $own['client_secrets_file']
    if ($client -isnot [string] -or -not [IO.Path]::IsPathFullyQualified($client)) { throw 'Private separate client path required' }
    $client = [IO.Path]::GetFullPath($client)
    foreach ($base in @($repo,$state)) {
        $prefix = $base.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
        if ($client.Equals($base,[StringComparison]::OrdinalIgnoreCase) -or $client.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Private client outside state and checkout required' }
    }
    foreach ($peerName in $data.Keys) {
        $peer = $data[$peerName]
        if ($peerName -ceq 'google_tasks_reschedule' -or $peer -isnot [Collections.IDictionary]) { continue }
        if ($peer['client_id'] -ceq $own['client_id']) { throw 'Independent desktop app required' }
        if ($peer['client_secrets_file'] -is [string] -and [IO.Path]::GetFullPath($peer['client_secrets_file'],$dir).Equals($client,[StringComparison]::OrdinalIgnoreCase)) { throw 'Independent client file required' }
        if ($peer['encryption_key_env'] -is [string] -and $peer['encryption_key_env'] -match '^VANCE_GOOGLE_TASKS_RESCHEDULE_') { throw 'Independent key reference required' }
    }
    # No key reader, DPAPI, credential file, browser, worker or provider is accessed.
    [ordered]@{
        operation='tasks.task.reschedule'
        status='fixture-only-live-setup-gated'
        config_shape_verified=$true
        exact_list_count=$ids.Count
        replaces_existing=[bool]$ReplaceExisting
        callback_path='/tasks-reschedule/oauth/callback'
        provider_scope='https://www.googleapis.com/auth/tasks'
        provider_scope_broader_than_reviewed_date_correction=$true
        credential_accessed=$false
        consent_started=$false
        task_changed=$false
    } | ConvertTo-Json -Compress
    exit 0
} catch {
    [Console]::Error.WriteLine('invalid-tasks-reschedule-setup-plan')
    exit 1
}
