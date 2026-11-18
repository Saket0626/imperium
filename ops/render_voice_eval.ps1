#Requires -Version 5.1
param([Parameter(Mandatory)][string]$Plan,[Parameter(Mandatory)][string]$OutputDirectory,[string]$MetricsPath)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$vancePlan=Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
if ($vancePlan.version -ne 1 -or $vancePlan.jobs.Count -gt 128) { throw 'Invalid local speech plan' }
$vanceOutput=[IO.Path]::GetFullPath($OutputDirectory)
if (-not (Test-Path -LiteralPath $vanceOutput -PathType Container)) { throw 'Existing output directory required' }
$vanceMetrics=@()
if ($MetricsPath) {
    $MetricsPath=[IO.Path]::GetFullPath($MetricsPath)
    if ([IO.Path]::GetDirectoryName($MetricsPath) -ne $vanceOutput -or [IO.Path]::GetExtension($MetricsPath) -ne '.json' -or (Test-Path -LiteralPath $MetricsPath)) { throw 'Use a new JSON metrics file in the output directory' }
}
$vanceSynth=[System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $vanceVoices=@($vanceSynth.GetInstalledVoices() | Where-Object Enabled | ForEach-Object { $_.VoiceInfo.Name })
    foreach ($vanceJob in $vancePlan.jobs) {
        if ($vanceJob.file -notmatch '^[a-f0-9]{24}\.wav$' -or $vanceJob.voice -notin $vanceVoices -or $vanceJob.speed -notin @(1.0,0.9) -or $vanceJob.parts.Count -gt 16) { throw 'Invalid local speech job' }
        $vanceTarget=Join-Path $vanceOutput $vanceJob.file
        if (Test-Path -LiteralPath $vanceTarget) { throw 'Speech target already exists' }
        $vanceSynth.SelectVoice($vanceJob.voice)
        $vanceLang=$vanceSynth.Voice.Culture.Name
        $vanceBody=''
        foreach ($vancePart in $vanceJob.parts) {
            if ($vancePart.text.Length -gt 2000 -or $vancePart.break_after_ms -notin @(0,700)) { throw 'Invalid speech segment' }
            $vanceBody += [Security.SecurityElement]::Escape([string]$vancePart.text)
            if ($vancePart.break_after_ms) { $vanceBody += '<break time="700ms" />' }
        }
        if ($vanceJob.speed -eq 0.9) { $vanceBody='<prosody rate="-10%">'+$vanceBody+'</prosody>' }
        $vanceSsml='<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="'+$vanceLang+'">'+$vanceBody+'</speak>'
        $vanceFormat=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
        $vanceRenderClock=[Diagnostics.Stopwatch]::StartNew()
        $vanceSynth.SetOutputToWaveFile($vanceTarget,$vanceFormat)
        $vanceSynth.SpeakSsml($vanceSsml)
        $vanceSynth.SetOutputToNull()
        $vanceRenderClock.Stop()
        $vanceMetrics += @{file=$vanceJob.file;synthesis_to_wave_complete_ms=$vanceRenderClock.Elapsed.TotalMilliseconds}
    }
} finally { $vanceSynth.Dispose() }
if ($MetricsPath) {
    @{evidence='local synthesis to WAV completion; no playback or hearing';jobs=@($vanceMetrics)} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $MetricsPath -Encoding UTF8
}
