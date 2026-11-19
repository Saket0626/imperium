# Reversible voice attenuation and echo

Batch B experiment on `28a8634`. The local lab compared full-volume playback
with a brief volume reduction on early speech activity. Vosk still decided
when speech was clear enough to stop the reply. An offline comparison tested
whether subtracting a copy of the outgoing waveform could avoid unwanted
volume changes from echo. All inputs were explicitly synthetic.

## Browser experiment

Both arms used the predecoded Windows speech fixture in Chrome and the actual
VANCE browser page, WebSocket, Vosk worker and Silero shadow activity provider.
A test adapter lowered the amplitude to 55% over 24 ms, then restored normal
volume within a 300 ms schedule on the Web Audio clock. It accepted at most one
fresh observation from the current watch capture while audio was playing.
The control arm received the same observations at full volume. The fixture
fed recordings through the normal media packet sender. It opened no mic.

| Browser check | Control | Attenuation |
| --- | ---: | ---: |
| Genuine quiet or correction input | 4/4 stopped | 4/4 stopped |
| Backchannel, injected echo or noise | 6/6 kept playing | 6/6 kept playing |
| Early volume reduction on genuine input | 0/4 | 4/4 |
| Unwanted volume reduction on negative cases | 0/6 | 4/6 |
| Estimated onset to last render packet, median / p95 | 785.8 / 848.7 ms | 780.1 / 848.6 ms |

Each of the five clips was repeated twice per arm. Volume reduction was
scheduled 127.0 ms median and 139.0 ms p95 after estimated genuine input onset
across four trials. A local meter before and after the gain node observed the
target factor in all eight volume-change trials, including the false cues.
The meter observed restoration after 309.3 ms median and 313.3 ms p95, including
sample timing. Both backchannel and injected echo moved the volume twice.
The noise fixture caused no gain change. A change in gain is a separate outcome
from stopping. The digital render measurements show no evidence that the gain
change shortened time to Stop.

All eight expected stops saved exactly the browser-acknowledged text prefix.
There were zero late starts, late word markers, unexpected stops or tasks.
Windows capture received only the owned Chrome process tree. Both the browser
and capture worker closed cleanly. The volume measurements come from the audio
graph and the stop measurements come from the owned digital render stream.
Acoustic timing, intelligibility and comfort require listening evidence.

## Synthetic output-reference comparison

The checked-in probe uses the first synthetic reply sentence as its output
reference. It tries to fit one delayed copy to a causal 128 ms history, with a
160 ms delay search. The residual feeds a fresh Silero state. It never reaches
Vosk, the browser playback controller or the action engine. A positive case
only counts if the first qualifying volume cue follows the estimated onset of
the intended voice. This catches echo-triggered changes that happen before a
later genuine correction in the same clip.

- Raw activity matches **3/11** cases. It triggers on six negative clips and
  triggers before the intended voice in two overlapping positive clips.
- The output reference matches **5/11**. It removes clean direct echo and
  moves the quiet overlapping request from an early 512 ms cue to a valid
  704 ms cue after its 570 ms onset. Reflected, clipped, late and unrelated echo
  still trigger. The correction over reflections triggers at 512 ms before its
  950 ms input onset. Backchannel over direct echo still triggers.

This is a synthetic subtraction experiment with a known output timeline. It
does not establish acoustic echo cancellation or identify who spoke. Automatic
attenuation stays in the fixture lab. A future echo-aware detector needs to
pass the reflected and clipped cases, handle backchannels, and reliably preserve
quiet corrections before any owner-facing volume changes. Vosk remains the
lab's stop control. Neither digital gain nor render timing resolves the 300 ms
spoken Stop target. Live voice and handset acceptance remain open.

## Reproduce

Use the previous local browser and waveform assets. The ignored browser driver
`.vance/probe-reversible-attenuation.py` and `.vance/attenuation-fixture-audio.js`
reuse the [buffered playback fixtures](buffered-local-playback.md). Select fresh
output paths on every replay. The browser driver plays quiet synthetic output.

```powershell
$env:PYTHONPATH = 'prototype;ops'
.vance\activity-env\Scripts\python.exe ops/probe_voice_echo_attenuation.py --activity-model .vance/assets/silero-vad-066409f/silero_vad.onnx --synthetic-waveforms .vance/interruption-baseline-waveforms.json --synthetic-output .vance/buffered-local-render-fixtures/windows-speech-0.json --report .vance/FRESH-echo.json
$env:PYTHONPATH = '.vance;prototype;prototype/tests;ops'
@'
import runpy, sys
from pathlib import Path
sys.path.append(str(Path('.vance/activity-env/Lib/site-packages').resolve()))
runpy.run_path('.vance/probe-reversible-attenuation.py', run_name='__main__')
'@ | .venv\Scripts\python.exe -
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -q test_pilot_voice_interruption test_pilot_voice_activity test_pilot_voice_timing test_pilot_local_voice test_pilot_recognition_control test_pilot_voice_capture test_pilot_voice_analysis
```

The private index retains all 20 browser trials, graph levels, render timings,
the earlier and final synthetic comparisons, and the model and fixture hashes.
The recorded command reproduced all 11 waveform hashes and decisions. All 96
focused Python regressions, Ruff checks and compilation passed. Owner service
stayed disabled, with zero provider writes and no spending.
