# Speech stage accounting — partial Batch B evidence

## Measure the opening before trimming phone reply padding

The signed loopback probe compares the current Windows SAPI reply with
three lab-only alternatives that keep at most 20, 40 or 60 ms of leading
digital silence. Both μ-law encodings of zero count as silence. The
fixture crosses David and Zira in the caller and reply roles and rotates
the order of the four arms. The caller bytes and unmodified reply hashes
match within each comparison. The received reply matches the synthesized
bytes after removing the designated zero prefix. Every run retains the
existing 40 ms trailing trim, the saved 720 ms endpoint and the same
clock answer. Each local call admits one exact question and dispatches
zero operations.

The independent decoder checks the complete two-word opening before
reporting its aligned packet times. The new `opening_start_packet_ms`
is arrival of the packet containing the decoder-estimated start of the
first word. `first_word_packet_ms` measures arrival up to that word's
end. An estimated start on a packet boundary belongs to the next packet.
These are digital loopback measurements. Real acoustic and handset
timing need direct playback and listening evidence.

The current padding verified all eight replayed openings. Across the two
rounds, the 20, 40 and 60 ms arms verified six, four and six of eight
openings, respectively. Every mismatch was on the Zira reply. The edits
removed 5.5–60 ms of digital silence when they removed anything. Identical
shortened Zira samples sometimes passed and sometimes failed the decoder
check. The original leading padding stays in the streaming service.

The final round gave these results for the current audio. Times are
relative to the estimated end of the caller's synthetic speech. The p95
uses nearest rank and is the sample maximum here.

| Received marker | Median | p95 | Calls |
| --- | ---: | ---: | ---: |
| First audio packet, including silence | 797 ms | 823 ms | 4 |
| Packet at the decoded opening's start | 899 ms | 933 ms | 4 |
| Packet completing the first word | 1,102 ms | 1,151 ms | 4 |

One separate tool-assisted replay cleared the original Thursday review,
required fresh exact approval for Friday, made one verified fixture
Calendar write, and issued matching fixture text. The local receiver
verified the replacement review, progress update, clock answer and saved
status openings. During the tool wait the clock answer's opening began
at 881 ms and its first complete word arrived at 1,100 ms. The interrupted
original review did not contain enough audio to verify its opening.

All 106 focused tests passed on the existing runtime wheel. Lint,
formatting, targeted typing, compilation and dependency checks passed.
The comparison and its earlier repeat are saved under `.vance`; the
owner service stayed disabled and spending was $0. The next latency
measurement can reuse the same three markers on a mic and playback
loop to separate spoken onset from first intelligible audio.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/google-oauth-rejection-verified/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u ops/probe_phone_reply_padding.py --model .vance/assets/vosk-model-small-en-us-0.15 --output .vance/NEW-phone-reply-padding.jsonl
& $python -u ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
& $python -m unittest -q test_pilot_render_grade test_pilot_windows_phone_synth test_pilot_recognition_worker test_pilot_voice_endpoint test_pilot_phone_echo test_pilot_voice_interruption
```

## Measure complete opening words in a matched local call

`ops/benchmark_phone_devices.py` gives the same signed Calendar call and
the same synthetic 8 kHz μ-law input to CPU and Intel Vulkan in CPU,
Vulkan, Vulkan, CPU order. Each launch restores its device's validated
startup snapshot and primes the voice catalog. The replay uses Vosk and
Windows SAPI with production trailing-padding trim. It interrupts the
Thursday review, applies the Friday correction, waits for exact approval,
asks a clock question during a held verification read, and receives the
matching fixture text. The driver checks one verified Calendar write and
two clear submissions per call.

The grade uses a separate decoder on the audio packets received by the
local client. An exact opening phrase must match before the driver reports
the arrival time of the packet containing the end of the first word. The
caller signal end is estimated from the input waveform. The progress cue
uses the fixture verification start. The interrupted original review keeps
its own opening result. A clear can arrive before the opening is complete.
These measurements cover digital receive timing. A physical listener and
the live carrier still need direct verification.

| Received complete first word | CPU median / p95 | Vulkan median / p95 | Samples per device |
| --- | ---: | ---: | ---: |
| Corrected Calendar review | 1,210 / 1,233 ms | 1,210 / 1,218 ms | 2 |
| Progress after verification started | 2,547 / 2,578 ms | 2,625 / 2,703 ms | 2 |
| Clock question during verification | 1,085 / 1,100 ms | 1,132 / 1,132 ms | 2 |
| Saved verified status | 9,855 / 10,082 ms | 8,870 / 8,878 ms | 2 |

All four calls booked the exact Friday event from 3 to 4 p.m. Central and
issued the same matching fixture text. Both hardware paths used two model
calls per replay. The interrupted original reviews produced first packets
at 14.67–16.46 s on CPU and 12.80–12.99 s on Vulkan. Their short received
prefixes did not pass the complete opening grade. Draft model time took
13.85–15.56 s on CPU and 11.99–12.13 s on Vulkan. Saved-status model time
took 8.34–8.67 s and 7.49–7.52 s, respectively. Endpoint waits ranged
from 700 to 736 ms. Synthesis took 11–91 ms and the first local transport
submission took 0.23–1.18 ms. Reading the saved receipt took 1.39–1.94 ms.
The fixture deliberately held verification for 8.13–8.33 s.

Estimated caller onset to clear submission was 826 / 833 ms on CPU and
820 / 828 ms on Vulkan, median / p95 with four observations per device.
Clear submission followed recognition by 0–16 ms. The clock word and
the interruption samples still exceed the initial lab targets. The next
timing check is whether an earlier reversible playback pause can preserve
speech through echo and ordinary acknowledgments.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/post-review-model-context/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u ops/benchmark_phone_devices.py .vance/NEW-phone-device-words --cpu-seed .vance/current-owner-recipe-cache --vulkan-seed .vance/post-approval-vulkan-seed --vosk .vance/assets/vosk-model-small-en-us-0.15
& $python -m unittest -q test_pilot_windows_phone_synth test_pilot_recognition_worker test_pilot_voice_endpoint test_pilot_voice_evaluation test_pilot_phone_echo test_pilot_voice_interruption test_pilot_voice_service
& $python -m unittest -q -k streamed_calendar -k streamed_correction -k streamed_listen -k streamed_status test_pilot_bandwidth_voice.BandwidthVoiceTests
```

