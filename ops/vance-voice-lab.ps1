#Requires -Version 7.2
param(
    [string]$Config = 'pilot.local.json',
    [string]$Account = 'aarav',
    [ValidateRange(1,30)][int]$Minutes = 15,
    [switch]$FixtureAccount,
    [switch]$NoModel,
    [ValidateSet('hesitation','confusion','lag','loss','throttle')][string]$AnalysisFixture
)
$ErrorActionPreference = 'Stop'
$vanceRepo = Split-Path $PSScriptRoot
Set-Location -LiteralPath $vanceRepo
$vancePython = Join-Path $vanceRepo '.venv\Scripts\python.exe'
$vanceRun = [Guid]::NewGuid().ToString('N')
$vanceDirectory = Join-Path $vanceRepo ('.vance\voice-lab-'+$vanceRun)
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
d=Path(sys.argv[2]);fixture=sys.argv[3]=='1';no_model=sys.argv[4]=='1'
c={} if fixture and no_model else read_config(sys.argv[1])
lab={'version':1,'state_directory':str(d/'fixture-state') if fixture else c['state_directory']}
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
'@ | & $vancePython - $Config $vanceDirectory $vanceFixture $vanceOffline
if ($LASTEXITCODE -ne 0) { throw 'Voice lab configuration failed' }
if ($FixtureAccount) { $Account = 'lab-fixture' }
$vanceKey = if (-not $NoModel) {
    [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
}
function New-VanceLabChild([string[]]$Arguments) {
    $vanceStart = [Diagnostics.ProcessStartInfo]::new($vancePython)
    $vanceStart.UseShellExecute=$false; $vanceStart.CreateNoWindow=$true; $vanceStart.WorkingDirectory=$vanceRepo
    foreach($vanceArg in $Arguments) { $vanceStart.ArgumentList.Add($vanceArg) }
    if ($vanceKey) { $vanceStart.Environment['VANCE_LOCAL_MODEL_KEY']=$vanceKey }
    return [Diagnostics.Process]::Start($vanceStart)
}
$vanceRuntime=$null; $vanceLab=$null
try {
    if (-not $NoModel) {
        $vanceRuntime=New-VanceLabChild @('-m','imperium.pilot.cli','--config',$vanceModelConfig,'runtime-run','--port','8795')
        $vanceDeadline=[DateTime]::UtcNow.AddSeconds(120)
        $vanceReady=$false
        while ([DateTime]::UtcNow -lt $vanceDeadline -and -not $vanceRuntime.HasExited) {
            try {
                $vanceModels=Invoke-RestMethod -Uri 'http://127.0.0.1:8089/v1/models' -Headers @{Authorization=('Bearer '+$vanceKey)} -TimeoutSec 1
                if ($vanceModels.data.id -contains 'vance-local') { $vanceReady=$true; break }
            } catch { }
            Start-Sleep -Milliseconds 250
        }
        if (-not $vanceReady) { throw 'Managed local model did not become ready. Use -NoModel for local activities and drafts.' }
    }
    $vanceLabArgs=@('-m','imperium.pilot.local_voice','--config',$vanceLabConfig,'--account',$Account,'--minutes',"$Minutes",'--url-file',$vanceUrlFile,'--stop-file',(Join-Path $vanceDirectory 'stop.request'))
    $vanceAsrModel=Join-Path $vanceRepo '.vance\assets\vosk-model-small-en-us-0.15'
    if (-not $NoModel -or (Test-Path -LiteralPath $vanceAsrModel -PathType Container)) { $vanceLabArgs+=@('--asr-model',$vanceAsrModel) }
    if ($NoModel) { $vanceLabArgs+=@('--no-model') }
    if ($AnalysisFixture) { $vanceLabArgs+=@('--analysis-fixture',$AnalysisFixture) }
    $vanceLab=New-VanceLabChild $vanceLabArgs
    Write-Output ('Private session URL file: '+$vanceUrlFile)
    $vanceAccountMode = if ($FixtureAccount) { 'synthetic account' } else { 'existing owner state' }
    $vanceReasoningMode = if ($NoModel) { 'local controls, no model' } else { 'local model, proposal-only' }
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
