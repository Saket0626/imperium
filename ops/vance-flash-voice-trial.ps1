# Explicit interactive, disposable alternate voice conversation (no owner profile).
[CmdletBinding()]
param([ValidateRange(1,30)][int]$Minutes=15,[switch]$PlanOnly)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
$python=Join-Path $repo '.vance\activity-env\Scripts\python.exe'
$entry=Join-Path $PSScriptRoot 'run_flash_voice_trial.py'
if ($PlanOnly) {
    [PSCustomObject]@{
        mode='disposable-local-experimental-voice'
        minutes=$Minutes
        localInterpreterExists=(Test-Path -LiteralPath $python -PathType Leaf)
        runnerExists=(Test-Path -LiteralPath $entry -PathType Leaf)
        ownerProfileLoaded=$false
        providerWorkEnabled=$false
        publicSyntheticSeedPreferred=$true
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
