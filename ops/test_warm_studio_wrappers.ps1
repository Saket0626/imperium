#Requires -Version 7.2
<#!
.SYNOPSIS
Check the real PowerShell argument boundary and shortcut plan without installing
shortcuts, launching a model, opening browser sessions or reading owner data.
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
if (-not $IsWindows) { throw 'Windows required' }
$warmTestRepo=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$warmTestOwner=Join-Path $PSScriptRoot 'vance-owner-studio.ps1'
$warmTestInstaller=Join-Path $PSScriptRoot 'install-vance-studio-shortcuts.ps1'
$warmTestShell=(Get-Command pwsh -CommandType Application | Select-Object -First 1).Source

function Assert-WarmFixture([bool]$Condition,[string]$Check) {
    if (-not $Condition) { throw ('Warm wrapper fixture failed: '+$Check) }
}

foreach ($warmTestScript in @($warmTestOwner,$warmTestInstaller)) {
    $warmTestTokens=$null
    $warmTestErrors=$null
    [void][Management.Automation.Language.Parser]::ParseFile($warmTestScript,[ref]$warmTestTokens,[ref]$warmTestErrors)
    Assert-WarmFixture ($warmTestErrors.Count -eq 0) ('PowerShell parse '+[IO.Path]::GetFileName($warmTestScript))
}

# Only new private synthetic paths. Copy the Python venv redirector and its
# pyvenv.cfg, not the owner DB, provider keys, actual Studio launcher, or libs.
# The child is a minimal fake script using the installed base Python stdlib.
$warmTestFixture=Join-Path $warmTestRepo ('.vance\warm-wrapper-fixture-'+[guid]::NewGuid().ToString('N'))
$warmTestOps=Join-Path $warmTestFixture 'ops'
$warmTestVenv=Join-Path $warmTestFixture '.vance\activity-env'
$warmTestBin=Join-Path $warmTestVenv 'Scripts'
[void](New-Item -ItemType Directory -Path $warmTestOps,$warmTestBin)
$warmTestCopiedOwner=Join-Path $warmTestOps 'vance-owner-studio.ps1'
Copy-Item -LiteralPath $warmTestOwner -Destination $warmTestCopiedOwner
Copy-Item -LiteralPath (Join-Path $warmTestRepo '.vance\activity-env\pyvenv.cfg') -Destination (Join-Path $warmTestVenv 'pyvenv.cfg')
Copy-Item -LiteralPath (Join-Path $warmTestRepo '.vance\activity-env\Scripts\python.exe') -Destination (Join-Path $warmTestBin 'python.exe')
$warmTestConfig=Join-Path $warmTestFixture 'pilot.local.json'
Set-Content -LiteralPath $warmTestConfig -Encoding utf8NoBOM -Value '{"version":1,"state_directory":"synthetic-unused"}'
$warmTestArgPath=Join-Path $warmTestOps 'recorded-args.json'
@'
import json
from pathlib import Path
import sys
Path(__file__).with_name('recorded-args.json').write_text(json.dumps(sys.argv[1:]), encoding='utf-8')
'@ | Set-Content -LiteralPath (Join-Path $warmTestOps 'run_shared_voice_studio.py') -Encoding utf8NoBOM

# Execute the actual production wrapper against the isolated fake child.
& $warmTestShell -NoProfile -File $warmTestCopiedOwner -Account 'warm-fixture' -Config $warmTestConfig -Offline -WarmModel -Device vulkan -OpenBrowser -Minutes 1
Assert-WarmFixture ($LASTEXITCODE -eq 0) 'warm wrapper exit'
$warmTestArgs=@(Get-Content -LiteralPath $warmTestArgPath -Raw | ConvertFrom-Json)
Assert-WarmFixture (@($warmTestArgs | Where-Object {$_ -ceq '--warm-model'}).Count -eq 1) 'explicit warm argument'
Assert-WarmFixture ($warmTestArgs -ccontains '--owner-offline') 'offline child flag'
Assert-WarmFixture ($warmTestArgs -ccontains '--owner-local-review') 'owner review flag'
Assert-WarmFixture ($warmTestArgs -ccontains '--open-browser') 'explicit browser flag preserved'
Assert-WarmFixture ($warmTestArgs[([array]::IndexOf($warmTestArgs,'--device')+1)] -ceq 'vulkan') 'selected Vulkan'
Assert-WarmFixture ($warmTestArgs[([array]::IndexOf($warmTestArgs,'--threads')+1)] -ceq '6') 'threads recipe'
Assert-WarmFixture ($warmTestArgs[([array]::IndexOf($warmTestArgs,'--context-size')+1)] -ceq '4096') 'context recipe'
$warmTestWarmArgs=Join-Path $warmTestOps 'warm-args.json'
Copy-Item -LiteralPath $warmTestArgPath -Destination $warmTestWarmArgs