Use the validated seeds from the [matched text comparison](local-model-device.md#compare-the-same-conversation-after-an-approved-email).
The raw stage report and four closed-listener records are under
`.vance/phone-devices-first-words`. The p95 uses nearest rank and equals the
sample maximum in this replay. All 184 related packaged tests passed,
including 17 signed voice cases. The driver passed lint, typing, format,
compilation and dependency checks. Protected owner files and the journal
matched their hashes. Owner runtime disabled, $0.

## Release phone speech when decoding catches up

The streamed phone host now rechecks the endpoint when recognition reaches
the samples already received. The turn can finish during a gap between
packets if those samples contain enough quiet. The gap contributes no
silence of its own. Capture freshness, the configured silence interval,
the transcript settling checks and the existing call and context checks
still apply. The host submits the residual audio to the original decoder
before requesting one final transcript.

On `9b89ff9`, the signed loopback got no reply when the last quiet packet
queued a late decode and no additional packets arrived. The updated host
replied once. A second test inserted a gap after only 600 ms of received
silence. When the caller continued, the session kept the complete question
in one turn. A separate aligned test held the last decode until its audio
was stale. The exploratory catch-up build played a reply, and the final
build stayed quiet with no admitted turn.

The native replays use Vosk and two installed Windows voices on identical
PCMU inputs. The test briefly holds a real decoder feed, sends the full
quiet interval, then withholds further packets for 240 or 360 ms. All
four final replies started before those packets resumed, and all four
prior replies waited for more input. Both groups retained one exact clock
question per call and independently verified the same reply opening.

| Measurement | Prior median / p95 | Updated median / p95 |
| --- | ---: | ---: |
| Estimated input end to first received audio packet | 1,172 / 1,254 ms | 903 / 926 ms |
| Estimated input end to packet carrying the first verified word | 1,505 / 1,598 ms | 1,216 / 1,238 ms |
| Held decoder released to first received audio packet | 406 / 500 ms | 141 / 157 ms |

Each cell uses four observations with nearest-rank p95. The first
word still arrived after one second here. The local digital receiver
does not measure physical playback or carrier latency.

The baseline and final Calendar runs used matching input hashes. Both made
two playback clears, retired the Thursday draft, and booked exactly one
Friday event after fresh exact approval. The saved receipt and fixture
follow-up text agree on December 4 from 3 to 4 p.m. Central. The separate
receiver recognized the replacement review, progress, clock answer and
verified status. Both interrupted original reviews missed the opening
grade. The initial timing driver also held the wrong decoder feed during
warmup. The corrected driver starts counting feeds after preparation.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-endpoint-fresh-catchup
$prior = (Get-Item .vance/wheels/greeting-preserved-prefix/*.whl).FullName
$wheel = (Get-Item .vance/wheels/phone-endpoint-fresh-catchup/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -u .vance/probe-phone-endpoint-catchup.py --output .vance/NEW-phone-gaps-prior.jsonl
& $python -u .vance/probe-phone-silence-padding.py trimmed .vance/NEW-phone-endpoint-work-prior.json --work
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-phone-endpoint-catchup.py --expect-early --output .vance/NEW-phone-gaps-final.jsonl
& $python -u .vance/probe-phone-silence-padding.py trimmed .vance/NEW-phone-endpoint-work-final.json --work
& $python -m unittest -q test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -m unittest -q test_pilot_windows_phone_synth test_pilot_voice_service test_pilot_recognition_worker test_pilot_voice_endpoint test_pilot_phone_echo test_pilot_voice_interruption test_pilot_local_voice test_pilot_voice_analysis test_pilot_voice_capture test_pilot_voice_worker_storage test_pilot_voice_contention
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_google_review test_pilot_context_handoff test_pilot_revisions test_pilot_privacy
```

All 848 targeted packaged tests passed, including all 192 tests in
the signed phone class. The three endpoint tests passed in three
repeated runs. Ruff, formatting, targeted mypy, compilation and
dependency checks passed. All 160 runtime paths matched source.
Private report hashes are in `.vance/phone-endpoint-catchup-evidence-index.json`.
Owner runtime disabled, $0.

## Trim silence after a Windows-rendered phone reply

The mounted Bandwidth voice service now trims trailing digital silence from
the Windows SAPI render before it starts sending the reply. It recognizes
both G.711 μ-law zero encodings and retains up to 40 ms of that padding.
The leading audio, all nonzero samples and interior pauses are preserved.
Short endings and all-silent renders are returned unchanged. Raw rendering
remains available to local harnesses. Existing cancellation and review checks
still govern each turn and external action.

The exploratory edit shortened both edges. A matched Zira clock replay
then lost the word “it's” in the offline decoder, and a separate decode
of the same render reproduced the lost word. Keeping the original
leading audio recovered the verified opening in all final phone replays.
The 18-render comparison used two installed voices, three speeds and
three phrases. The production shape retained an identical prefix through
the last nonzero sample in every render. It removed 499–872.5 ms of
trailing silence.

Four signed, paced synthetic clock replays per wheel used the same input
bytes. The previous wheel ran on both sides of the two updated groups.
P95 uses nearest rank. The receiver's first-word time is the arrival of
the packet with the independently recognized word's end. Physical playback
requires a separate measurement.

| Measurement | Previous median / p95 | Updated median / p95 |
| --- | ---: | ---: |
| Submitted reply audio | 3,234 / 3,254 ms | 2,569 / 2,604 ms |
| First-to-last packet submission span | 3,328 / 3,422 ms | 2,680 / 2,703 ms |
| Estimated caller speech end to first verified word packet | 1,079 / 1,104 ms | 1,071 / 1,131 ms |

The gain is at the end of the reply. The first word remained above the
one-second target in this sample. Carrier and listener verification remain
open. The owner runtime stayed disabled and spending was $0.

One paired Calendar rehearsal per build used identical input bytes. Both
made two playback clears, prepared the Friday replacement, and made one
verified fixture booking after exact approval. Both sent the same fixture
follow-up. The receiver matched the replacement, progress, side answer
and verified status openings in each build. The interrupted original draft
missed the opening grade in both. A separate native mount check used the
PIN, received synthesized clock packets and closed its loopback listeners
cleanly.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-silence-tail
$prior = (Get-Item .vance/wheels/bandwidth-receipt-selection-final/*.whl).FullName
$wheel = (Get-Item .vance/wheels/phone-silence-tail/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
foreach ($run in @('previous-a','trimmed-a','trimmed-b','previous-b')) {
    $arm = ($run -split '-')[0]
    $build = if ($arm -eq 'previous') { $prior } else { $wheel }
    $env:PYTHONPATH = "$build;prototype/tests;ops"
    & $python -u .vance/probe-phone-silence-padding.py $arm ".vance/NEW-phone-silence-$run.json"
}
foreach ($arm in @('previous','trimmed')) {
    $build = if ($arm -eq 'previous') { $prior } else { $wheel }
    $env:PYTHONPATH = "$build;prototype/tests;ops"
    & $python -u .vance/probe-phone-silence-padding.py $arm ".vance/NEW-phone-silence-work-$arm.json" --work
}
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_windows_phone_synth test_pilot_voice_service test_pilot_local_voice test_pilot_voice_endpoint test_pilot_recognition_worker test_pilot_voice_analysis test_pilot_phone_echo test_pilot_voice_interruption test_pilot_voice_capture test_pilot_voice_worker_storage
& $python -m unittest -q -k mounted -k mount_validates -k synthesis -k streamed_calendar -k streamed_correction -k handoff -k streamed_listen test_pilot_bandwidth_voice
```

The final wheel passed 295 tests. The four focused checks passed in three
additional packaged runs. Ruff, targeted typing, compilation and dependency
checks passed, and all 160 runtime files matched source. Evidence is indexed
in `.vance/phone-silence-tail-evidence.json`.

## Keep Windows synthesis ready after interrupting an unfinished reply

VANCE can cancel an active Windows speech render and keep the worker for
the next reply. The worker cancels the current prompt and waits for that
prompt's completion before clearing its output. The host allows 150 ms
for the private pipe to settle after it requests cancellation. A matching
acknowledgment or a complete, validated audio response settles the request.
The cancelled reply yields no audio. If the request has yet to reach the
pipe, the response is invalid, or the deadline expires, the host retires
the worker so the next reply starts fresh. [Windows prompt cancellation](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer.speakasynccancel?view=netframework-4.8.1) · [Prompt completion event](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer.speakcompleted?view=netframework-4.8.1).

The portable regression covers a matching acknowledgment, valid audio that
crosses cancellation, an unrelated acknowledgment and a worker that ignores
the cancellation. The previous wheel restarted on the first two cases.

The paired replay interrupted a long synthetic render on the actual Windows
worker before response audio was ready. It then sent the same clock question
through Vosk and the authenticated local phone socket with fixed, varied
and jittered packet layouts. The previous build restarted the process in
all six samples. The updated build acknowledged cancellation and reused the
same process in all six. All 12 replacements rendered the same μ-law bytes
and a separate Vosk pass recovered the exact spoken clock reading.

| Measured stage | Samples per build | Previous median / p95 | Updated median / p95 |
| --- | ---: | ---: | ---: |
| Cancellation to synthesis returning control | 6 | 25.65 / 29.30 ms | 26.83 / 41.98 ms |
| Ordinary warm synthesis | 18 | 6.23 / 8.24 ms | 17.30 / 20.60 ms |
| Replacement reply synthesis | 6 | 358.79 / 407.05 ms | 18.49 / 21.46 ms |
| Estimated speech end to first replacement packet | 6 | 1,151.63 / 1,188.13 ms | 794.12 / 813.13 ms |

The previous build ran before and after the two updated groups. P95 uses
nearest rank. Completion polling adds about 11 ms to ordinary warm
synthesis on this host. The local replacement starts about 358 ms sooner
at the median. These timings measure the digital path at the local socket.
Physical playback and carrier interruption timing still need a live call.

The packaged suites passed 287 tests. All five process tests passed three
additional packaged runs. Ruff, targeted typing, compilation and dependency
checks passed. All 160 packaged runtime files matched source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-synth-inflight
$previous = (Get-Item .vance/wheels/phone-synth-drained/*.whl).FullName
$current = (Get-Item .vance/wheels/phone-synth-inflight/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
foreach ($condition in @('baseline-a','current-a','current-b','baseline-b')) {
    $arm = ($condition -split '-')[0]
    $wheel = if ($arm -eq 'baseline') { $previous } else { $current }
    $env:PYTHONPATH = "$wheel;$parser;.;prototype/tests;ops"
    & $python -u .vance/probe-phone-synth-inflight.py $arm "FRESH-$condition"
}
$env:PYTHONPATH = "$current;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_windows_phone_synth test_pilot_voice_service test_pilot_local_voice test_pilot_voice_endpoint test_pilot_recognition_worker test_pilot_voice_analysis test_pilot_phone_echo test_pilot_voice_interruption test_pilot_voice_capture test_pilot_voice_worker_storage
& $python -m unittest -q -k synthesis -k streamed_calendar_result -k mounted_keypad -k handoff -k streamed_listen test_pilot_bandwidth_voice
```

The private evidence index is `.vance/phone-synth-inflight-evidence.json`.
The owner service stayed disabled and spending was $0.

## Keep speech synthesis ready after discarding a completed reply

At this earlier checkpoint, Windows synthesis dropped a cancelled reply. If the worker had
already returned one complete, validated response on its private pipe,
the next request could reuse that worker. Cancelling while the exchange
was still running, timing out or receiving an invalid frame retired the
process. The result had to match the current request before any audio
could be returned.

The packaged regression on `da59a85` confirmed that cancelling at
response validation closed the already drained worker. The updated
fixture discards that response and reads the next request's exact new
frame from the same worker.

The paired Windows replay injects cancellation while decoding a
completed synthetic synthesis response. It then sends the same clock
question through Vosk and the authenticated local phone socket with
fixed, varied and jittered packet layouts. The same installed Windows
voice renders the clock reply. The time origin is the host's estimated
speech end. These are local digital-path observations.

| Measured stage | Previous build median / p95 | Updated build median / p95 |
| --- | ---: | ---: |
| Replacement reply synthesis | 370.59 / 433.88 ms | 6.91 / 7.43 ms |
| Estimated speech end to first submitted audio packet | 1,151.13 / 1,235.13 ms | 792.13 / 829.13 ms |

Each build contributed six trials. The runs bracketed the two updated
groups with a previous-build group on each side. The p95 uses nearest
rank. All 12 replies had the same synthesized bytes and a separate
Vosk pass recovered the exact clock reading. The local socket verified
the submitted opening packets. These values do not measure physical
handset playback or model inference.

The packaged suites passed 286 tests. The four synthesis process tests
passed three additional runs. Ruff, targeted typing, compilation and
dependencies passed. All 160 packaged runtime files matched source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-synth-drained
$previous = (Get-Item .vance/wheels/home-reentered-draft/*.whl).FullName
$current = (Get-Item .vance/wheels/phone-synth-drained/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
foreach ($condition in @('baseline-a','current-a','current-b','baseline-b')) {
    $arm = ($condition -split '-')[0]
    $wheel = if ($arm -eq 'baseline') { $previous } else { $current }
    $env:PYTHONPATH = "$wheel;$parser;.;prototype/tests;ops"
    & $python -u .vance/probe-phone-synth-drained.py $arm "FRESH-$condition"
}
$env:PYTHONPATH = "$current;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_windows_phone_synth test_pilot_voice_service test_pilot_local_voice test_pilot_voice_endpoint test_pilot_recognition_worker test_pilot_voice_analysis test_pilot_phone_echo test_pilot_voice_interruption test_pilot_voice_capture test_pilot_voice_worker_storage
& $python -m unittest -q -k synthesis -k streamed_calendar_result -k mounted_keypad -k handoff -k streamed_listen test_pilot_bandwidth_voice
```

The evidence index is `.vance/phone-synth-drained-evidence.json`.
Owner runtime disabled and spending was $0.

## Test a short volume reduction during overlap

The signed loopback now compares a shadow activity trigger with a short
change in outgoing volume. The two arms use the same 8 kHz caller recording
and the same Windows voice. Three consecutive 32 ms windows at or above
0.65 on the post-filter input can reduce the next six 40 ms reply packets.
Their gains are 0.65, 0.35, 0.25, 0.25, 0.35 and 0.65. The original sample
count and order are preserved. The echo filter sees the bytes actually
submitted, and the loopback client checks those bytes against the shaped
render. The ordinary recognizer still owns interruption and admission.

One run uses a fixed 640 ms shifted echo prefix. The other returns the
wire reply continuously so the change in outgoing volume affects the
audio mixed back into the call. The fixed arms match the entire presented
input. In the continuous arms the caller recording is fixed while returned
playback depends on local packet timing. These are local PCMU measurements.

| Echo return | Arm | First lower-volume packet, median / p95 | Clear submission, median / p95 | Exact caller turns | Controls with lowered volume |
| --- | --- | ---: | ---: | ---: | ---: |
| Fixed shifted prefix | Shadow | — | 740 / 861 ms, n=2 | 1/2 | 0/3 |
| Fixed shifted prefix | Lower volume | 154 / 157 ms, n=2 | 724 / 844 ms, n=2 | 1/2 | 3/3 |
| Continuous | Shadow | — | 740 / 876 ms, n=4 | 4/4 | 0/3 |
| Continuous | Lower volume | 130 / 166 ms, n=4 | 740 / 860 ms, n=4 | 4/4 | 2/3 |

The time origin is the host's estimated caller onset. The p95 uses nearest
rank. The first continuous run was on the exact wheel and the repeated
quiet and correction cases were on source in the reverse arm order.
Both fixed-prefix quiet cases asked for a repeat. Both continuous arms
recognized the same exact requests. All 12 control calls received their
complete reply with zero clears and no extra owner turns. Outgoing volume
changed on five of six controls in the intervention arm, including two
backchannels, two returned-speech controls and one noise control. The
continuous replay showed no median benefit for clear submission. The
arm remains lab-only. A better early cue needs to distinguish caller
speech from an acknowledgment and returned audio before it can change
normal playback. The roughly 300 ms clear target, physical handset timing
and listener ratings remain open. No real message or call was placed and
spending was $0.

The focused wheel run collected 130 tests, with 128 passing and two
skipped. All 158 packaged runtime files matched source. The waveform
hashes, per-call reports and test log are indexed in
`.vance/phone-volume-evidence-index.json`.

```powershell
$wheel = (Get-Item .vance/wheels/retired-carrier-sessions/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
$probe = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--waveforms','.vance/interruption-baseline-waveforms.json','--activity-model','.vance/assets/silero-vad-066409f/silero_vad.onnx')
foreach ($condition in @('shadow','attenuate')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_playback_pause.py @probe --condition $condition --output ".vance/NEW-volume-fixed-$condition.jsonl"
}
foreach ($condition in @('attenuate','shadow')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_playback_pause.py @probe --return-echo --condition $condition --output ".vance/NEW-volume-dynamic-$condition.jsonl"
}
./.venv/Scripts/python.exe -m unittest -q test_pilot_phone_echo test_pilot_voice_interruption test_pilot_recognition_worker test_pilot_voice_service test_pilot_voice_analysis
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$probe[1] = 'source'
foreach ($condition in @('shadow','attenuate')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_playback_pause.py @probe --return-echo --case quiet --case correction --condition $condition --output ".vance/NEW-volume-repeat-$condition.jsonl"
}
```

## Measure the quiet gap from the final phone packet

The packaged Calendar fixture had occasionally issued a third playback
clear. Delaying the second clock-reply chunk by 240 ms reproduced it on
the prior implementation. The synthetic caller began waiting after just
one of the two chunks. In that replay, the status question began with
184 ms left in the modeled echo window. The host had already submitted
the short clock reply and had no unsent reply samples by the clear.

The fixture now waits for the complete clock reply on the socket before
its quiet gap. It still injects the late second chunk in the correction
case. A separate case speaks about 100 ms after the final packet, inside
the echo window. It keeps the legitimate third clear and the normal
400 ms gap produces two clears. Both cases require exact approval and
verify one Friday Calendar write and its matching text. The phone host
keeps its existing interruption behavior.

Every submitted caller clear includes the signed offset from estimated
playback end to caller onset and the count of unsent 8 kHz reply samples.
A positive offset puts the estimated end before onset. These are local
pacing measurements. The report does not retain words or audio in these
fields, and the results cannot establish when a handset played or
stopped audio.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-clear-late-clock
$wheel = (Get-Item .vance/wheels/phone-clear-late-clock/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k streamed_correction_clears_playback test_pilot_bandwidth_voice
& $python -m unittest -v -k status_question_during_echo_tail test_pilot_bandwidth_voice
```

The packaged replay ran each scenario three times. These timings cover
estimated caller onset to clear submission inside the local socket fixture.

| Scenario | Clear events | Median | p95 |
| --- | ---: | ---: | ---: |
| Delayed clock reply, then status after the quiet gap | 6 | 101.5 ms | 203 ms |
| Status within the clock reply's echo window | 9 | 94 ms | 156 ms |

The packaged suites collected 271 cases, with 269 passing and two
skipped. The five focused source cases passed and all 158 runtime files
matched the wheel. Owner runtime disabled and spending was $0. The
local index `.vance/phone-clear-late-clock-evidence-index.json` includes
the earlier failure, the reproduced timing and the final results.

## Clear the phone buffer once per audio submission

The Bandwidth host now retires the old playback generation on every
interrupt. It sends a carrier clear when audio has been submitted since
the last clear. A second cancellation before any new submission still
retires late audio without sending a second packet. Audio submitted
after a clear can be cleared normally. This decision uses the socket's
submission history. The local pacing clock is only an estimate of what
could be buffered. [Bandwidth stream controls](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/startStream/).

The host counts successful clear submissions and records their reasons
in the same report. Caller interruptions, context or capture policy
changes, recognition recovery, and withdrawn status or progress
playback stay distinguishable. The report retains no transcript or raw
audio for this accounting.

The preceding packaged Calendar run once saw a third clear. Ten
isolated traced repeats of that build showed two actual caller clears
per run. The earlier third packet's cause remains unconfirmed. The
authenticated socket regression reproduced a separate wire defect in
the old build. Cancel before playback and cancel immediately after a
real clear both produced empty-buffer clears. The new socket sequence
rejects old-generation audio and sends exactly one clear for each
newly submitted audio segment.

Four normal traces on the new package also observed two caller clears.
When the fixture reduced the silence before its final status question
from 400 ms to 20 ms, two traces observed a third caller interruption
after new clock-reply audio. The focused short-gap regression checks
all three clear reasons, the fresh RCS approval and the single exact
Friday Calendar write. The normal-gap fixture still expects two clears.

The held-reply regression now marks the first reply and the replacement
with distinct audio. When the caller interrupts before the first
reply reaches the socket, only the replacement reaches the wire. A
backchannel still releases the held reply. Both cases send zero clears.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-clear-generation
$wheel = (Get-Item .vance/wheels/phone-clear-generation/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest test_pilot_bandwidth_voice test_pilot_phone_echo `
  test_pilot_voice_interruption test_pilot_recognition_worker `
  test_pilot_voice_service test_pilot_profiles
```

The exact wheel passed 248 checks with two skips across two 125-case
shards. The authenticated socket and short-gap Calendar cases each
passed three additional packaged runs. All 158 packaged runtime files
matched source. Commands, wheel hash, trace hashes and shard logs are
indexed locally in `.vance/phone-clear-evidence-index.json`.

These observations use local carrier fixtures. Physical playback and
stop time on the handset remain open. Owner runtime disabled and $0.

## Bind a short spoken time to the phone prompt that asked for it

The opt-in phone host scopes a time-specific prompt to one call, the
conversation context, and the message boundary at the disputed turn.
Its response window opens when the full prompt has been submitted.
A new owner message, a context change, an unfinished prompt or an
expired window fences the bare answer. A call that can still speak
asks for the request and time again.

Within the window, a complete bare clock needs agreement on the
hour, minute and explicit AM or PM. A missing or unavailable result
asks for the time again. On agreement, VANCE reads back the time and
asks what to do with it. That acknowledgment stays outside the
owner-message journal, reasoning and action review. A later full
request or explicit correction follows the normal review path.

The signed phone replay uses controlled decoders to create the
initial clock conflict. It then streams Windows-generated PCMU
answers to real Vosk and Whisper for the short-time capture. The
other work turns use the signed local voice path, synthetic
RCS callbacks and a Calendar HTTP fixture.

| Bare answer case | Observed result |
| --- | --- |
| David, 3:15 p.m. | Vosk and Whisper agreed. VANCE read back 3:15 p.m. and asked what to do with it. |
| Zira, 9:15 a.m. | Both decoders agreed. The pending request remained unchanged. |
| David, 3:15 without AM/PM | VANCE asked again for AM or PM. |
| David, 3:15 p.m. after a newer RCS request | VANCE asked which request and time. Both requests stayed pending. |
| David, 3:15 p.m. after expiry | VANCE asked which request and time. The original request stayed pending. |

All five signed loopback calls kept the bare answer out of the
owner-message journal and made zero model calls, proposals or
Calendar writes at that step. A subsequent explicit Friday
correction in the first call led to one fixture event after
delivered RCS review and fresh approval. The other four calls
produced zero writes. The prompt-scope regression separately
exercised a replaced prompt object, a message arriving during
capture, and missing or conflicting alternate results.

The 155 focused source regressions, the new prompt-scope test and
314 exact-wheel tests passed. Ruff, targeted typing, compilation
and dependency checks passed. All 158 packaged runtime files
matched source. Wheel SHA-256
`0d195e8ab5fd7416a42dd7a0288ed1e790e39b8669faa4af41660eb7f4281982`.
The owner task stayed disabled and spend was $0. Actual handset
and carrier-call acceptance remain open.

```powershell
$wheel = Get-Item .vance/wheels/scoped-clock-answers/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_clock_answers.py --source wheel --model .vance/vosk-acoustic-window/6 --whisper .vance/whisper-tiny-en-d026532 --output .vance/NEW-clock-answers.jsonl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade test_pilot_profiles
```

## Preserve a pending Calendar request through a spoken time question

An exact spoken time question can use the immediately preceding pending
Calendar request in the same account context. VANCE reads back the
saved title, day, full window and zone as requested details. The
question leaves the task pending and consumes no inference. When the
next owner turn is an explicit date-only correction, the existing
repair path can carry the exact time from the same request into fresh
review. An intervening topic, a stale request or a missing intake
boundary prevents that carry.

The opt-in recognition comparison also checks whether two decoders
heard different minutes or meridiems in the same short clock phrase.
VANCE asks for the time with AM or PM and holds both interpretations
out of history and reasoning. The owner must supply fresh words.
The saved request and review policy decide the payload.

Four signed PCMU work calls ran against the pinned local Qwen3-4B,
with controlled decoder outputs, real Windows synthesis and local
RCS/Calendar fixtures. Qwen answered the opening conversational
question in each call. The later work turns used the shared Calendar
and review code.

| Case before the fresh Friday correction | Phone result |
| --- | --- |
| Different opening, same clock | Asked for a rephrase and held the disputed words |
| Same opening, different clock notation | Read back the pending Thursday 3:15–4:15 p.m. Central window |
| Different minutes or different AM/PM | Asked for the time with AM or PM and held the disputed words |

Each test finished with a fresh owner utterance that corrected only
the day and one verified fixture event after delivered review and
approval. The exact review and matching receipt showed Friday,
December 4, 2026, 3:15–4:15 p.m. Central on the primary calendar.
At the question or disagreement step, all four traces had zero
model calls, proposals and provider writes. A separate source test
confirmed that an unrelated conversation leaves older pending work
untouched. Clock disagreement still requires the opt-in comparison
and a supported clock phrase. Bare time-only answers after a prompt
need their own scoped acoustic test.

`143` focused source tests and `313` exact-wheel tests passed.
Ruff, targeted typing, compilation and dependency checks passed.
All 158 wheel runtime files matched source. The synthetic Qwen
startup probe took 76.2 seconds and the listener was closed after
the test. Wheel SHA-256
`170a29ecec7cbcccd2f8c9b1337254bc275b69b6c26111256d91eb98459e2384`.
The owner runtime stayed disabled and spend was $0. Live carrier
and handset acceptance remain open.

```powershell
$wheel = Get-Item .vance/wheels/pending-clock-continuity/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_time_review.py --source wheel --require-clarification --include-format-control --include-clock-conflicts --output .vance/NEW-clock-continuity
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade test_pilot_profiles
```

## Clarify a garbled opening before using a spoken time

The opt-in phone comparison can align a bounded spoken quarter-hour
ending such as “three fifteen” with the other decoder's “315” or
“3:15”. Different short openings still require fresh words. Identical
openings across those formats continue through the existing speech
path. This comparison supplies no time, AM/PM, identity or approval
to the conversation or Calendar executor.

Both prior David-voice time-question cases were replayed through the
signed PCMU host with real Vosk and local Whisper. Under steady and
shifted echo, Vosk said “with the three fifteen” and Whisper said
“Was that 315?”. The updated host asked for a rephrase in both calls
and kept the garbled words out of the journal.

A separate signed phone and RCS fixture injects those same decoder
results and uses the pinned local Qwen3-4B, Windows synthesis and
the real Calendar connector against a local provider fixture. The
baseline wrote the garbled turn into history and asked Qwen to
interpret it. Qwen made no proposal. The subsequent date correction
also received “I left your calendar alone.” and no exact review
was produced.

The updated run gave a spoken rephrase prompt with zero model calls,
proposals or writes for the garbled turn. Fresh Friday words then
carried the pending 3:15–4:15 p.m. Central window into an exact
review for the primary Calendar. Delivered RCS review and fresh
approval preceded one verified fixture write and its matching text
receipt. Qwen answered the ordinary opening question in both runs.

The format-only control let “was that three fifteen” reach the model
when the alternate only changed the representation. It produced no
proposal or write. The reply did not resolve the time question, and
the following short Friday correction still produced no review.
Carrying a pending request across this intervening question remains
an independent work item.

An unprepared model call hit its deadline. Synthetic startup
inference took 87.2 and 101.8 seconds in the completed runs.
Once warmed, the model still took about 20 seconds on the ordinary
opening turn. The recognition guard added no model inference. Both
owned listeners were closed after the trials.

The 29 focused source tests and 271 packaged tests passed. The
158 packaged runtime files matched source. Ruff, targeted typing,
compilation and dependency checks passed. Wheel SHA-256
`8b15bbca4c74e8991d2bab94c2495580b30e47a66bd25decf6be3cde26e97f9f`.
The owner task remained disabled and spending was $0. The work,
review and delivery used local fixtures. Live carrier and handset
acceptance remain open.

```powershell
$old = Get-Item .vance/wheels/two-fresh-rephrase/vance_pilot-0.1.0-py3-none-any.whl
$new = Get-Item .vance/wheels/time-opening-review/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $old.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_time_review.py --source wheel --output .vance/NEW-time-baseline
$env:PYTHONPATH = $new.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_time_review.py --source wheel --require-clarification --include-format-control --output .vance/NEW-time-repair
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $new.FullName + ';prototype/tests;ops'
$models = @('--model','.vance/vosk-acoustic-window/6','--shadow-whisper','.vance/whisper-tiny-en-d026532')
foreach ($echo in @('shifted','steady')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel @models --compare-openings --held-out --case-name quiet-confirm-time --swap-voices --second-repeat-rephrased --echo $echo --output .vance/NEW-time-$echo.jsonl
}
```

## Ask for a rephrase after a second recognition disagreement

In the opt-in local phone host, an opening-word disagreement on
a fresh repeat now asks the caller to put the request another way.
Butler, Robotic and Friend each have their own wording for this
recognition prompt. A low-confidence repeat can still ask the caller
to speak a little louder. Both prompts require fresh words and use
the existing scope, permission and exact-review checks.

The replay can send two fresh recordings in one signed call, one
after each fully received repeat prompt. It hashes the prompt audio
the client received and the PCMU bytes it submitted. The trace ties
each recognition capture to the corresponding input sample window
and looks up the capture that wrote the exact event in the SQLite
journal. This keeps an earlier failed decode from being credited for
the later successful turn. Recorded fixture text is synthetic.

The shifted-echo studio case failed twice when it repeated the
same words, even with the second repeat at full level. With the
new prompt, the second recording asked “Is the studio available?”
and the host admitted those exact words once. The signed Calendar
fixture also exercised the rephrase prompt. The Thursday request
stayed out of review until fresh Friday words arrived. One verified
Friday Calendar write followed delivered RCS review and fresh
approval.

| Signed synthetic outcomes | Same words | Rephrased second repeat |
| --- | ---: | ---: |
| Calls | 20 | 20 |
| Exact admission | 12 | 13 |
| A second fresh response was submitted | 8 | 8 |
| Exact admission from that second response | 2 | 3 |
| Further repeat needed | 4 | 3 |
| Missed turn | 2 | 2 |
| Inexact admission | 2 | 2 |

The sample covers both Windows voices under steady and shifted echo.
All four “do not cancel” cases and all four Friday corrections were
exact in each condition. The Thursday booking remained unresolved in
the rephrased condition. In two rephrased time-question runs with the
same voice, Vosk admitted “with the three fifteen” and Whisper
returned “Was that 315?” The current opening comparison classified
this as other disagreement and let the primary result through.
The studio result demonstrates recovery in one case. A reliable
improvement across phrases or voices remains unproven.

Comparison wait was 187 ms median and 250 ms nearest-rank p95 in both
conditions, over 16 same-words and 17 rephrased checks. The 15 focused
source tests and the 270 packaged regression tests passed. The wheel's
158 runtime files matched source. Ruff, targeted typing, compilation
and dependency checks passed.

Wheel SHA-256 `4faa5d5a70dd0d4cf5dd25faa65d830d012eacb054a46f4bd4e17e51ed3f13ce`.
Owner runtime stayed disabled. All calls and connector actions here
used local fixtures. Spending was $0. Actual carrier playback and
handset receipt remain unverified.

```powershell
$old = Get-Item .vance/wheels/signed-opening-comparison/vance_pilot-0.1.0-py3-none-any.whl
$new = Get-Item .vance/wheels/two-fresh-rephrase/vance_pilot-0.1.0-py3-none-any.whl
$argsForProbe = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--shadow-whisper','.vance/whisper-tiny-en-d026532','--compare-openings','--held-out')
foreach ($echo in @('shifted','steady')) {
    $env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $old.FullName + ';prototype/tests;ops'
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py @argsForProbe --echo $echo --second-repeat-full --output .vance/NEW-same-$echo.jsonl
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py @argsForProbe --echo $echo --second-repeat-full --swap-voices --output .vance/NEW-same-swapped-$echo.jsonl
    $env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $new.FullName + ';prototype/tests;ops'
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py @argsForProbe --echo $echo --second-repeat-rephrased --output .vance/NEW-rephrased-$echo.jsonl
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py @argsForProbe --echo $echo --second-repeat-rephrased --swap-voices --output .vance/NEW-rephrased-swapped-$echo.jsonl
}
```

## Ask for fresh words when local decoders disagree about the opening

The signed loopback phone host can opt into a second local decoder
before admitting a final transcript after mixed playback or during a
fresh restatement. It checks the same post-filter PCM as the primary
decoder. It retains up to six seconds of audio in memory for the
check and uses one worker per call. Ordinary dry turns skip the check.

The opening rule can request a generic repeat. Alternate words stay
out of playback, history, reasoning and the action path. Agreement,
an empty result, a disagreement elsewhere or a 1.25-second timeout
leave the primary admission decision in force. New speech cancels
the check and supersedes the earlier capture. Admission still checks
the original capture context. The opt-in is limited to the local host
constructor and replay harness.

The matched quiet fixtures stopped both previously admitted opening
errors. With shifted echo, the studio question asked for a second
repeat. With steady echo, the garbled “please do not cancel” asked for
a repeat and the fresh capture admitted the exact request. The
full-level retry run still needed another studio repeat and admitted
one “a” / “the” difference in the booking phrase. The request's
opening and booking day were preserved in that case.

| Signed synthetic PCMU outcomes | Count |
| --- | ---: |
| Exact admission on the first capture | 2 |
| Exact admission after fresh speech | 7 |
| Further repeat needed | 6 |
| Missed turn | 1 |
| Inexact admission | 1 |
| Backchannel, echo or noise control preserved | 3 |

The host waited 172 ms median and 234 ms nearest-rank p95 for 12
completed comparison checks. Those measurements cover the worker
wait and polling on loopback. The explicit timeout fixture exercises
a blocked decoder separately.

The signed Calendar fixture kept the pending Thursday request out of
review while the decoders disagreed. Fresh exact Friday words led to
one bound RCS review. Fixture delivery and fresh approval preceded
one verified Friday 3–4 p.m. Central Calendar write and the matching
receipt. Separate signed fixtures exercised the full deadline and
late results after fresh speech. The timeout retained only accepted
primary words. The stale-result case recorded only the newer turn.

```powershell
$wheel = Get-Item .vance/wheels/signed-opening-comparison/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
$models = @('--model','.vance/vosk-acoustic-window/6','--shadow-whisper','.vance/whisper-tiny-en-d026532')
foreach ($echo in @('shifted','steady')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel @models --compare-openings --held-out --echo $echo --output .vance/NEW-opening-$echo.jsonl
}
./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel @models --compare-openings --held-out --echo shifted --repeat-level full --output .vance/NEW-opening-full.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel @models --compare-openings --waveforms .vance/interruption-baseline-waveforms.json --include-controls --echo shifted --output .vance/NEW-opening-controls.jsonl
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$suites = @('test_pilot_bandwidth_voice','test_pilot_calendar_plan','test_pilot_messages','test_pilot_voice_interruption','test_pilot_windows_phone_synth','test_pilot_render_grade','test_pilot_profiles')
./.venv/Scripts/python.exe -m unittest @suites
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest @suites
```

Source and the exact wheel each passed 270 tests. Ruff, formatting,
targeted typing, compilation and dependency checks passed. All 158
packaged runtime files matched the source checkout. Wheel SHA-256
`5df394164d0b4e674df77149be8523b79f8c28dd95070f71fb6c86c18035b8e2`.
The runs used synthetic phone audio, signed loopback transport and
local provider fixtures. The owner task stayed disabled. No provider
traffic or spending occurred. Actual handset and carrier-call
verification remain open.

## Compare leading words on the capture that entered history

The local Whisper comparison now records the first capture and the
fresh restatement separately. It replays the actual PCM submitted
to the Vosk worker after the signed synthetic call ends. The grade
uses the capture whose recorded Vosk words match the single user
turn in the phone journal. Controls and unresolved repeat requests
remain visible in their own grades.

The shadow check flags leading disagreement when the two decoders
share at least three words at the end and disagree in no more than
three words at the beginning of either transcript. The rule checks
ordinary words and preserves both decoders' wording in the lab
report. The live host retains the existing admission decisions.

The earlier first-capture-only grade skipped the shifted studio
case because the host had already asked for a repeat. The actual
restatement dropped “could.” The new comparison links that turn
to its own decoder input and finds the missing word. It also finds
the steady return's garbled “please do” in the first capture.

Across 15 held-out calls, six produced one exact admitted turn and
two produced an inexact turn. The shadow comparison flagged the
opening in both inexact turns. It flagged zero of the six exact
turns. There were six unresolved repeats and one missed turn. A
whole-utterance disagreement check would also flag two exact time
questions because Whisper rendered the spoken “three” as “3.”

Ten matched reference calls added four exact admissions and six
backchannel, echo and noise controls. The shadow comparison flagged
zero of the four exact admissions. All six controls finished the
original reply without a clear. Across the held-out and reference
captures, Whisper's local offline decode took 161 ms median and
234 ms nearest-rank p95 over 35 completed decodes.

A separate signed studio-question replay used the existing optional
tentative readback. It played one tentative response, took about
188 ms from the check start to the result, and admitted the exact
words after a fresh full-level recording. The two-decoder admission
comparison stays in the lab pending a trial of its timing and
behavior in an isolated phone host. Source and the exact wheel each
passed 77 focused checks, including the signed Calendar review and
restatement regressions. Ruff, formatting and compilation passed.
Owner runtime stayed disabled and spend was $0. Actual handset and
carrier-call verification remain open.

```powershell
$wheel = Get-Item .vance/wheels/quiet-phrase-retry/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
$models = @('--model','.vance/vosk-acoustic-window/6','--shadow-whisper','.vance/whisper-tiny-en-d026532')
foreach ($echo in @('shifted','steady','dry')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel @models --held-out --echo $echo --output .vance/NEW-agreement-held-$echo.jsonl
}
foreach ($echo in @('shifted','steady')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel @models --waveforms .vance/interruption-baseline-waveforms.json --include-controls --echo $echo --output .vance/NEW-agreement-control-$echo.jsonl
}
```

## Test fresh quiet phrases and guide an unclear repeat

The quiet corpus adds five new Windows synthetic utterances using
the David and Zira voices at phone gain 0.32–0.38. It includes a
question, “please do not cancel,” “no, keep,” a Friday correction,
and a time readback. The probe compares caller-only, steady return
and shifted return with matched PCMU input. It records whether the
opening words survive every admitted turn. A missing turn remains
visible in the exact-admission grade.

The new corpus grades the signed phone journal and the replay of its
actual decoder calls. The first shifted attempt exposed a difference
when replaying an isolated capture on a fresh decoder. The held-out
grade uses the actual streamed result, including prior decoder
state. The earlier offline sample-substitution experiment remains
available in the original waveform mode.

When a fresh multiword restatement again has low confidence after
the host's playback and echo window end, VANCE asks the caller to
repeat a little louder. The first repeat still uses the ordinary prompt. A bare
acknowledgment keeps using that prompt and stays out of the action
path. The low-confidence words stay out of history, and the exact
delivery and approval requirements stay in force. The signed
regression expects one Friday event after a clear correction, exact
RCS review and fresh approval.

| Original package, five cases per row | Exact turns | Inexact admissions | Still needed a repeat | Missed |
| --- | ---: | ---: | ---: | ---: |
| Dry, same-level repeat | 3 | 0 | 2 | 0 |
| Dry, full-level repeat | 4 | 1 | 0 | 0 |
| Steady return, same-level repeat | 1 | 1 | 2 | 1 |
| Shifted return, same-level repeat | 2 | 1 | 2 | 0 |
| Shifted return, full-level repeat | 3 | 1 | 1 | 0 |

The louder repeat recovered the complete Friday phrase under both
conditions. “No, keep the Thursday booking” became “no keep a
Thursday booking” in both full-level runs. The shifted same-level
run admitted the studio question with “could” missing. The exact
grade counts both omissions and substitutions. The steady return
garbled the start of the negated cancellation request and missed
the time question. The shifted studio case exposes a first-word
failure before a prompt can be given. The replay checks record some
differences between live decoder steps and offline reproduction.
Admission counts come from the signed phone journal.

The updated wheel matched the caller, mixed stimulus and original
reply hashes in the same-level dry and shifted comparisons. It kept
the prior exact-admission results and submitted four of the new
louder prompts, two in each condition. The packaged Calendar replay
played the new prompt after a bare acknowledgment and an unclear
restatement. A fresh recording retained the original 3–4 PM Central
slot on Friday, and one fixture event verified after delivery of the
RCS review and fresh approval. Source passed 88 focused tests and
the exact wheel passed 267. All 158 runtime paths matched source.
Ruff, targeted mypy, compilation and dependency checks passed.
These are synthetic local calls. The owner runtime stayed disabled,
and spend was $0. Actual handset and call verification remain open.

```powershell
$model = '.vance/vosk-acoustic-window/6'
$wheel = Get-Item .vance/wheels/pending-phone-restatement/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
foreach ($echo in @('dry','steady','shifted')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel --model $model --held-out --echo $echo --require-accurate-admission --output .vance/NEW-quiet-$echo.jsonl
}
foreach ($echo in @('dry','shifted')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel --model $model --held-out --echo $echo --repeat-level full --require-accurate-admission --output .vance/NEW-quiet-full-$echo.jsonl
}
$wheel = Get-Item .vance/wheels/quiet-phrase-retry/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
foreach ($echo in @('dry','shifted')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel --model $model --held-out --echo $echo --output .vance/NEW-quiet-prompt-$echo.jsonl
}
./.vance/activity-env/Scripts/python.exe ops/probe_phone_pending_restatement.py --source wheel --model $model --fault split --returned-preview steady
```

## Grade admission after an echo packet shifts

In the shifted quiet fixture, the first frame at the packet skip
arrives about 160 ms into the stimulus. At its old position the two
half-frame correlations explain about 0.2% and 0% of the energy.
One packet ahead, those fits explain 93% and 92%. Around 300 ms,
the original alignment has aged out, while both halves again have
strong fits at the expected position.

The first prototype moved the active alignment after a strong
one-frame fit. The second only subtracted that isolated frame at
the established gain. It left formal realignment to the existing
second-frame check. Both versions required a recent same-stream
match, two consistent halves, and already submitted playback. The
original package failed the synthetic regression on a skipped
packet, a repeated packet and a recently expired alignment. The
isolated-frame prototype passed all three.

On the signed quiet-speech replay, the isolated-frame prototype
reduced the decoder-input RMS error in 160–320 ms from 1,084 to
182 sample units. Vosk admitted “you stay for a short conversation”
with every reported word at confidence 1.0. The shipping filter
requests a repeat and admits the exact phrase when the clean
restatement arrives. The prototype stays in the lab because it
admitted an incomplete request.

The probe now grades the admitted turn separately from the waveform
and confidence scores. Its optional admission check fails if the
caller text enters the journal with missing or substituted words,
appears twice, or never arrives after a repeat. The JSONL report
still records the outcome on failure.

| Matched case | Current package | Isolated-frame prototype |
| --- | --- | --- |
| Shifted return, quiet speech | Exact after repeat | Incomplete turn admitted |
| Shifted return, Friday correction | Exact first capture | Exact first capture |
| Steady return, quiet speech | Exact first capture | Exact first capture |
| Steady return, Friday correction | Exact first capture | Exact first capture |

The packaged runs matched by caller, mixed stimulus, returned
prefix and rendered reply hashes. The new check exited with failure
on the prototype's shifted quiet case and passed the current
package. The prototype completed the backchannel, returned speech
and noise controls without a false clear. Its full Calendar replay
and isolated retry both timed out while waiting for audio before
the review. The current package's verified Calendar review and
approval are recorded in the previous checkpoint.

The source and shipping wheel each passed 77 focused tests. The
private evidence retains both prototype traces, the isolated-frame
patch and wheel, and the matched admission reports. The owner
runtime stayed disabled at $0. The read-only handset check still
shows SMS permission denial and an unconfigured RCS route.
[Provider recheck](bandwidth-provider.md#read-the-build-account-product-catalog)

```powershell
$model = '.vance/vosk-acoustic-window/6'
foreach ($arm in @('pending-phone-restatement','quiet-frame-bridge')) {
    $wheel = Get-Item .vance/wheels/$arm/vance_pilot-0.1.0-py3-none-any.whl
    $env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
    foreach ($echo in @('shifted','steady')) {
        ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel --model $model --waveforms .vance/interruption-baseline-waveforms.json --echo $echo --require-accurate-admission --output .vance/NEW-$arm-$echo.jsonl
    }
}
```

## Locate the quiet words lost during a shifted return

The signed local probe records the exact decoder packet boundaries,
then compares the same capture before filtering, after filtering and
with the aligned synthetic caller signal alone. It substitutes short
spans offline while leaving all other samples and packet boundaries
in place. The observed decoder transcript must match the offline
replay of the actual filtered bytes. Analysis saves hashes, scores
and transcript evidence from these synthetic inputs.

In the shifted-return quiet fixture, the unfiltered result began
“we can count” and the filtered result began “the can stay.” The
known caller said “could you stay.” Substituting only the 160–320 ms
span from the start of the stimulus recovered the exact phrase
without a low-confidence word. Substituting the first 160 ms left
the error. These replacements use the known synthetic waveform.
The steady return and the louder Friday correction passed with
the current filter. The shifted quiet run asked for fresh words.
Playing the same caller clip after that prompt without the echo
produced one exact quiet turn.

The Calendar fixture returns a 640 ms prefix of the actual spoken
style preview into the caller's split correction. The replay
requires the exact Friday review, verifies that nothing executes
before approval, and checks one matching event and follow-up after
signed RCS delivery and approval. The repeat branch checks that a
bare acknowledgment still leaves the original request waiting.

The source and wheel each reproduced the four diagnosis cases with
matched phone, returned audio and reply hashes. Two additional
Calendar calls per build verified the bound review and wrote one
Friday 3–4 PM Central fixture event each. With the steady return,
both calls needed the additional fresh recording. With the shifted
return, both recognized the exact correction on the first capture
with the leading “wait” lost. Neither Calendar path used the model.
The first fixture incorrectly required a repeat in both cases.
The final grader accepts a direct result only when the recorded
material words, bound review and verified event all match.

Source and package each passed 77 focused tests. Ruff lint and
format and compilation passed. Owner runtime stayed disabled and
spend was $0. The next filter experiment should test reacquisition
around the 160 ms delay change with the unaffected control cases
held fixed. Physical handset audio and actual calls remain open.

```powershell
$wheel = Get-Item .vance/wheels/pending-phone-restatement/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$model = '.vance/vosk-acoustic-window/6'
foreach ($echo in @('shifted','steady')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_opening_words.py --source wheel --model $model --waveforms .vance/interruption-baseline-waveforms.json --echo $echo --output .vance/NEW-opening-$echo.jsonl
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_pending_restatement.py --source wheel --model $model --fault split --returned-preview $echo
}
```

## Compare early pauses before a Calendar restatement

The signed replay compares shadow activity with a 240 ms hold on
unsent first-reply packets. The short trigger requires three
consecutive 32 ms Silero windows at or above 0.65. The sustained trigger
requires eight. The probe observes post-filter audio for the same
first reply. It leaves clear and transcript admission with the
existing recognizer. The hold never queues or authorizes work.

The negative controls return a matched prefix of the actual reply
with a prescribed delay change. The replay checks that an uncleared
reply reaches the client byte-for-byte. A separate signed replay
starts the same experiment on the style preview while a Thursday
Calendar request waits. It checks the received preview prefix and
grades the split correction, exact RCS review and Calendar fixture
outcome after fresh approval. The package under test is the existing
restatement wheel.

The three arms used matching phone input and rendered reply hashes.
Each contained two intended interruptions and three controls. Every
control eventually received the complete original reply. Both holds
introduced a gap on the acknowledgment and on returned speech.

| Hold trigger | Unwanted holds | Backchannel packet gap | Echo packet gap |
| --- | ---: | ---: | ---: |
| Shadow | 0/3 | 78 ms | 63 ms |
| Three consecutive windows | 2/3 | 250 ms | 312 ms |
| Eight consecutive windows | 2/3 | 250 ms | 281 ms |

Both intended inputs cleared in every arm. The Friday correction
remained exact. The quiet request needed a repeat each time. Local
clear submission for the correction was 619–620 ms across the arms.
The longer trigger moved its intervention from about 151 to 291 ms
and still paused on both controls. Both triggers stay in the lab.
These packet timings describe the local host and client. Playing
queued samples on a handset can shift the audible gap and stop.

All three matched Calendar calls verified exactly one Friday fixture
event after the exact RCS review was delivered and freshly approved.
The client received an exact prefix of the original preview before
the single clear in each run. The largest preview submission gaps
were 62 ms in shadow mode, 250 ms with three windows and 281 ms
with eight. The corresponding clears were 619, 627 and 631 ms.
Shadow and the three-window run needed the additional recording.
Each arm has one sample, so the difference in restatements cannot
establish a benefit. Next, grade how well the quiet caller's words
survive returned playback and verify the readback path separately.

Source and the exact wheel each passed 77 focused checks. All 158
packaged runtime files matched source. Ruff lint and format and
compilation passed. The owner runtime stayed disabled and spending
was $0.

```powershell
$wheel = Get-Item .vance/wheels/pending-phone-restatement/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$probeArgs = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--activity-model','.vance/assets/silero-vad-066409f/silero_vad.onnx')
foreach ($arm in @('shadow','activity','sustained')) {
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_playback_pause.py @probeArgs --waveforms .vance/interruption-baseline-waveforms.json --condition $arm --hold-ms 240 --output .vance/NEW-pause-$arm.jsonl
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_pending_restatement.py @probeArgs --fault split --playback-pause $arm
}
```

## Wait for fresh words after a generic phone readback

In the earlier runtime, after a generic repeat prompt finished and its
echo window expired, a bare “yes” entered ordinary conversation. The
signed regression reached the model fixture and returned an unrelated
answer. Generic and candidate readbacks now both keep the existing
ten-second restatement window from the prompt's final estimated echo
end. Agreement, disagreement and low-confidence restatements inside
the window ask for fresh words. An accepted fresh utterance ends it.

The signed regression uses a pending Thursday request. The initial
uncertain correction, a bare “yes” and a low-confidence Saturday
restatement each leave the original waiting and create no review or
Calendar write. A clear Friday restatement cancels the old request and
carries the exact clock to one fresh RCS review. A matching delivery
event and signed approval gate the verified Friday fixture write and
matching follow-up.

The acoustic harness uses a split synthetic utterance and a clip with
the last 120 ms of detected speech cut. On the split recording the
host asked for a repeat. Earlier replays sometimes also rejected the
first clean restatement. The harness allows one additional fresh
recording and checks that the original is still waiting when it asks
again. On the clipped recording Vosk was confident in “actually
friday of that we.” The action path asked for the full updated
details and held off on a new review. Recognition confidence alone
missed this end-of-utterance loss.

Each acoustic condition passed once against source and once against
the exact wheel, with matched input hashes. Both split runs needed
the additional recording before a fresh exact review. Both clipped
runs recovered after the caller spoke the complete booking and a
model fixture supplied its plan. Every run verified one Friday
3–4 PM Central fixture event after native review delivery and fresh
RCS approval. The local host submitted playback clear at 623 and
658 ms for the split audio and 515 and 518 ms for the clipped audio.
These timings measure local packet handling. The handset and actual
call still need verification.

The source suite passed 142 tests and the exact wheel passed 257.
All 158 runtime files in the wheel matched source. Ruff lint and
format, targeted mypy, compilation and dependency checks passed.
The owner runtime stayed disabled and spend was $0.

```powershell
$model = '.vance/vosk-acoustic-window/6'
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_pending_restatement.py --source source --model $model --fault split
./.vance/activity-env/Scripts/python.exe ops/probe_phone_pending_restatement.py --source source --model $model --fault clipped
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/pending-phone-restatement
$wheel = Get-Item .vance/wheels/pending-phone-restatement/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_pending_restatement.py --source wheel --model $model --fault split
./.vance/activity-env/Scripts/python.exe ops/probe_phone_pending_restatement.py --source wheel --model $model --fault clipped
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot as p; assert '.whl' in p.__file__; unittest.main(module=None)" -q test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade
```

## Correct a pending text request during spoken playback

The signed local phone rehearsal starts a Butler style preview and
queues an authenticated RCS request for Thursday from 3 to 4 PM
Central while it plays. Before that Calendar request gets a review,
the simulated caller interrupts with “Wait, actually, Friday of that
week.” The WebSocket receives a clear during playback. Once the
words pass recognition, the correction retires the earlier
conversation request and leaves one Calendar action for review. It
keeps the exact clock and Central offset with zero model requests
for the correction.

The fixture rejects a signed RCS approval before review delivery.
A matching delivery event and fresh signed approval let the connector
start. While Google fixture verification is held, the client receives
a progress notice and can interrupt it to ask the time. The Calendar
receipt and exact follow-up text appear only after verification
resumes. The Google fixture stores one Friday event. The final spoken
status uses one model fixture request and the saved receipt. The
wire checks reject late chunks from either cleared reply.

The initial split recording of “Wait” and “Actually, Friday of that
week” got a repeat prompt. In an offline decode of the same wording,
the Zira clip without “Wait” had one low-confidence word despite an
exact transcript. The matched continuous clip passed the confidence
check. The existing confidence gate was retained.

One source and two packaged replays used identical audio hashes.
All three verified one exact Friday event with no Thursday write.
Each timing row gives the median and nearest-rank p95 for three
observations. The interrupted preview yielded too few received words
to verify its opening in all three trials.

| Measurement | Median / p95 |
| --- | ---: |
| Caller onset to clear during preview | 618 / 647 ms |
| Caller onset to clear during progress | 722 / 739 ms |
| First verified review word from correction end | 1,268 / 1,283 ms |
| First verified progress word from start of tool verification | 2,593 / 2,875 ms |
| First verified clock word from question end | 1,116 / 1,131 ms |
| First verified status word from question end | 1,347 / 1,363 ms |

These are local signed WebSocket, Vosk, Windows synthesis, RCS
and Google fixture measurements. Clear submission is measured on
the host clock. The reply grader independently recognizes the PCMU
packets received by the client. The estimated clear and verified
clock timings are above the initial lab targets. The phone path
still lacks playback acknowledgment. Human listening and the actual
carrier call remain open. The owner runtime stayed disabled and
spend was $0.

The focused suite passed 256 tests against source and 256 against the
existing Calendar-repair wheel. All 158 packaged runtime files matched
source. Ruff lint and format, compilation and dependency checks passed.

```powershell
$model = '.vance/vosk-acoustic-window/6'
$suite = @('test_pilot_bandwidth_voice','test_pilot_calendar_plan','test_pilot_messages','test_pilot_voice_interruption','test_pilot_windows_phone_synth','test_pilot_render_grade')
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source source --model $model --before-review --analysis off --grade-openings --progress-audio-ms 1400
./.vance/activity-env/Scripts/python.exe -m unittest -q @suite
$wheel = Get-Item .vance/wheels/exact-pending-calendar-repair/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model $model --before-review --analysis off --grade-openings --progress-audio-ms 1400
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot as pilot; assert '.whl' in pilot.__file__; unittest.main(module=None)" -q @suite
```

## Save how long VANCE waits for the end of a voice turn

Type `voice patience 1200` in an authenticated text thread or in the
voice lab to wait for at least 1.2 seconds of quiet. The supported
range is 500–2,500 ms. `voice patience default` restores the channel's
normal pause of 720 ms for streaming phone or 1,100 ms for browser.
The setting is independent of wording, voice speed and pronunciation.

The phone reads the preference when each capture starts. The browser
loads it on connection and refreshes it with the current voice settings
in a reply. Editing the browser's silence control takes precedence in
that tab. A saved pause still allows ordinary phrase-completion guards.
It takes precedence over optional analysis suggestions in the browser.
An explicit Finish remains available. The phone still waits for possible
continuation after a short interruption such as “wait.”

The signed SMS fixture saves the choice only after authentication, then
the shared voice session resets it. Neither edit creates an external
action. The phone comparison saves each setting through the preference
handler and exercises the signed local WebSocket without overriding the
endpoint timer in code. Vosk decodes two synthetic voices, with exact
input bytes matched across the settings. A fresh decoder checks for the
first spoken reply word in the received audio packets.

| Saved pause | Exact clock turns | Exact turns with an 840 ms mid-sentence pause | First verified clock word packet, median / p95 |
| --- | ---: | ---: | ---: |
| 520 ms | 2/2 | 0/2 | 931 / 944 ms |
| 720 ms | 2/2 | 0/2 | 1,063 / 1,068 ms |
| 1,200 ms | 2/2 | 2/2 | 1,564 / 1,574 ms |

The four unsuccessful paused clips split into two turns. Each timing
pair uses two observations and the nearest-rank p95. A faster clock
response does not establish a safe shorter default for conversation.
The final package passed 297 tests. Seven browser source suites passed,
and all 156 packaged runtime paths matched source.

These are digital local packet measurements. Real device playback,
listener timing and the carrier call still need verification. A shorter
pause helps quick questions finish sooner and can split a longer thought.
Spending was $0 and the owner runtime stayed disabled.

```powershell
$wheel = Get-Item .vance/wheels/voice-saved-patience-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
$env:OPENBLAS_NUM_THREADS = '1'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_endpoints.py --source wheel --model .vance/vosk-acoustic-window/6 --use-saved-patience --patience 520 720 1200 --case clock --case complete-sounding-prefix-840 --voice 0 --voice 1 --output .vance/NEW-saved-patience.jsonl
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.bandwidth_speech_host as host; assert '.whl' in host.__file__; unittest.main(module=None)" -q test_pilot_profiles test_pilot_voice_capture test_pilot_voice_endpoint test_pilot_local_voice test_pilot_company_controls test_pilot_voice_analysis test_pilot_bandwidth_voice test_pilot_bandwidth_integration test_pilot_windows_phone_synth
```

## Keep delayed readback echo out of a new caller turn

The signed local fixture replayed the prompt it received at 55 percent
gain. David's synthetic restatement began 800 ms into the returned
waveform. The previous wheel recorded “actually this Friday after
lunch” correctly in both tentative cases, then recorded the end of
its own prompt as another caller turn and cleared playback again.

When the reply to a restatement starts, the filter now keeps the
preceding readback's submitted audio as an independent reference.
The current reply gets the first match attempt. The old reference
uses strong waveform matches and their short continuity check.
It holds up to eight seconds of samples and expires ten seconds
after the estimated echo tail. A new readback, echo reset or stopped
call also drops that reference.

| Signed phone-format replay | Previous exact turns | Updated exact turns | Updated frames removed after the next reply began |
| --- | ---: | ---: | ---: |
| Tentative prompt, 800 ms delay | 0/1 | 1/1 | 64 |
| Tentative prompt, 1,600 ms delay, clipped return and shifted opening | 0/1 | 1/1 | 62 |
| Generic prompt, 800 ms delay | 1/1 | 1/1 | 0 |

Here an exact result requires one accepted caller restatement after
the opening, one prompt, and the actual restatement reaching the
fixture socket. The prior and updated input hashes matched in all
three pairs. The updated calls each cleared once and made zero
external writes. The largest filter time observed on a frame in
the final three replays was 4.76 ms. The source and first updated
wheel each passed 82 focused tests, including separate Calendar
approval and RCS routing.

The wider suite found three earlier recognition recovery failures.
All three also failed on the previous wheel. After a backlog or
stale decoder queue, recovery drops suspect capture audio and waits
for fresh quiet. The optional readback check tried to access audio
on that recovery record. Recovery now goes straight to the generic
repeat request. The existing tests verify that the rejected words
never reach caller history or create an action, a fresh turn can
proceed, and a repeated backlog ends the call. All three passed
from source after the fix. The final wheel passed 184 tests, including
the full Bandwidth voice suite. All 156 wheel paths matched source.

The voice evidence uses signed synthetic PCMU, local recognition
and Windows speech synthesis. Carrier audio and owner listening
remain open. The owner runtime stayed disabled and spending was $0.
Next, verify carrier audio and listening once a free approved route
is available. The Batch A send dependency is tracked separately.
[Bandwidth evidence](bandwidth-provider.md)

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$wheels = @{before='phone-delayed-readback'; after='phone-overlapped-readback-recovery'}
$probe = @('--source','wheel','--vosk-model','.vance/vosk-acoustic-window/6','--whisper-model','.vance/whisper-tiny-en-d026532','--case','friday','--voice','zira','--overlap-readback-ms','800','--restate','Actually, this Friday after lunch.','--restate-voice','david')
foreach ($build in @('before','after')) {
    $wheel = Get-Item ".vance/wheels/$($wheels[$build])/vance_pilot-0.1.0-py3-none-any.whl"
    $env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --conditions caller-only --candidate-readback --return-readback-ms 800 --output ".vance/NEW-$build-candidate.jsonl"
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --conditions shifted --candidate-readback --return-readback-ms 1600 --clip-returned-readback --output ".vance/NEW-$build-clipped.jsonl"
    ./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --conditions caller-only --return-readback-ms 800 --output ".vance/NEW-$build-generic.jsonl"
}
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.bandwidth_speech_host as host; assert '.whl' in host.__file__; unittest.main(module=None)" -q test_pilot_phone_echo test_pilot_voice_interruption test_pilot_recognition_worker test_pilot_profiles test_pilot_bandwidth_voice
```

## Reject delayed readback echo during phone restatement

The signed fixture returned the readback it actually received
at 55 percent gain, starting 800 ms after completion. In the
previous wheel the tentative prompt added “please repeat or
correct that” to caller history. The generic prompt added two
of its own phrases. Both returned prompts caused an extra clear,
and the tentative case triggered an extra repeat request.

Readback playback now keeps at most eight seconds of its
submitted waveform for up to ten seconds after the echo tail.
The usual 1.25-second history still applies to other replies.
Strong waveform matches and their bounded continuation can use
the older reference. The weaker mixed-speech search stays in
its usual recent window. The reference expires on media or idle
polling and clears when a new reply replaces it or the call closes.

The updated wheel replayed the same returned audio bytes in each
matched case. It filtered 188 delayed frames for the tentative
prompt and 100 for the generic prompt. Each prompted once and
cleared once. The only new caller text after the opening was
“actually this Friday after lunch,” spoken as a separate synthetic
turn after the returned audio. Ordinary conversation and action
review still use the existing intake path.

Two further shifted-echo trials returned the tentative readback
after 1,600 ms and used David for the fresh synthetic caller turn
after Zira's initial request. Both admitted the fresh words
exactly. They filtered 188 delayed frames without clipping and
185 with clipping. The clipped run used the existing saturation
fit on 162 frames. Both calls issued one clear and one readback.
These tests exercised voice variation on one authenticated route.

Source and the exact wheel each passed 81 focused tests, including
strong matching without NumPy, the eight-second cap, expiry,
separate Calendar approval and RCS review. This is synthetic local
audio. Physical handset playback, carrier behavior and human
listening remain open. All 156 wheel runtime paths matched source.
Lint, formatting, typing, compilation and dependency checks passed.
The owner runtime stayed disabled and spending was $0.

```powershell
$previous = Get-Item .vance/wheels/phone-shorter-restate/vance_pilot-0.1.0-py3-none-any.whl
$current = Get-Item .vance/wheels/phone-delayed-readback/vance_pilot-0.1.0-py3-none-any.whl
$env:OPENBLAS_NUM_THREADS = '1'
$probe = @('--source','wheel','--vosk-model','.vance/vosk-acoustic-window/6','--whisper-model','.vance/whisper-tiny-en-d026532','--case','friday','--voice','zira','--conditions','caller-only','--return-readback-ms','800')
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $previous.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --candidate-readback --output .vance/NEW-delayed-before-candidate.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --output .vance/NEW-delayed-before-generic.jsonl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $current.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --candidate-readback --restate 'Actually, this Friday after lunch.' --output .vance/NEW-delayed-after-candidate.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --restate 'Actually, this Friday after lunch.' --output .vance/NEW-delayed-after-generic.jsonl
$shifted = @('--source','wheel','--vosk-model','.vance/vosk-acoustic-window/6','--whisper-model','.vance/whisper-tiny-en-d026532','--case','friday','--voice','zira','--conditions','shifted','--candidate-readback','--return-readback-ms','1600','--restate','Actually, this Friday after lunch.','--restate-voice','david')
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @shifted --output .vance/NEW-delayed-shifted.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @shifted --clip-returned-readback --output .vance/NEW-delayed-clipped.jsonl
```

## Shorten tentative readbacks and test open-ended restatement

The signed probe now waits for the complete repeat prompt at the
local client, leaves a short silence for the playback tail, and
plays a fresh synthetic caller turn. It grades the admitted words
against that turn's exact text and checks the reply reached the
client. The initial caller samples, returned playback mixture and
restatement samples matched byte for byte across each direct
comparison. The calls use real local recognition and synthesis
with fixture carrier routing and zero external writes.

| Readback | Complete audio at client | Exact restatements | Median / p95 from complete prompt to reply packet |
| --- | ---: | ---: | ---: |
| Generic repeat | 3,979 ms | 2/2 | 3,532 / 3,547 ms |
| Earlier tentative wording | 7,399 ms | 2/2 | 3,531 / 3,546 ms |
| Shorter tentative wording | 6,469 ms | 2/2 | 3,508 / 3,531 ms |

Each row uses the same “Friday afternoon, please” restatement
once with caller-only audio and once with shifted returned audio
on the preceding turn. Shortening the request to “Please repeat
or correct that” removed 930 ms of prompt audio. The generic
prompt was still 2,490 ms shorter in this comparison. The shorter
tentative prompt also admitted “Actually, this Friday after lunch”
exactly in both conditions. There were eight complete calls and
eight exact fresh turns. These are local packet timings, including
the fixture's 480 ms pause before it speaks.

The restatement window now treats standalone affirmations and
rejections as a request to hear the full words again. Two replies
in succession leave the same original deadline in force. A fresh
request with low-confidence words also gets a repeat in that window
when there is no playback overlap. In the signed Calendar fixture,
“yeah” and “no” each prompted a repeat. The journal held only the
opening message and the substantive restatement. The restatement
produced one exact Calendar proposal, which needed the separate SMS
approval before it produced one verified Friday fixture event.

Source and the exact wheel each passed 79 focused tests. All 156
packaged runtime files matched source. Lint, formatting, typing,
compilation and dependency checks passed. Generic readback remains
the default. Human listening, physical handset and carrier tests
remain open. The owner runtime stayed disabled and spending was $0.

```powershell
$previous = Get-Item .vance/wheels/phone-readback-restate/vance_pilot-0.1.0-py3-none-any.whl
$current = Get-Item .vance/wheels/phone-shorter-restate/vance_pilot-0.1.0-py3-none-any.whl
$env:OPENBLAS_NUM_THREADS = '1'
$probe = @('--source','wheel','--vosk-model','.vance/vosk-acoustic-window/6','--whisper-model','.vance/whisper-tiny-en-d026532','--case','friday','--voice','zira','--conditions','caller-only','shifted')
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $previous.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --restate 'Friday afternoon, please.' --output .vance/NEW-restate-generic.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --candidate-readback --restate 'Friday afternoon, please.' --output .vance/NEW-restate-long.jsonl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $current.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --candidate-readback --restate 'Friday afternoon, please.' --output .vance/NEW-restate-short.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @probe --candidate-readback --restate 'Actually, this Friday after lunch.' --output .vance/NEW-restate-paraphrase.jsonl
```

## Ask the caller to restate a tentative phone transcript

The signed lab can inject a local second decoder for a completed
turn that the phone host would already send to readback because
of low word confidence. Echo-contaminated and unstable openings
still use the generic repeat prompt. The candidate must differ
from the primary words and pass text-length, filler and
returned-reply checks. Agreement can still be wrong.

The optional check keeps at most six seconds of mono PCM in
memory and runs one worker for the call. The host waits up to
1.25 seconds for it, then uses the generic repeat prompt. New
caller speech or disconnect cancels the request. A worker still
finishing native inference keeps its slot until it exits, and
late results are discarded. Ordinary host construction uses
the generic readback and the existing Vosk configuration.

“I think I heard …” introduces tentative wording and asks the
caller to repeat or correct it. The host voices that suggestion
without using it as a conversation message. A bare affirmative
in the restatement window gets a generic repeat prompt. A fresh
request passes through normal recognition, context and action
review. The proposed action needs its own approval.

The signed Calendar fixture established that order. The
tentative Friday wording and a subsequent “yes” produced zero
Calendar proposals or writes. The explicit restatement saved
one proposal for Friday from 2 to 2:30 PM Central. An authenticated
SMS approval then led to one fixture write and verified follow-up
text. The voice journal contained only the opening request and
the explicit restatement. Separate cases verified that a late
result after timeout or new speech cannot re-enter the call.
Source and the exact wheel each passed 69 focused tests,
including the original Calendar and RCS reviews, and nine profile
tests. All 156 packaged runtime files matched source. Lint,
formatting, typing, compilation and dependency checks passed.

In the local Vosk/Whisper replay, the caller-only and shifted
cases produced a tentative Friday readback, while the steady
case used the generic repeat. A second series verified that all
three complete readback clips arrived at the local client
byte for byte. Across the four tentative readbacks, median and
p95 check times were 180 and 203 ms, and first submission times
were 975 and 996 ms from estimated last voice. The full
tentative clip contained about 7.4 seconds of audio at 8 kHz.
All three shifted controls completed the original
reply with zero clears. The timing is local packet submission
on synthetic audio. Physical listening, carrier verification
and the interruption timing target remain open. Total spending
was $0.

```powershell
$wheel = Get-Item .vance/wheels/phone-readback-restate/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
$env:OPENBLAS_NUM_THREADS = '1'
$argsForReadback = @('--source','wheel','--vosk-model','.vance/vosk-acoustic-window/6','--whisper-model','.vance/whisper-tiny-en-d026532','--candidate-readback','--case','friday','--voice','zira','--conditions','caller-only','steady','shifted')
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @argsForReadback --controls .vance/interruption-baseline-waveforms.json --output .vance/NEW-readback-controls.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py @argsForReadback --output .vance/NEW-readback-complete-audio.jsonl
./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_bandwidth_voice.BandwidthVoiceTests.test_candidate_readback_requires_fresh_words_and_calendar_approval
```

## Compare final transcripts on caller-only and mixed date corrections

The caller-only probe reproduced “wait I'm in Friday afternoon”
from the same Zira PCMU bytes as the earlier signed replay. The
same phrase was exact with David. On a separate literal “I am in
the Friday afternoon session” control, both voices decoded
literally. These results isolate the original failure to
recognition of that caller input.

The lab now grades Whisper tiny.en and Vosk on identical decoded
caller PCM. The signed path also copies the PCM submitted to Vosk
for the first overlapping capture and compares completed captures
after the fixture call ends. The report includes separate hashes for
caller PCMU, returned audio, combined input and decoder input. It
scores exact words after case and punctuation normalization and
records first-reply completion and the actual admitted transcript.
The Whisper model receives only synthetic capture audio in memory.

Direct caller-only phone-format results were 8/10 exact for Vosk
and 10/10 for Whisper. Whisper recovered the Zira Friday request
and “Actually, make it Thursday at noon.” Its median/p95 decode
was 875/1,319 ms across ten clips, with a 434 ms model load in
the same process. The raw negative controls produced “Mm-home”
for a backchannel, the assistant's own words on echo, and a
blank-audio token on noise. The independent pass therefore needs
the existing speech and interruption decisions in front of it.

The local sherpa-onnx lab uses Whisper tiny.en at upstream revision
`d026532c022fa99fd789d6b32446a1df7b6bfc43`. The INT8 encoder and
decoder matched their upstream LFS SHA-256 values, and the token
table matched its Git blob. The private provenance record lists all
three digests. The production phone path uses the configured Vosk
and the existing reply, action review and approval boundaries.
[Sherpa Whisper documentation](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/whisper/tiny.en.html) · [Pinned model files](https://huggingface.co/csukuangfj/sherpa-onnx-whisper-tiny.en/tree/d026532c022fa99fd789d6b32446a1df7b6bfc43).

| Signed fixture condition | Completed / attempted | Vosk final exact | Vosk exact admitted | Whisper final exact |
| --- | ---: | ---: | ---: | ---: |
| Caller-only | 10/10 | 8/10 | 7/10 | 10/10 |
| Steady returned audio | 9/10 | 8/9 | 6/9 | 9/9 |

One steady call failed its opening fixture before a comparable
overlap was available. The original attempt is preserved. The
isolated retry reached the overlap. Both recognizers agreed on
the wrong “I'm in Friday afternoon” wording, and the current
host asked for a repeat. In two additional shifted-return cases,
Whisper recovered the exact Friday and Thursday wording from
the same completed PCM that Vosk misheard. Together the signed
comparisons contain 21 exact Whisper results in 22 completed
speech captures. Replays of the same caller input contribute
separate observations.

Whisper took 878 ms median and 1,135 ms p95 on the 19 initial
completed captures. This measures decoder work after call
completion. All three
signed controls preserved the first reply with zero clears or
external effects. On those captured inputs the independent
decoder produced a short syllable, part of the assistant's reply
and a music token. A future readback experiment needs caller
confirmation even when the models agree and needs to measure the
additional wait. The current evaluation is synthetic. Physical
handset acceptance and the playback timing target remain open.

Source and the exact tested wheel each passed 60 focused tests.
All 156 packaged runtime files matched source. Lint, formatting,
typing, compilation and dependency checks passed. The owner
runtime stayed disabled and the comparison cost $0.

```powershell
$wheel = Get-Item .vance/wheels/phone-revised-opening/vance_pilot-0.1.0-py3-none-any.whl
$env:OPENBLAS_NUM_THREADS = '1'
$env:PYTHONPATH = '.vance/zipformer-lab/deps;prototype;prototype/tests;ops'
$assets = @('--vosk-model','.vance/vosk-acoustic-window/6','--whisper-model','.vance/whisper-tiny-en-d026532')
$controls = @('--controls','.vance/interruption-baseline-waveforms.json')
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py --source source @assets --clean-only --output .vance/NEW-date-clean.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py --source source @assets --clean-only --case friday --voice zira @controls --output .vance/NEW-date-controls.jsonl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py --source wheel @assets --conditions caller-only steady @controls --output .vance/NEW-date-signed.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py --source wheel @assets --case friday --voice zira --conditions steady shifted --output .vance/NEW-date-friday-retry.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_date_corrections.py --source wheel @assets --case thursday --voice zira --conditions shifted --output .vance/NEW-date-thursday-shifted.jsonl
```

## Ask for a repeat when overlapping speech produces unstable opening words

The saved high-confidence failure moved through “get on,” “I'm
currently” and “congressional” before admitting “get on for a
short conversation.” The caller had asked “Could you stay for a
short conversation?” Every final word scored above 0.92.

The phone host now keeps a bounded set of opening words for each
decoder segment. Three incompatible openings in one segment flag the
transcript. Filler and extensions of the same word do not count as
revisions. The host asks for a repeat when it has both that flag and
mixed-playback evidence. A finalized segment resets the list of
opening words, so a separate “wait” segment can lead into a
correction. The new check runs at transcript admission after the
existing interruption decision. Temporary opening words stay
within the active capture.

Archived traces supplied 116 repeat and control observations. The
check flagged one of seven incorrectly admitted turns and preserved
all 31 exact turns. It also flagged one correction whose existing
score checks had already requested a repeat. These observations
include multiple runs of the same source clips. The old wheel fails
the exact high-confidence regression. The source and new wheel each
passed 65 focused tests, including the observed substitution, a
multi-segment Friday correction, the clean-audio comparison, exact
Calendar approval and RCS review. All 156 packaged runtime paths
matched source. Lint, formatting, typing, compilation and dependency
checks passed.

The signed probe now continues its optional offline decoder replays
through finalization. Every comparison uses the captured recognizer
input from the same call. On the one-second returned-echo condition,
the current host asked for a repeat on the quiet request and on the
Friday correction. Chunk-16 returned “for a short conversation” for
the quiet clip. Both alternate decoders retained part of the
correction and missed its opening. Their median and p95 full-replay
CPU-side wall times were 723/1,077 ms for chunk-16 and 332/757 ms for
20m, with 10 runs each across the 40 and 100 ms input batches. All
three current playback controls completed the original reply. The
alternate decoders ran after the call.

Four additional synthetic phrases used two local voices, each with
caller-only audio and the same audio with an 800 ms returned prefix.
Both availability and pause requests and the recipient correction
were exact in both conditions. “Wait, I meant Friday afternoon”
was recognized as “wait I'm in Friday afternoon” in both conditions.
The low score on the substitution prompted a repeat in both runs.
The new opening check flagged none of those eight calls. Repeatable
date recognition and the physical handset acceptance remain open.
The separate Calendar rehearsal verified one approved Friday event
from 3 to 4 PM Central with matching follow-up text. It recorded
two clears and verified four of five received reply openings. All
testing used local fixtures and cost $0.

```powershell
$wheel = Get-Item .vance/wheels/phone-revised-opening/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
$probe = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--waveforms','.vance/interruption-baseline-waveforms.json','--echo','fixed','--echo-ms','1000','--echo-gain','0.35','--repeat','1','--zipformer-model','.vance/zipformer-lab/chunk16','--zipformer-model','.vance/zipformer-lab/20m')
$cases = @('--case','quiet','--case','correction','--case','backchannel','--case','injected-assistant-echo','--case','continuous-noise')
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @probe @cases --output .vance/NEW-revised-opening-signed.jsonl
./.vance/activity-env/Scripts/python.exe .vance/grade-phone-revised-openings.py
./.vance/activity-env/Scripts/python.exe .vance/probe-phone-revised-opening-phrases.py --output .vance/NEW-revised-opening-phrases.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
```

## Filter returned phone audio after playback clears

The send queue was already cleared when audio from a previously
submitted packet arrived at the phone host. A fixed-clock regression
sent an exact returned waveform after a recognized “wait.” On the
previous build the still-open recognizer received it as 20 ms more
speech. The current build removes that waveform from the same
capture and still sends one carrier clear immediately. Submitted
reference audio remains eligible for filtering for 300 ms after the
clear. It expires on a media frame or idle poll and is discarded
earlier on capture finish or cancellation. Capture retention
applies only to recognition-triggered clears.

A separate offline comparison tried recovering one shifted packet
using both halves of the same waveform and a recent gain. This
lowered quiet-clip waveform error at all four shifted settings, and
one additional quiet transcript matched the caller-only reference.
In the signed louder comparison it still asked the quiet caller to
repeat and falsely cleared the injected-echo control. That filter
remains an experiment. The checked-in change keeps the existing
attenuation and preserves its reference briefly through a clear.

The signed harness now counts how many audio frames arrive and how
many are filtered while the interrupted capture is still open.
Fixed returned input can use a one-second prefix. The replay logs
keep separate hashes of the reply prefix, scheduled echo and
combined phone input. Timing ends at local receipt of the clear.

The earlier wheel admitted one of two exact Friday corrections.
The current wheel admitted one of three completed corrections
and filtered 10 returned frames on that exact turn. The other two
clears arrived after the returned prefix and the caller got a
repeat request. Quiet wording was wrong on both earlier-wheel
trials and all three completed current-wheel trials. One current
run admitted the wrong opening with every word score above 0.92.
That preserved counterexample makes confidence alone insufficient
for judging transcript fidelity. An initial current-wheel series
also recorded an opening repeat and a transport closure without
usable overlap evidence. Both attempts are preserved.

| Local receipt of clear | Earlier median | Earlier p95 | Earlier n | Current median | Current p95 | Current n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Friday correction | 805 ms | 859 ms | 2 | 1,281 ms | 1,515 ms | 3 |
| Quiet request | 2,266 ms | 2,781 ms | 2 | 2,781 ms | 3,063 ms | 3 |

The measurements start at the fixture's first voiced packet. The
samples are small and include both exact and failed transcriptions.
The retained reference takes effect after the measured clear.

All three current-wheel controls played the complete first reply.
The separate signed Calendar rehearsal recorded one verified
Friday fixture write from 3 to 4 PM Central with matching follow-up
text. It graded four of five received reply openings and recorded
two clears. The source and wheel each passed 63 focused checks,
including exact Calendar approval and RCS review, and 66 further
RCS provider and runtime checks. The broader source suite ran
167 checks successfully and had one import error from a mistyped
RCS test module. The 66 passing RCS tests used the actual module
names. All 156 wheel runtime paths matched source. Lint, format,
typing, compilation and dependencies passed. These were local
synthetic calls at $0. Physical playback, the 300 ms interruption
target, and quiet-speech acceptance remain open.

```powershell
$previous = Get-Item .vance/wheels/bandwidth-account-products-final/vance_pilot-0.1.0-py3-none-any.whl
$current = Get-Item .vance/wheels/phone-capture-tail/vance_pilot-0.1.0-py3-none-any.whl
$common = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--waveforms','.vance/interruption-baseline-waveforms.json','--echo','fixed','--echo-ms','1000','--echo-gain','0.35')
$env:PYTHONPATH = $previous.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @common --case correction --case quiet --repeat 2 --output .vance/NEW-capture-tail-before.jsonl
$env:PYTHONPATH = $current.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @common --case correction --case quiet --repeat 2 --output .vance/NEW-capture-tail-after.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @common --case backchannel --case injected-assistant-echo --case continuous-noise --repeat 1 --output .vance/NEW-capture-tail-controls.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
```

## Compare early decoder words and protect the mixed backchannel

The signed probe can copy the frames submitted to Vosk for the
first overlapped capture and replay them into local Zipformer
models at 40 and 100 ms per feed. Each alternative starts fresh
on the same audio and records the source position of its first
words and first prospective cue. The cue screen looks for an
unmatched explicit control or two distinct non-filler words
outside the reply. The screen is a measurement only. The alternate
models run after the call and their numbers are source positions
with separately measured decode cost.

An initial offline screen across steady and shifted echo put the
chunk-16 quiet cue around 1,920 ms after fixture onset. Its partial
began with “for a.” The 20m model produced no quiet cue. Neither
model produced a qualifying cue on the nine control recordings in
that screen. The signed frames provide a separate comparison under
the phone host's actual capture and echo handling.

Across 11 signed replays, both Zipformer variants produced zero
qualifying cues on six control inputs. On all three quiet inputs,
the chunk-16 cue was the incomplete “for a short conver” at
1,980–2,000 ms of source audio. The 20m model produced no quiet cue.
Vosk's provisional cue arrived in 1,118–1,391 ms on those inputs
and also had incorrect words. On the correction, Vosk surfaced
“wait” in 588–725 ms. Chunk-16 reached “wait” at 1,020–1,100 ms
on one schedule and “wake actu” at 1,980–2,000 ms on the other.
The 20m correction cue was a fragment near 2,900 ms. These
results keep the alternate cues in the lab.

One signed replay revealed a false clear in the current Vosk
path. The mixed backchannel first produced “and then” and “mm hum.”
The final decoder segment revised it to “and then hum.” Only “hum”
had a word score above 0.75. The previous confidence rule applied
to fewer than three words, so the reply cleared before VANCE
asked for a repeat. No extra caller message entered history.

The mixed gate now also checks longer phrases containing a filler
when scores are available. At least one non-filler word must meet
the existing confidence threshold. Echo checks still run first.
Explicit controls follow their existing path. The preserved
backchannel sequence passes the patched gate and fails on the
earlier wheel.

The packaged replay used the same caller, rendered reply, returned
prefix and mixed PCMU hashes. It completed the original reply on
four backchannel runs, the injected-echo case and the noise case.
The correction stayed a single exact Friday turn. The quiet
request still needed a repeat.

The packaged Calendar rehearsal verified one exact Friday fixture
event from 3 to 4 PM Central and produced matching follow-up text.
It recorded four owner turns and two clears. The receive grader
matched four of five reply openings. The caller interrupted the
original review before the grader had enough words. The 300 ms
target and physical handset verification remain open. The runs
used synthetic audio and fixture accounts at $0. Source and the
exact package each passed 62 focused tests. Lint, formatting,
targeted typing, compilation and dependency checks passed. All
156 runtime files in the wheel matched source.

```powershell
$original = Get-Item .vance/wheels/phone-fixed-echo-fit/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $original.FullName + ';prototype/tests;ops'
$probe = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--waveforms','.vance/interruption-baseline-waveforms.json','--repeat','1','--echo','fixed','--echo-ms','640','--zipformer-model','.vance/zipformer-lab/chunk16','--zipformer-model','.vance/zipformer-lab/20m')
$cases = @('--case','quiet','--case','correction','--case','backchannel','--case','injected-assistant-echo','--case','continuous-noise')
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @probe @cases --echo-gain 0.46 --echo-schedule jump-then-hold --output .vance/NEW-provisional-jump.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @probe @cases --echo-gain 0.29 --echo-schedule lag-then-catch-up --output .vance/NEW-provisional-lag.jsonl
```

## Measure reversible phone playback pauses

The louder shifted-echo trace gave the experimental decoder its
first matching partial, “a,” at 800 ms of input. It later returned
“you can pay for a short conversation.” The opening “you can”
matches the assistant's reply. The independent tail “short
conversation” first appeared at 2,100 ms. The interruption gate
cleared only on later recognition evidence.

Silero on the same phone-path residual produced a cue for all six
genuine quiet or correction inputs across steady and shifted echo.
Three consecutive 32 ms windows at probability 0.65 also flagged
seven of nine controls. Even a threshold of 0.96 with four windows
and recent waveform subtraction flagged six controls and caught
three genuine requests. Direct speech activity is an early signal
and has trouble distinguishing a backchannel or surviving echo.

The signed lab compares the same inference in shadow mode and with
one 300 ms pause in reply submission. The host retains the reply's
unsent packets and resumes its normal pacing. Recognition still
owns clear, transcript admission and repeat prompts. A third trial
requires the existing mixed-echo rule for two distinct tail words
before the reversible pause may start. The tool checks the exact
reply bytes and records the largest gap between local client
receipts during the original reply. Physical playback is a separate
measurement.

| Same louder shifted PCMU | Shadow gap | Activity-only gap | Activity-only pause applied |
| --- | ---: | ---: | --- |
| Quiet request | 63 ms | 360 ms | Yes |
| Friday correction | 47 ms | 312 ms | Yes |
| Backchannel | 63 ms | 329 ms | Yes |
| Echo-only | 78 ms | 328 ms | Yes |
| Continuous noise | 78 ms | 63 ms | No |

The activity-only pause engaged at about 101 ms on the quiet
request and 83 ms on the correction, measured from the host's
detected onset. Playback resumed and finished on all three
controls without a clear or extra caller turn. The two gaps on
controls are unwanted pauses. The quiet words still needed a
repeat and the Friday transcript remained exact.

The transcript-assisted pause ran on the experimental echo-recovery
wheel. It paused the quiet reply at 2,113 ms from detected onset and
none of its three controls. On the exact matched quiet input its
packet gap was 313 ms with the pause and 78 ms in shadow mode. The
clear arrived at 2,703 ms with the pause and 2,735 ms in shadow mode.
Each timing has one trial. Both required a repeat. The three
correction trials across the signed arms retained one exact Friday
turn each. All nine controls received their complete original reply.

The first fixture launch read a playback field before the initial
reply. The harness now checks for queued audio first. The corrected
campaign verified 16 signed calls. The two pause policies stay in
the lab. A useful next cue must arrive earlier than the two-word
matching rule and distinguish caller words from returned playback
and acknowledgments. The 300 ms interruption target and physical
playback measurement remain open. The lab used synthetic audio
and fixture accounts at $0. Source and the current wheel each
passed 61 focused checks, including the exact Calendar approval
and RCS review cases.

```powershell
$current = Get-Item .vance/wheels/phone-fixed-echo-fit/vance_pilot-0.1.0-py3-none-any.whl
$recovery = Get-Item .vance/wheels/phone-shifting-echo/vance_pilot-0.1.0-py3-none-any.whl
$argsForProbe = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--activity-model','.vance/assets/silero-vad-066409f/silero_vad.onnx','--waveforms','.vance/interruption-baseline-waveforms.json')
$env:PYTHONPATH = $current.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_playback_pause.py @argsForProbe --condition shadow --output .vance/NEW-pause-shadow.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_playback_pause.py @argsForProbe --condition activity --output .vance/NEW-pause-activity.jsonl
$env:PYTHONPATH = $recovery.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_playback_pause.py @argsForProbe --condition words --output .vance/NEW-pause-words.jsonl
```

## Follow changes in phone echo delay

The signed loopback client received the first 640 ms of reply audio
and replayed it with a prescribed timing change. One schedule
inserted a 20 ms gap at 160 ms and skipped a packet at 440 ms.
The other skipped a packet first and inserted a gap later. The
input used gain 0.29 for the first schedule and 0.46 for the second.
The submitted source prefix, scheduled echo and mixed caller PCMU
have separate hashes. The held-out schedules preserve the caller
clip and the duration of the returned reply.

The recovery experiment tested a new echo position against the
already validated gain from the same stream. It allowed a shift
of up to 40 ms within the existing recent alignment window. Both
halves still had to pass the existing waveform check.

An independent offline pass compared the checked-in filter and the
shift recovery on five fixtures under each of five schedules. The
quiet residual is squared waveform error as a fraction of the
unfiltered input error. The echo-only control expects silence.

| Echo prefix and gain | Schedule | Quiet residual before | Quiet residual with recovery |
| --- | --- | ---: | ---: |
| 640 ms at 0.29 | Gap then skip | 10.38% | 5.72% |
| 640 ms at 0.46 | Skip then gap | 10.04% | 7.62% |
| 800 ms at 0.38 | Gap then skip | 9.84% | 4.50% |
| 480 ms at 0.62 | Skip then gap | 18.53% | 4.23% |
| 640 ms at 0.35 | Steady | 0.73% | 0.73% |

At the reported precision nine of 25 offline measurements improved
and sixteen matched. The older and current signed wheels both
misheard the quiet request on the gap-then-skip schedule and
requested a repeat on the skip-then-gap schedule. One older-wheel
call ended its opening with a repeat prompt before the correction
fixture could run. An isolated retry verified that correction.

| Quiet request | Current wheel | Recovery experiment |
| --- | --- | --- |
| Gap then skip at 0.29 | Misheard opening, clear at 1,156 ms (one run) | Repeat requested, clear at 1,437 ms (one run) |
| Skip then gap at 0.46 | Repeat requested, clears at 1,094 and 1,313 ms | Repeat requested, both clears at 2,719 ms |

Each timing ends when the local client received the clear. In the
louder recovery trial, the early partials did not confirm an
interruption. The host cleared on a result from roughly 2.66 seconds
of caller input and marked the transcript for review. The current
wheel cleared on a result from roughly 0.8 seconds of input. The
recovery remains a lab experiment because it delayed interruption
and still left the quiet words uncertain.

Across the three builds and two schedules, all 18 signed controls
finished playback and all six Friday corrections stayed exact.
The recovery build's echo-only trial needed one isolated retry
after the opening turn failed. The date, time and approval were
verified again in the recovery wheel's separate Calendar rehearsal.
The fixture received one Friday write and generated matching text.
Source and the current wheel each passed 61 focused checks,
including the Calendar approval and RCS review cases.
The next test should trace the first overlapping words after a
delay change and compare when they can safely suspend playback.
Physical handset playback and the 300 ms target remain open. The
local campaign used synthetic audio and fixture accounts at $0.

```powershell
$wheel = Get-Item .vance/wheels/phone-fixed-echo-fit/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$probe = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--waveforms','.vance/interruption-baseline-waveforms.json','--echo','fixed','--echo-ms','640','--repeat','1')
$cases = @('--case','quiet','--case','correction','--case','backchannel','--case','injected-assistant-echo','--case','continuous-noise')
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @probe @cases --echo-gain 0.29 --echo-schedule lag-then-catch-up --output .vance/NEW-shifted-lag.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @probe @cases --echo-gain 0.46 --echo-schedule jump-then-hold --output .vance/NEW-shifted-jump.jsonl
```

## Repair the quiet request on fixed returned phone audio

The signed local client now has a fixed echo mode. It receives the
actual first reply through the socket, holds a 640 ms prefix, and
mixes those same bytes into the same caller clip at gain 0.35. This
puts the echo at a fixed position relative to the caller and returns
only audio the host already submitted. The test fingerprints the
resulting PCMU. The host and decoder still run at phone pace.

The earlier filter asked for a repeat after hearing “did you stay”
on the quiet fixture. Bypassing the filter mixed assistant wording
into the transcript and also produced a repeat. The frame trace
showed a burst of playback at the beginning of capture, before the
filter had established a match. Keeping an existing alignment for
quiet frames removed more echo later in the clip and still left the
opening words unclear.

The filter now checks two separate parts of the first strong mixed
frame at the same playback offset. Both must correlate strongly and
give gain estimates within 10%. A weaker mixed match still needs a
second frame. Quiet frames can continue a recent validated alignment
using the existing checks on both halves. They cannot establish or
refresh an alignment. The filter subtracts only reference samples
already submitted for playback.

| Quiet fixture, same PCMU | Exact single turns | Repeat prompts | Caller onset to client clear median / p95 |
| --- | ---: | ---: | ---: |
| Earlier wheel, attenuation bypassed in the lab | 0/1 | 1 | 1,750 / 1,750 ms |
| Earlier wheel | 0/1 | 1 | 1,500 / 1,500 ms |
| Updated source | 1/1 | 0 | 828 / 828 ms |
| Updated wheel | 3/3 | 0 | 797 / 844 ms |

The updated wheel also kept three Friday corrections as exact single
turns. Source and wheel each finished the first reply through the
backchannel, echo-only and noise controls with zero clears and zero
extra owner turns. The latency table ends at receipt of the clear
event on the local client. Physical playback timing and the 300 ms
target remain open.

The offline residual check covered three echo lengths and three gains
on each of five fixtures. For the quiet 640 ms clip at gain 0.35,
squared residual error fell from 1.47% to 0.73% of the unfiltered
input error. All nine quiet variants improved. The backchannel and
noise measurements matched at the report's precision. The echo-only
control uses silence as its expected residual. Overall, 20 of 45
conditions improved and the other 25 matched at that precision.

The packaged Calendar rehearsal handled four owner turns and two
clears. The fixture account verified one approved Friday event from
3 to 4 PM Central and produced matching follow-up text. The local
receive grader recognized four of five reply openings. The original
review was interrupted before enough words arrived to grade it.
Source and wheel each passed 61 focused tests covering echo,
recognition, interruption, and exact Calendar approval and RCS review.
Both new echo regressions failed against the earlier wheel as expected.
Lint, format, typing, compile and dependency checks passed. All 156
runtime files in the new wheel matched source. Owner disabled, $0.

```powershell
$wheel = Get-Item .vance/wheels/phone-fixed-echo-fit/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$fixed = @('--source','wheel','--model','.vance/vosk-acoustic-window/6','--waveforms','.vance/interruption-baseline-waveforms.json','--echo','fixed','--echo-ms','640','--echo-gain','0.35')
$cases = @('--case','quiet','--case','correction','--case','backchannel','--case','injected-assistant-echo','--case','continuous-noise')
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @fixed @cases --repeat 1 --output .vance/NEW-fixed-echo-controls.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py @fixed --repeat 2 --output .vance/NEW-fixed-echo-repeats.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
```

## Trace repeat prompts on the phone decoder

The isolated replay records the clean caller clip, the actual PCMU the
test client sent during the overlap, and the exact packet/reset/flush
sequence Vosk received after the host's audio processing. The fixture's
returned playback depends on when reply packets reach the client side
of the loopback and on when the stream clears. Identical caller and
reply hashes therefore establish the same source audio for the trial.
The hash after echo mixing establishes whether the presented clip was
also identical.

The probe replays each native input sequence into a fresh instance of
the same Vosk model and compares provisional text, final text and
reported word confidence. Only the known synthetic fixture text,
hashes, recognition outcomes and timing go into its report. Raw bytes
stay in process memory for the replay. The production phone host has
no trace hooks or new logging.

The initial returned-echo runs with Vosk cleared all 16 intended
interruptions. Across source and wheel, all eight Friday corrections
were exact single turns. The eight quiet requests yielded four repeat
prompts and four transcripts with “speak” substituted for the
fixture's “stay.” The older comparison mislabeled a “speak” transcript
as exact. The probe now grades admitted words against the canonical
fixture task, including the expected turn count.

The first wheel had three distinct mixed inputs for four quiet
attempts and four distinct sequences at the decoder. Refeeding its
exact native input sequences changed an early Vosk partial on each
quiet attempt. The replay matched all final output and word confidence
that the original decoder produced. One source run produced a repeat
prompt after final words “like conversation with” and a lowest word
confidence of 0.409.

| Packaged Vosk loopback | Fixture | Exact single turns | Repeat prompts | Onset to clear median / p95 |
| --- | --- | ---: | ---: | ---: |
| Returned playback, first wheel run | Quiet | 0/4 | 2 | 1,408 / 1,603 ms |
| Returned playback, first wheel run | Friday correction | 4/4 | 0 | 659 / 668 ms |
| Caller-only input during playback | Quiet | 4/4 | 0 | 548 / 563 ms |
| Caller-only input during playback | Friday correction | 4/4 | 0 | 713 / 760 ms |

The caller-only arm still received a reply on the signed socket and
delivered the original caller audio byte-for-byte. All eight trials
matched their native replays and recorded zero recognition recoveries.
A second returned-playback wheel series again delivered four exact
Friday corrections, two quiet substitutions and two quiet repeat
prompts. Both requested repeats followed decoder recovery before a
final transcript. In one of those runs recovery itself cleared
playback. A carrier clear, recognition-based clear, final transcript
and safely admitted turn each have their own evidence.

The next experiment needs a fixed echo packet schedule and both
negative controls and action checks. The timings above end at local
clear submission. Physical handset timing and delivery are open.
All 32 signed trials used synthetic audio and fixture accounts at $0.
Source and wheel each passed 59 focused checks covering echo,
recognition, interruption, and exact Calendar approval and RCS review.

```powershell
$model = '.vance/vosk-acoustic-window/6'
$clips = '.vance/interruption-baseline-waveforms.json'
$wheel = Get-Item .vance/wheels/quiet-repair-watch/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py --source wheel --model $model --waveforms $clips --repeat 4 --echo returned --output .vance/NEW-repeats-echo.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_recognition_repeats.py --source wheel --model $model --waveforms $clips --repeat 4 --echo caller-only --output .vance/NEW-repeats-caller.jsonl
```

## Keep the quiet interruption and its correction safe

The baseline trace follows the same signed PCMU through recognition,
endpointing and playback. In the Zipformer correction, the caller paused
for 880 ms between “wait” and “actually Friday.” The host reached its
720 ms quiet checkpoint with an empty transcript and ended the capture.
The final feed surfaced “wait” during finalization, leaving the second
phrase to open a separate turn. During the quiet overlap, the assistant's
own “for” appeared first and the filtered mixed capture later ended in
“short conversation.” The earlier gate treated the whole capture as echo.

During playback, the host now uses the existing 1,520 ms correction
window for an unresolved capture containing 120–500 ms of voiced input.
Normal turns keep their existing endpoint. The echo guard can ask the
caller to repeat when the finalized, filtered mixed capture begins with
echo and ends with two distinct new words. The ambiguous wording stays
out of the owner turn history and the action executor.

Source and wheel each replayed five matched signed PCMU cases per
decoder. Both decoders cleared for both intended interruptions and
kept playing through a nasal acknowledgment, injected assistant echo
and continuous noise. The clean caller and synthesized reply hashes
were identical across source, wheel and the overlapping baseline
cases.

| Signed loopback | Zipformer quiet overlap | Zipformer Friday correction | Vosk quiet overlap | Vosk Friday correction |
| --- | --- | --- | --- | --- |
| Source | Repeat at 3,025 ms | One turn at 1,181 ms | Repeat at 1,416 ms | One turn at 619 ms |
| Exact wheel | Repeat at 2,994 ms | One turn at 1,182 ms | “Speak” for “stay” at 1,369 ms | Repeat at 775 ms |

Times are estimated caller onset to clear submission, with one case
per cell. A repeat means the host generated a request to say it again
and kept the uncertain transcript out of history. Vosk's final wording
or confidence varied across runs. The configured phone decoder remains
Vosk. The alternate needs broader
speech coverage, faster clears and a full action rehearsal before it
can replace the current lane. The measured clears exceed the 300 ms
lab target.

In the packaged Vosk Calendar rehearsal, four caller turns and two
clears led to one approved Friday “Radio practice” event at 3–4 PM
Central. The Calendar fixture verified that event and returned matching
follow-up text. The independent local receive grader recognized the
expected words in four of five openings. The original review was
interrupted before enough words arrived to grade it. Physical handset
playback and delivery remain open. No live provider request or real
external write occurred. Owner disabled, $0.

Source and the exact wheel each passed 88 focused tests, including the
signed Calendar and RCS review fixtures. All 156 runtime files in the
wheel matched source. Lint, formatting, type, compile and dependency
checks passed.

```powershell
$baseline = '.vance/vosk-acoustic-window/6'
$alternate = '.vance/zipformer-lab/chunk16'
$samples = '.vance/interruption-baseline-waveforms.json'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/quiet-repair-watch
$wheel = Get-Item .vance/wheels/quiet-repair-watch/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_decoder_comparison.py --source wheel --vosk-model $baseline --zipformer-model $alternate --waveforms $samples --suite interruptions --output .vance/NEW-quiet-repair-wheel.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model $baseline --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
```

## Replay an alternate decoder through the signed phone host

The paired lab runner uses the existing six-frame Vosk model and the
local quantized Zipformer chunk-16 model. Both get the same synthetic
PCMU over the signed loopback carrier at 100 ms decoder feeds. The pause
suite uses 720 ms of host quiet. The interruption suite returns playback
packets under jitter and grades genuine caller speech and negative controls.
The recognition worker resets the lab adapter's stream between captures.
Its optional right context is appended only after the host ends capture.

| First packaged run | Exact single turns across clock and paused inputs | Decoder recoveries in those inputs | Genuine interruptions caught | False clears on negative controls |
| --- | ---: | ---: | ---: | ---: |
| Vosk | 4/8 | 2 | 2/2 | 0/3 |
| Zipformer | 5/8 | 1 | 1/2 | 1/3 |

All 13 input pairs had matching hashes. The exact-turn counts come from
regrading the saved transcripts with case and punctuation removed. The
first script graded capitalization literally and rejected the alternate's
uppercase text. The new driver uses the same lexical comparison for both
models. It still grades turn count and preserves the original transcripts.
The final source clock replay passed for both decoders.

Vosk cleared both intended interruptions with a median of 1,041 ms and
p95 of 1,337 ms from estimated onset to clear submission. Zipformer
cleared the Friday correction at 1,135 ms and missed the quiet request.
It also cleared a reply after a nasal acknowledgment transcribed as
“M M,” adding a caller turn. The capture had no aligned word scores.
The alternate split “wait, actually Friday” into two caller turns
and two clears. That split repeated in the later source and wheel runs.

The interruption gate now treats an isolated split hum with missing or
misaligned scores as ambiguous. Scored initials and resolved longer
phrases keep their usual interruption behavior. This rule acts during a
playback watch. The current phone decoder is Vosk. The quiet miss still
blocks acceptance of the alternate for playback control.

The earlier wheel failed the new regression for unscored “M M.”
The updated source replay preserved the complete reply on the same
backchannel and kept only the opening caller question in history.
Both decoders interrupted for the separate Friday correction on the
same input pair. The packaged follow-up repeats the backchannel,
correction and quiet request with the updated gate.
It retained the entire backchannel reply on both decoders. Vosk
caught both genuine interruptions. Zipformer again missed the quiet
request and split the Friday correction. The current packaged Vosk
Calendar call kept four caller turns and two clears, verified one
Friday event after exact approval and returned its matching text.

Sixteen standalone fixtures compared Zipformer finalization with and
without 500 ms of extra right context after the input ended. With
160 ms of synthetic input quiet, zero added context yielded 0/16 exact
transcripts and a 0.07 ms median flush. Adding context yielded 6/16
and 126 ms. With 720 ms of input quiet, the counts were 8/16 and
9/16, with flush medians of 0.08 and 109 ms. Faster finalization
lost wording in this corpus. The signed comparison uses the 500 ms
setting in the alternate lab adapter.

Source and the exact wheel each passed 86 focused regression tests,
including the signed Calendar and RCS review fixtures. All 156 runtime
files in the wheel matched source. Lint, formatting, targeted typing,
compilation and dependency checks passed. No carrier request or real
external write occurred. Owner disabled, $0.

```powershell
$baseline = '.vance/vosk-acoustic-window/6'
$alternate = '.vance/zipformer-lab/chunk16'
$samples = '.vance/interruption-baseline-waveforms.json'
$wheel = Get-Item .vance/wheels/split-nasal-watch/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_decoder_comparison.py --source wheel --vosk-model $baseline --zipformer-model $alternate --waveforms $samples --output .vance/NEW-decoder-comparison.jsonl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe .vance/probe-zipformer-final-context.py --output .vance/NEW-zipformer-final-context.jsonl
```

## Locate the phone decoder stalls inside Vosk

The decoder profiler replays the two synthetic endpoint voices and six
pinned Calendar utterances. It records the wall time for Vosk's
waveform processing and its transcript retrieval separately. Each arm
uses the same PCMU input and the six-frame acoustic setting. The second
arm narrows the decoding search from beam 10 to beam 8 and limits active
states to 2,000 from 3,000. Both arms use the same model weights.

| Offline model, 100 ms per feed | Exact fixtures | Waveform processing median / p95 / max | Transcript retrieval median / p95 / max |
| --- | ---: | ---: | ---: |
| Six-frame baseline | 14/16 | 20.6 / 305.6 / 828.9 ms | 0.10 / 0.39 / 7.45 ms |
| Narrower search | 14/16 | 20.3 / 308.3 / 902.7 ms | 0.11 / 0.50 / 4.34 ms |

Each arm has 736 decoder calls. Its final transcripts match the other
arm on all 16 inputs. Both interpret the two synthetic hesitations
as extra words. The narrower search offers no consistent wall-time
improvement at this sample size. The slow stage is waveform processing
in this replay, so accelerating transcript extraction would leave the
measured stalls in place.

The process CPU follow-up used four recovery-inducing inputs at both
packet sizes. The slowest 100 ms feed took 907 ms of wall time and
703 ms of CPU time. The slowest 40 ms feed took 650 ms of wall time
and 578 ms of CPU time. The feed cost was largely CPU work in these
observations. Shorter packets still had substantial stalls.

The signed replay used eight matched inputs per profile at 720 ms of
base quiet. Each produced two exact one-turn transcripts, split the two
840 ms pauses after the complete-sounding clock question and recovered
from one decoder overload. The first verified clock word reached the
client at 1,336.5 / 1,522 ms for the baseline and 1,328.5 / 1,432 ms for
the narrower search. Each pair is median / p95 with two clock samples.
The rest of the transcripts include wording errors and incomplete turns.

The narrower profile completed the full signed Calendar rehearsal.
It kept four caller turns and two clears, retired Thursday, verified
one Friday event after exact approval and returned the matching fixture
text. The clock, progress and verified-status openings were recognized
from the received client packets. The phone setting uses the existing
profile. Real carrier playback and recognition remain open.

The next lab gate is to compare an available local decoder with these
same recovery inputs at the production packet cadence. A candidate
needs to finish the pauses and preserve existing interruption controls
before entering the full Calendar comparison. The current evidence
defines a throughput failure and a separate endpoint quality failure.

The final source driver also completed one paired clock replay. Source
and wheel each passed 80 focused regression checks. All 156 packaged
runtime files matched source. Only the Vosk configuration differed
across the two 14-file model directories. Lint, formatting, targeted
typing, compilation and dependency checks passed. Owner disabled, $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$baseline = '.vance/vosk-acoustic-window/6'
$candidate = '.vance/phone-decoder-search/beam8-active2000'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_decoder_profile.py --model $baseline --model $candidate --calendar-pcmu .vance/asr-phone-isolation --output .vance/NEW-decoder-profile.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_decoder_profile.py --model $baseline --decode-ms 100 --decode-ms 40 --case unfinished-prefix-840 --case hesitation-640 --output .vance/NEW-decoder-cpu.jsonl
$wheel = Get-Item .vance/wheels/rcs-approved-action/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_endpoints.py --source wheel --model $baseline --compare-model $candidate --patience 720 --case clock --case complete-sounding-prefix-840 --case unfinished-prefix-840 --case hesitation-640 --output .vance/NEW-signed-decoder-profile.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model $candidate --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
```

## Compare short and long pauses at the phone endpoint

The signed replay compares 520, 720 and 920 ms of base quiet on the
same synthetic phone inputs. It uses warm Windows synthesis, the same
Vosk model and actual signed local WebSockets. The prompt with no pause
and two longer versions start with identical audio for “What time is
it?” The longer versions add “in Chicago” after 640 or 840 ms of quiet.
Two other cases pause after “in” and after “uh.” The fixture measures
pause length in 20 ms PCMU blocks and retains a 40 ms guard around each
splice. No work is dispatched in these short calls.

Each result records exact saved user turns, repeat prompts, clear
events and decoder recovery. Clock timing separates the first received
packet from the packet carrying the first verified word. The base quiet
is changed inside the synthetic test process. The separate window after
“wait” and the quiet window for decoder recovery use their normal values.

The exploratory source run overlapped the separate Calendar replay.
It produced repeat prompts as well as incomplete observations. The
packaged timing comparison used one phone job at a time and a bounded
3.6-second observation after the fixture input. Both reports preserve
the missed turns and exact input hashes. All 30 inputs matched between
the source and packaged runs.

| Isolated base quiet | Exact one-turn transcripts | Split turns | Repeat prompts from decoder recovery | Clock first verified word packet, median / p95 |
| --- | ---: | ---: | ---: | ---: |
| 520 ms | 4/10 | 1 | 1 | 1,234.5 / 1,365 ms, n=2 |
| 720 ms | 4/10 | 1 | 4 | 1,618 / 1,913 ms, n=2 |
| 920 ms | 5/10 | 0 | 4 | 1,709 / 1,709 ms, n=1 |

Both 520 and 720 ms split an 840 ms pause into a clock question
and a separate “in Chicago” turn. In the exploratory run, 520 ms
split one 640 ms pause as well. The 920 ms lane produced no split in
this sample. One of its two clock inputs needed a repeat. A separate
set of single-turn recognitions had wording differences from the
fixture. The clock timing samples include only verified openings.

The isolated calls recorded nine decoder recoveries. One decoder
feed took 895 ms in a call with 12 ms peak media lag at the host.
These cases show a different failure boundary from completing a
turn during a pause. With the shorter setting, the median time to the
first verified word exceeded one second and only four of ten transcripts
matched in one turn.

The packaged 720 ms Calendar rehearsal verified one exact Friday event
and returned the matching fixture text. Three attempts at 520 ms stopped
before approval. In the traced attempt, the endpoint finalized “wait
actually Friday this week” after 580 ms of quiet. “Same time” entered
as its own turn and interrupted the replacement review, so the expected
approval and verification sequence could not continue. The fixture
retains that trace along with the two earlier failures.

The phone default is 720 ms. The next lab experiment should profile
the decoder feeds on the same recovery-inducing clips. Compare
changes to how frames reach the decoder while grading the complete
turn, first-word arrival, recovery and interruption independently.
The acoustic interruption target and physical handset verification
remain open.

Source and wheel each passed 80 focused regression tests. Lint,
formatting, targeted typing, compilation and dependency checks passed.
The owner pilot stayed disabled and spending was $0.

```powershell
$model = '.vance/vosk-acoustic-window/6'
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_endpoints.py --source source --model $model --output .vance/NEW-phone-endpoints-source.jsonl
$wheel = Get-Item .vance/wheels/rcs-approved-action/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_endpoints.py --source wheel --model $model --output .vance/NEW-phone-endpoints-wheel.jsonl
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model $model --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 520
```

## Recognize the opening words received by the local phone client

The signed Calendar replay now grades the PCMU packets the loopback client
actually received. A separate Vosk decoder sees a bounded copy of each
received reply and checks a fixed opening phrase. The report maps each
recognized word boundary to the timestamp of the packet that contains it.
It separates first packet, first verified word end and complete opening.
Synthesis inputs and unreceived or cleared audio cannot contribute to the
grade. The grading record keeps timing and a pass or failure reason.

Speech replies use the estimated end of their own paced fixture input.
The progress notice instead starts at the fixture's verification hook.
Recording the input association also covers the case where a backchannel
starts before the previous reply submits any audio. Measurements use the
local client's receive clock and retrospective ASR alignment. Carrier
buffering, physical playback and human intelligibility still need evidence.

The normal replay begins the next clock question on receipt of the first
progress packet. A second setting waits for 1.4 seconds of that exact
packet stream before asking. This exposes how much of the update reaches
the client when the conversation allows time for it. Both settings retain
the correction, fresh exact approval, one verified Calendar write and the
matching fixture follow-up text.

Three source and three packaged calls used identical synthetic input
hashes, warm Windows synthesis and the local Vosk model. Each call
retired Thursday's proposal, approved the replacement by fixture SMS,
recorded one Friday Calendar event and produced the same follow-up text.
The progress update was graded while the Calendar verification remained
on hold.

| Reply | First packet | Packet containing first verified word end | Packet containing complete opening | Verified openings |
| --- | ---: | ---: | ---: | ---: |
| Original review, interrupted | 1,244 / 1,533 ms | — | — | 0/6 |
| Replacement review | 1,124 / 1,155 ms | 1,522 / 1,545 ms | 2,740 / 2,874 ms | 6/6 |
| Progress update from start of fixture verification | 2,196 / 2,328 ms | 2,602 / 2,734 ms | 3,336 / 3,531 ms | 6/6 |
| Clock question during verification | 982 / 1,179 ms | 1,311 / 1,491 ms | 1,709 / 1,850 ms | 6/6 |
| Verified status | 1,238 / 1,363 ms | 1,784 / 1,878 ms | 3,332 / 3,394 ms | 6/6 |

Each cell gives the median and nearest-rank p95. The clock question
used the local fast path with zero model calls. On the host clock, its
endpoint took 761 / 790 ms, endpoint to final transcript took 79 /
250 ms, and synthesis took 26 / 32 ms. The host and client estimate
the end of the input at different points, so their timings use separate
origins. The median passed one second by the first verified word end.
Twelve speech interruptions took 737 / 833 ms from estimated onset to
host clear submission. The recognized input accounted for 700 / 700 ms
of source audio. The host then took 15 / 31 ms from result ready to clear.

Both immediate-interruption runs received part of the progress notice
without verifying its opening phrase. The packaged overlap run began the
backchannel before the first review packet and retained the exact Friday
result. It graded the review against the original Thursday input.
The evidence preserves the unverified openings. The roughly 300 ms
acoustic stop target and the physical handset call remain open.
The next endpoint comparison should grade exact transcripts and first
word timing on matched complete turns, pauses inside a sentence and overlap.

The source and packaged regression suites each passed 195 checks.
The 156 shipped runtime files match the existing wheel byte for byte.
Lint, formatting, targeted mypy, compilation and dependency checks
passed. The owner pilot stayed disabled and spending was $0.

```powershell
$model = '.vance/vosk-acoustic-window/6'
$suite = @('test_pilot_render_grade','test_pilot_bandwidth_voice','test_pilot_voice_interruption','test_pilot_voice_endpoint','test_pilot_phone_echo','test_pilot_recognition_worker','test_pilot_windows_phone_synth')
$env:PYTHONPATH = '.;prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -m unittest -q @suite
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source source --model $model --analysis off --grade-openings --progress-audio-ms 1400
$wheel = Get-Item .vance/wheels/rcs-approved-action/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -m unittest -q @suite
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model $model --analysis off --grade-openings --progress-audio-ms 1400
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model $model --analysis off --grade-openings --acknowledged-correction .vance/interruption-baseline-waveforms.json --resume-during-reply
```

## Brief clicks during automatic turn finish

One high-energy block late in a pause used to restart the full silence
window. In automatic capture, after 250 ms of quiet, the browser now
invalidates a pending end decision immediately on new activity. It waits
for 24 ms of sustained activity before restarting the window. An isolated
click postpones the next check briefly, and the browser still sends its
PCM to the recognizer. Sustained quiet speech restarts the window too.
Manual Finish and the server's transcript and context checks still apply.

The matched native test used an isolated Chrome profile, a generated
stream into the actual AudioWorklet, a loopback Vosk connection, and the
same warm Butler clock reply. The noisy input adds five 5 ms synthetic
clicks after the last speech signal. The Windows capture received render
audio only from the owned Chrome process. An independent Vosk pass verified
the opening words in the render. The starting clock is the estimated end
of the scheduled fixture signal. All 12 samples had the exact transcript,
reply and saved playback acknowledgment. Each cell is median / nearest-rank
p95 in milliseconds, with three samples per input and implementation.

| Input and boundary | Previous wheel | Updated source |
| --- | ---: | ---: |
| Clean, Finish | 1,103 / 1,106 | 1,102 / 1,106 |
| Clean, first render signal | 1,369 / 1,435 | 1,360 / 1,377 |
| Clicks, Finish | 2,567 / 2,567 | 1,130 / 1,130 |
| Clicks, first render signal | 2,818 / 2,831 | 1,388 / 1,401 |
| Clicks, end of first independently verified word | 2,938 / 2,951 | 1,508 / 1,521 |

The separate browser-source replay used the actual loopback recognizer
and 18 turns. All 16 default turns kept their full inputs, including the
quiet and 1.4-second pause cases. With keyboard impulses, the new client
finished 1,300 ms sooner and kept the same transcript. The explicit
500 ms trial still cut off the long pause. The 2,000 ms trial kept it.
The delayed-reply scenario verified one progress notice followed by the
replacement response. It used a controlled local delay.

The initial replay was blocked by recognition preparation, and a second
run completed the audio matrix but missed the short progress observation
window. The driver now waits for actual recognition readiness and uses
a longer injected progress delay for the lab's one-second idle poll.
Eight browser suites passed 98 checks. The full pilot passed 976 tests
with two scheduler skips. The wheel passed 106 checks and matched all
150 package paths.

These timings describe one synthetic question and a digital render stream.
Default automatic finish still exceeds one second here. Acoustic listening,
actual phone timing, and the full approved call remain open. Both native
sessions closed their render worker and browser. Live requests and spending
were zero.

The next timing comparison needs participant speech with pauses and
overlap, plus the verified Calendar tool-wait flow. The clean automatic
path still spends about 1.1 seconds in the silence window before decoding
finishes and synthesis starts.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.vance\activity-env\Scripts\python.exe ops/probe_voice_turns.py --private-directory .vance/FRESH-endpoint-turns --synthetic-bundle .vance/voice-evaluation-verified --synthetic-clean .vance/voice-lab-synthetic.wav --asr-model .vance/assets/vosk-model-small-en-us-0.15 --baseline b3f5358 --seconds 300
```

Use `ops/probe_voice_turns.mjs` with the new fixture directory. The isolated
Chrome procedure is in `.vance/probe-endpoint-click-render.py`. Its baseline
imports the previous wheel, and its current lane imports the source. Use
fresh output directories to preserve prior reports.

## Independently recognized words in the local render stream

An isolated Chrome profile sent a paced synthetic clock question through
VANCE's authenticated loopback browser, Vosk and the Butler clock reply.
Chrome used an installed local English voice. A Windows process-loopback
capture was scoped to that Chrome process and its children. Render samples
stayed in a bounded in-memory window, and the report kept timings.
[Application loopback capture](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/).

A fresh offline recognizer verified the exact opening `the time is` from the
rendered bytes. Once that opening matched, the grader reported the end sample
of its first word and of the whole opening. These positions measure words in
the digital render independently of browser synthesis callbacks. The input
microphone, physical speaker and listener-rated intelligibility remain
separate acceptance checks.

The first six captures played and journaled the exact reply, but this host
returned zero for device positions across adjacent loopback packets. A second
attempt also rejected the assumption that per-packet QPC times would stay on
an exact 10 ms grid. The corrected probe rejects timestamp and discontinuity
flags, checks time order, and maps each recognized word boundary to its own
packet's timestamp and sample offset. It retains spacing variation in the
report. A bracketed DevTools query aligns the browser's monotonic clock to
the Windows counter. [Audio packet timestamp contract](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-getbuffer).

### Warm clock replies

The input was the same synthetic `What time is it?` waveform in all nine
runs. The earlier file had about 845 ms of trailing silence. The warm probe
trimmed it to 120 ms beyond the 20 ms RMS-based signal-end estimate and
verified that the complete question survived the trim. The ASR alignment of
the final input word ended about 60 ms after that energy threshold. A typed
style preview warmed Chrome's voice before the measured runs. Scripted
Finish sent the capture as soon as the trimmed fixture arrived. Both automatic
lanes used the shipping end-check policy and a synthetic worklet completion.

| Stage | Scripted Finish | Explicit 500 ms | Default 1,100 ms |
| --- | ---: | ---: | ---: |
| Input signal end to Finish | 120.2 / 120.7 ms | 618.3 / 627.7 ms | 1,631.0 / 1,632.2 ms |
| Finish to final transcript | 47.7 / 94.8 ms | 36.7 / 38.6 ms | 37.8 / 40.2 ms |
| Final transcript to reply text | 66.3 / 67.5 ms | 60.0 / 68.8 ms | 65.0 / 79.4 ms |
| Reply text to synthesis request | 1.7 / 1.7 ms | 1.1 / 1.9 ms | 1.2 / 1.2 ms |
| Synthesis request to first render signal | 292.7 / 296.3 ms | 289.0 / 293.8 ms | 280.8 / 285.9 ms |
| Input signal end to first render signal | 524.7 / 579.8 ms | 1,007.0 / 1,018.3 ms | 2,014.6 / 2,032.6 ms |
| Input signal end to first verified word end | 644.7 / 699.8 ms | 1,127.0 / 1,138.3 ms | 2,134.6 / 2,152.6 ms |
| Input signal end to verified three-word opening end | 1,124.7 / 1,179.8 ms | 1,607.0 / 1,618.3 ms | 2,614.6 / 2,632.6 ms |

Values are median and nearest-rank p95 with three samples per lane. Each run
had the exact input transcript and clock response, with nine exact playback
acknowledgments in SQLite. The render grader independently found the opening
in all nine. Model calls, tasks, live provider requests and spend were zero.
One earlier unprimed scripted run on the longer fixture took 2.73 seconds to
first render. Keep the cold and warm figures apart. These small samples use
the Windows digital stream and the known synthetic input clock.

A follow-up logged each end decision on two more exact replies. The explicit
setting finished on its first silence decision at 609 ms after the signal end.
The default returned `recognizer-pending` at 1,215 ms and `recognizer-settling`
at 1,414 ms, then allowed Finish at its third check at 1,614 ms. The next
endpoint experiment tested a bounded wait on [the same end check](#answer-the-same-end-check-after-decode).

### Reproduction

Use the existing local Vosk asset and the tracked scorer for a bounded synthetic
mono 16 kHz WAV. A verified report contains numeric boundaries and no decoded
word values. The owned-process trial uses private scripts under `.vance`
and saves only timings. Give new trials a fresh report directory.

All 54 focused tests passed. Using the actual installed Vosk asset, the scorer
accepted the expected question and rejected an opening that occurred later in
the clip, silence, and an audible tone.

```powershell
$env:PYTHONPATH = '.;.vance;prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/grade_voice_render.py --model .vance/assets/vosk-model-small-en-us-0.15 --synthetic-wav .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav --opening 'what time is it'
.\.venv\Scripts\python.exe .vance/probe-render-prefix-warm.py
.\.venv\Scripts\python.exe -m unittest test_pilot_render_grade test_pilot_local_voice test_pilot_recognition_worker test_pilot_voice_timing test_pilot_voice_endpoint -q
```

## Answer the same end check after decode

The authenticated local capture can keep one end check for up to 350 ms while
Vosk reaches its received-audio cursor. The result returns with the same check
ID and capture ID. A new recognized phrase makes the queued check stale.
Unfinished phrases and recognition settling remain part of the decision.
Manual Finish retires the queued check. Timeout gives the browser a retry
suggestion, and a replaced or expired check cannot later finish the capture.

The frozen wheel and updated source both ran the same six warm synthetic
clock requests through native Chrome, Vosk and Windows process-loopback
capture. Each default capture on the prior wheel received three end
decisions. On updated source the counts were one, two and one. The second
updated capture still needed a settling check. Every run had the exact input,
clock reply, independent rendered opening and playback journal. Both Chrome
and capture processes exited cleanly. No model calls, tasks, live provider
requests or spending occurred.

| Median / nearest-rank p95 | Default, prior | Default, updated | Explicit 500 ms, prior | Explicit 500 ms, updated |
| --- | ---: | ---: | ---: | ---: |
| Signal end to Finish | 1,626.1 / 1,640.2 ms | 1,222.0 / 1,413.2 ms | 645.1 / 695.8 ms | 620.9 / 628.7 ms |
| Signal end to first render | 2,114.5 / 2,166.4 ms | 1,612.5 / 1,852.5 ms | 1,156.6 / 1,212.5 ms | 1,058.8 / 1,095.3 ms |
| Signal end to first verified word end | 2,234.5 / 2,286.4 ms | 1,732.5 / 1,972.5 ms | 1,276.6 / 1,332.5 ms | 1,178.8 / 1,215.3 ms |

Each table cell uses three trials. The explicit lane returned one decision per
capture on both revisions. Absolute synthesis timings varied across runs. Both
updated automatic lanes remained above the one-second first-render target in
these samples. Human hearing and physical microphone and speaker timing
remain open.

All 254 source voice regression tests and 112 isolated wheel checks passed.
The wheel matched 143 source paths. Five browser source suites passed along
with a separate VM check that delivered the delayed response under its
original ID and observed one Finish.

```powershell
$env:PYTHONPATH = '.;.vance;prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_endpoint test_pilot_voice_capture test_pilot_local_voice test_pilot_recognition_worker -q
.\.venv\Scripts\python.exe .vance/probe-end-check-render.py current
```

The render script uses the existing ignored synthetic waveform and owned
Windows capture adapter. Select a fresh report directory for a new replay.

## Earlier callback and file-render evidence

Subsequent recognition/control work and its incomplete phone/noise pipeline
results are recorded in [recognition worker](recognition-worker.md).

The [browser interruption measurements](#recognized-interruptions-in-chrome)
below link real local ASR confirmation, synthesis cancellation and the
conversation journal.

Reference `5d3b0b9`. The full VANCE goal and Batches A/B/C remain open. This increment
measures software stages without treating callbacks, generated files or simulated
acknowledgments as sound heard. Owner runtime remains disabled; $0, SMS0, empty
public origin and the original uncertain SMS/provider403 are preserved.

## Browser and recognition measurements

The local lab's export is version 2. Each turn has a pinned monotonic origin and
an explicit origin label: last RMS activity, Finish request, typed submission, or
turn receipt when earlier timing is unavailable. RMS activity can include noise
and is not a semantic or acoustic end-of-speech annotation. Manual transcript
review followed by Send is a new typed input; its measurements do not pretend to
include the earlier microphone/review interval.

| Measurement | Actual boundary |
| --- | --- |
| `asr_feed_ms`, `asr_feed_calls` | Capture-local decoder feed/JSON work and count |
| `asr_flush_ms` | Final decoder result/reset work |
| `activity_to_finish_request_ms` | Last detected RMS activity to browser Finish |
| `finish_request_to_send_ms` | Finish request through worklet tail flush |
| `finish_send_to_transcript_ms` | Browser Finish send to final transcript receipt; includes transport/server work |
| `submit_to_turn_ms`, `turn_to_reply_ms` | Browser send/turn/reply event intervals |
| `model_ms`, `proposal_ms`, `reasoning_and_proposal_ms` | Existing host stages; no extra inference |
| `reply_to_synthesis_request_ms` | Reply receipt to first synthesis request |
| `synthesis_request_to_start_event_ms` | Synthesis request to engine start event, including any queue delay |
| `synthesis_start_to_first_word_event_ms` | First engine start to first word boundary callback |
| `synthesis_request_to_end_event_ms` | First synthesis request through last chunk's normal end callback |

The compatibility `synthesis_start_ms` field remains origin-to-start-event, not
isolated synthesis cost. `first_intelligible_audio_ms` and `acoustic_stop_ms` stay
null. Text-only replies produce no speech timing or playback acknowledgment.
Missing stages remain missing/null, never zero invented from a partial event.

Decoder counters reset with each new capture, survive the final flush for export,
and contain no transcript/audio. Only the matching final capture supplies them to
its automatic turn. Late captures cannot replace current measurements. Browser
exports copy bounded numeric stage fields; task receipts, arbitrary server timing
objects and rejected/raw model text are not copied into those measurements.
The existing activity view and permission/receipt logic retain their roles.

Stop still clears queued synthesis before network work and remains separate from
cancelling external actions. The archived prior browser source reproduces a timing
defect: a cancellation error callback records 20 ms, then a duplicate end callback
rewrites it as 120 ms. The new measurement retains the first Stop and first terminal
callback across duplicate callbacks and repeated Stop. This repairs accounting;
it does not prove a 20-ms acoustic playback stop or change external work state.

## Native software-path experiment

The owned private `profile-speech-path.py` and `speech-path-probe.py` archive their
exact source and reuse pinned Qwen3-4B, the signed CPU runtime and the existing
Vosk model. Synthetic Windows TTS inputs travel through the actual authenticated
loopback WebSocket, capture framing, Vosk, shared conversation/reasoner and reply
transport. No owner configuration, provider secret or dispatch worker is loaded.
Three fixture connector contracts match the earlier selected reply benchmark;
this is not full-catalog or tool-assisted performance acceptance.

Packets are paced until each source frame would be available, then explicitly
finished. No automatic endpoint policy is graded here. The last input sample above
the fixture threshold is an annotated signal end, not human-rated speech completion.
Client and server traces use the same process monotonic clock to split Finish send
to server receive, server processing to final transcript send, and final send to
client receipt. These are instrumented loopback boundaries, not carrier timing.

Successful reply text is rendered to a 16-kHz mono signed-16-bit WAV using the
existing installed voice. `render_voice_eval.ps1 -MetricsPath` optionally records
request-to-WAV-completion time without text or playback. The metrics target must
be a new JSON file in the output directory; it cannot overwrite a WAV or prior
metrics. Renderer subprocess wall time is separate and includes process startup.
This file-rendering baseline is not the browser synthesis engine's timing and
cannot establish first audible/intelligible audio. No file is played and no
playback acknowledgment is sent. Unplayed assistant text must remain out of history.

Successful samples retain transcript accuracy, decoder counts, model timing,
transport boundaries and WAV hashes/duration. Capture failures retain available
capture state; pre-failure decoder timing is not yet exported. Failures are kept
separately and never silently retried or mixed into successful latency samples.

The first native attempt times out before any model request and then encounters
a temporary-database cleanup error. Its read-only state copy has no turns, messages
or tasks. A separate decoder/fixture-reasoner diagnostic completes a greeting but
returns a capture failure on the clock clip. The probe ignores that event and
waits until timeout; that diagnostic's failed capture has four accepted frames.
The exact capture-failure cause and the first native stall's cause remain unproved.
Neither is identified with the older watch/stale-media failures.

The corrected probe persists its fixture DB and metadata trace, handles capture
errors immediately, and retains one authenticated conversation connection across
turns. It completes all eight samples: four greetings and four clock questions,
with eight exact transcripts, four actual model POSTs, no tasks/provider effects
and no unplayed assistant history. This is a distinct successful experiment, not
proof that the earlier failures cannot recur. Different connection lifecycle and
uncontrolled host/cache conditions prevent a causal attribution.

| Actual software boundary | Median / p95 | n |
| --- | ---: | ---: |
| Decoder feed work over each input | 109.887 / 641.685 ms | 8 |
| Decoder final flush/reset | 12.465 / 18.595 ms | 8 |
| Client Finish send to server receive | 4.109 / 12.274 ms | 8 |
| Server Finish receive to final transcript send | 13.796 / 20.705 ms | 8 |
| Final transcript send to client receive | 0.636 / 0.706 ms | 8 |
| Reply send to client receive | 0.915 / 1.431 ms | 8 |
| Warm greeting Finish send to reply | 7.344 / 8.291 s | 3 |
| Clock Finish send to reply, inference-free | 67.323 / 74.224 ms | 4 |
| Warm greeting synthesis to WAV completion | 13.999 / 15.242 ms | 3 |
| Clock synthesis to WAV completion | 11.932 / 25.342 ms | 4 |
| Warm greeting signal end to validated WAV | 8.681 / 9.648 s | 3 |
| Clock signal end to validated WAV | 1.183 / 1.235 s | 4 |

These are nearest-rank p95s from small samples, not population tails. The fresh
model process's first inference takes 51.234 seconds; its Finish-to-reply interval
is 51.348 seconds and remains included in the four-attempt greeting report.
Warm figures explicitly exclude only that first request. Vosk model load is
451.787 ms and connection/decoder setup 183.636 ms, before per-turn measurements.
The native source ZIP matches all 50 recorded files; both owned model wrappers
exit 0 with ports closed, including the failed first experiment.

The greeting fixtures include about 703 ms between annotated signal end and
explicit Finish. The warm greeting renderer subprocess adds a median 631.505 ms,
including PowerShell startup; neither is isolated browser synthesis cost. Decoder
feed work overlaps streaming input and must not simply be added to post-Finish
latency. Ordinary conversation is predominantly delayed by inference in these
samples. No under-one-second first-audio or acoustic interruption acceptance is
established, and no meaningful tool wait or connected action is exercised here.

## Verification and reproduction

- Idle Python regression: 699 collected, 697 passed/two existing scheduler skips,
  339.554 seconds. The model experiment starts only after that run terminates.
- Seven browser source-VM suites: 66 groups pass. The four new groups repeat in
  three fresh kernels, 12 observations; these use synthetic clocks and no browser.
- Two decoder tests repeat three times, 6/6, with real HTTP/native inference
  forbidden. Focused decoder/capture22/22, 4.248 seconds; actual isolated wheel
  decoder/capture22/22, 3.895 seconds. All 43 packaged Python/JS/HTML files match.
- Ruff/format, changed runtime typing, compile and dependency checks pass. Whole
  pilot mypy retains the same 57 pre-existing diagnostics.
- Actual local renderer test produces a nonzero mono16k WAV and diagnostics;
  invalid-WAV metrics targets and existing metrics are rejected before overwrite.
  Initial Node command lookup, unsupported `process`/module-query test attempts
  and corrected explicit archived-source reproduction remain separately recorded.

Use the existing Python environment with `PYTHONPATH=prototype;prototype/tests`:
`python -m unittest test_pilot_voice_timing test_pilot_voice_capture -v`, and the
full `test_pilot*.py` discovery command. Run `node ops/test_voice_timing.mjs` plus
the other six existing browser suites using an available Node runtime; the current
environment uses the provided Node REPL because `node` is not on shell PATH.
These are source-VM tests with mocked browser media/playback, not browser automation.
Private native helpers, inputs, outputs, trace/report and source ZIP make the exact
local experiment inspectable without committing generated audio or session tokens.

## Recognized interruptions in Chrome

The voice lab cancels local synthesis first and sends the browser's latest
cumulative word-boundary prefix before retiring the request. Request-based
cancellation is still available when the browser has yet to receive a turn
generation. Its reply reports whether history and the interruption journal
were saved. Speech recognized after normal playback continues the same
capture and leaves the completed turn's timing intact.

Synthetic recordings from the earlier interruption comparison were paced
through the shipping browser's binary framing and the authenticated loopback
server. Real Vosk recognized the inputs. Installed local Chrome speech ran
muted using a fixed reply fixture. Its word-boundary and cancellation events
were checked against the SQLite journal. The owner microphone, system-wide
audio, foundation model and provider services remained unused.

The browser and socket tests reproduce three problems on `8b999fc`. A
confirmed turn after playback added stop metrics to the finished reply.
Manual Stop sent request cancellation before the last prefix could be
saved. Request-based cancellation omitted persistence status when SQLite
was busy.

An additional matched browser test holds the SQLite writer lock until
a positive prefix acknowledgment fails, then releases it before Stop.
The test pauses the isolated synthesis engine after that failed write to
hold the word-boundary position. These contention trials grade the saved
sequence and do not enter the interruption timing sample.

Both baseline contention trials lost the latest prefix. The updated
browser saved the exact prefix in all three repeats and cleared the
unplayed reply. The busy request-based Python fixture also confirms that
the stop takes effect and reports the failed writes accurately.

The other 14 browser trials cover four recognized interruptions, six
negative cases, two button stops and two cases of speech after completion.
Each of the four interruptions and two button stops saved the latest
engine-confirmed prefix. The backchannel, injected assistant echo and
continuous noise had zero false stops in six trials. Speech after
completion left both finished replies and their metrics intact.

| Software boundary | Median / p95 | n |
| --- | ---: | ---: |
| Synthetic input start to browser confirmation observer | 862.9 / 951.7 ms | 4 |
| Source media admitted when Vosk confirmed | 800 / 900 ms | 4 |
| Synthetic input start to browser calling cancel | 862.7 / 951.7 ms | 4 |
| Browser cancel to engine terminal event after recognition | 0.35 / 0.80 ms | 4 |
| Button dispatch to browser calling cancel | 0.30 / 0.30 ms | 2 |
| Browser cancel to engine terminal event after the button | 0.50 / 0.60 ms | 2 |

The source clock includes any leading silence in the fixture, and p95
uses nearest rank. The wait for recognized words dominates the measured
software path. The engine ran muted. Speaker-output stop and human
intelligibility remain unmeasured. Windows Application Control blocked
the experimental process-only recorder before capture with error 4551.
The run ended without taking a system-wide capture. Microsoft documents
process-scoped capture and the audio packet clock. [Application loopback](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/) · [Packet clock](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-getbuffer)

In a separate offline replay, reducing Vosk feed size from 100 ms to
50 or 20 ms preserved all 22 expected decisions per size. This included
two repeats each of seven synthetic PCM clips and four phone-format
variants. Median/p95 source positions across 12 intended stops were
800/900, 775/900 and 760/880 ms respectively. The small gain leaves the
spoken interruption target open. Browser PCM and Vosk feeds stay at 100 ms.

Browser fixture commands use the ignored local assets and fresh output
directories. The first command compares Vosk behavior on synthetic input
through the actual browser. The second holds and releases the write lock
before issuing Stop. Source-VM tests and the Python contention suite
exercise the same contracts without a browser.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-browser-recognition-stop.py .vance/NEW-stop --repeat 2
.\.venv\Scripts\python.exe .vance/probe-browser-recognition-stop.py .vance/NEW-busy --contention --repeat 3
.\.venv\Scripts\python.exe .vance/probe-watch-frame-sizes.py .vance/NEW-frame-sizes.json
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_contention test_pilot_voice_interruption test_pilot_voice_capture -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-browser-interruption
```

The full pilot had 804 passes and two existing scheduler skips. Seven
browser source suites, 51 focused Python checks and 113 wheel checks
passed. The packaged run checks the current runtime and browser
asset bytes and repeats the busy request-cancellation regression six
times. Ruff, formatting, targeted typing, compilation and dependency
checks passed. Runtime stayed disabled and the original SMS journal
and configuration matched their protected hashes. There was no spend
or live provider traffic.

Wheel SHA-256: `e0265c0cb5ccfb2ac8b8e2cc44ab9f5b7e6d0b486a77ec87b211d4e721c13c5d`.

Actual microphone/native-browser playback, human listening/comfort, clean/phone/
tool-assisted latency targets, live Hume and the complete owner call/SMS flow
remain open. Preserve the earlier false-cutoff/keyboard-delay results, original
watch/stale-media investigations and all offline crew/production-scale gates.
Next reproduce capture failures with per-frame decoder/capture/control timing,
then extend the retained-session experiment to phone-quality, noisy and paused
fixtures. Keep the current model until an alternative demonstrates a quality and
latency advantage; do not optimize away freshness or permission checks.
