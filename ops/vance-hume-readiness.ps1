#Requires -Version 7.2
<#[ Local-only Hume product credential readiness. No network or media access. ]#>
[CmdletBinding()]
param([switch]$PlanOnly,[string]$SecretDirectory,[switch]$Interactive)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$vanceProcess=$null
$vanceChild=$null
$vanceValues=@{}
$vancePresent=@{}
$vanceOverrides=@{}
$vanceResult=$null
$vanceCode=1
try {
    if (-not $IsWindows) { throw 'Windows protected credential storage required' }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vancePython=Join-Path $vanceRepo '.venv\Scripts\python.exe'
    if (!(Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Existing VANCE local interpreter required' }
    $vanceDefaultRoot=[IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    $vanceRoot=if ($SecretDirectory) {[IO.Path]::GetFullPath($SecretDirectory)} else {$vanceDefaultRoot}
    if ($vanceRoot.StartsWith($vanceRepo.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase) -or $vanceRoot -ieq $vanceRepo) { throw 'Protected credentials must stay outside the checkout' }
    $vanceProducts=[ordered]@{
        expression_measurement='VANCE_HUME_EXPRESSION_API_KEY'
        audio_decisions='VANCE_HUME_AUDIO_DECISIONS_API_KEY'
    }
    if (Test-Path -LiteralPath $vanceRoot) { Assert-VanceNotReparse (Get-Item -LiteralPath $vanceRoot -Force) }
    foreach ($vanceProduct in $vanceProducts.Keys) {
        $vanceName=$vanceProducts[$vanceProduct]
        $vanceFile=Join-Path $vanceRoot ($vanceName.ToLowerInvariant()+'.dpapi')
        $vancePresent[$vanceProduct]=[bool](Test-Path -LiteralPath $vanceFile -PathType Leaf)
    }
    if ($PlanOnly) {
        [ordered]@{mode='protected-local-plan';products=$vancePresent;key_decryption=$false;provider_requests=0;audio_transmitted=$false;free_media_verified=$false;spend=0} | ConvertTo-Json -Depth 4
        $vanceCode=0
    } else {
        foreach ($vanceProduct in $vanceProducts.Keys) {
            $vanceName=$vanceProducts[$vanceProduct]
            # Explicit protected local command: never silently reuse an ambient API key.
            if ([Environment]::GetEnvironmentVariable($vanceName,'Process')) {
                $vanceOverrides[$vanceProduct]='ambient-key-not-loaded'
                continue
            }
            if (-not $vancePresent[$vanceProduct]) { continue }
            try { $vanceValues[$vanceName]=Get-VanceProviderSecret $vanceName $vanceRoot }
            catch { $vanceOverrides[$vanceProduct]='protected-value-unavailable' }
        }
        $vanceChild=[Diagnostics.ProcessStartInfo]::new()
        $vanceChild.FileName=$vancePython
        $vanceChild.WorkingDirectory=$vanceRepo
        $vanceChild.UseShellExecute=$false
        $vanceChild.CreateNoWindow=$true
        $vanceChild.RedirectStandardOutput=$true
        $vanceChild.RedirectStandardError=$true
        foreach ($vanceArg in @('-B','-m','imperium.pilot.cli','hume-readiness')) { [void]$vanceChild.ArgumentList.Add($vanceArg) }
        $vanceChild.Environment.Clear()
        foreach ($vanceName in @('SystemRoot','WINDIR','TEMP','TMP','PATH','PROCESSOR_ARCHITECTURE','LOCALAPPDATA','USERPROFILE')) {
            $vanceOs=[Environment]::GetEnvironmentVariable($vanceName,'Process')
            if ($vanceOs) { $vanceChild.Environment[$vanceName]=$vanceOs }
        }
        $vanceChild.Environment['PYTHONPATH']=Join-Path $vanceRepo 'prototype'
        $vanceChild.Environment['PYTHONNOUSERSITE']='1'
        foreach ($vanceName in $vanceValues.Keys) { $vanceChild.Environment[$vanceName]=$vanceValues[$vanceName] }
        $vanceProcess=[Diagnostics.Process]::Start($vanceChild)
        # No direct output or exception containing protected material is rendered.
        $vanceStdout=$vanceProcess.StandardOutput.ReadToEnd()
        $null=$vanceProcess.StandardError.ReadToEnd()
        $vanceProcess.WaitForExit()
        if ($vanceProcess.ExitCode -ne 0 -or $vanceStdout.Length -gt 8192) { throw 'Local readiness check failed' }
        $vanceParsed=$vanceStdout | ConvertFrom-Json -AsHashtable
        if ($vanceParsed['audio_transmitted'] -ne $false -or $vanceParsed['free_media_verified'] -ne $false -or $vanceParsed['products'].Count -ne 2) { throw 'Unexpected readiness report' }
        $vanceResult=[ordered]@{}
        foreach ($vanceProduct in $vanceProducts.Keys) {
            $vanceEntry=$vanceParsed['products'][$vanceProduct]
            if ($vanceEntry['key_env'] -cne $vanceProducts[$vanceProduct] -or $vanceEntry['access'] -cnotin @('not-configured','configured-unchecked','invalid-key-format') -or $vanceEntry['media_access'] -cne 'unverified') { throw 'Unexpected readiness category' }
            $vanceAccess=if ($vanceOverrides.Contains($vanceProduct)) {$vanceOverrides[$vanceProduct]} else {$vanceEntry['access']}
            $vanceResult[$vanceProduct]=[ordered]@{protected_file_present=$vancePresent[$vanceProduct];access=$vanceAccess;media_access='unverified'}
        }
        [ordered]@{mode='protected-local-check';products=$vanceResult;provider_requests=0;audio_transmitted=$false;free_media_verified=$false;spend=0} | ConvertTo-Json -Depth 5
        $vanceCode=0
    }
} catch {
    [Console]::Error.WriteLine('VANCE Hume readiness: local check unavailable (no provider or audio request).')
} finally {
    if ($vanceChild) { foreach ($vanceName in @('VANCE_HUME_EXPRESSION_API_KEY','VANCE_HUME_AUDIO_DECISIONS_API_KEY')) { [void]$vanceChild.Environment.Remove($vanceName) } }
    $vanceValues.Clear()
    if ($vanceProcess) { $vanceProcess.Dispose() }
}
if ($Interactive) {
    Write-Host 'This checked only local protected credentials; it did not contact Hume or transmit audio.'
    $null=Read-Host -Prompt 'Press Enter to close'
}
exit $vanceCode
