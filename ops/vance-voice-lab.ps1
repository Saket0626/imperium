#Requires -Version 7.2
param(
    [string]$Config = 'pilot.local.json',
    [string]$Account = 'aarav',
    [ValidateRange(1,30)][int]$Minutes = 15,
    [switch]$FixtureAccount,
    [switch]$NoModel,
    [ValidatePattern('^[a-z][a-z0-9_-]{0,31}$')][string]$CrewProfile,
    [string]$CrewTimezone = 'UTC',
    [ValidateSet('hesitation','confusion','lag','loss','throttle','overlap')][string]$AnalysisFixture
)
$ErrorActionPreference = 'Stop'
$vanceRepo = Split-Path $PSScriptRoot
Set-Location -LiteralPath $vanceRepo
$vancePython = Join-Path $vanceRepo '.venv\Scripts\python.exe'
$vanceRun = [Guid]::NewGuid().ToString('N')

function Get-VanceCrewDirectory([string]$Path, [Security.Principal.SecurityIdentifier]$Owner) {
    $vanceSystem = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
    $vanceAcl = [Security.AccessControl.DirectorySecurity]::new()
    $vanceAcl.SetOwner($Owner)
    $vanceAcl.SetAccessRuleProtection($true, $false)
    $vanceFull = [Security.AccessControl.FileSystemRights]::FullControl
    $vanceInherit = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor
        [Security.AccessControl.InheritanceFlags]::ObjectInherit
    foreach ($vanceSid in @($Owner, $vanceSystem)) {
        $vanceAcl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            $vanceSid, $vanceFull, $vanceInherit, 'None', 'Allow'))
    }
    $vanceInfo = [IO.FileSystemAclExtensions]::CreateDirectory($vanceAcl, $Path)
    if ($vanceInfo.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Crew directory must not be redirected' }
    $vanceActual = [IO.FileSystemAclExtensions]::GetAccessControl($vanceInfo)
    $vanceRules = @($vanceActual.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    $vanceIdentities = @($vanceRules | ForEach-Object { $_.IdentityReference.Value } | Sort-Object -Unique)
    $vanceUnexpected = @($vanceRules | Where-Object {
        $_.AccessControlType -ne 'Allow' -or $_.FileSystemRights -ne $vanceFull -or
        $_.InheritanceFlags -ne $vanceInherit -or $_.PropagationFlags -ne 'None'
    })
    if (-not $vanceActual.AreAccessRulesProtected -or
        $vanceActual.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $Owner.Value -or
        $vanceRules.Count -ne 2 -or $vanceUnexpected.Count -ne 0 -or
        $Owner.Value -notin $vanceIdentities -or $vanceSystem.Value -notin $vanceIdentities) {
        throw 'Crew directory permissions are not private'
    }
    return $vanceInfo.FullName
}

$vanceCrewState = ''
if ($CrewProfile) {
    if (-not $IsWindows -or $FixtureAccount -or $PSBoundParameters.ContainsKey('Account')) {
        throw 'CrewProfile requires a Windows user and its own account'
    }
    $Account = 'crew-' + $CrewProfile.ToLowerInvariant()
    $vanceLocal = [Environment]::GetFolderPath('LocalApplicationData')
    if (-not $vanceLocal) { throw 'Windows local application data is unavailable' }
    $vanceAncestor = Get-Item -LiteralPath $vanceLocal -Force
    while ($vanceAncestor) {
        if ($vanceAncestor.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Crew state must not traverse a reparse point' }
        $vanceAncestor = $vanceAncestor.Parent
    }
    $vanceOwner = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $vanceCrewRoot = Get-VanceCrewDirectory (Join-Path $vanceLocal 'VanceCrew') $vanceOwner
    $vanceCrewState = Get-VanceCrewDirectory (Join-Path $vanceCrewRoot $Account) $vanceOwner
    foreach ($vanceDbFile in @('pilot.sqlite3', 'pilot.sqlite3-wal', 'pilot.sqlite3-shm', 'pilot.crew-mute')) {
        $vanceDb = Get-Item -LiteralPath (Join-Path $vanceCrewState $vanceDbFile) -Force -ErrorAction SilentlyContinue
        if ($vanceDb -and ($vanceDb.PSIsContainer -or ($vanceDb.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
            throw 'Invalid crew state file'
        }
        if ($vanceDb) {
            $vanceDbAcl = [IO.FileSystemAclExtensions]::GetAccessControl([IO.FileInfo]$vanceDb)
            $vanceDbRules = @($vanceDbAcl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
            if ($vanceDbAcl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $vanceOwner.Value -or
                @($vanceDbRules | Where-Object { $_.IdentityReference.Value -notin @($vanceOwner.Value, 'S-1-5-18') }).Count -gt 0) {
                throw 'Crew state file permissions are not private'
            }
        }
    }
    $vanceDirectory = Join-Path $vanceCrewState ('voice-lab-'+$vanceRun)
} else {
    $vanceDirectory = Join-Path $vanceRepo ('.vance\voice-lab-'+$vanceRun)
}
New-Item -ItemType Directory -Path $vanceDirectory | Out-Null
$vanceModelConfig = Join-Path $vanceDirectory 'model.json'
$vanceLabConfig = Join-Path $vanceDirectory 'lab.json'
$vanceUrlFile = Join-Path $vanceDirectory 'session.url'
# Model supervisor gets an empty, separate account database. The voice lab loads
# no provider secrets and starts no account worker. Fixture mode is explicitly synthetic.
$vanceFixture = if ($FixtureAccount) { '1' } else { '0' }
$vanceOffline = if ($NoModel) { '1' } else { '0' }
@'
import json,sys
from pathlib import Path
from imperium.pilot.config import read_config
from imperium.pilot.store import Store
d=Path(sys.argv[2]);fixture=sys.argv[3]=='1';no_model=sys.argv[4]=='1';crew=sys.argv[5]
c={} if no_model and (fixture or crew) else read_config(sys.argv[1])
state=crew or (str(d/'fixture-state') if fixture else c['state_directory'])
lab={'version':1,'state_directory':state}
if not no_model:
 model={'version':1,'state_directory':str(d/'model-state'),'reasoning':c['reasoning']}
 (d/'model.json').write_text(json.dumps(model),encoding='utf-8')
 lab['reasoning']=c['reasoning']
(d/'lab.json').write_text(json.dumps(lab),encoding='utf-8')
if fixture:
 s=Store(d/'fixture-state'/'pilot.sqlite3')
 s.register('lab-fixture','+13125550101','+13125550102','AC'+'1'*32,'America/Chicago')
 s.set_provisioned('lab-fixture',verified=True)
 with s.db() as db:db.execute("UPDATE accounts SET enabled=1 WHERE id='lab-fixture'")
'@ | & $vancePython - $Config $vanceDirectory $vanceFixture $vanceOffline $vanceCrewState
if ($LASTEXITCODE -ne 0) { throw 'Voice lab configuration failed' }
if ($FixtureAccount) { $Account = 'lab-fixture' }
$vanceKey = if (-not $NoModel) {
    [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
}
function New-VanceLabChild([string[]]$Arguments, [string]$ModelInstance) {
    $vanceStart = [Diagnostics.ProcessStartInfo]::new($vancePython)
    $vanceStart.UseShellExecute=$false; $vanceStart.CreateNoWindow=$true; $vanceStart.WorkingDirectory=$vanceRepo
    foreach($vanceArg in $Arguments) { $vanceStart.ArgumentList.Add($vanceArg) }
    if ($vanceKey) { $vanceStart.Environment['VANCE_LOCAL_MODEL_KEY']=$vanceKey }
    if ($ModelInstance) { $vanceStart.Environment['VANCE_MANAGED_MODEL_INSTANCE']=$ModelInstance }
    return [Diagnostics.Process]::Start($vanceStart)
}
$vanceRuntime=$null; $vanceLab=$null
$vanceModelInstance=$null
$vanceModelState=Join-Path $vanceDirectory 'model-state'
try {
    if (-not $NoModel) {
        $vanceRuntime=New-VanceLabChild @('-m','imperium.pilot.cli','--config',$vanceModelConfig,'runtime-run','--port','8795')
        $vanceDeadline=[DateTime]::UtcNow.AddSeconds(15)
        $vanceRuntimeStatus=Join-Path $vanceModelState 'runtime/status.json'
        while ([DateTime]::UtcNow -lt $vanceDeadline -and -not $vanceRuntime.HasExited) {
            try {
                $vanceStatus=Get-Content -Raw -LiteralPath $vanceRuntimeStatus | ConvertFrom-Json
                # This directory is unique to this launch. A Windows venv can host Python in a child PID.
                if ($vanceStatus.instance -cmatch '^[a-f0-9]{32}$') {
                    if ($vanceStatus.model_managed -eq $true) { $vanceModelInstance=$vanceStatus.instance }
                    break
                }
            } catch { }
            Start-Sleep -Milliseconds 250
        }
    }
    $vanceLabArgs=@('-m','imperium.pilot.local_voice','--config',$vanceLabConfig,'--account',$Account,'--minutes',"$Minutes",'--url-file',$vanceUrlFile,'--stop-file',(Join-Path $vanceDirectory 'stop.request'))
    $vanceAsrModel=Join-Path $vanceRepo '.vance\assets\vosk-model-small-en-us-0.15'
    if (Test-Path -LiteralPath $vanceAsrModel -PathType Container) { $vanceLabArgs+=@('--asr-model',$vanceAsrModel) }
    if ($vanceModelInstance) { $vanceLabArgs+=@('--model-readiness-state',$vanceModelState) }
    else { $vanceLabArgs+=@('--no-model') }
    if ($CrewProfile) { $vanceLabArgs+=@('--crew-timezone',$CrewTimezone) }
    if ($AnalysisFixture) { $vanceLabArgs+=@('--analysis-fixture',$AnalysisFixture) }
    $vanceLab=New-VanceLabChild $vanceLabArgs $vanceModelInstance
    Write-Output ('Private session URL file: '+$vanceUrlFile)
    $vanceAccountMode = if ($CrewProfile) { 'private crew profile' } elseif ($FixtureAccount) { 'synthetic account' } else { 'existing owner state' }
    $vanceReasoningMode = if ($vanceModelInstance) { 'local model, proposal-only when verified' } else { 'local controls, no model' }
    Write-Output "Evidence mode: $vanceAccountMode, $vanceReasoningMode"
    while (-not $vanceLab.WaitForExit(1000)) {
        # The lab observes its own stop file and closes playback/turns cooperatively.
    }
    Write-Output ('Voice lab exit: '+$vanceLab.ExitCode)
    if ($vanceLab.ExitCode -ne 0) { throw 'Local voice lab failed; inspect the reported stage' }
} finally {
    $vanceCleanupFailures = @()
    if ($vanceLab -and -not $vanceLab.HasExited) {
        New-Item -ItemType File -Path (Join-Path $vanceDirectory 'stop.request') -Force | Out-Null
        if (-not $vanceLab.WaitForExit(5000)) { $vanceCleanupFailures += 'Local lab did not stop cooperatively' }
    }
    if ($vanceRuntime -and -not $vanceRuntime.HasExited) {
        $vanceStop=New-VanceLabChild @('-m','imperium.pilot.cli','--config',$vanceModelConfig,'runtime-stop','--timeout','90')
        $vanceStop.WaitForExit(); $vanceStop.Dispose()
        if (-not $vanceRuntime.WaitForExit(90000)) { $vanceCleanupFailures += 'Model supervisor did not stop cooperatively' }
    }
    if ($vanceRuntime) { Write-Output ('Model supervisor exit: '+$vanceRuntime.ExitCode); $vanceRuntime.Dispose() }
    if ($vanceLab) { $vanceLab.Dispose() }
    Remove-Item -LiteralPath $vanceUrlFile -ErrorAction SilentlyContinue
    $vanceKey=$null
    if ($vanceCleanupFailures.Count) { throw ($vanceCleanupFailures -join '. ') }
}
