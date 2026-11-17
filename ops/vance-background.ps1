#Requires -Version 7.2
<#
.SYNOPSIS
Start, inspect, stop or remove the current-user Vance background task.
.DESCRIPTION
Uses Task Scheduler with InteractiveToken and Limited privileges. No password,
logon trigger, elevation, public bind or power-policy change is installed. The
PC must be awake and this user signed in. Run 'stop' before editing configuration
or updating code. Only the exact task registered for this checkout/configuration
is managed. 'run' is the internal scheduler entry point.
#>
[CmdletBinding()]
param(
    [ValidateSet('start', 'status', 'stop', 'remove', 'run')]
    [string]$Action = 'status',
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [ValidateRange(1, 65535)]
    [int]$Port = 8787,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')]
    [string]$KeyName = 'google-token-key'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceStage = 'configuration-invalid'
$vanceControl = $null
try {
    if (-not $IsWindows) { throw 'Windows required' }
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vanceConfigPath = [IO.Path]::GetFullPath($Config, $vanceRepo)
    if ($vanceConfigPath -match '["\x00-\x1f]') { throw 'Invalid configuration path' }
    if (-not (Test-Path -LiteralPath $vanceConfigPath -PathType Leaf)) { throw 'Configuration missing' }
    $vancePython = Join-Path $vanceRepo '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Python environment missing' }

    if ($Action -eq 'run') {
        & (Join-Path $PSScriptRoot 'vance-local.ps1') -Config $vanceConfigPath -KeyName $KeyName `
            -PilotArguments @('runtime-run', '--port', [string]$Port)
        exit $LASTEXITCODE
    }

    $vanceStage = 'scheduler-unavailable'
    $vanceSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $vanceIdentity = $vanceSid + '|' + $vanceRepo.ToLowerInvariant() + '|' + $vanceConfigPath.ToLowerInvariant()
    $vanceDigest = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData(
        [Text.Encoding]::UTF8.GetBytes($vanceIdentity))).Substring(0, 20).ToLowerInvariant()
    $vanceTaskName = 'Vance-Pilot-' + $vanceDigest
    $vanceDescription = 'Vance local runtime v1; current-user manual start; ' + $vanceDigest
    $vanceShell = (Get-Process -Id $PID).Path
    $vanceScript = [IO.Path]::GetFullPath($PSCommandPath)
    $vanceArguments = '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "' +
        $vanceScript + '" -Action run -Config "' + $vanceConfigPath + '" -Port ' +
        $Port + ' -KeyName "' + $KeyName + '"'
    if ($Action -ne 'status') {
        $vanceStage = 'runtime-control-busy'
        $vanceControlDirectory = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Vance\runtime'
        [void][IO.Directory]::CreateDirectory($vanceControlDirectory)
        $vanceControl = [IO.File]::Open((Join-Path $vanceControlDirectory ($vanceDigest + '.lock')),
            [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    }
    $vanceTask = Get-ScheduledTask -TaskName $vanceTaskName -ErrorAction SilentlyContinue
    if ($vanceTask) {
        # Refuse a collision or changed registration; never overwrite an unknown task.
        $vanceStage = 'scheduler-registration-mismatch'
        $vanceTaskUser = [string]$vanceTask.Principal.UserId
        if ($vanceTaskUser -notmatch '^S-1-') {
            $vanceTaskUser = [Security.Principal.NTAccount]::new($vanceTaskUser).Translate(
                [Security.Principal.SecurityIdentifier]).Value
        }
        if ($vanceTask.Description -cne $vanceDescription -or
            @($vanceTask.Actions).Count -ne 1 -or
            [IO.Path]::GetFileName($vanceTask.Actions[0].Execute) -ine 'pwsh.exe' -or
            $vanceTask.Actions[0].Arguments -cne $vanceArguments -or
            $vanceTask.Actions[0].WorkingDirectory -ine $vanceRepo -or
            $vanceTaskUser -ine $vanceSid -or
            [int]$vanceTask.Principal.LogonType -ne 3 -or
            [int]$vanceTask.Principal.RunLevel -ne 0 -or
            @($vanceTask.Triggers | Where-Object { $null -ne $_ }).Count -ne 0) {
            throw 'Refusing to manage a different scheduled task'
        }
        if ($Action -eq 'start' -and $vanceTask.Actions[0].Execute -ine $vanceShell) {
            $vanceStage = 'scheduler-shell-changed-remove-then-start'
            throw 'Remove old registration before starting with the updated shell'
        }
    }

    function Get-VanceRuntimeStatus {
        $vanceJson = & $vancePython -m imperium.pilot.cli --config $vanceConfigPath runtime-status
        if ($LASTEXITCODE -ne 0) { throw 'Runtime status failed' }
        return ($vanceJson -join "`n" | ConvertFrom-Json -AsHashtable)
    }

    if ($Action -eq 'start') {
        $vanceStage = 'scheduler-register-failed'
        if (-not $vanceTask) {
            $vancePrincipal = New-ScheduledTaskPrincipal -UserId $vanceSid -LogonType Interactive -RunLevel Limited
            $vanceTaskAction = New-ScheduledTaskAction -Execute $vanceShell -Argument $vanceArguments `
                -WorkingDirectory $vanceRepo
            $vanceTaskSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
                -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
                -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
            $vanceTask = Register-ScheduledTask -TaskName $vanceTaskName -Action $vanceTaskAction `
                -Principal $vancePrincipal -Settings $vanceTaskSettings -Description $vanceDescription
        }
        $vanceStage = 'scheduler-start-failed'
        Enable-ScheduledTask -TaskName $vanceTaskName | Out-Null
        $vanceRuntime = Get-VanceRuntimeStatus
        if (-not $vanceRuntime.active) { Start-ScheduledTask -TaskName $vanceTaskName }
        # Managed readiness includes up to three bounded local inference probes.
        for ($vanceAttempt = 0; $vanceAttempt -lt 420; $vanceAttempt++) {
            $vanceRuntime = Get-VanceRuntimeStatus
            if ($vanceRuntime.ready) { break }
            Start-Sleep -Milliseconds 500
        }
    } elseif ($Action -in @('stop', 'remove')) {
        $vanceStage = 'runtime-stop-failed'
        # Prevent a queued failure-restart from resurrecting an explicitly stopped runtime.
        if ($vanceTask) { Disable-ScheduledTask -TaskName $vanceTaskName | Out-Null }
        $vanceStopDeadline = [DateTime]::UtcNow.AddSeconds(100)
        do {
            # An already-running scheduled action may still be loading DPAPI or
            # Python. Disabling it does not cancel that action. Keep requesting
            # cooperative stop until the action AND its services have ended.
            $vanceJson = & $vancePython -m imperium.pilot.cli --config $vanceConfigPath runtime-stop --timeout 5
            $vanceStopped = $vanceJson -join "`n" | ConvertFrom-Json -AsHashtable
            $vanceTask = Get-ScheduledTask -TaskName $vanceTaskName -ErrorAction SilentlyContinue
            $vanceTaskBusy = $vanceTask -and [string]$vanceTask.State -in @('Running', 'Queued')
            if ($vanceStopped.stop_complete -and -not $vanceTaskBusy) { break }
            if ([DateTime]::UtcNow -ge $vanceStopDeadline) { throw 'Cooperative stop did not finish' }
            Start-Sleep -Milliseconds 250
        } while ($true)
        if ($Action -eq 'remove' -and $vanceTask) {
            $vanceStage = 'scheduler-still-running'
            for ($vanceAttempt = 0; $vanceAttempt -lt 20; $vanceAttempt++) {
                $vanceTask = Get-ScheduledTask -TaskName $vanceTaskName
                if ([string]$vanceTask.State -notin @('Running', 'Queued')) { break }
                Start-Sleep -Milliseconds 250
            }
            if ([string]$vanceTask.State -in @('Running', 'Queued')) { throw 'Task still running' }
            Unregister-ScheduledTask -TaskName $vanceTaskName -Confirm:$false
        }
    }

    $vanceStage = 'runtime-status-failed'
    $vanceTask = Get-ScheduledTask -TaskName $vanceTaskName -ErrorAction SilentlyContinue
    $vanceScheduler = @{ installed = [bool]$vanceTask; task_name = $vanceTaskName }
    if ($vanceTask) {
        $vanceScheduler.state = [string]$vanceTask.State
        $vanceScheduler.last_result = (Get-ScheduledTaskInfo -TaskName $vanceTaskName).LastTaskResult
    }
    $vanceRuntime = Get-VanceRuntimeStatus
    @{ scheduler = $vanceScheduler; runtime = $vanceRuntime;
       availability = 'while-this-user-is-signed-in-and-pc-is-awake' } | ConvertTo-Json -Depth 8
    if ($Action -eq 'start' -and -not $vanceRuntime.ready) { exit 2 }
} catch {
    [Console]::Error.WriteLine('vance-background: ' + $vanceStage)
    exit 1
} finally {
    if ($vanceControl) { $vanceControl.Dispose() }
}
