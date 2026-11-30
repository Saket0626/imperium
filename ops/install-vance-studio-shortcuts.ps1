#Requires -Version 7.2
<#
.SYNOPSIS
Create reversible per-user Start Menu shortcuts for the existing local VANCE Studio.
.DESCRIPTION
Does not start Studio, sign in, install a service, modify credentials or spend money.
Existing unrelated shortcuts are never overwritten. The reconnect shortcut is
an explicit owner-initiated consent operation, not an automatic login.
WarmModel optionally adds separate model-host start/stop and warm Studio
shortcuts with a matching recipe. PreferWarmModel adds two separate Quick start
shortcuts that choose a verified matching idle host only when already running.
QuantizeSpeech adds an explicitly labeled offline voice listening trial.
EssentialsOnly adds only the explicitly selected no-model local essentials shortcut.
AlternateVoiceOfflineOnly adds only the separate experimental owner Offline voice shortcut.
PlanOnly returns the shortcut plan without
touching the Start Menu or launching anything.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [ValidateSet('cpu','vulkan')] [string]$Device = 'cpu',
    [switch]$WarmModel,
    [switch]$PreferWarmModel,
    [switch]$QuantizeSpeech,
    [switch]$EssentialsOnly,
    [switch]$AlternateVoiceOfflineOnly,
    [switch]$PlanOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'Windows required' }
$vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$vanceConfig = [IO.Path]::GetFullPath($Config,$vanceRepo)
$vanceLauncher = Join-Path $vanceRepo 'ops\vance-owner-studio.ps1'
$vanceIcon = Join-Path $vanceRepo 'ops\assets\vance-studio.ico'
$vancePowerShell = (Get-Command pwsh -CommandType Application | Select-Object -First 1).Source
if (!(Test-Path -LiteralPath $vanceConfig -PathType Leaf) -or !(Test-Path -LiteralPath $vanceLauncher -PathType Leaf) -or !(Test-Path -LiteralPath $vanceIcon -PathType Leaf)) { throw 'Existing owner config, launcher and icon required' }
if ($vanceConfig.Contains('"') -or $vanceLauncher.Contains('"')) { throw 'Unsupported shortcut path' }
$vanceCommon = '-NoProfile -File "' + $vanceLauncher + '" -Account "' + $Account + '" -Config "' + $vanceConfig + '" -Device ' + $Device + ' -OpenBrowser'
$vanceActions = @(
    @{Name='VANCE Studio'; Extra=''; Description='Open the private shared assistant using existing protected account configuration.'},
    @{Name='VANCE Studio - Offline'; Extra=' -Offline'; Description='Open existing owner context and local reminders without provider credentials.'},
    @{Name='VANCE Studio - Enhanced recognition'; Extra=' -RecognitionReview'; Description='Open the same assistant with optional local alternate transcript review; no automatic replacement.'},
    @{Name='Reconnect Google and open VANCE'; Extra=' -ReconnectGoogle'; Description='Explicitly renew the existing Google identity, then open Studio.'}
)
foreach ($vanceAction in $vanceActions) {
    $vanceAction.Target=$vancePowerShell
    $vanceAction.Arguments=$vanceCommon+$vanceAction.Extra
    $vanceAction.Script=$vanceLauncher
    $vanceAction.WindowStyle=7
}
$vanceAudioCheck=Join-Path $vanceRepo 'ops\vance-audio-diagnostics.ps1'
if (Test-Path -LiteralPath $vanceAudioCheck -PathType Leaf) {
    if ($vanceAudioCheck.Contains('"')) { throw 'Unsupported sound check path' }
    $vanceActions+=@{Name='VANCE - Check sound'; Target=$vancePowerShell; Script=$vanceAudioCheck; Arguments=('-NoProfile -File "'+$vanceAudioCheck+'" -Window'); WindowStyle=7; Description='Inspect default Windows output and Chrome mixer mute/volume without changing settings or recording audio.'}
}
$vanceMonitor=Join-Path $vanceRepo 'ops\vance-local-reminder-monitor.py'
$vanceMonitorPython=Join-Path $vanceRepo '.vance\activity-env\Scripts\pythonw.exe'
if ((Test-Path -LiteralPath $vanceMonitor -PathType Leaf) -and (Test-Path -LiteralPath $vanceMonitorPython -PathType Leaf)) {
    if ($vanceMonitor.Contains('"')) { throw 'Unsupported monitor path' }
    $vanceActions+=@{Name='VANCE - Local reminder monitor'; Target=$vanceMonitorPython; Script=$vanceMonitor; Arguments=('"'+$vanceMonitor+'" --account "'+$Account+'" --config "'+$vanceConfig+'" --device '+$Device); WindowStyle=1; Description='Open the optional private local reminder monitor; explicitly start it to show a generic local cue.'}
}
if ($WarmModel) {
    $vanceWarmRunner=Join-Path $vanceRepo 'ops\run_studio_warm_model.py'
    $vanceWarmPython=Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (!(Test-Path -LiteralPath $vanceWarmRunner -PathType Leaf) -or !(Test-Path -LiteralPath $vanceWarmPython -PathType Leaf)) { throw 'Existing warm model runner and voice environment required' }
    if ($vanceWarmRunner.Contains('"')) { throw 'Unsupported warm model path' }
    # The host is a separate explicit model-only process. The reviewed or
    # offline warm Studio shortcuts merely lease it; they never start it.
    $vanceWarmOwnerArguments=$vanceCommon+' -Threads 6 -ContextSize 4096 -WarmModel'
    $vanceWarmHostArguments='"'+$vanceWarmRunner+'" --minutes 120 --device '+$Device+' --threads 6 --context-size 4096'
    $vanceActions+=@{Name='VANCE - Start warm local model'; Target=$vanceWarmPython; Script=$vanceWarmRunner; Arguments=$vanceWarmHostArguments; WindowStyle=1; Description='Explicitly keep the pinned local model warm for up to 120 minutes; no account or provider access.'}
    $vanceActions+=@{Name='VANCE - Stop warm local model'; Target=$vanceWarmPython; Script=$vanceWarmRunner; Arguments=('"'+$vanceWarmRunner+'" --stop'); WindowStyle=1; Description='Request the exact current local model supervisor to stop; no account action.'}
    $vanceActions+=@{Name='VANCE Studio - Warm'; Target=$vancePowerShell; Script=$vanceLauncher; Arguments=$vanceWarmOwnerArguments; WindowStyle=7; Description='Lease the already-running local model for private owner Studio; existing review protections still apply.'}
    $vanceActions+=@{Name='VANCE Studio - Warm Offline'; Target=$vancePowerShell; Script=$vanceLauncher; Arguments=($vanceWarmOwnerArguments+' -Offline'); WindowStyle=7; Description='Lease the already-running local model without provider credentials.'}
}
if ($PreferWarmModel) {
    # No new service and no changes to any existing cold/warm shortcut.
    $vanceQuickArguments=$vanceCommon+' -Threads 6 -ContextSize 4096 -PreferWarmModel'
    $vanceActions+=@{Name='VANCE Studio - Quick start'; Target=$vancePowerShell; Script=$vanceLauncher; Arguments=$vanceQuickArguments; WindowStyle=7; Description='Open VANCE using a verified matching idle warm model when already available, or cold when no warm host is held.'}
    $vanceActions+=@{Name='VANCE Studio - Quick start Offline'; Target=$vancePowerShell; Script=$vanceLauncher; Arguments=($vanceQuickArguments+' -Offline'); WindowStyle=7; Description='Open existing local owner context without provider credentials, preferring the verified matching idle warm model.'}
}
if ($QuantizeSpeech) {
    $vanceActions+=@{Name='VANCE Studio - Quantized voice trial (Offline)'; Target=$vancePowerShell; Script=$vanceLauncher; Arguments=($vanceCommon+' -Offline -QuantizeSpeech'); WindowStyle=7; Description='Experimental local Pocket int8 listening trial without provider credentials. Use regular Studio to restore default voice.'}
}
if ($EssentialsOnly) {
    if ($WarmModel -or $PreferWarmModel -or $QuantizeSpeech -or $AlternateVoiceOfflineOnly) { throw 'EssentialsOnly cannot be combined with model or speech options' }
    $vanceEssentialsRunner=Join-Path $vanceRepo 'ops\run_offline_essentials.py'
    $vanceEssentialsPython=Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (!(Test-Path -LiteralPath $vanceEssentialsRunner -PathType Leaf) -or !(Test-Path -LiteralPath $vanceEssentialsPython -PathType Leaf)) { throw 'Existing local essentials runner and browser environment required' }
    if ($vanceEssentialsRunner.Contains('"')) { throw 'Unsupported essentials path' }
    $vanceActions=@(@{Name='VANCE Studio - Local Essentials';Target=$vanceEssentialsPython;Script=$vanceEssentialsRunner;Arguments=('"'+$vanceEssentialsRunner+'" --account "'+$Account+'" --config "'+$vanceConfig+'" --open-browser');WindowStyle=1;Description='Access private local reminders and notes when the conversation model is unavailable. No model, microphone, native voice engine or provider connection.'})
}
if ($AlternateVoiceOfflineOnly) {
    if ($WarmModel -or $PreferWarmModel -or $QuantizeSpeech -or $EssentialsOnly) { throw 'AlternateVoiceOfflineOnly cannot be combined with other mode options' }
    $vanceAlternateLauncher=Join-Path $vanceRepo 'ops\vance-flash-voice-trial.ps1'
    if (!(Test-Path -LiteralPath $vanceAlternateLauncher -PathType Leaf) -or $vanceAlternateLauncher.Contains('"')) { throw 'Existing alternate voice launcher required' }
    $vanceActions=@(@{Name='VANCE Studio - Experimental alternate voice Offline';Target=$vancePowerShell;Script=$vanceAlternateLauncher;Arguments=('-NoProfile -File "'+$vanceAlternateLauncher+'" -OwnerAccount "'+$Account+'" -OwnerConfig "'+$vanceConfig+'"');WindowStyle=7;Description='Experimental alternate local voice with your existing private Offline context and separately reviewed local reminders; no connected provider work or default change.'})
}
if ($PlanOnly) {
    foreach ($vanceAction in $vanceActions) {
        [pscustomobject]@{Name=$vanceAction.Name; TargetPath=$vanceAction.Target; Arguments=$vanceAction.Arguments; WorkingDirectory=$vanceRepo; Description=$vanceAction.Description; IconLocation=($vanceIcon+',0'); WindowStyle=$vanceAction.WindowStyle}
    }
    return
}
$vancePrograms = [IO.Path]::GetFullPath([Environment]::GetFolderPath([Environment+SpecialFolder]::Programs))
$vanceFolder = Join-Path $vancePrograms 'VANCE Studio'
if (!(Test-Path -LiteralPath $vanceFolder)) { [void](New-Item -ItemType Directory -Path $vanceFolder) }
$vanceFolderItem=Get-Item -LiteralPath $vanceFolder -Force
if (!$vanceFolderItem.PSIsContainer -or ($vanceFolderItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unsafe shortcut directory' }
$vanceShell = New-Object -ComObject WScript.Shell
try {
    foreach ($vanceAction in $vanceActions) {
        $vancePath=Join-Path $vanceFolder ($vanceAction.Name + '.lnk')
        if (Test-Path -LiteralPath $vancePath) {
            $vanceExisting=Get-Item -LiteralPath $vancePath -Force
            if ($vanceExisting.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unsafe existing shortcut' }
            $vancePrior=$vanceShell.CreateShortcut($vancePath)
            if ($vancePrior.TargetPath -ine $vanceAction.Target -or !$vancePrior.Arguments.Contains('"'+$vanceAction.Script+'"')) { throw 'Existing unrelated shortcut; no replacement' }
        }
    }
    foreach ($vanceAction in $vanceActions) {
        $vancePath=Join-Path $vanceFolder ($vanceAction.Name + '.lnk')
        $vanceShortcut=$vanceShell.CreateShortcut($vancePath)
        $vanceShortcut.TargetPath=$vanceAction.Target
        $vanceShortcut.Arguments=$vanceAction.Arguments
        $vanceShortcut.WorkingDirectory=$vanceRepo
        $vanceShortcut.Description=$vanceAction.Description
        $vanceShortcut.IconLocation=$vanceIcon+',0'
        $vanceShortcut.WindowStyle=$vanceAction.WindowStyle
        $vanceShortcut.Save()
        $vanceVerified=$vanceShell.CreateShortcut($vancePath)
        if ($vanceVerified.TargetPath -ine $vanceAction.Target -or $vanceVerified.Arguments -cne $vanceAction.Arguments) { throw 'Shortcut verification failed' }
        Write-Output ('Installed: '+$vanceAction.Name)
    }
} finally {
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($vanceShell)
}
