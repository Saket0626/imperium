# Local render timing for manual and spoken interruptions

Batch B evidence on VANCE source `c83c60f`. The Windows probe received output
only from an isolated Chrome process and its children. It used synthetic reply
text, an installed local voice, and the normal authenticated VANCE browser page.
The probe retained levels, packet sizes and timestamps in memory and saved only
trial measurements. It opened no microphone or system-wide audio capture.
Windows process loopback measures a digital render stream independently of a
physical speaker or listener. [Microsoft process-loopback sample](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/)

## Method

- A 440 Hz Web Audio control confirmed signal from the owned browser in both
  sessions. The render capture used 44.1 kHz stereo PCM. Trial scoring used a
  level threshold of 8 RMS on signed 16-bit samples and the end of the last
  above-threshold 10 ms packet. The Windows packet clock is expressed in QPC
  units, so the driver could bracket browser control calls using the same
  counter. [Microsoft capture clock contract](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-getbuffer)
- The manual Stop lane clicked the shipping control during the first speech
  segment with measured render signal. It required signal before each click, silence after
  Stop, and an exact match between the browser acknowledgment and SQLite
  history. A local fixture generated the reply without a language-model call.
- The spoken lane injected hashed 16 kHz synthetic fixtures through the shipping
  browser frame sender, from the same speech-recognition watch used by the
  VANCE mic path. Vosk and the actual browser handled the confirmation and
  cancellation. This bypasses the microphone and worklet. “Input onset” in the
  table is the first 20 ms fixture window with RMS at least 100, aligned to a
  bracket around the first injected packet. The bracket covers up to 18.3 ms
  for the six accepted interruptions. Packet and onset bin widths also limit
  precision. No physical playback-to-microphone echo was introduced.

## Results

| Signal | Samples | Median | p95 |
| --- | ---: | ---: | ---: |
| Fixture text submission to first Windows render signal | 8 | 270.8 ms | 323.7 ms |
| Manual Stop to final render packet, upper estimate | 8 | 46.7 ms | 56.1 ms |
| Correction first input packet to browser confirmation | 3 | 836.1 ms | 948.7 ms |
| Quiet request first input packet to browser confirmation | 3 | 677.4 ms | 738.5 ms |
| Correction fixture onset to final render packet, upper estimate | 3 | 946.1 ms | 946.8 ms |
| Quiet request fixture onset to final render packet, upper estimate | 3 | 919.9 ms | 924.5 ms |

p95 uses nearest rank. The eight button presses saved exactly the browser's
reported prefix. The 12 recognition trials repeated four waveforms three times.
Both intended clips confirmed on every repeat, with the exact acknowledged
prefix saved and a silent render tail. All six backchannel and injected-echo
trials kept playing through the observation point. Across both sessions the
report records zero capture timestamp errors and discontinuity flags. The
browser instances and capture workers exited cleanly. The manual run also kept
an empty HTTP handshake warning from the loopback listener.

The manual render path was below 60 ms in this sample. Intentional speech still
exceeds the roughly 300 ms target. Its combined median was 932.1 ms and p95
946.8 ms, with six repeats across two distinct clips. The first-render figure
uses a typed request and fixed output. First intelligible audio after real
speech, speaker output, acoustic echo, and listener comfort need separate tests.

## Faster recognition candidate

The shadow probe fed the same seven synthetic waveforms to full Vosk and a
grammar limited to explicit interruption words plus an unknown token. At the
current 100 ms frame size, the constrained grammar proposed `wait` at 400 ms
of source audio, compared with 900 ms for the full recognizer on the correction.
It also mislabeled the backchannel as `actually` and the injected assistant
echo as `wait`. Requiring 100 ms of stability preserved both false positives.
Repeating at 50 and 25 ms preserved those mistakes. Full recognition fed in
25 ms frames gained at most 50 ms on these clips. Smaller frames here were an
offline decoder experiment. The shipping media protocol still uses 100 ms PCM
packets. The constrained grammar did not qualify for playback control.

## Reproduction

The existing Windows workstation can replay with the private fixtures and
scripts under `.vance`. Give each new run a fresh output location in its probe
driver so the previous report is preserved. The grammar probe runs offline.
The two Chrome probes play quiet synthetic audio.

```powershell
$env:PYTHONPATH = '.vance;prototype;prototype/tests;ops'
.venv\Scripts\python.exe .vance/probe-owned-process-voice.py
.venv\Scripts\python.exe .vance/probe-owned-process-watch.py
.venv\Scripts\python.exe .vance/probe-voice-grammar-shadow.py
.venv\Scripts\python.exe -m unittest -q test_pilot_voice_interruption test_pilot_voice_timing test_pilot_local_voice test_pilot_recognition_control
```

All 41 focused tests passed. Source hashes, fixtures, private reports and the
failed grammar cases are indexed in `.vance/owned-process-voice-evidence.json`.
The owner runtime stayed disabled, with zero provider writes and $0 spending.

Next compare a buffered local-audio output path with browser synthesis to
measure the render tail after recognition. Run any faster interruption detector
against the same quiet, backchannel and echo clips before giving it playback
control. A full call still needs carrier access and approved handset evidence.
