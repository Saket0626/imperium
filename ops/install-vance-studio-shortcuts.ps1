#Requires -Version 7.2
<#
.SYNOPSIS
Create reversible per-user Start Menu shortcuts for the existing local VANCE Studio.
.DESCRIPTION
Does not start Studio, sign in, install a service, modify credentials or spend money.
Existing unrelated shortcuts are never overwritten. The reconnect shortcut is
an explicit owner-initiated consent operation, not an automatic login.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [ValidateSet('cpu','vulkan')] [string]$Device = 'cpu'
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
$vancePrograms = [IO.Path]::GetFullPath([Environment]::GetFolderPath([Environment+SpecialFolder]::Programs))
$vanceFolder = Join-Path $vancePrograms 'VANCE Studio'
if (!(Test-Path -LiteralPath $vanceFolder)) { [void](New-Item -ItemType Directory -Path $vanceFolder) }
$vanceFolderItem=Get-Item -LiteralPath $vanceFolder -Force
if (!$vanceFolderItem.PSIsContainer -or ($vanceFolderItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unsafe shortcut directory' }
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
$vanceMonitor=Join-Path $vanceRepo 'ops\vance-local-reminder-monitor.py'
$vanceMonitorPython=Join-Path $vanceRepo '.vance\activity-env\Scripts\pythonw.exe'
if ((Test-Path -LiteralPath $vanceMonitor -PathType Leaf) -and (Test-Path -LiteralPath $vanceMonitorPython -PathType Leaf)) {
    if ($vanceMonitor.Contains('"')) { throw 'Unsupported monitor path' }
    $vanceActions+=@{Name='VANCE - Local reminder monitor'; Target=$vanceMonitorPython; Script=$vanceMonitor; Arguments=('"'+$vanceMonitor+'" --account "'+$Account+'" --config "'+$vanceConfig+'" --device '+$Device); WindowStyle=1; Description='Open the optional private local reminder monitor; explicitly start it to show a generic local cue.'}
}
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