& $warmTestShell -NoProfile -File $warmTestCopiedOwner -Account 'warm-fixture' -Config $warmTestConfig -Offline -Minutes 1
Assert-WarmFixture ($LASTEXITCODE -eq 0) 'cold wrapper exit'
$warmTestColdArgs=@(Get-Content -LiteralPath $warmTestArgPath -Raw | ConvertFrom-Json)
Assert-WarmFixture (!($warmTestColdArgs -ccontains '--warm-model')) 'default stays cold'
Assert-WarmFixture ($warmTestColdArgs[([array]::IndexOf($warmTestColdArgs,'--device')+1)] -ceq 'cpu') 'default stays CPU'

& $warmTestShell -NoProfile -File $warmTestCopiedOwner -Account 'warm-fixture' -Config $warmTestConfig -Offline -PreferWarmModel -Device vulkan -OpenBrowser -Minutes 1
Assert-WarmFixture ($LASTEXITCODE -eq 0) 'preferred warm wrapper exit'
$warmTestPreferredArgs=@(Get-Content -LiteralPath $warmTestArgPath -Raw | ConvertFrom-Json)
Assert-WarmFixture (@($warmTestPreferredArgs | Where-Object {$_ -ceq '--prefer-warm-model'}).Count -eq 1) 'explicit preferred warm argument'
Assert-WarmFixture (!($warmTestPreferredArgs -ccontains '--warm-model')) 'no forced warm lease'
Assert-WarmFixture (!($warmTestPreferredArgs -ccontains '--reconnect-google')) 'no automatic reconnect'
Assert-WarmFixture ($warmTestPreferredArgs -ccontains '--owner-offline') 'preferred offline preserved'
Assert-WarmFixture ($warmTestPreferredArgs[([array]::IndexOf($warmTestPreferredArgs,'--device')+1)] -ceq 'vulkan') 'preferred device unchanged'
Assert-WarmFixture (!($warmTestColdArgs -ccontains '--prefer-warm-model')) 'default unchanged, not preferred'
Remove-Item -LiteralPath $warmTestArgPath
& $warmTestShell -NoProfile -File $warmTestCopiedOwner -Account 'warm-fixture' -Config $warmTestConfig -Offline -WarmModel -PreferWarmModel -Minutes 1 2>$null
Assert-WarmFixture ($LASTEXITCODE -ne 0) 'conflicting model options rejected'
Assert-WarmFixture (!(Test-Path -LiteralPath $warmTestArgPath)) 'conflict has no child launch'

