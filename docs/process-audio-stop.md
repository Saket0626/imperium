# Local render timing for manual and spoken interruptions

## Measure a keypad stop through the phone playback receiver

`ops/probe_phone_keypad_render.py` reuses the mounted PIN and keypad
fixture. A background WebSocket reader sends each received audio packet
to the Windows receiver as it arrives. The receiver captures the
original channel and resets playback when the authenticated `clear`
arrives. The probe timestamps the synthetic keypad HTTP POST and
requires active original render immediately before each POST.

Each pass runs six stop measurements with a synthetic tone and two
with Vosk caller recognition and the regular Windows speech response.
Two complete passes verified all 16 stops. The existing fixture also
checks that wrong credentials, the wrong offer, stale events and a
duplicate cannot stop the reply. It sends another utterance and gets a
reply after the first authorized stop. The independent scheduled task
keeps its exact saved state, and the calls produce no external actions.

| Local measure | Samples | Median | p95 |
| --- | ---: | ---: | ---: |
| Keypad callback POST to clear receipt | 16 | 20 ms | 29 ms |
| Clear receipt to last original render signal | 16 | 53 ms | 61 ms |
| Keypad callback POST to last original render signal | 16 | 74 ms | 82 ms |
| Same end-to-end measure, speech trials | 4 | 70 ms | 80 ms |

The p95 uses nearest rank. The first probe read media in batches while
sending caller audio and overfilled the native speech receiver.
Its six tone trials are retained in `.vance/keypad-render-first.json`
outside the summary. The continuous reader verified both the tone and
speech paths in `.vance/keypad-render-paced.json` and
`.vance/keypad-render-final.json`. The latter verified at least 150 ms
of silence after the last original signal. The shortest observed
silent tail was 1,060 ms.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python ops/probe_phone_keypad_render.py --model .vance/assets/vosk-model-small-en-us-0.15 --output .vance/NEW-keypad-render.json
& $python -m unittest -q test_pilot_render_grade test_pilot_phone_echo test_pilot_voice_interruption test_pilot_voice_capture test_pilot_bandwidth_voice.BandwidthVoiceTests.test_mounted_keypad_stop_is_fenced_to_active_playback test_pilot_bandwidth_voice.BandwidthVoiceTests.test_mounted_pin_selects_one_stream_and_keeps_the_private_listener_separate test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_clears_playback_and_keeps_exact_calendar_approval
```

All 86 related packaged checks passed, along with Ruff, formatting,
targeted typing, compilation and dependency checks.

These measurements begin at the synthetic callback POST and end at
process-scoped Windows digital render. A live test still needs actual
key-to-callback transport and handset playback. The same distinction
applies to the separate 300 ms spoken interruption target. Owner
runtime disabled, $0.

## Measure a reversible hold on an early wait cue

`ops/probe_phone_warm_hold.py` runs the warmed decoder in both arms of
the signed synthetic phone replay. In the hold arm, a `wait` result
from the current playback generation can hold the remaining ordinary
reply for up to 500 ms. The cue must be fresh and the caller capture
active. Playback already submitted to the receiver can finish draining.
The host retains the unsent bytes and the existing recognizer still
owns the clear, transcript admission and any approval changes. The
harness excludes status and work-progress audio from the hold.

The receiver uses the same calibrated Windows digital render as the
earlier comparisons. It compares the end of the last original-channel
signal above 8 RMS and the receipt of the regular streaming clear.
The two pilot replays held at 376 and 415 ms after the start of the
caller fixture. The receiver's last original signal came at 497 and
513 ms, 85 and 49 ms earlier than its paired shadow-only results.
Both arms returned a complete repeat prompt for each correction.

The wider replay ran all ten cases in both arms. In the repeat of the
two Friday cases, the holds advanced the last original signal by 108
and 29 ms. Across the four paired corrections, held audio ended at
466–536 ms from fixture onset. The receiver still rendered the original
for 94–121 ms after the host stopped submitting it. The host's local
queue estimate at the hold ranged from 6 to 17 ms. The quiet request
used the normal repeat path. All seven controls kept the full original
reply and the candidate caused no holds on them.

In a separate two-acknowledgment control, the harness injected one
false cue. Submission resumed 509 ms after the hold began and 510 ms
in the verification repeat. The
receiver got all 50,472 original samples in order, with matching
hashes between arms and no clear or extra caller turn. The measured
render span increased by 480 ms in that paired replay.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
$probe = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json')
& $python ops/probe_phone_warm_hold.py @probe --case friday-correction-with-aside --case friday-correction-with-equal-overlap --output .vance/NEW-phone-warm-hold-focus.jsonl
& $python ops/probe_phone_warm_hold.py @probe --case two-acknowledgments --inject --output .vance/NEW-phone-warm-hold-injected.jsonl
& $python ops/probe_phone_warm_hold.py @probe --output .vance/NEW-phone-warm-hold-all.jsonl
& $python -m unittest -q test_pilot_voice_interruption test_pilot_phone_echo test_pilot_render_grade test_pilot_voice_timing test_pilot_recognition_worker test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_clears_playback_and_keeps_exact_calendar_approval test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_after_backchannel_keeps_exact_calendar_approval
```

