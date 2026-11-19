# Buffered local playback comparison

Batch B evidence on source `4f57e6b`, following the measured
[Windows render baseline](process-audio-stop.md). Both arms used the same VANCE
page, reply text, account fixture, local Microsoft David voice family and owned
Chrome process measurement. The native arm used Chrome's installed voice. The
buffered arm used WAVs rendered by Windows System.Speech and played by a test
adapter through Web Audio. The two engines supplied independent waveforms.
Trials interleaved the arms and reversed the order in the middle repeat.

Each WAV contained one sentence of the same fixture reply. The adapter derived
word boundaries from the synthesizer's source positions and emitted them only
after Chrome's output clock reached each marker. Stop requests cancelled the
audio node and its marker timer before the existing application sent its cancel
frames. The application's normal acknowledgment path persisted the prefix. The
journal comparison verifies that acknowledgment. It cannot independently
determine which words a person heard. [Windows word timing](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speakprogresseventargs.audioposition?view=netframework-4.7.2) · [Web Audio output clock and stop](https://www.w3.org/TR/webaudio-1.0/)

## Matched interruption trials

Thirty trials exercised a button press near the first word acknowledgment, a
spoken correction, a quiet request, a backchannel and injected assistant echo.
Both arms used three repeats per case. The speech fixtures entered through the
normal browser frame sender and actual Vosk recognition. Neither an owner
microphone nor physical feedback from the speaker was part of the experiment.

| Measured stage | Samples per arm | Chrome synthesis median / p95 | Buffered median / p95 |
| --- | ---: | ---: | ---: |
| Typed fixture submission to first render | 15 | 257.0 / 318.6 ms | 280.7 / 363.7 ms |
| Early button press to final render packet | 3 | 34.7 / 43.5 ms | 92.5 / 93.3 ms |
| First injected packet to browser confirmation | 6 | 703.1 / 846.5 ms | 747.2 / 843.5 ms |
| Recognition-triggered cancel to final render packet | 6 | 242.4 / 396.8 ms | 88.5 / 95.5 ms |
| Estimated fixture onset to final render packet | 6 | 918.7 / 933.3 ms | 725.1 / 837.3 ms |

p95 uses nearest rank. Render timing estimates use the end of the last 10 ms
packet above the existing RMS threshold, with a browser-to-QPC clock bracket
of at most 1.3 ms. Fixture onset uses a 20 ms amplitude window. Standalone
regressions overlapped some of the matched trials, so these are observed
latencies on one workstation. Inference timing varied across repeats. The
buffered arm's first-render figures include playback of predecoded WAVs.
Fresh synthesis, model response time and first intelligible audio require
separate measurements.

All 18 expected stops saved the exact reported prefix and had a silent tail.
All 12 backchannel and echo trials continued without an automatic stop. No
late starts or late buffered word markers occurred after Stop. There were no
capture errors, timestamp errors, discontinuities or tasks. Fixture accounting
recorded 60 rows across 30 turns. The fixture reasoner made zero neural or
external calls.

## Stop at fixed playback positions

A second run exercised 24 button presses, with three repeats in each arm at
each target. The targets were relative to first measured render signal and were
hit within 3.3 ms. This measures button presses without running recognition on
each turn. Both arms retained exact acknowledgments and fenced late playback.

| Target after first render | Chrome synthesis tail median / p95 | Buffered tail median / p95 |
| ---: | ---: | ---: |
| 300 ms | 97.7 / 99.1 ms | 87.8 / 89.1 ms |
| 650 ms | 98.9 / 98.9 ms | 88.3 / 98.5 ms |
| 1,000 ms | 139.6 / 148.5 ms | 88.4 / 98.9 ms |
| 1,450 ms | 3/3 already in a speech gap | 3/3 already in a speech gap |

The last phase has signed measurements in the report. They mark a natural
gap before the click, with silence through the observation window. Across the
remaining fixed phases, the buffered path kept its tail below 100 ms. The
separate early button test favored Chrome synthesis. Together the arms show
that render position affects the comparison and that buffered output can cap
the length of the render tail in the tested spoken cases.

## Pipeline boundary and next gate

Three fresh Windows synthesis processes rendered the fixture. First-sentence WAV
completion measured 13.2 ms median and 29.5 ms p95. First-sentence audio plus
word markers measured 27.5 ms median and 62.8 ms p95. The full five-chunk
PowerShell process measured 468.8 ms median and 491.0 ms p95 including process
startup and report output. The two browser sessions decoded all five WAVs in
124.5 and 126.6 ms including transfer over the test driver. Those separately
measured costs cannot be treated as end-to-end synthesis latency.

The buffered adapter is a lab candidate. Keep the application on the existing
voice path while evaluating fresh-reply streaming, voice preferences, first
intelligible audio and real listening. The spoken path still misses the 300 ms
target, with 0.7–0.8 seconds observed before recognition in the comparison.
The next test should compare an independent low-latency offline recognizer
against Vosk using the same speech and negative fixtures, including the prior
backchannel and echo failures. Verify exact corrections and action state before
adopting a faster gate. Live handset and call acceptance still need the
authorized provider path.

## Reproduction and verification

The private `.vance` scripts use existing local speech assets and source. Select
fresh output locations in the drivers before replay. The two Chrome runs play
quiet synthetic speech. The failed initial run is preserved. It reached voice
and buffer setup but queried a nonexistent fixture usage table, before recording
any timed trials. The corrected driver uses the actual `usage` table.

```powershell
$env:PYTHONPATH = '.vance;prototype;prototype/tests;ops'
powershell.exe -NoProfile -NonInteractive -File .vance/render-buffer-fixtures.ps1 -Plan .vance/buffered-local-render-fixtures/plan.json -Report .vance/buffered-local-render-fixtures/FRESH.json
.venv\Scripts\python.exe .vance/probe-matched-buffered-render-final.py
.venv\Scripts\python.exe .vance/probe-phase-controlled-buffered.py
.venv\Scripts\python.exe -m unittest -q test_pilot_voice_interruption test_pilot_voice_timing test_pilot_local_voice test_pilot_recognition_control test_pilot_voice_capture test_pilot_voice_analysis
```

All 76 focused tests passed. Both completed Chrome sessions and audio workers
closed normally. Their consoles record empty HTTP handshake warnings. Both
reports matched the same shipping source hashes and five fixture WAV hashes.
The owner runtime stayed disabled. Provider writes and spending were zero.
