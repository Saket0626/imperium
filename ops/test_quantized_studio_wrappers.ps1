#Requires -Version 7.2
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$trialRoot=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$trialFixture=Join-Path $trialRoot ('.vance\quantized-wrapper-fixture-'+[guid]::NewGuid().ToString('N'))
$trialOps=Join-Path $trialFixture 'ops'
$trialEnv=Join-Path $trialFixture '.vance\activity-env'
$trialBin=Join-Path $trialEnv 'Scripts'
[void](New-Item -ItemType Directory -Path $trialOps,$trialBin,(Join-Path $trialOps 'assets'))
function Assert-Trial([bool]$condition,[string]$description) {
    if (-not $condition) { throw ('Quantized wrapper fixture failed: '+$description) }
}
foreach ($trialScript in @('vance-owner-studio.ps1','install-vance-studio-shortcuts.ps1')) {
    $trialSource=Join-Path $PSScriptRoot $trialScript
    $trialTokens=$null; $trialErrors=$null
    [void][Management.Automation.Language.Parser]::ParseFile($trialSource,[ref]$trialTokens,[ref]$trialErrors)
    Assert-Trial ($trialErrors.Count -eq 0) ('parse '+$trialScript)
    Copy-Item -LiteralPath $trialSource -Destination $trialOps
}
Copy-Item -LiteralPath (Join-Path $trialRoot 'ops\assets\vance-studio.ico') -Destination (Join-Path $trialOps 'assets')
Copy-Item -LiteralPath (Join-Path $trialRoot '.vance\activity-env\pyvenv.cfg') -Destination (Join-Path $trialEnv 'pyvenv.cfg')
Copy-Item -LiteralPath (Join-Path $trialRoot '.vance\activity-env\Scripts\python.exe') -Destination (Join-Path $trialBin 'python.exe')
$trialConfig=Join-Path $trialFixture 'pilot.local.json'
Set-Content -LiteralPath $trialConfig -Encoding utf8NoBOM -Value '{"version":1,"state_directory":"synthetic-unused","google":{"enabled":true},"google_tasks":{"enabled":true}}'
@'
import json,os,sys
from pathlib import Path
Path(__file__).with_name('recorded.json').write_text(json.dumps({"args":sys.argv[1:],"provider_keys":[k for k in os.environ if "ENCRYPTION_KEY" in k or "API_KEY" in k]}),encoding='utf-8')
'@ | Set-Content -LiteralPath (Join-Path $trialOps 'run_shared_voice_studio.py') -Encoding utf8NoBOM
$trialLauncher=Join-Path $trialOps 'vance-owner-studio.ps1'
$trialInstaller=Join-Path $trialOps 'install-vance-studio-shortcuts.ps1'
$trialShell=(Get-Command pwsh -CommandType Application | Select-Object -First 1).Source
& $trialShell -NoProfile -File $trialLauncher -Account 'trial-fixture' -Config $trialConfig -Offline -Minutes 1
Assert-Trial ($LASTEXITCODE -eq 0) 'default wrapper exit'
$trialDefault=Get-Content -LiteralPath (Join-Path $trialOps 'recorded.json') -Raw | ConvertFrom-Json
& $trialShell -NoProfile -File $trialLauncher -Account 'trial-fixture' -Config $trialConfig -Offline -Minutes 1 -QuantizeSpeech
Assert-Trial ($LASTEXITCODE -eq 0) 'explicit wrapper exit'
$trialExplicit=Get-Content -LiteralPath (Join-Path $trialOps 'recorded.json') -Raw | ConvertFrom-Json
Assert-Trial (@($trialExplicit.args | Where-Object {$_ -ceq '--quantize-speech'}).Count -eq 1) 'one exact opt-in'
Assert-Trial (($trialDefault.args | ConvertTo-Json -Compress) -ceq (@($trialExplicit.args | Where-Object {$_ -cne '--quantize-speech'}) | ConvertTo-Json -Compress)) 'all other child flags unchanged'
Assert-Trial ($trialDefault.args -ccontains '--owner-offline') 'offline own context'
Assert-Trial ($trialDefault.provider_keys.Count -eq 0 -and $trialExplicit.provider_keys.Count -eq 0) 'no provider credential forwarded'
$trialBaseline=@(& $trialInstaller -Account 'trial-fixture' -Config $trialConfig -PlanOnly)
$trialPlan=@(& $trialInstaller -Account 'trial-fixture' -Config $trialConfig -PlanOnly -QuantizeSpeech)
$trialEntry=@($trialPlan | Where-Object {$_.Name -like '*Quantized voice trial*'})
Assert-Trial ($trialEntry.Count -eq 1 -and $trialPlan.Count -eq ($trialBaseline.Count+1)) 'one extra explicitly labeled shortcut'
Assert-Trial ($trialEntry[0].Arguments -match ' -Offline -QuantizeSpeech$') 'trial shortcut is explicit offline only'
Assert-Trial ($trialEntry[0].Arguments -notmatch '-ReconnectGoogle|WarmModel') 'no new consent or warm requirement'
$trialRetained=@($trialPlan | Where-Object {$_.Name -notlike '*Quantized voice trial*'})
Assert-Trial (($trialRetained | ConvertTo-Json -Depth 3 -Compress) -ceq ($trialBaseline | ConvertTo-Json -Depth 3 -Compress)) 'all existing shortcut definitions unchanged'
Write-Output 'Quantized wrapper/shortcut fixture passed: exact opt-in, unchanged default/scope, no real shortcuts or native launch.'