All 77 related packaged checks passed, including the two signed tests
for exact Calendar approval after a correction. Ruff, formatting,
targeted typing, compilation and dependency checks passed. The raw
timings and hashes are in `.vance/phone-warm-hold-*.jsonl`.

The measurements cover local digital render and signed loopback media.
The 300 ms sustained stop target, natural-speaker comfort and real
handset verification remain open. The owner runtime stayed disabled
and spending was $0.

## Compare 20 and 40 ms outgoing phone packets

The same Windows receiver compared the shipped 40 ms `playAudio`
packets with 20 ms packets. Both used the same 120 ms receiver buffer,
Vosk configuration, recognition rules and synthetic inputs. Five cases
ran on each packet size and repeated with inbound jitter and reversed
packet-size order. The size change applies only in the comparison.

| Measure | 40 ms packets | 20 ms packets |
| --- | ---: | ---: |
| Caller onset to last original signal, median / p95 (6 each) | 381 / 902 ms | 378 / 898 ms |
| Caller onset to clear receipt, median / p95 (6 each) | 630 / 843 ms | 629 / 842 ms |
| Jittered Friday correction, clear to last original signal | 59 ms | 56 ms |
| Continuation after a backchannel, onset to last signal (2 each) | 183–195 ms | 200–245 ms |
| Uninterrupted backchannel and noise reply, digital render span (4 each) | 5,440–5,480 ms | 5,530–5,580 ms |

All ten paired input, original reply and replacement hashes matched.
Both packet sizes passed all six intentional interruptions and all four
controls. Each original reply in an uninterrupted control reached the
receiver in full. Its measured render span grew by 60–110 ms in the
paired 20 ms runs. In the ordinary Friday correction without jitter,
both renders ended in a gap before the clear. In the jittered repeat,
both reached the next audible part of the reply. The roughly 3 ms median
gain across interruptions leaves the 300 ms sustained-stop target open.
The shipping outgoing packet size remains 40 ms.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python ops/probe_phone_render_stop.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --compare-play-packets --repeats 2 --output .vance/NEW-phone-render-play-packet-ab.json
& $python -m unittest -q test_pilot_render_grade test_pilot_phone_echo test_pilot_voice_timing test_pilot_voice_interruption
```

The report is `.vance/phone-render-play-packet-ab.json`, SHA-256
`111943f71d6b2628355a6bf88cb71dc9be27508f9358588e26fe42cb11d826ed`.
All 61 related packaged tests passed. The comparison used digital Windows
render and a local authenticated socket. An earlier intent decision needs
matched controls with returned echo and backchannels, plus handset evidence
when carrier access permits. Owner runtime disabled, $0.

## Measure output from the signed local phone receiver

`ops/probe_phone_render_stop.py` feeds signed local Bandwidth media through
the existing synthetic caller, Vosk recognizer and Windows speech synth.
It decodes the exact received 8 kHz μ-law into stereo Windows PCM, with
the original reply audible in the left channel and any reply after a
clear audible in the right. Each reply starts with 120 ms of prebuffer.
The receiver handles `clear` using `waveOutReset`, then resumes only on
new packets. Windows process-scoped loopback records render timestamps
and per-channel levels. No caller microphone or raw output is recorded.
[Windows queue reset](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-waveoutreset) ·
[Windows render clock](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-getbuffer).

The driver compares the first active caller frame, clear receipt and
native reset on the same QPC clock used by the capture timestamps. The
stop estimate is the end of the last original-channel packet above 8 RMS
on signed 16-bit PCM. A preceding speech gap and the end of the original
signal can precede the clear. The estimated time therefore describes
the captured signal. The clear and the count of pending buffers have
separate fields. The replay separately checks the exact received reply
bytes and the number of saved user turns. Missing output, wrong-side
signal or capture errors fail the appropriate check.

Before any call replay the receiver queues a 600 ms synthetic tone. In
one run it drains the queue. In the other run it clears after 240 ms
and queues a right-channel tone. The comparison requires a measurable
tail in the first arm and a short original tail followed by the
replacement in the second arm. This verifies the system can detect a
queue flush before using the setup to grade a call.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python ops/probe_phone_render_stop.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --repeats 3 --output .vance/NEW-phone-render-stop.json
& $python -m unittest -q test_pilot_bandwidth_voice test_pilot_voice_interruption test_pilot_voice_timing test_pilot_voice_service test_pilot_bandwidth_integration
$case = 'test_pilot_bandwidth_voice.BandwidthVoiceTests.test_stream_transport_close_fences_text_handoff_before_outbox_commit'
& $python -m unittest -q (@($case) * 12)
& $python -m unittest -q -k stream_transport_close -k before_submission -k during_synthesis -k backchannel -k streamed_correction -k streamed_calendar test_pilot_bandwidth_voice.BandwidthVoiceTests
```

