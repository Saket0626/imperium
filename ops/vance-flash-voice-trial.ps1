# Explicit interactive alternate voice: default disposable, separately selected private owner Offline.
[CmdletBinding()]
param(
    [ValidateRange(1,30)][int]$Minutes=15,
    [string]$OwnerConfig,
    [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')][string]$OwnerAccount,
    [switch]$PlanOnly
)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
$python=Join-Path $repo '.vance\activity-env\Scripts\python.exe'
$entry=Join-Path $PSScriptRoot 'run_flash_voice_trial.py'
if ([bool]$OwnerConfig -ne [bool]$OwnerAccount) { throw 'Explicit owner config and account must be provided together' }
$ownerMode=[bool]$OwnerConfig
if ($ownerMode) {
    $OwnerConfig=[IO.Path]::GetFullPath($OwnerConfig,$repo)
    if (!(Test-Path -LiteralPath $OwnerConfig -PathType Leaf)) { throw 'Existing owner configuration required' }
}
if ($PlanOnly) {
    [PSCustomObject]@{
        mode=$(if ($ownerMode) {'owner-offline-experimental-voice'} else {'disposable-local-experimental-voice'})
        minutes=$Minutes
        localInterpreterExists=(Test-Path -LiteralPath $python -PathType Leaf)
        runnerExists=(Test-Path -LiteralPath $entry -PathType Leaf)
        ownerProfileLoaded=$false
        providerWorkEnabled=$false
        publicSyntheticSeedPreferred=$true
        existingVerifiedWarmHostPreferred=$ownerMode
        exactPublicVoicePreviewPreferred=$true
        localPreparationPagePreferred=$true
        normalVoiceChanged=$false
        started=$false
        spend=0
    } | ConvertTo-Json -Compress
    return
}
if (!(Test-Path -LiteralPath $python -PathType Leaf) -or !(Test-Path -LiteralPath $entry -PathType Leaf)) {
    throw 'The existing isolated local voice trial runtime is unavailable.'
}
# The explicit owner mode has a separate minimal inherited environment, so
# even ambient protected provider credentials never enter the Python process.
if ($ownerMode) {
    $start=[Diagnostics.ProcessStartInfo]::new($python)
    $start.UseShellExecute=$false
    $start.WorkingDirectory=$repo
    $start.Environment.Clear()
    foreach ($name in @('SYSTEMROOT','WINDIR','SYSTEMDRIVE','TEMP','TMP','PATH','LOCALAPPDATA','APPDATA','USERPROFILE','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMFILES(X86)','COMSPEC','PATHEXT','PROCESSOR_ARCHITECTURE')) {
        $value=[Environment]::GetEnvironmentVariable($name,'Process')
        if ($value) { $start.Environment[$name]=$value }
    }
    $start.Environment['PYTHONPATH']=(Join-Path $repo 'prototype')+';'+$PSScriptRoot
    $start.Environment['PYTHONNOUSERSITE']='1'
    $start.Environment['PYTHONDONTWRITEBYTECODE']='1'
    $start.Environment['HF_HUB_OFFLINE']='1'
    $start.Environment['TRANSFORMERS_OFFLINE']='1'
    $start.Environment['NO_PROXY']='127.0.0.1,localhost,::1'
    foreach ($arg in @('-B',$entry,'--minutes',[string]$Minutes,'--quick-seed','--preview-audio','--owner-config',$OwnerConfig,'--owner-account',$OwnerAccount,'--prefer-warm-model')) {
        $start.ArgumentList.Add($arg)
    }
    $child=[Diagnostics.Process]::Start($start)
    try { $child.WaitForExit(); $status=$child.ExitCode }
    finally { if (!$child.HasExited) {$child.Kill($true)}; $child.Dispose() }
    exit $status
}
# The tested runner independently sanitizes the native model child environment,
# re-verifies the exact native assets, and never opens the normal owner store.
$env:PYTHONPATH=(Join-Path $repo 'prototype')+';'+$PSScriptRoot
$env:PYTHONNOUSERSITE='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:NO_PROXY='127.0.0.1,localhost,::1'
& $python -B $entry --minutes $Minutes --quick-seed --preview-audio
exit $LASTEXITCODE