# The installer PlanOnly path returns the real intended .lnk properties
# before touching the Start Menu or constructing a COM shortcut object.
$warmTestColdPlan=@(& $warmTestInstaller -Account 'warm-fixture' -Config $warmTestConfig -PlanOnly)
Assert-WarmFixture (@($warmTestColdPlan | Where-Object {$_.Name -match 'Warm|Quick start'}).Count -eq 0) 'no default warm or quick shortcuts'
$warmTestExpectedCold=@('VANCE Studio','VANCE Studio - Offline','VANCE Studio - Enhanced recognition','Reconnect Google and open VANCE')
foreach ($warmTestName in $warmTestExpectedCold) {
    Assert-WarmFixture (@($warmTestColdPlan | Where-Object {$_.Name -ceq $warmTestName}).Count -eq 1) ('preserved '+$warmTestName)
}
foreach ($warmTestDevice in @('cpu','vulkan')) {
    $warmTestPlan=@(& $warmTestInstaller -Account 'warm-fixture' -Config $warmTestConfig -Device $warmTestDevice -WarmModel -PlanOnly)
    $warmTestNew=@($warmTestPlan | Where-Object {$_.Name -match 'Warm'})
    Assert-WarmFixture ($warmTestNew.Count -eq 4) 'only four explicit warm shortcuts'
    $warmTestStart=@($warmTestNew | Where-Object {$_.Name -ceq 'VANCE - Start warm local model'})[0]
    $warmTestStop=@($warmTestNew | Where-Object {$_.Name -ceq 'VANCE - Stop warm local model'})[0]
    $warmTestReview=@($warmTestNew | Where-Object {$_.Name -ceq 'VANCE Studio - Warm'})[0]
    $warmTestOffline=@($warmTestNew | Where-Object {$_.Name -ceq 'VANCE Studio - Warm Offline'})[0]
    Assert-WarmFixture ($warmTestStart.Arguments -match ('--device '+$warmTestDevice+' --threads 6 --context-size 4096$')) 'matching host recipe'
    Assert-WarmFixture ($warmTestStart.Arguments -notmatch '--account|--config|--owner|--stop') 'host has no account or provider args'
    Assert-WarmFixture ($warmTestStop.Arguments -match ' --stop$') 'independent stop'
    Assert-WarmFixture ($warmTestStop.Arguments -notmatch '--device|--account|--config') 'stop is instance-bound, not recipe selector'
    Assert-WarmFixture ($warmTestReview.Arguments -match ('-Device '+$warmTestDevice+' -OpenBrowser -Threads 6 -ContextSize 4096 -WarmModel$')) 'matching reviewed Studio recipe'
    Assert-WarmFixture ($warmTestOffline.Arguments -match ('-Device '+$warmTestDevice+' -OpenBrowser -Threads 6 -ContextSize 4096 -WarmModel -Offline$')) 'matching offline Studio recipe'
    $warmTestRetained=@($warmTestPlan | Where-Object {$_.Name -notmatch 'Warm'})
    $warmTestBase=@(& $warmTestInstaller -Account 'warm-fixture' -Config $warmTestConfig -Device $warmTestDevice -PlanOnly)
    Assert-WarmFixture (($warmTestRetained | ConvertTo-Json -Depth 3 -Compress) -ceq ($warmTestBase | ConvertTo-Json -Depth 3 -Compress)) 'existing non-warm shortcut definitions unchanged'
    $warmTestQuickPlan=@(& $warmTestInstaller -Account 'warm-fixture' -Config $warmTestConfig -Device $warmTestDevice -PreferWarmModel -PlanOnly)
    $warmTestQuick=@($warmTestQuickPlan | Where-Object {$_.Name -match 'Quick start'})
    Assert-WarmFixture ($warmTestQuick.Count -eq 2) 'exactly two opt-in quick shortcuts'
    $warmTestQuickReview=@($warmTestQuick | Where-Object {$_.Name -ceq 'VANCE Studio - Quick start'})[0]
    $warmTestQuickOffline=@($warmTestQuick | Where-Object {$_.Name -ceq 'VANCE Studio - Quick start Offline'})[0]
    Assert-WarmFixture ($warmTestQuickReview.Arguments -match ('-Device '+$warmTestDevice+' -OpenBrowser -Threads 6 -ContextSize 4096 -PreferWarmModel$')) 'matching preferred recipe'
    Assert-WarmFixture ($warmTestQuickOffline.Arguments -match ('-Device '+$warmTestDevice+' -OpenBrowser -Threads 6 -ContextSize 4096 -PreferWarmModel -Offline$')) 'matching preferred offline recipe'
    Assert-WarmFixture ($warmTestQuickReview.Arguments -notmatch '-ReconnectGoogle| -WarmModel') 'no automatic reconnect or forced warm'
    $warmTestQuickRetained=@($warmTestQuickPlan | Where-Object {$_.Name -notmatch 'Quick start'})
    Assert-WarmFixture (($warmTestQuickRetained | ConvertTo-Json -Depth 3 -Compress) -ceq ($warmTestBase | ConvertTo-Json -Depth 3 -Compress)) 'existing default shortcuts unchanged by preferred option'
    $warmTestBoth=@(& $warmTestInstaller -Account 'warm-fixture' -Config $warmTestConfig -Device $warmTestDevice -WarmModel -PreferWarmModel -PlanOnly)
    Assert-WarmFixture ($warmTestBoth.Count -eq ($warmTestBase.Count+6)) 'combined explicit modes add distinct six shortcuts'
    Assert-WarmFixture (@($warmTestBoth.Name | Sort-Object -Unique).Count -eq $warmTestBoth.Count) 'no shortcut name duplicates'

}

Write-Output 'Warm wrapper and shortcut plan checks passed; no actual owner data, model, browser or Start Menu installation.'