The drain calibration showed 389 ms of remaining signal after the
measurement point. The matched reset calibration cut that to 49 ms
and rendered the replacement on the other channel. Ten buffers were
pending at the reset. Capture reported no timestamp errors or gaps.

| Caller input | Replays | To last original signal, median / p95 | To clear receipt, median / p95 |
| --- | ---: | ---: | ---: |
| Friday correction during playback | 3 | 879 / 894 ms | 824 / 836 ms |
| Quiet request during playback | 3 | 371 / 395 ms | 623 / 645 ms |
| Friday correction after a backchannel | 3 | 193 / 223 ms | 615 / 618 ms |
| All intentional interruptions | 9 | 371 / 894 ms | 623 / 836 ms |

The ordinary Friday correction produced another 56–60 ms of original
digital output after the receiver got the clear. Recognition used 800 ms
of source audio in all three ordinary corrections. The host took another
0–16 ms from result readiness to sending the clear. With the quiet request
and the continuation after a backchannel, the last measured original
signal preceded the clear. All nine interruptions received the exact
replacement bytes and rendered replacement signal. All six backchannel
and continuous-noise controls received the full original reply, with
zero replacement signal or clears. One repeat of each case used jitter.
The p95 uses nearest rank. With three observations per input it is the
largest observation.

The raw metrics are in `.vance/phone-render-stop-repeats.json`. The
uncalibrated first run and final-code five-case smoke are preserved as
`.vance/phone-render-stop-first.json` and
`.vance/phone-render-stop-final-smoke.json`. In those two runs the
receiver rendered a shorter prefix of the same ordinary reply. Its
original channel went quiet at 475 and 473 ms, while the clear still
took 813 and 804 ms. The receiver got 15,040 original μ-law samples in
both shorter runs and 15,360–15,680 in the three longer ones. The extra
40–80 ms of received media crosses a gap in the original waveform.

The broad packaged run passed 477 of 478 tests. One socket-close fixture
hit a Windows file-in-use error while deleting its temporary SQLite journal.
The fixture now waits for the interrupted reasoning future as well as the
socket. It confirmed the interrupted outcome and empty text outbox in 12
repetitions. All 30 related packaged tests passed after the fixture fix,
and all 160 packaged runtime files matched source. Ruff, formatting,
targeted typing, compilation and dependency checks passed.

The replay uses a local Windows queue with fixed prebuffer, stereo labels
and synthetic media. Actual carrier buffering, speaker or handset output,
acoustic echo and listener comfort still need their own measurements. The
next timing increment should reduce time to confirmation without losing the
backchannel and noise controls. The owner runtime stayed disabled and
the test cost $0.

## Digital render from browser synthesis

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
