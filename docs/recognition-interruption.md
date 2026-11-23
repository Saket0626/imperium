# Recognition-confirmed local interruption

## Verify a phone interruption before any audio is sent

The during-synthesis replay now has a mode that renders distinct
original and follow-up replies. The receiver checks the exact ordered
audio on the authenticated socket. An interruption before submission
passes only when the receiver gets the complete replacement with zero
original bytes and zero clears. A clear after submission passes when an
original prefix precedes the clear and the full replacement follows it.
An acknowledgment passes when the original reply completes with no
replacement or clear. The driver also checks the caller-turn count and
rejects indistinguishable renders or mixed bytes across the boundary.

The previous replay used the same rendered text for both turns. It
counted a missing clear on the standalone correction as a miss. In the
matched updated replay, both standalone corrections passed as cancellations
before submission. The old render finished while the caller was speaking,
and the receiver got only the new reply. Both backchannel-to-Friday
sequences at a 600 ms gap received 1,280 original samples, one clear and
the complete replacement. All four acknowledgment and impulse controls
received the entire original reply.

A separate signed regression holds the original synthesizer until its
cancellation token is set. The synthesizer then deliberately returns
stale bytes. The receiver gets only the new reply and the conversation
retains the two exact caller turns. The fixture creates no actions.

One additional run with packet jitter reproduced all four outcomes.
Across the three continuation trials, the last original packet reached
the local client 31, 31 and 63 ms after the continuation began. The clear
arrived at 625, 625 and 641 ms. These times describe receipt of packets and
the clear on the local socket. Playback already buffered by the carrier or
speaker still needs direct measurement.

The separate Calendar rehearsal still made two clears, booked one exact
Friday event after approval and produced matching fixture text. Four
completed openings passed the receive grade. The interrupted original
review still lacks a complete opening grade.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
$probe = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json','--during-render','--finish-reply','--verify-render-replacement','--case','backchannel','--case','correction','--backchannel-gap','600','--backchannel-impulse')
& $python ops/probe_bandwidth_interruptions.py @probe --repeat 2
& $python ops/probe_bandwidth_interruptions.py @probe --jitter
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off --grade-openings --progress-audio-ms 1400
& $python -m unittest -q test_pilot_render_grade test_pilot_voice_interruption test_pilot_voice_service test_pilot_phone_echo test_pilot_recognition_worker test_pilot_voice_endpoint
& $python -m unittest -q -k before_submission -k during_synthesis -k backchannel -k streamed_correction -k streamed_calendar test_pilot_bandwidth_voice.BandwidthVoiceTests
```

The two native reports are `.vance/during-render-reply-boundary.json` and
`.vance/during-render-reply-jitter.json`. The first matched the earlier
caller and original render hashes in all eight observations. The previous
clear-only report remains available under `.vance/phone-backchannel-native-final.json`.
All 177 related packaged tests passed, including 28 signed phone cases.
The held-synthesizer regression passed three repeated runs. Lint,
formatting, targeted typing, compilation and dependencies passed. The
protected owner files and journal matched their saved hashes. Owner
runtime disabled, $0. The next acceptance check still needs to measure
audible stop and restart on an authorized physical call.

## Keep a backchannel from starting or extending a pause

The early hold already used after a nasal acknowledgment now uses the
phone media clock. Its voiced samples have to be fresh, arrive from after
playback resumed, and show no match from the playback echo filter. The
quiet timer follows the last observed source audio. A packet arriving
after that timer expires cannot revive the hold. During the hold the host
keeps unsent reply audio in order and resumes from that position.
Recognition still controls the carrier clear and caller-turn admission.

A separate signed replay exposed a false clear in ordinary playback with
returned audio. Vosk offered “mmm,” then “mmm have,” and finalized
“mmm ohio” on the synthetic “mm-hm.” The new check keeps a known nasal
acknowledgment from clearing the reply when a lone added word changes on
finalization in a mixed capture. A stable extra word can still qualify
through the existing confidence check. Explicit interruption commands
keep their existing path. The check is scoped to one capture.

The earlier wheel started the reversible hold on late audio, audio from
before playback, and a residual already matched by the echo filter. It
also extended an expired hold. The updated tests reject those inputs,
pause on fresh continuation and resume without moving audio bytes. The
earlier gate cleared the revised nasal acknowledgment even with an
imprecise lone word. The updated tests preserve an explicit “wait” and a
stable, confident continuation.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-backchannel-evidence
$prior = (Get-Item .vance/wheels/post-review-model-context/*.whl).FullName
$wheel = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$heldout = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--activity','.vance/assets/silero-vad-066409f/silero_vad.onnx','--waveforms','.vance/interruption-baseline-waveforms.json','--return-echo')
$continuation = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json','--during-render','--finish-reply','--case','backchannel','--case','correction','--backchannel-gap','600','--backchannel-impulse')
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k yield_uses_fresh_audio -k mixed_nasal_acknowledgment test_pilot_bandwidth_voice.BandwidthVoiceTests test_pilot_voice_interruption
& $python .vance/probe-ordinary-phone-pause-heldout.py @heldout
& $python ops/probe_bandwidth_interruptions.py @continuation
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python .vance/probe-ordinary-phone-pause-heldout.py @heldout --repeat 2
& $python ops/probe_bandwidth_interruptions.py @continuation
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off --grade-openings --progress-audio-ms 1400
& $python -m unittest -q -k backchannel -k echo -k streamed_correction -k streamed_calendar -k mounted_keypad test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -m unittest -q test_pilot_privacy test_pilot_company_controls test_pilot_context_handoff test_pilot_voice_service test_pilot_local_voice
& $python -m unittest -q test_pilot_voice_interruption test_pilot_phone_echo test_pilot_recognition_worker test_pilot_voice_endpoint test_pilot_voice_capture test_pilot_voice_analysis
```

The held-out signed replay counted one false clear among three controls on
the previous wheel. Two updated repetitions completed the entire reply
on all six acknowledgment controls. All four intentional interruptions
cleared and reached the journal once. Caller and rendered-reply hashes
matched. Both builds paused for the 600 ms backchannel-to-Friday sequence
and kept it one turn. The isolated impulse completed playback. Both builds
admitted the standalone correction during synthesis without a carrier
clear, which the harness counted as a miss.

The separate Calendar call made two clears, wrote one exact Friday event
from 3 to 4 p.m. Central, and produced matching fixture text. The receiver
recognized four completed reply openings. The interrupted original review
still lacks a complete opening grade.

All 358 related packaged tests passed, including 24 signed voice cases.
The four focused tests passed three repeats. Lint, formatting, targeted
typing, compilation and dependencies passed. All 160 runtime files
matched source. The local reports are `.vance/fresh-phone-heldout-*` and
`.vance/phone-backchannel-*-final.json`. Protected owner files and the
journal matched their hashes. Owner runtime disabled, $0. The 300 ms
target and physical handset playback remain open. The next during-render
replay should distinguish the original reply bytes from the new turn's
reply when grading a stop before submission.

## Ask for fresh words on a weak correction after playback

The streaming phone path checks aligned recognition scores on an
explicit correction even after the previous reply finishes playing.
It recognizes the same revision cues as authenticated intake. A weak
correction gets the existing restatement prompt before it can enter
the conversation or alter the saved request. A positive acknowledgment
alone leaves the request waiting. The guard also preserves normal
control phrases such as “actually, talk slower.”

The signed loopback fixture finishes playback, admits a quiet-time
correction and then supplies a restatement. The previous build prepared
a Saturday review from the initial weak transcript. The new build
keeps the original Thursday request intact until a clear Friday
correction. It then retires Thursday, prepares one exact Friday review
and verifies the fixture appointment after fresh RCS approval. The
follow-up text matches the verified result. The weak and acknowledgment
turns create no work or owner transcript entry.

The local audio replay uses the same 8 kHz μ-law inputs in both arms.
Windows synthesis generated the synthetic caller and Vance audio.
Vosk supplied the final words and aligned confidence through the actual
signed socket. The first screened waveform's score rose above the
threshold in the socket replay. The subsequent comparison used the
same selected waveform across both builds. The recorded scores are
decoder observations and the test measures the local digital path.

Both baseline replays produced a Saturday proposal with zero write
attempts. Both updated replays held the weak input, kept the bare
acknowledgment out of history and verified one Friday appointment
after fresh review and approval. The minimum aligned score in the
initial transcript was about 0.52 across the four replays.

The package passed 425 tests, including 55 streaming cases. Both
focused checks passed three additional runs. All 160 runtime paths
matched source. Ruff, targeted typing, compilation and dependency
checks passed. Evidence is indexed in `.vance/phone-quiet-correction-evidence.json`.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$previous = (Get-Item .vance/wheels/home-rate-limit-restart/*.whl).FullName
$env:PYTHONPATH = "$previous;$parser;prototype/tests;ops"
& $python -m unittest -v -k uninterrupted_weak_correction test_pilot_bandwidth_voice

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-quiet-correction
$current = (Get-Item .vance/wheels/phone-quiet-correction/*.whl).FullName
foreach ($condition in @('baseline-a','current-a','current-b','baseline-b')) {
    $arm = ($condition -split '-')[0]
    $wheel = if ($arm -eq 'baseline') { $previous } else { $current }
    $env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
    & $python -u .vance/probe-quiet-correction.py $arm "FRESH-$condition"
}
$env:PYTHONPATH = "$current;$parser;prototype/tests;ops"
& $python -m unittest -q -k correction -k restatement -k readback -k handoff -k mounted_keypad test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_interruption test_pilot_voice_capture test_pilot_voice_endpoint test_pilot_recognition_worker test_pilot_phone_echo test_pilot_local_voice test_pilot_voice_service test_pilot_revisions test_pilot_calendar_plan test_pilot_context_handoff test_pilot_profiles
```

Physical playback and a carrier call heard by the owner remain open.
The owner service stayed disabled and spending was $0.

## Say noon and midnight in verified Calendar speech

Calendar replies say “noon” and “midnight” when a verified endpoint lands
exactly there in the account's display zone. Any unnamed endpoint in
that range has an explicit AM or PM. Midnight at the end of a cross-day
range keeps its date. Fractional times and both sides of a repeated daylight-saving hour
keep their exact clock and zone labels. The rendering happens after
receipt validation, so provider arguments and SMS time formatting are
independent of the spoken wording.

The fixture on `03f7978` used “8 a.m. to 12 p.m.” A Vosk replay of the
David voice recovered the busy period but lost the start of the checked
window. An isolated comparison used eight ranges with David and Zira
at 8 kHz μ-law and compared the previous wording, spelled-out day parts,
and explicit AM/PM. “8 AM to noon” recovered the window start and end
with both voices. Other recognition misses remained in the corpus,
including a time-zone word and part of a date on cross-midnight clips.
These are machine-decoded waveforms.

In two signed local call replays, the current wording recovered both
“busy from nine to ten a.m.” and “eight a.m. to noon Central Standard
Time.” The same synthetic input and Google/SMS fixtures were used
for both replays. The output voice changed. Each verified one exact
Calendar read with the matching follow-up text. From releasing the fixture
provider to receiving the first result packet, including the side answer,
the median was 3.97 s and the nearest-rank p95 was 4.17 s (n = 2).

The final wheel passed 22 streaming checks and 364 related tests. Six
exact clock cases covered noon, midnight, cross-day and fractional
boundaries. All 24 SMS receipt comparisons across three wording profiles
were byte-for-byte matches to the prior build. All 160 packaged runtime
files matched source. Ruff and targeted typing passed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/spoken-calendar-boundaries
$wheel = (Get-Item .vance/wheels/spoken-calendar-boundaries/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_receipts test_pilot_calendar_plan test_pilot_google test_pilot_local_voice test_pilot_reply_evidence test_pilot_voice_service test_pilot_revisions test_pilot_status_benchmark test_pilot_voice_intake_time
& $python -m unittest -q -k streamed_calendar_result -k streamed_progress -k streamed_correction -k streamed_status -k spoken_calendar -k available_clock test_pilot_bandwidth_voice
& $python -u .vance/probe-spoken-calendar-boundaries.py
& $python -u .vance/compare-calendar-range-pronunciation.py
& $python -u .vance/compare-calendar-range-uppercase.py
```

The private evidence index is `.vance/spoken-calendar-boundaries-evidence.json`.
The owner runtime stayed disabled and spending was $0. A call heard on
the owner's handset and the outbound Bandwidth 403 remain open.

## Speak the saved Calendar result after a side answer

On a PIN-authenticated streaming call, the active availability check
can give one spoken result after the current answer. The call watches
the original owner turn and exact action across an unrelated question.
An active capture, a pending turn or existing playback gets priority.
The notice uses the saved Google Calendar receipt and the caller's
current wording and voice settings.

The host rechecks the same receipt before submitting audio and between
chunks. It drops a changed receipt before playback and clears queued
audio if the receipt changes after submission. An interruption after
the first chunk keeps the result quiet for the rest of the call. A
request for the saved status is still available. The notice stays out
of conversation history. The carrier interface supplies no proof of
what the caller heard.

The packaged `d4096d4` baseline gave the clock answer but timed out
waiting for the Calendar result. The updated fixture runs perform one
exact FreeBusy read after an authenticated SMS approval of a delivered
review. They cover the side-answer order, receipt withdrawal during
synthesis, receipt withdrawal during playback, and a spoken “Wait.”
The result text matches the fixture response and its signed delivery
callbacks settle the exact owner message. Speech interruption and
withdrawal issue no additional Calendar requests.

The phone lab uses 8 kHz μ-law speech replay on an authenticated local
WebSocket. Real Vosk decodes the synthetic input, Windows SAPI renders
the replies and the fixture compares received audio to the synthesis
bytes. In the first replay, the saved-status wording put the window
before the busy period. Vosk recovered the hours and decoded “busy”
as “lizzie.” The foreground renderer now puts the result first in the
caller’s wording profile, then states the checked range and any omitted
busy periods. Explicit requests for an older saved result still use
the existing status wording.

Both final replays recovered “you're busy from nine to ten a.m.” Vosk
misrecognized “eight a.m.” in the subsequent checked range in both
replays. The result audio was 11.95 seconds, down from 15.19 seconds
in the first replay. From releasing the fixture provider to receiving
the first result packet, including the clock answer and its audio
guard, the median was 3.76 s and p95 was 3.83 s (n = 2, nearest rank).
Result synthesis took 25.03 ms median and 26.39 ms p95. These timings
measure the local transport and synthetic audio.

The final wheel passed 16 streaming phone checks and 404 related
tests. All 160 runtime files matched source. Ruff, targeted typing
and dependency checks passed.

The owner runtime remains disabled. The outbound Bandwidth 403 and
earlier uncertain SMS are preserved. Actual call and handset delivery
remain open. No live provider request or spending occurred.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/carrier-calendar-result-ready
$wheel = (Get-Item .vance/wheels/carrier-calendar-result-ready/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k streamed_calendar_result -k progress -k mounted_keypad -k same_call -k streamed_listen -k streamed_correction test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_receipts test_pilot_local_voice test_pilot_reply_evidence test_pilot_voice_service test_pilot_voice_interruption test_pilot_context_handoff test_pilot_presence test_pilot_privacy test_pilot_calendar_plan
& $python -u .vance/probe-carrier-calendar-result.py 2
```

The evidence index is `.vance/carrier-calendar-result-evidence-index.json`.

## Stop a streaming reply from the keypad

The PIN-authenticated Bandwidth streaming route can opt into a keypad
stop. Press `*` while VANCE is speaking to clear that reply. The
media socket stays open for the next utterance. The stop clears queued
speech and resets the current capture while it briefly retains the
returned-audio guard. Scheduled work keeps its own state.

The route issues an offer-scoped callback credential after PIN
authentication. Bandwidth documents an asynchronous keypad callback
through `StartGather`. Its streaming WebSocket carries audio and the
playback clear. The callback transfers a fresh star press to the
matching active media loop. That loop checks authorization and the
current playback start before clearing. A two-second freshness bound
and per-offer ordering keep late and duplicate events out of later
replies. The activity receipt counts local keypad clears and stores no
digit transcript. [Bandwidth StartGather](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/startGather/)
· [DTMF callback](https://dev.bandwidth.com/docs/voice/programmable-voice/webhooks/dtmf/)
· [Stream format](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/startStream/).

The socket fixture kept audio playing for a different key, a stale
callback, a duplicate, an authenticated event for a different offer,
and a delayed press from before the current reply. Wrong-call and
wrong-route credentials were refused. Two fresh presses cleared the
respective replies. A separate scheduled task retained its journal state.
The exact wheel repeated this scenario three times with fixture
transcripts and once with Vosk and Windows SAPI. All eight fresh presses
cleared the expected reply. Measured from initiating the fixture HTTP POST
to receiving the clear on the local WebSocket, the median was 25.4 ms
and p95 was 33.0 ms. The Vosk/SAPI run took 6.7 and 12.5 ms. Actual
key-to-callback transport and speaker silence still need a handset test.

For spoken interruption, a matched offline replay used the same 35
synthetic clips, six-frame Vosk model and ordinary lexical gate at
three decoder packet sizes. Times start at the estimated voiced frame.
This grade counts leading false control words. It leaves ordinary
conversational interruption decisions to the full voice tests.

| Decoder packets | Correct controls | False control words | Correct by 300 ms | Median / p95 source time |
| --- | ---: | ---: | ---: | ---: |
| 100 ms | 12/14 | 0/21 | 0 | 670 / 780 ms |
| 40 ms | 12/14 | 0/21 | 0 | 630 / 740 ms |
| 20 ms | 12/14 | 0/21 | 0 | 620 / 720 ms |

The keypad mode is available only when
`voice.bandwidth_ingress.streaming.keypad_stop` is true. The next live
check pairs the authenticated carrier callback and clear with observed
playback stop on the same handset.

All 447 distinct related packaged tests passed. All 159 runtime files
in the wheel matched source. Ruff, format, targeted typing, compilation
and dependency checks passed.

The local evidence is indexed in `.vance/keypad-stop-evidence-index.json`.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/keypad-stop-final
$wheel = (Get-Item .vance/wheels/keypad-stop-final/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k mounted_keypad -k mounted_pin test_pilot_bandwidth_voice
& $python .vance/probe-keypad-stop-timing.py .vance/NEW-keypad-timing.json
& $python .vance/compare-six-interrupt-window.py .vance/NEW-interrupt-window.json
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_voice_service test_pilot_voice_interruption test_pilot_phone_echo test_pilot_voice_capture test_pilot_recognition_worker test_pilot_revisions test_pilot_privacy test_pilot_presence test_pilot_context_handoff
& $python -m unittest -q -k mounted -k keypad -k media -k streamed_listen -k streamed_correction test_pilot_bandwidth_voice
```

## Answer a side question before the Calendar update

The existing signed Calendar replay can now ask for the time before
the first progress update. With the previous wheel, the clock answer
arrived but the next audio timed out while Google verification was
held. The prior reply generation had retired the watch on that
specific action.

The streamed phone call retains one action watch across unrelated
turns. When verification is still running, the next update identifies
the Calendar request. The message binds to the original owner turn
and action and uses the current voice generation for playback. Before
sending audio it checks the current context, live lease and whether
the work still needs a result. “Just listen,” leaving the conversation
and a text handoff retire the spoken watch. The fixture for “just
listen” verifies silence during the hold, one approved Calendar
write and the matching follow-up.

The replay applies a Friday correction, sends the exact new review
for approval, holds a local verification read while the caller asks
for the time, and reports the Friday result after verification. The
receipt, exact fixture Calendar event and text all have the same
window. Measurements below concern packets and local waveform
recognition. A physical call, actual handset delivery and human
listening remain open.

Three packaged replays used identical input waveforms, local Vosk
recognition and Windows synthesis. Analysis was off. For each row,
n = 3 and the nearest-rank p95 is the largest observed value.

| Measure | Median | p95 |
| --- | ---: | ---: |
| Clock input end to first reply packet | 817 ms | 832 ms |
| Clock input end to packet containing the first recognized word | 1,113 ms | 1,113 ms |
| Held verification start to first Calendar progress packet | 6,141 ms | 6,172 ms |
| Held verification start to packet containing the first recognized progress word | 6,500 ms | 6,516 ms |
| Clock reply synthesis | 11.2 ms | 12.8 ms |
| Calendar progress synthesis | 25.0 ms | 27.7 ms |
| Estimated correction onset to clear submission | 638 ms | 643 ms |

All three calls verified the clock, progress and final status
openings. The first review in each call was interrupted before the
local grader had enough words. The recognized clock and clear
observations remain above the initial lab targets. The owner
runtime stayed disabled, the saved HTTP 403 was preserved, and no
live provider requests or spending occurred.

All 691 distinct tests passed from the wheel. The three focused
checks passed on three repeats. Ruff, targeted mypy, compilation and
dependency checks passed. All 158 packaged runtime files matched
source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-work-continuation
$wheel = (Get-Item .vance/wheels/voice-work-continuation/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off --grade-openings --clock-before-progress --endpoint-ms 720
& $python -m unittest -q -k progress_follows_an_unrelated_question -k listen_request_silences_progress -k streamed_progress_is_withdrawn test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_voice_interruption test_pilot_voice_analysis test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_contention test_pilot_voice_intake_time
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_profiles test_pilot_reply_evidence test_pilot_service
```

The evidence index is `.vance/voice-work-continuation-evidence-index.json`.

## Compare early phone interruption cues without changing playback

The signed 8 kHz μ-law replays use the five overlapping-speech holdouts,
a return of the assistant's own audio and continuous noise. Each input
ran twice, with reversed case order on the second pass. The test retains
up to six seconds of aligned raw and echo-filtered PCM in memory while
the first reply has audio left to submit. No audio is saved. Local
activity and lexical inference run offline on those exact 16 kHz frames
after the call. Vosk controls the actual clear and transcript admission
throughout the live loopback.

The activity comparison uses 32 ms Silero windows with a 0.65 threshold
and a consecutive run of three or eight windows. A lexical candidate
requires the same leading control or the same two distinct new words in
two consecutive Zipformer observations. It also requires three voiced
windows in the last 256 ms. The timing records how much source audio
was available for the decision. A positive cue only counts when its
support starts at or after the fixture's first voiced caller packet.

| Offline cue | Genuine cues | By 300 ms | False cues | Source median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Unfiltered activity, 96 ms | 0/6 | 0/6 | 8/8 | — |
| Filtered activity, 96 ms | 6/6 | 6/6 | 4/8 | 104 / 136 ms |
| Filtered activity, 256 ms | 6/6 | 6/6 | 4/8 | 264 / 296 ms |
| Filtered activity with Zipformer 20m words | 2/6 | 0/6 | 0/8 | 1,448 / 1,448 ms |
| Filtered activity with Zipformer chunk16 words | 2/6 | 0/6 | 0/8 | 1,512 / 1,512 ms |

The unfiltered activity streak began before caller onset in every
positive case. Filtering rejected return-only audio and noise with
returned audio. Both filtered thresholds still flagged the four
acknowledgment controls, including the keyboard case. Both Zipformer
variants supplied words only on the quiet overlapping request. Neither
variant produced a qualifying leading control on any clip. The
largest per-trial window inference p95 was 0.37 ms for Silero,
8.40 ms for Zipformer 20m, and 17.05 ms for chunk16.

All eight negative calls completed playback. All six positives
received the existing repeat prompt, with only the opening user
turn in history. The ten overlapping trials matched the previous
input, returned-audio and mixed-signal hashes and playback grades.
The candidate cues were identical across repetitions. One final run
reproduced all seven cases with the CLI's aggregate output. This evidence
keeps the candidate cues in the lab.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = Get-Item .vance/wheels/phone-mixed-holdout/*.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
$env:OPENBLAS_NUM_THREADS = '1'
& $python ops/probe_phone_interruptions_shadow.py --model .vance/vosk-acoustic-window/6 --activity-model .vance/assets/silero-vad-066409f/silero_vad.onnx --zipformer .vance/zipformer-lab/20m --zipformer .vance/zipformer-lab/chunk16 --waveforms .vance/interruption-baseline-waveforms.json --output .vance/NEW-phone-shadow.jsonl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
& $python -m unittest -q test_pilot_voice_activity test_pilot_recognition_worker test_pilot_voice_interruption test_pilot_phone_echo
```

All 85 packaged checks passed, along with lint, formatting, targeted
typing, compilation and dependency checks. The signed inputs, model
fingerprints and run summaries are indexed in
`.vance/phone-shadow-holdout-evidence-index.json`.
The timings measure source position and offline inference per window.
Handset playback and actual carrier stop timing still require separate
evidence. The owner runtime stayed disabled and spending was $0.

## Ask for a repeat after stable divergence in overlapping phone speech

The signed holdout overlays two distinct installed voices on a local
PCMU call. It adds packet jitter and returns a fixed 640 ms prefix of the
assistant's own audio at lower volume with a 20 ms gap and catch-up.
The positive inputs are a quiet request over a short aside and a Friday
correction over the same second voice at two gains. The negative inputs
are overlapping acknowledgments and a pair of impulse packets after a
backchannel. The runner separately grades the clear, the exact recorded
words, and whether an entire repeat prompt reaches the loopback client.

On the previous wheel, all three Vosk settings missed both quiet
requests. A diagnostic replay on each model found the same final
substitution, “you only got a lot for a second.” The first recognized
word, “you,” had matched the reply. The rest stabilized on wording
unrelated to both the intended request and the assistant's output.
Each model asked for a repeat on both versions of the Friday correction
in both runs. Both negative cases let playback finish in every run.

The gate now allows a finalized, stable divergence to ask for a repeat
when the capture was marked as possible echo and also contains measured
mixed playback. The previous partial and final words must match. The
opening shares a word with the reply, the final has at least six words
and four distinct words outside the compared playback text. A short
fragment, a changing partial or the echoed reply itself stays on the
ordinary path. A repeat does not adopt the ambiguous wording into
assistant context or an action. It cannot establish which person spoke.

The final six-frame wheel repeated the ten calls with matching input,
returned audio and mixed-signal digests. Both quiet misses became full
repeat prompts, with clears observed at the loopback client after 2,515
and 2,547 ms from the first voiced fixture packet. The four Friday
inputs still requested a repeat, and all four negative replies
completed. No overlapping transcript was saved as a caller turn. Four
additional clipped or quieter return-only calls produced zero clears
and zero additional turns. The new fallback still takes substantially
longer than the 300 ms initial target.

## Compare decoder settings on two full Calendar calls

The pre-fix wheel ran a normal correction and a correction after a
backchannel with each decoder setting. Each call used the same inputs
as the other settings for its scenario. The fixture required a new
exact SMS approval, played a real tool-wait update during a held local
verification and verified one Friday event at 3–4 p.m. Central.
The received follow-up text matched that receipt.

| Acoustic chunk | Standard clear times, ms | Backchannel clear times, ms |
| --- | ---: | ---: |
| Six frames | 611, 733 | 1,729, 704 |
| Three frames | 732, 700 | 1,734, 716 |
| Nine frames | 627, 718 | 1,725, 705 |
| Final six-frame wheel | | 1,743, 711 |

The first backchannel time includes the pause in the input. Each timed
cell has two clear observations from one fixture call. The final wheel
matched the corrected payload and follow-up text with one fixture write.
The alternate settings remain in the lab. These tests measure the local
socket. Some runs shared the machine with other fixture checks.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = Get-Item .vance/wheels/phone-spoken-reference/*.whl
$env:PYTHONPATH = $prior.FullName + ';prototype/tests;ops'
$corpus = '.vance/interruption-baseline-waveforms.json'
& $python ops/probe_phone_decoder_holdout.py --model .vance/vosk-acoustic-window/6 --model .vance/vosk-acoustic-window/3 --model .vance/vosk-acoustic-window/9 --waveforms $corpus --output .vance/NEW-phone-holdout-prior.jsonl
foreach ($chunk in 6,3,9) {
    $model = ".vance/vosk-acoustic-window/$chunk"
    & $python ops/probe_phone_work_conversation.py --source wheel --model $model --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
    & $python ops/probe_phone_work_conversation.py --source wheel --model $model --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720 --acknowledged-correction $corpus --resume-during-reply
}
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-mixed-holdout
$current = Get-Item .vance/wheels/phone-mixed-holdout/*.whl
$env:PYTHONPATH = $current.FullName + ';prototype/tests;ops'
$model = '.vance/vosk-acoustic-window/6'
& $python ops/probe_phone_decoder_holdout.py --model $model --waveforms $corpus --output .vance/NEW-phone-holdout-current.jsonl
& $python ops/probe_phone_work_conversation.py --source wheel --model $model --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720 --acknowledged-correction $corpus --resume-during-reply
& $python ops/probe_phone_echo.py --model $model --case clipped-echo --case quieter-echo --repeat 2
$env:PYTHONPATH += ';' + (Resolve-Path .vance/mac-typedstream).Path
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_interruption test_pilot_phone_echo test_pilot_recognition_worker test_pilot_recognition_preparation test_pilot_voice_service test_pilot_voice_capture test_pilot_local_voice test_pilot_voice_contention test_pilot_voice_analysis test_pilot_context_handoff test_pilot_company_controls
& $python -m unittest -q test_pilot_privacy test_pilot_revisions test_pilot_presence test_pilot_bandwidth_integration test_pilot_sms_parts
```

All 629 distinct packaged tests passed. Four focused gate tests passed
three packaged repetitions. Ruff, targeted mypy, compilation and
dependency checks passed. The wheel matched all 158 runtime files.

The owner runtime stayed disabled and spending was $0. The fixture and
runtime results are indexed in `.vance/phone-mixed-holdout-evidence-index.json`.
Acoustic playback, live carrier and the Bandwidth outbound 403 remain open.

## Compare against submitted speech during a phone interruption

The phone host now binds echo comparison to the reply submitted to the
carrier within the existing echo window. An earlier reply's expired words
cannot mask a genuine stop while the next response is being prepared.
If another reply begins while a capture is already open, its words may
explain later input as echo. The host records the first admitted sample
after submission and keeps that reference out of earlier decoder
results. This also applies to the final transcript and repeat prompt.

Two signed socket fixtures failed on the previous package.
Its earlier “Please wait for the update” masked a new “wait” during
synthesis. A reply that started during an acknowledgment then cleared when
the decoder returned that reply's own words. The updated fixtures cancelled
synthesis, produced the pause clarification, and preserved every byte of
the newly started reply during the echo case. Each wrote zero external
actions or messages.

The native pair used the same Windows SAPI PCMU and six-frame Vosk for
both wheels. The old wheel saved the opening and clock question, missed
“wait,” and continued the held response. The new wheel saved all three
turns, cancelled the in-flight speech and submitted a clear 605 ms after
estimated control onset. Vosk had processed 600 ms of audio after
estimated onset when it recognized the control. Handset playback timing
still needs a live listening test.

The new package also took the full signed Calendar fixture call through
a correction, exact SMS approval and a spoken tool-wait update. It
verified one Friday event from 3 to 4 p.m. Central and returned the
matching fixture follow-up text. Four of five openings were recognizable.
The interrupted review was too short to grade. The two socket clears
took 654 and 704 ms, and the clock reply's first recognized word packet
arrived 1,147 ms after estimated speech end.

## Recheck shorter Vosk acoustic chunks

The pre-fix wheel ran the same synthetic clips and rendered reply with
three, six and nine acoustic frames per chunk, fixed 100 ms decoder
feeds, returned audio and packet jitter. Each arm ran five inputs twice.
Both quiet requests and both Friday corrections produced exactly one
additional caller turn each. Every acknowledgment, injected echo and
continuous-noise case let the whole reply finish with no new turn.

| Vosk acoustic chunk | Genuine clears | False clears | Onset to socket clear median / p95 |
| --- | ---: | ---: | ---: |
| Six frames | 4/4 | 0/6 | 740 / 891 ms |
| Three frames | 4/4 | 0/6 | 677 / 735 ms |
| Nine frames | 4/4 | 0/6 | 662 / 751 ms |

These p95s are the largest of four positive observations per setting.
The sample provides a reason to test the alternatives with unseen mixes,
speaker overlap and full work conversations. All three exceeded the
300 ms target in these replays. Runtime decoder settings stay as configured.
The updated wheel repeated the six-frame arm on the same bytes. It
preserved the ten exact transcripts and completed all six negative
replies. Its four intended clears took 732 ms median and 861 ms p95.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-spoken-reference
$prior = Get-Item .vance/wheels/phone-context-switch/*.whl
$current = Get-Item .vance/wheels/phone-spoken-reference/*.whl
$env:PYTHONPATH = $prior.FullName + ';prototype/tests;ops'
foreach ($chunk in 6,3,9) {
    & $python ops/probe_bandwidth_interruptions.py --model ".vance/vosk-acoustic-window/$chunk" --waveforms .vance/interruption-baseline-waveforms.json --playing-onset --return-echo --finish-reply --jitter --repeat 2 --case quiet --case correction --case backchannel --case injected-assistant-echo --case continuous-noise
}
foreach ($wheel in $prior,$current) {
    $env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
    & $python .vance/probe-phone-spoken-reference.py
}
$env:PYTHONPATH = $current.FullName + ';prototype/tests;ops'
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
& $python ops/probe_bandwidth_interruptions.py --model .vance/vosk-acoustic-window/6 --waveforms .vance/interruption-baseline-waveforms.json --playing-onset --return-echo --finish-reply --jitter --repeat 2 --case quiet --case correction --case backchannel --case injected-assistant-echo --case continuous-noise
$env:PYTHONPATH += ';' + (Resolve-Path .vance/mac-typedstream).Path
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_context_handoff test_pilot_company_controls test_pilot_local_voice test_pilot_voice_analysis test_pilot_twilio_media test_pilot_voice_interruption test_pilot_phone_echo test_pilot_recognition_worker
& $python -m unittest -q test_pilot_privacy test_pilot_bandwidth_integration test_pilot_presence test_pilot_revisions test_pilot_sms_parts
```

All 616 distinct packaged tests passed. The nine focused tests passed
three packaged repetitions. Ruff, targeted mypy, compilation and
dependency checks passed. All 158 runtime files matched the wheel.

The evidence index is `.vance/phone-spoken-reference-evidence-index.json`.
The owner service stayed disabled and spending was $0. Live carrier and
listening acceptance remains open. The separate Bandwidth outbound SMS
403 still gates the next owner handset probe.

## Ask for a repeat if the final words may include playback

A partial transcript can stop a reply before the decoder has settled
on the words. The phone host now checks the final wording against the
playback reference captured when the caller started speaking. It also
keeps a capture marked as contaminated open until the usual endpoint.
Both cases use the existing, context-bound repeat prompt after quiet.
The ambiguous words stay out of conversation history, reasoning and
action review.

Two signed loopback cases reproduced the failure on the previous wheel.
In one, the decoder confirmed an interruption on a different partial,
then settled on wording from the assistant's reply. In the other, an
echo-like prefix led into a correction and the older host dropped that
capture immediately. The updated cases each produced one clear, one
spoken repeat request, no extra model request and zero external effects.
The correction and exact-approval regressions also passed.

The matched-origin probe returns one exact 8,000-byte PCMU prefix in one
call and feeds the same bytes during first-reply synthesis in another.
The returned arm starts after at least 240 ms of submitted playback and
checks that each packet arrived on the local WebSocket before sending
it back. The independent arm verifies that the client
has received zero reply bytes when input starts. It measures clears,
audio completion, matched echo frames, and saved caller turns separately.
This evidence uses synthetic speech and a loopback media transport.

Both wheels ran each condition twice with matching input and synthesized
reply hashes across all eight runs. The returned input matched 39 frames
per run, produced zero clears and left the reply complete. The independent
input matched zero frames and produced one clear and one repeat request
per run. Only the opening remained in the journal in either condition.
These outcomes distinguish an observed echo reference from independent
speech without establishing who is speaking. Real room audio and handset
timing are still open.

The source and exact wheel each passed 62 focused tests, and all 156
runtime files matched the shipped source. The separate packaged Calendar
replay verified one Friday fixture event after exact approval and the
matching follow-up text. Owner disabled, no provider requests, $0.

```powershell
$model = '.vance/vosk-acoustic-window/6'
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model $model --matched-origins --repeat 2 --jitter
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-matched-origin
$wheel = Get-Item .vance/wheels/phone-matched-origin/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model $model --matched-origins --repeat 2 --jitter
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --model $model --source wheel --analysis off
```

## Ask for a repeat when interruption audio has no returned echo

In the signed PCMU replay, both the names-and-times clip and the
code-switch clip interrupted playback. Vosk produced garbled
wording with weak aligned scores. The previous wheel saved both
transcripts because it had detected no returned assistant audio.

The phone host now checks aligned scores on every confirmed
interruption. The check runs after the playback gate and before
normal conversation intake. A weak transcript goes through the
existing repeat path. It supplies no words to history, reasoning
or action revision. Unscored input and ordinary uninterrupted
speech follow their existing paths.

The source replay and packaged replays with and without returned
echo requested a repeat for both garbled clips and retained the
clear Friday correction. Each replay matched the expected playback
behavior for four intended interruptions and three negative controls.
The ordinary speech and unaligned-score controls also passed.
Estimated onset to clear submission on the packaged loopback
was median 746 ms and p95 837 ms without echo, and median 869 ms
and p95 999 ms with echo (four samples per condition). These
measurements end at transport submission. The playback target
and what an owner actually hears still need live evidence.

Two synthetic SAPI voices were mixed into the caller audio, with
the second voice starting 220 ms after the first. The prior wheel
admitted blended wording at all three gains. The updated wheel
asked for a repeat at the strongest gain (0.90). The two lower
gains still reached history with blended words. The clean Friday
control continued in both wheels. These clips do not establish
which speaker is authorized.

The separate signed Calendar call still accepted the clean Friday
correction and verified one Friday event after fresh SMS approval.
The text follow-up matched the verified Calendar receipt.

The previous wheel failed both new weak-score cases without returned
echo. The source passed 34 focused tests and the candidate wheel
passed 35. The first broader wheel run hit a Windows SQLite temporary
file lock during cleanup. The isolated affected case and the full
215-test wheel rerun passed. Lint, formatting, dependency checks and
all 155 runtime path comparisons passed. Targeted mypy still reports
the same existing optional generation attribute diagnostic.

```powershell
$wheel = Get-Item .vance/wheels/phone-interruption-readback/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_bandwidth_voice test_pilot_voice_interruption test_pilot_revisions test_pilot_local_voice test_pilot_voice_service test_pilot_voice_analysis test_pilot_context_handoff test_pilot_profiles
$trace = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json','--playing-onset','--finish-reply')
.\.vance\activity-env\Scripts\python.exe .vance/trace-phone-final-word-alignment.py @trace
.\.vance\activity-env\Scripts\python.exe .vance/trace-phone-final-word-alignment.py @trace --return-echo
.\.vance\activity-env\Scripts\python.exe .vance/probe-phone-two-synthetic-speakers.py wheel
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json --resume-during-reply
```

The two-voice runner reuses the hashed PCMU inputs in its local
manifest. The protected SMS evidence hashes matched. The owner
runtime stayed disabled and spending was $0.

## Preserve word scores across finalized phone segments

In the signed code-switch replay, Vosk finalized “k a l can we
move the meeting to friday” on a feed result. It scored “move”
at 0.51. The final flush was empty. The previous phone host
kept the text across those two results but lost its scores, so
the unverified transcript entered normal intake.

The host now carries each finalized segment's scores alongside
its text until the capture ends. It checks for one decoder score
per recognized unit and one normalized word per unit. If any
segment lacks that alignment, the capture falls back to existing
unscored behavior. The scores remain local to the capture.
Partial recognition and playback clearing follow the existing
gate.

In the source replay, the code-switched input cleared playback
and produced a repeat prompt. Its incorrect wording stayed out
of the conversation journal. The unclear names-and-times input
still asked for a repeat, and the exact Friday correction
continued intact. This addresses confidence lost between decoder
segments. Code-switched recognition and real handset trials
remain open.

The exact wheel matched all 155 packaged source paths. Its
signed mixed-playback matrix kept all four intended clears
and zero false clears across three negative controls. The
code-switch and names-and-times inputs each requested one
repeat. A separate signed Calendar fixture accepted a clean
correction, required fresh approval and verified one Friday
event with matching follow-up. The wheel passed 242 tests.
The 22 focused source checks, lint, formatting, typing,
compilation and dependency checks passed. No live requests,
owner task disabled and $0.

```powershell
$traceArgs = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json','--playing-onset','--finish-reply','--return-echo')
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/trace-phone-final-word-alignment.py @traceArgs --case code-switch --case names --case correction
$wheel = Get-Item .vance/wheels/phone-segment-confidence/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/trace-phone-final-word-alignment.py @traceArgs
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json --resume-during-reply
```

## Honor a finalized hold on while the capture stays open

Two short synthetic “hold on” requests were clearing at about
2.1 seconds during returned phone playback. The signed trace showed
an exact two-word segment with scores of 1.0 on both words. The
interruption gate treated it as still partial because the larger
capture had yet to finish. The endpoint allowed its usual additional
time for a phrase ending in “on.”

Playback can now clear from that finalized segment when both words
score at least 0.90. An unscored partial still waits. Echo rejection
still runs first. The capture remains open so someone can finish
“actually, Friday” in the same turn. On its own, “hold on” takes
the local voice pause path and preserves the current action state.

| Same mixed phone audio and rendered reply | Previous clear receipt | Candidate source | Candidate wheel |
| --- | ---: | ---: | ---: |
| David “hold on” | 2094 ms | 1812 ms | 1796 ms |
| Zira “hold on” | 2156 ms | 1813 ms | 1828 ms |

These are local socket clear receipt times from the first voiced
fixture packet. The source and wheel retained all five intended
clears and let all three acknowledgment controls finish. In a
separate wheel comparison both voices continued to the Friday
correction after a one-second gap. The clear moved 531 and 468 ms
earlier, measured relative to the start of the second phrase.
Each yielded one clear and one correction turn. A matched replay
of the assistant saying “hold on” let its reply finish without a
clear. The Calendar wheel fixture used the new pause, exact Friday
correction, fresh approval and one verified write with matching
follow-up.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/trace-phone-pause-phrases.py
.\.vance\activity-env\Scripts\python.exe .vance/probe-phone-hold-continuations.py
$wheel = Get-Item .vance/wheels/early-final-phone-hold/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/trace-phone-pause-phrases.py
.\.vance\activity-env\Scripts\python.exe .vance/probe-phone-hold-continuations.py
.\.vance\activity-env\Scripts\python.exe .vance/probe-phone-hold-calendar.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off
```

The exact wheel matched all 155 packaged source paths and passed 241
focused tests on rerun. A browser priority-mute case errored in the
first run and passed in isolation on both revisions. Lint,
formatting, typing, compilation and dependency checks passed. The
timing improvement is specific to this finalized pause phrase.
The 300 ms target and actual acoustic stop on a handset remain open.

## Ask for a repeat before using a doubtful phone transcript

When someone speaks over returned playback, Vosk can hear that the
person has interrupted but miss a detail in what they said. The
previous build recognized a synthetic “Uh, make it Friday” as
“ah make it writing” and saved that wording as the caller's turn.
The final guessed word scored 0.66 in the diagnostic.

The phone capture remembers whether it overlapped with matched mixed
playback even after the old reply clears. Once recognition accepts
the interruption, the host checks the final aligned local word
scores. A multiword capture with a score below 0.75 on a substantive
word takes the repeat path. Fillers and certain weak opening words
are ignored. Brief acknowledgments still use the interruption gate.
The threshold is a lab heuristic and needs testing with real callers
and varied lines. This path requires aligned scores for the whole
accepted transcript.

The repeat uses the caller's voice and wording settings and the same
authenticated playback and context fences as the ordinary reply.
Only a context-bound turn record is created. The uncertain wording
and word scores never reach the model, revision parser, conversation
history, or action review. No text handoff or tool is queued. Existing
authorizations stay in force until the caller gives a clear new turn
or uses a separate action control. A context change can withdraw the
pending repeat.

The signed source replay cleared the five intended inputs and
preserved playback for all three acknowledgments. The old wrong
Friday transcript became one repeat prompt and stayed out of
history. The second Friday input was heard as “on Friday morning”
and continued normally. The separate Calendar fixture still passed
through a clear correction, fresh approval, one exact Friday
event and matching follow-up.

The wheel repeated both signed paths. It matched all 155 packaged
source paths and passed 270 focused tests. The 98-test source set
also passed. The original mixed-playback matrix retained four
intended clears and three complete negative controls. In that
matrix, one names-and-times clip triggered a repeat instead of its
previous garbled transcript. The code-switch clip's incorrect
opening still reached ordinary intake. Clear receipt timing was
861 ms median and 983 ms p95 across the four intended interruptions.
These lab results leave multilingual recognition, varied-line
calibration, and handset listening open.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-short-phone-recognition.py --mixed
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_revisions test_pilot_voice_interruption test_pilot_context_handoff test_pilot_profiles test_pilot_voice_intake_time -q
$wheel = Get-Item .vance/wheels/phone-transcript-readback/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-short-phone-recognition.py --mixed
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json --resume-during-reply
```

## Weak final recognition during mixed phone playback

Two signed local replays cut off a reply on short acknowledgments. The
partial “I'll have” counted as three words because the apostrophe split
the contraction. A separate trace collected final word scores with
Vosk's existing local decoder. “I hat” scored 0.38 and 0.21 in that
trace. “Mmm ohio” scored 0.96 on the filler and 0.68 on the other word.
The two installed voices both produced 1.0 on each word of “hold on.”
The trace enabled extra decoder detail for diagnosis. The candidate
enabled final word scores only.

The interruption gate treats contractions as one word. When a phone
capture includes confirmed mixed playback, a partial under three
words still needs a control. A final answer of that size with aligned
local scores needs a score of at least 0.75 on a non-filler word or
an explicit control. The narrow threshold is a lab heuristic. Word
scores can be wrong. The decoder keeps only the current result's
scores in memory, and the phone host uses them only when the result
covers the entire text under review. Capture resets clear the scores.
The assistant, tool executor and activity journals receive no scores.

| Same synthetic input and reply audio | Prior wheel | Candidate source | Candidate wheel (two passes) |
| --- | ---: | ---: | ---: |
| Acknowledgments that cleared playback | 2/3 | 0/3 | 0/6 |
| Intended interruptions that cleared playback | 5/5 | 5/5 | 10/10 |

The three candidate acknowledgments each let the same 50,472 reply
samples reach the client in order. Only the opening caller turn
entered history. The five positives include two “hold on” clips,
an explicit wait and two shorter Friday corrections with hesitations.
One Friday clip was mistranscribed as “ah make it writing” in both
builds. The four “hold on” clears in the candidate wheel took
2.09–2.19 seconds after the first voiced fixture packet. Explicit
wait took 0.80–0.81 seconds (n=2). The 300 ms target, real callers,
and actual acoustic stop still need evidence.

The private driver `.vance/probe-short-phone-recognition.py` uses
the checked-in signed replay and the installed David and Zira
voices. The reports retain exact input and reply hashes and scores
from synthetic audio only. Run the same driver against source or
an isolated wheel by setting the import path.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-short-phone-recognition.py --mixed
$wheel = Get-Item .vance/wheels/short-phone-recognition/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-short-phone-recognition.py --mixed --repeat 2
```

The exact wheel passed 203 focused tests with all 155 package paths
matching source. A source run timed out waiting for a status fixture.
That case, the mounted listener and the confidence regressions passed
in the focused rerun. The first source run also exposed the mounted
fixture's old constructor signature, which now verifies that the
production factory opts in to word scores. Lint, formatting,
compilation and dependency checks passed. The sole typing diagnostic
in the affected service was reproduced against the prior source.

The original mixed-playback wheel matrix retained all four intended
clears and let all three negative controls finish. Clear timing in
that matrix was 877 ms median and 951 ms p95 (n=4). The identical
second-speaker waveform and the caller repeating the assistant's
exact words still expose the known attribution limits. The scored
wheel also ran the signed Calendar fixture with a correction, tool
wait and fresh review. The fixture recorded one verified Friday
event at 3:00 PM CST and a follow-up text with the same details.
Actual handset hearing and outbound delivery remain open.

## Ordinary playback pause experiment

The signed local replay started the reply before the caller stimulus.
It used post-filter audio, Vosk, the existing Silero activity worker,
and Windows synthesis. The test adapter could withhold one sequence of
outgoing packets briefly and then resume the same queue. Recognition
still controlled the clear. The activity worker received synthetic
frames only and did not control the work executor.

| Returned-packet replay, five matched cases | Quiet input | Friday correction | Pauses on three negative controls |
| --- | --- | --- | ---: |
| Control with no added hold | Clear received at 860 ms | Clear received at 812 ms | 0/3 |
| Hold capped at 850 ms | First hold at 94 ms, clear at 860 ms | First hold at 94 ms, release at 672 ms, clear at 797 ms | 2/3 |
| Hold capped at 240 ms | First hold at 47 ms, release at 297 ms, clear at 875 ms | First hold at 110 ms, release at 375 ms, clear at 813 ms | 2/3 |

The timestamps use the client's first voiced fixture packet as their
reference. At the longer setting, both intended interruptions had sent
their last old packet before the hold at 63 ms. The correction sent more
old packets after release. The acknowledgment and injected echo entered
the longer hold for 781 and 859 ms. At the shorter setting the same two
controls paused for 250 and 266 ms. Continuous noise caused no hold in
these runs. This measures packet delivery around a pause. A temporary
gap does not meet the 300 ms sustained playback-stop target.

Every recorded first-reply sequence was an exact prefix of the rendered
audio. In the longer experiment the initial quiet tail expired before
one acknowledgment reply could finish. The matched control and shorter
hold used a reply-duration deadline and all three uncleared replies
reached the client byte-for-byte.

The published replay now records the first reply's received sample count
and hash, and asserts that its packets form the rendered prefix. Add
`--finish-reply` to let an uncleared reply finish under a bounded deadline.
On the existing exact wheel the two negative controls each received all
50,472 samples and the correction cleared once. None of these checks
measures sound at the handset.

A separate five-case replay used two installed synthetic voices for
“yes”, “uh-huh”, “mm-hm”, “hold on a moment” and a Friday correction.
Both intended interruptions cleared in both arms. The short hold
paused on all three acknowledgments. Vosk mistook two acknowledgments
for new turns in both arms, including the control with no hold. These
failures are separate from the earlier matched echo and noise controls.
The independent trace reproduced a clear on the partial “I'll have”
during “uh-huh” and on the final “mmm ohio” during “mm-hm”. Both had
matched mixed playback. The during-render probe still kept its isolated
acknowledgment and joined the 600 ms continuation into one repair turn.
The runtime retains recognition-confirmed interruption. On this evidence
an ordinary activity pause introduced audible-gap risk without a reliable
continued stop.

The `ordinary-phone-pause-*` evidence keeps exact stimulus and reply
hashes, recognition traces, the work-free signed test output and both
hold caps. The spectrum probe compares candidate acoustic features
against the initial and additional voices. It shows overlap between
acknowledgments and intentional controls in the early high-frequency
ratios. A separate intent cue needs evaluation before it can drive an
ordinary pause. The dedicated post-backchannel continuation behavior
remains available under its prior conditions.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$probe = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--activity','.vance/assets/silero-vad-066409f/silero_vad.onnx','--waveforms','.vance/interruption-baseline-waveforms.json','--return-echo')
$cases = @('--case','quiet','--case','correction','--case','backchannel','--case','injected-assistant-echo','--case','continuous-noise')
.\.vance\activity-env\Scripts\python.exe .vance/probe-ordinary-phone-pause-bounded.py @probe @cases
.\.vance\activity-env\Scripts\python.exe .vance/probe-ordinary-phone-pause-bounded.py @probe @cases --pause --hold-ms 240
.\.vance\activity-env\Scripts\python.exe .vance/probe-ordinary-phone-pause-heldout.py @probe
.\.vance\activity-env\Scripts\python.exe .vance/probe-ordinary-phone-pause-heldout.py @probe --pause --hold-ms 240
$wheel = Get-Item .vance/wheels/known-phone-echo-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --playing-onset --finish-reply --return-echo --case backchannel --case continuous-noise --case correction
```

The focused audio regressions passed all 36 tests. Ruff, formatting,
typing and compilation passed for the probe. The owner task stayed
disabled, the earlier SMS journal and runtime configuration hashes
matched, and there were zero external requests and $0 in spending.

## Match mixed phone playback across successive frames

At `05792d5`, the two remaining synthetic false clears mixed actual
returned reply packets with a brief acknowledgment and with continuous
noise. The trace marked the exact returned source sample and accounted
for the resampler's held input sample. In the noise case, several known
alignments explained 84–89% of incoming energy and had no exact 24-sign
anchor. The known acknowledgment alignment peaked at 61%. The original
strong match requires 99% explained energy. It matched no frames in
either replay.

The phone filter keeps the existing strong and continuation paths. If
those miss and NumPy is available, it finds a weaker fit within the
bounded submitted waveform. Subtraction requires a second observation
within 40 ms at the same delay and stream binding, with gains within 30%
of the larger estimate. The fit uses the smaller gain. A single weak
match leaves the audio intact. Reset discards its alignment and speech
timing evidence. `voice-lab` now includes the existing pinned NumPy
dependency. Hosts without NumPy keep their prior filter path.

The first correlation-only candidate removed the noise false clear. The
acknowledgment still cleared on the decoder's short partial “and then”.
The final text was “mm hum”. After a confirmed mixed return, the
recognition gate now lets a short non-control partial settle before
clearing. A leading control and a divergent longer or final phrase can
still qualify. A short genuine overlap can take longer to confirm.

| Signed local replay | Genuine clears | False clears | Median / p95 clear reception |
| --- | ---: | ---: | --- |
| Prior source, full returned-packet matrix | 4/4 | 2/3 | 718 / 766 ms, n=4 |
| Updated source, full dry matrix | 4/4 | 0/3 | 757 / 844 ms, n=4 |
| Updated source, full returned-packet matrix | 4/4 | 0/3 | 844 / 969 ms, n=4 |
| Updated wheel, correction and both mixed controls twice | 2/2 | 0/4 | 812 / 813 ms, n=2 |

The packaged repetitions each detected four mixed frames during the
correction, two during the acknowledgment and thirty during the noise
case. The full mixed source run measured at most 2.51 ms in a filter
call. Mixed replay clear reception was slower than the prior sample.
Packet timestamps describe the signed replay client. Audible carrier
playback and the 300 ms target remain open. The identical-waveform
speaker and verbatim repetition controls still cannot establish whom
the signal came from.

An isolated test checked that one weak fit leaves PCM unchanged, an
unrelated binding stays unmodified, and a confirmed fit reduces the
measured echo while preserving the competing input. The full packaged
Friday correction still required fresh review, verified one fixture
Calendar write and produced the matching text. Source passed 163 tests
and the exact wheel passed 201 with 155 source paths matched. The base
environment passed 35 tests with the new NumPy-specific test skipped.
The affected type check retained one prior host diagnostic. Lint,
format, compilation and dependency checks passed.

The probes used NumPy 2.4.6 in the existing local activity environment.
Baseline and candidate inputs and diagnostics are indexed privately. The
owner task stayed disabled, the prior SMS and config hashes matched, and
there were zero external provider requests and zero spending.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$vanceReplay = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json','--playing-onset')
.\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py @vanceReplay
.\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py @vanceReplay --return-echo
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/known-phone-echo-final
.\.vance\activity-env\Scripts\python.exe -u .vance/check-known-phone-echo-wheel.py
$wheel = Get-Item .vance/wheels/known-phone-echo-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py @vanceReplay --return-echo --case backchannel --case continuous-noise --case correction --repeat 2
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json --resume-during-reply
```

## Wait for clearer recognition after filtering playback echo

A signed phone replay started sending the reply before injecting the
preserved echo fixture. The prior gate cleared on a filtered partial
that started like the reply and misheard two of its early words. The
recognizer subsequently recovered the reply's wording. The premature
clear had already let that echo create a caller turn.

The gate now defers a two- to four-word partial that starts with a reply
word when waveform filtering touched the capture and no interruption
control is present. An unresolved short partial does not mark the capture
as contaminated. A divergent longer or final phrase can still qualify,
and a leading control such as “wait” can still clear immediately after
recognition. The extra evidence requirement can delay a genuinely short
ambiguous interruption after echo filtering.

The baseline and patched dry runs have identical input and reply PCMU
hashes for all seven primary cases. All four genuine interruptions
cleared in both runs. The three negative controls produced one false
clear before the change and zero after. The patched reply echo left
only the original caller turn. Clear reception stayed above 300 ms on
the four positives in both runs. The timing is measured at the local
socket boundary.

A separate Silero shadow compared residual playback samples after the
existing filter. Four consecutive 32 ms windows at 0.65 first qualified
at 133–165 ms of source audio on the four dry genuine inputs. The
backchannel and injected echo also qualified. The shadow never drove
playback and the change adds no activity model dependency.

The checked-in probe's `--playing-onset` mode timestamps the client's
first voiced input packet during already-started output. It can return
actual reply packets with `--return-echo`. Without a stop, the last-packet
metric reflects the reply continuing. Clear reception and the last
packet remain separate observations.

| Replay while audio was playing | Genuine clears | False clears | Median / p95 clear reception |
| --- | ---: | ---: | --- |
| Prior source, seven dry cases | 4/4 | 1/3 | 742 / 843 ms, n=4 |
| Updated source, same seven dry cases | 4/4 | 0/3 | 750 / 860 ms, n=4 |
| Updated wheel, correction and injected echo twice | 2/2 | 0/2 | 812 / 813 ms, n=2 |
| Prior source, seven cases with returned reply packets | 4/4 | 2/3 | 711 / 750 ms, n=4 |
| Updated source, same seven cases with returned packets | 4/4 | 2/3 | 718 / 766 ms, n=4 |

The mixed replays still falsely cleared on an acknowledgment and on
continuous noise. Both had zero matched filter frames. The identical
waveform speaker and reply-repetition probes remain limited. This change
fixes the reproduced filtered-echo failure. Actual carrier playback and
the roughly 300 ms target remain open.

The exact wheel also ran the signed Calendar call with an acknowledged
Friday correction during playback. The Thursday proposal was retired,
fresh exact approval preceded the single verified Friday fixture event,
and the fixture follow-up text matched. The call saved no heard-playback
claim. The owner runtime stayed disabled, prior SMS and config hashes
matched, live provider requests were zero, and spending was $0.
The focused source passed 161 tests and the exact wheel passed 199
with all 155 source paths matched. Ruff, formatting, compilation,
targeted typing and dependencies passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$vanceReplay = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json','--playing-onset')
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py @vanceReplay
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py @vanceReplay --return-echo
.\.venv\Scripts\python.exe -m unittest test_pilot_phone_echo test_pilot_bandwidth_voice test_pilot_recognition_worker test_pilot_voice_interruption test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_local_voice test_pilot_windows_phone_synth -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/playing-phone-echo-final
.\.venv\Scripts\python.exe -u .vance/check-playing-phone-echo-wheel.py
$wheel = Get-Item .vance/wheels/playing-phone-echo-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py @vanceReplay --case correction --case injected-assistant-echo --repeat 2
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json --resume-during-reply
```

The private `playing-phone-*` reports preserve the two baseline traces,
the matched input hashes, shadow activity, updated partials and package
replays. To evaluate the remaining mixed false clears, first measure how
much returned playback the filter matches under staggered noise and
acknowledgment fixtures.

## Yield already-started playback when the caller continues

After a settled acknowledgment releases a reply, the host arms one
short pause in packet submission. During the first second of that
reply, 80 ms of consecutive activity after echo filtering can trigger
the pause. Quiet for 260 ms lets the same audio resume in sequence.
The pause lasts at most 850 ms. Recognition still owns the explicit
clear and the accepted caller turn. The temporary hold affects packet
submission only, and the saved action and review follow their usual
authorization path.

The signed local replay times the actual send of the first continued
input packet, the last received old reply packet and the clear received
by the client. It exercises a 600 ms gap with and without returned
fixture playback. A standalone acknowledgment, continuous
noise and a brief synthesized click provide controls. A separate replay
returns actual clipped playback packets. These measurements describe
the loopback boundary. Carrier buffer drain and physical playback need
their own test.

| Build | Last old packet median / p95 | Clear median / p95 | Corrections |
| --- | --- | --- | ---: |
| Prior package | 641 / 641 ms | 665 / 672 ms | 4 |
| Updated source | 55 / 63 ms | 657 / 657 ms | 2 |
| Updated package | 32 / 46 ms | 672 / 672 ms | 4 |

Per continued correction the prior package sent 15–16 packets after
resumption. Both updated builds sent 1–2. Every correction stayed one
caller turn with one clear. The click and the three returned echo-only
conditions produced zero pauses and clears. The full signed Calendar
call activated the hold while reading the first proposal, cancelled
Thursday, confirmed one Friday event after fresh SMS approval, and
sent a matching fixture text.

Source passed 158 focused tests. The exact wheel passed 270 and matched
155 source paths. Lint, format, targeted typing, compilation and
dependency checks passed.

```powershell
$voiceArguments = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json','--during-render','--backchannel-gap','600','--backchannel-impulse','--case','backchannel','--case','continuous-noise','--repeat','2')
$env:PYTHONPATH = '.vance/wheels/phone-backchannel-echo-continuity/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py @voiceArguments
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py @voiceArguments --return-echo
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_phone_echo test_pilot_bandwidth_voice test_pilot_recognition_worker test_pilot_voice_interruption test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_local_voice test_pilot_windows_phone_synth -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-yield
$env:PYTHONPATH = '.vance/wheels/phone-yield/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py @voiceArguments
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py @voiceArguments --return-echo
.\.venv\Scripts\python.exe ops/probe_phone_echo.py --model .vance/assets/vosk-model-small-en-us-0.15 --held-backchannel .vance/interruption-baseline-waveforms.json --case echo --case quieter-echo --case clipped-echo
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json --resume-during-reply
```

## Remove clipped playback when the caller corrects a reply

The signed phone host already subtracts closely matched returned playback.
A clipped return can have the correct timing and sign pattern but fail the
linear-amplitude check. The host can now fit a symmetric clipping limit
when both extrema recur in the frame. It estimates the gain from the
unsaturated samples and accepts the fit only if it explains at least 99%
of observed frame energy under the existing bounded alignment search.
The predicted samples are clipped before 16 kHz interpolation and
subtracted from the incoming frame. The same recent submitted samples
and per-reply lifetime constrain both fits.

Mixed speech can break the sign pattern even when playback retains its
position and gain. After a strong waveform match, the host can check
that alignment at the new input sample position for up to 100 ms. Both
halves of the new frame must still support its predicted waveform. This
subtraction preserves the unrelated part of the signal. It
never extends the 100 ms window without a new strong match. Aggregate
counters distinguish clipped and continued matches. Alignment and raw
samples expire with the reply.

The native replay waits for a held “mm-hm,” then returns audio actually
received from the signed local socket. It repeats the exact and quieter
echo controls, the regular mixed correction and the clean caller. The
clipped controls saturate only the returned playback before combining it
with the caller. The caller said “wait actually Friday.” In the first
baseline replay the clipped mix yielded “playing it actually Friday.”
The first updated replay kept the full correction. The clipping-only build
still had a missed and a split ordinary overlap in its six-case replay.
The follow-on alignment test preserved the complete correction in all
three ordinary-overlap trials. A focused waveform check also tests
unrelated clipped input, caller residual and unrelated stream identity.

In the final source and package six-case matrix, all nine echo-only
trials produced zero clears and zero extra caller turns. The source and
package accepted all nine caller inputs with one clear and one intact
Friday correction apiece. In one package repetition both mixed cases
began at “actually” and omitted “wait.” The key words and repair
boundary survived. The largest waveform-processing sample in that
matrix was 2.47 ms on the package. The earlier package produced one
echo-only false clear and one split correction in the same 12-call
replay procedure.

The package also passed four replays with playback already in progress.
Both echo-only controls kept playing, and the two genuine interruptions
each produced a single clear and a Friday correction. Source passed 156
focused tests and the exact wheel passed 268, with 155 matching paths.
The full signed Calendar replay also required a fresh review, verified
one Friday fixture event and sent a matching fixture text.

```powershell
$echoCases = @('--case','echo','--case','quieter-echo','--case','clipped-echo','--case','overlap','--case','clipped-overlap','--case','caller')
$env:PYTHONPATH = '.vance/wheels/phone-backchannel/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_echo.py --model .vance/assets/vosk-model-small-en-us-0.15 --held-backchannel .vance/interruption-baseline-waveforms.json --repeat 2 @echoCases
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_phone_echo test_pilot_bandwidth_voice test_pilot_voice_interruption test_pilot_recognition_worker test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_local_voice test_pilot_windows_phone_synth -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-backchannel-echo-continuity
$env:PYTHONPATH = '.vance/wheels/phone-backchannel-echo-continuity/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_echo.py --model .vance/assets/vosk-model-small-en-us-0.15 --held-backchannel .vance/interruption-baseline-waveforms.json --repeat 2 @echoCases
.\.venv\Scripts\python.exe ops/probe_phone_echo.py --model .vance/assets/vosk-model-small-en-us-0.15
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json
```

## Distinguish a backchannel from a continued correction

A ready phone reply can resume before the ordinary 1.2-second deadline
after an isolated nasal acknowledgment. The recognizer must keep the
same wording across adjacent results and cover at least 480 ms of
quiet since the latest voiced frame the host has received. Hesitations
and captures marked as possible playback do not get an early release.
When voiced audio has already resumed after a pause and the recognizer
still sees the acknowledgment, the deadline can extend to 1.85 seconds
to let recognition catch up. Playback already in progress still uses
the existing clear path.

The correction intake recognizes an explicit spoken correction after a
leading acknowledgment. It keeps the full owner transcript and uses
the correction wording to select eligible recent work. The resulting
proposal still needs a fresh exact review. Playback timing and partial
recognition do not create or approve any external action.

The comparison keeps the archived backchannel, noise and correction
controls and adds synthetic “actually, Friday” after measured pause
lengths. The first version tried 360 ms of decoded quiet. It resumed
earlier on a standalone backchannel and sent more packets before clearing
the continued corrections after 480 and 600 ms gaps, so that version was
held back. The final comparison measures packet arrival at the local
client after the sender begins the continued input. That is a loopback
timing measurement. Carrier buffering and acoustic overlap need
independent listener evidence.

| Input | Prior package | Updated package |
| --- | --- | --- |
| Stand-alone backchannel hold (n=2 per build) | 1,203–1,219 ms | 1,109 ms in both |
| 120–480 ms gaps (n=8 per build) | 3–14 superseded packets after continued input | Zero superseded packets |
| 600 ms gap (n=2 per build) | 13–14 superseded packets after continued input | 14–15 superseded packets after continued input |

Both builds accepted all 12 intentional interruptions and had zero
false clears in four standalone backchannel or noise controls. Each
continued correction remained one caller turn. Longer gaps and
returned playback echo after early release need further replay. The
roughly 300 ms already-playing stop target and live carrier playback
remain open.

The previous wheel failed the signed Calendar regression at the
replacement proposal. The updated source and wheel each completed a
real local recognition and Windows speech replay of “mmm actually
Friday.” Each cancelled Thursday, verified one Friday event after a
fresh exact SMS approval, and returned the matching fixture text. Both
kept the spoken tool-wait update and the separate time question during
verification. The source passed 189 focused checks. The exact wheel
passed 266 and matched 155 source paths.

```powershell
$phoneCases = @('--case', 'backchannel', '--case', 'continuous-noise', '--case', 'correction', '--backchannel-gap', '120', '--backchannel-gap', '240', '--backchannel-gap', '360', '--backchannel-gap', '480', '--backchannel-gap', '600')
$env:PYTHONPATH = '.vance/wheels/phone-caller-first/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --during-render --repeat 2 @phoneCases
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_phone_echo test_pilot_recognition_worker test_pilot_voice_interruption test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_local_voice test_pilot_revisions test_pilot_windows_phone_synth -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-backchannel
$env:PYTHONPATH = '.vance/wheels/phone-backchannel/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --during-render --repeat 2 @phoneCases
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json
```

## Let an active caller finish before starting a reply

The signed Bandwidth stream checks for an active caller capture before
submitting the first audio packet of a regular reply. A capture can begin
while VANCE is reasoning or rendering. The ready reply now waits up to
1.2 seconds for that capture to resolve. Confirmed speech supersedes the
reply through the existing recognition and clear path. A backchannel
keeps the reply available. Continuous unrecognized noise can delay first
audio until the deadline. Later audio packets still use the existing pacing
and recognition-confirmed clear. Work progress keeps its own stricter
withdrawal rule while the caller is active.

The hold acts only on playback. It uses no cue to change a transcript,
cancel an external action or change permissions. At eventual submission
the existing generation and receipt checks still apply. The timing report
records the hold when audio starts. It also identifies a reply held and
cancelled with zero packets submitted.

The comparison releases the already rendered reply when the next caller
capture starts. Both builds receive the same preserved synthetic PCMU over
the signed loopback socket. Vosk and Windows speech are real local
components. The first reply and provider accounts are fixtures. The
separate already-playing run includes the archived assistant echo.

| Build | Interrupted reply packets submitted | Caller turns kept | False clears on backchannel or noise |
| --- | --- | ---: | ---: |
| Prior wheel `f7a7696` | 14–19 per interruption | 8/8 | 0/4 |
| Updated source | 0 across all eight | 8/8 | 0/4 |
| Updated wheel | 0 across all eight | 8/8 | 0/4 |

Backchannels and continuous noise delayed the first packet by
1,203–1,219 ms in the updated builds, including the socket poll.
That cost applies when the reply becomes ready during the active
capture. It is an open tuning point. The waveform hashes, synthesized
first reply hashes and accepted caller transcripts matched across all
36 trials. The names and code-switch fixtures still contain ASR errors.
The control event in these runs still took roughly 750–770 ms median.
The improvement is avoiding audio overlap at reply start.

When playback had already started, the exact wheel stopped for all four
intended interruptions and kept playing for the backchannel, archived
echo and continuous noise. Estimated onset-to-clear submission was
762 ms median and 869 ms p95 (n=4). The 300 ms target and actual carrier
clear-to-silence remain unverified.

The full packaged Calendar replay finished with two clears, four caller
turns, a spoken tool-wait update and one verified Friday fixture event.
The fixture SMS reported the same date, time range and time zone.
The next local comparison should try releasing the hold earlier for a
recognized backchannel with measured silence, including backchannels
followed by a correction.

The source suite passed 151 focused checks. The exact wheel passed
228 and matched 155 source paths.

```powershell
$callerCases = @('--case', 'quiet', '--case', 'correction', '--case', 'names', '--case', 'code-switch', '--case', 'backchannel', '--case', 'continuous-noise')
$env:PYTHONPATH = '.vance/wheels/google-publication/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --during-render --repeat 2 @callerCases
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --during-render --repeat 2 @callerCases
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_phone_echo test_pilot_recognition_worker test_pilot_voice_interruption test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_local_voice test_pilot_windows_phone_synth -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-caller-first
$env:PYTHONPATH = '.vance/wheels/phone-caller-first/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --during-render --repeat 2 @callerCases
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json @callerCases --case injected-assistant-echo
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off
```

## Filter a matching phone playback waveform

The signed Bandwidth stream keeps up to 8,000 recent μ-law source samples
from audio it actually submitted. It uses at most 1.25 seconds of
reference time for the current reply. A clear, new reply or stream close
discards the reference. The call path keeps only aggregate timing and
match counts in its report.

The filter compares the incoming decoded waveform with that reference
before speech detection and Vosk. It checks a bounded set of candidate
positions. A close match subtracts the fitted playback signal and keeps
the residual, including any remaining caller audio. Low-confidence
frames pass through. The existing recognition gate still owns clears
and the existing executor owns corrections and approval. The PCM packet
position remains the same, and the optional analysis sidecar sees the
same input as recognition.

Waveform subtraction can leave a broken echo. One archived replay
changed “we can talk” into “we get talked” before Vosk settled on
“we get talk.” When the filter has matched playback in that capture,
two ambiguous words or a provisional final word get time to resolve.
A reading with one changed interior word can still match playback when
the surrounding words agree. A contaminated capture can still clear
playback when it starts with a clear control such as “wait.” Ordinary
ambiguous speech in that capture is discarded before it reaches the
assistant, including after the endpoint.

The full local replay injects PCMU frames the client actually received.
It includes same-level playback, quieter requantized playback, a caller
correction mixed over playback, and a caller-only control. The old build
heard its own “Weight matters” as “wait matters” and accepted that as a
caller turn. The revised filter acts on the matching frames before Vosk.
Physical echo, speaker attribution, clipping and unfamiliar audio
paths still need live listening. The 300 ms interruption target is open.

In the matched replay, the old wheel cut off all four echo-only calls and
journaled each as speech. The new source and wheel each had zero cuts and
zero extra caller turns in those four calls. Each also accepted all four
caller speech fixtures, with one clear and the Friday correction per call.
In overlapping audio, Vosk sometimes began the correction at “actually”
and omitted “wait.” A separate exact-wheel Calendar replay still required
a fresh SMS approval, verified one Friday event and sent the matching
fixture text.

The archived echo that exposed damaged words passed three repeated source
trials and the exact wheel's preserved seven-waveform run. Earlier
intermediate failures stay in the private evidence record.
The largest measured matching time was 1.53 ms on source and 1.33 ms
on the wheel. In the preserved waveform run, genuine clear submission
took 824 ms median and 853 ms p95 (n=4).

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_echo.py --model .vance/assets/vosk-model-small-en-us-0.15 --repeat 2
.\.venv\Scripts\python.exe -m unittest test_pilot_phone_echo test_pilot_bandwidth_voice test_pilot_recognition_worker test_pilot_voice_interruption test_pilot_local_voice test_pilot_voice_analysis test_pilot_voice_endpoint test_pilot_windows_phone_synth -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-echo-confirm
$env:PYTHONPATH = '.vance/wheels/phone-echo-confirm/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_echo.py --model .vance/assets/vosk-model-small-en-us-0.15 --repeat 2
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off
```

## Locate delay before the clear

The Bandwidth host now records the source audio duration used for a
decision, the estimated delay from that source position to the decoder
result, and the local time from that result to clear submission. This
separates recognition from the socket control. The input sample time is
estimated from the μ-law stream and available frame positions.

Using the installed Vosk model, two synthetic Windows voices and phone
μ-law conversion, a grammar limited to “wait” and unknown words showed
the first “wait” partial after 280 ms on six explicit requests. The same
result occurred on all eight tested lookalike inputs, including “Weight matters,”
“Way too soon,” “Wake me later” and “What did you say?”. The unrestricted
recognizer exposed the explicit “wait” partial in 520 to 760 ms. A grammar
with competing near-sounding words missed all six explicit requests.
The phone keeps the existing recognition gate. The local comparison is
`.vance/compare-early-wait.py` with its output in
`.vance/compare-early-wait-initial.json`.

See [playback pacing](bandwidth-provider.md#keep-packet-pacing-through-late-socket-polls)
for the matched whole-call comparison and current clear timing. Carrier
clear-to-silence and human interruption feedback still need a live call.

The same seven primary phone waveforms yielded four genuine clears and
zero false clears. The paused correction produced one clear. Median
estimated onset-to-clear was 770 ms and p95 was 838 ms (n=4).
The second-speaker and exact-repeat counterexamples still apply.

## Keep a paused correction in one Bandwidth turn

Vosk on the Bandwidth loopback heard the preserved synthetic
“wait … actually Friday” clip as two owner turns with the original
endpoint. It sent two clear events. The host now gives a confirmed,
standalone “wait” another 800 ms of capture patience while the original
audio is already clearing. The continuation stays in the same utterance.
The signed Calendar fixture also sends a one-second gap between the
control and the new date. It still requires a fresh exact review and
checks the verified Friday event and matching text.

The phone host reuses the same recognition check for backchannels
whether a reply is playing or the stream is between turns. The
number of journaled owner turns therefore stays at zero for an
isolated synthetic “mm him” backchannel that Vosk uses for “mm-hm”.

The new runner uses real Vosk and warmed Windows synthesis over a
loopback Bandwidth media socket. It converts the preserved synthetic
16 kHz recordings to telephone μ-law. Timing starts at the first
voiced carrier frame estimate and ends when the clear command is
submitted to the socket. Each row below uses the same seven primary
waveforms with a prerecorded opening and fixture reply. P95 is the
nearest rank across four genuine interruptions.

| Arm | Genuine clears | False clears | Correction clears | Median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Prior behavior, 100 ms recognition packets | 4/4 | 0/3 | 2 | 746 / 823 ms |
| Updated wheel, 100 ms recognition packets | 4/4 | 0/3 | 1 | 762 / 838 ms |
| Updated source, 40 ms recognition packets | 4/4 | 0/3 | 1 | 731 / 791 ms |

The three primary negative inputs were a backchannel, injected
assistant echo, and continuous noise. The identical-waveform second
speaker still stopped playback, and a user repeating the exact reply
could still be missed. The one-sample-tail control passed in all
three arms. The shipped recognition packet size remains 100 ms.
The 40 ms experiment gained about 31 ms at the median in this one
pass and remained above the 300 ms target. Carrier clearing to
physical silence and listener comfort need a live test.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --decode-ms 40
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice_interruption test_pilot_local_voice test_pilot_recognition_worker test_pilot_voice_endpoint
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-interruption
$env:PYTHONPATH = '.vance/wheels/bandwidth-interruption/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --decode-ms 100
```

The source passed 114 checks. The exact wheel passed 163 and matched
154 paths. The owner runtime remained disabled with zero spend and
live provider requests.

The subsequent [local speech timing comparison](local-speech-activity.md) measures
a faster optional provider in shadow mode. It preserves this recognition gate and
reports backchannel/echo failures explicitly; it does not grant playback authority.

The [text-only reply check](#text-only-replies-and-echo) below tests the
same recorded words with speech enabled and disabled in the real browser.

This continues Batch B without accepting voice, phone or human comfort. The
[previous RMS failures](voice-capture-faults.md) remain preserved. All A/B/C and
the full goal stay open. No owner mic, live provider, new model inference, account
worker, public ingress or spending is used.

## Implemented path

The current local server advertises `vance-recognition-interruption-v1` and uses
the existing offline Vosk recognizer to confirm words before an opted-in browser
stops playback. `voice_interruption.py` is a bounded, replaceable text gate, not
speaker identification, emotion inference or authority. Empty recognition and a
small explicit filler/backchannel vocabulary are ignored. Pause words can confirm
alone; ordinary input requires two words. This English-model experiment does not
establish multilingual quality.

Only Keep mic open with an active microphone enables watch capture. Nonces,
sample clocks, real PCM/phone decoding and existing queue/nonce limits apply.
Loudness alone cannot stop playback on the current path. A watch expires at12
seconds of media and renews with a fresh nonce. Unconfirmed transcripts stay in
RAM, outside shared history, memory, analysis, models and tasks. Startup discards
older pre-turn preroll/partial audio; disable/Stop/priority mute/disconnect/page
exit fence stale results and microphone promises. Automatic modes stay off.

Echo comparison uses only the current generation's generated reply in RAM,
separate from heard-history. Matching contiguous words or a partial final word
can be ignored. Arbitrary substitutions are never ignored: a changed date must
not be dismissed as a near-match. Old replies cannot supply another generation's
reference. This is not acoustic echo cancellation. Echo-like words followed by
new content force review of the full transcript; automatic submission is disabled
and no recognized words are silently stripped.

A matching capture/generation confirmation clears browser playback and requests a
generation stop with the actual played prefix. The same capture/decoder continues,
preserving the opening of “wait, actually Friday.” Unconfirmed/stale nonce
preservation is rejected. Stop leaves external tasks unchanged; only a subsequent
correction turn invokes state-aware revision and fresh exact review. A controlled
full-path test preserves Thursday at Stop, then retires it on the correction and
leaves Friday proposed/unapproved. No external executor runs in this lab.

Confirmed quiet speech uses a lower activity floor and changed ASR text extends
patience; endpointing remains experimental. The recognizer accepts a real
one-sample tail without padding and returns overlong text intact to the host's
rejection boundary instead of silently truncating a final request.

## Same-waveform results and limitations

Private `.vance/interruption-baseline-waveforms.json` retains seven original
synthetic inputs with sample counts, hashes, PCM and RMS240/600-ms source-VM
results. Restored samples reproduce the original matrix. Real Vosk processes the
same PCM hashes through the actual authenticated loopback WebSocket:

| Input | RMS240 ms | RMS600 ms | Recognition source position |
| --- | --- | --- | --- |
| Quiet request | Missed | Missed |700 ms |
| Wait / Friday correction | Detected | Missed |900 ms |
| Names / time question | Detected | Detected |700 ms |
| Code-switch fixture | Detected | Detected |900 ms |
| Backchannel | Unwanted stop | Ignored |Ignored |
| Injected assistant echo | Unwanted stop | Unwanted stop |Ignored |
| Continuous seeded noise | Unwanted stop | Unwanted stop |Ignored |

The four intended PCM clips have median800/p95900 ms, n4, from source start to
recognition, including leading silence. This is **not acoustic playback-stop
latency**, does not meet the roughly300-ms target, and is not end-of-speech timing.
Source-VM tests independently check immediate cancel on a matching recognition
message; combining these does not prove actual heard stopping time.

Four phone-transformed cases use the existing fixture encoder and real8-kHz μ-law
transport decoding/resampling. Quiet/correction confirm at700/900 ms; backchannel/
echo are ignored. The box-average downsample/μ-law fixture is not a full carrier
or acoustic simulation. The names PCM transcript still misrecognizes names/times;
no normalization hides those errors and critical details still need review.

Two deliberate identical-waveform counterexamples fail: another speaker's request
still triggers interruption; a user repeating the reply verbatim is ignored as
echo. These relabeled synthetic signals are not real multi-speaker recordings or
speaker-separation proof. A one-sample-tail diagnostic succeeds. Automatic voice
interaction remains **unaccepted**, including these failures and recognition lag.

All14 real-loopback cases verify0 tasks/model-usage rows, no ASR user history,
exact five-character heard prefixes and rejected late full acknowledgements. Reply
text is an explicitly injected fixture, not an actual model response to audio.
Final transcripts and per-case ASR feed median/p95/n are in private
`interruption-recognition-verified.json` and `interruption-phone-verified.json`.
Earlier attempts remain preserved. No physical mic, browser AEC, real overlap,
actual call, human listener, first intelligible audio, live Hume or handset proof.
The previous native CUA recheck remains unverified after its URL-confidence safety
stop; no bypass/retry. The independent Hume-free configuration remains usable.

## Reproduction and next gate

Reuse the existing environment, approved Vosk asset and preserved synthetic manifest:

```powershell
.\.venv\Scripts\python ops/probe_voice_interruptions.py --asr-model .vance/assets/vosk-model-small-en-us-0.15 --synthetic-waveforms .vance/interruption-baseline-waveforms.json --output .vance/FRESH-recognition.json
.\.venv\Scripts\python ops/probe_voice_interruptions.py --asr-model .vance/assets/vosk-model-small-en-us-0.15 --synthetic-waveforms .vance/interruption-baseline-waveforms.json --phone-only --output .vance/FRESH-phone.json
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p test_pilot_voice_interruption.py -q
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python -m pip wheel . --no-deps --wheel-dir .vance/FRESH-wheel
```

Twenty new Python tests cover policy/bounds, stale references, real watch transport,
exact repair, expiry and review. Eight new source-VM groups in
`ops/test_voice_interruption.mjs` add to the prior28: loudness alone, stale results,
same-capture sequencing, echo review, renewal, mic disable, quiet patience and
priority mute. Recognition events are simulated there; actual ASR is the separate
loopback probe. The established isolated wheel build succeeds. A no-isolation
attempt failed for missing `bdist_wheel`; its log is preserved and no runtime
package upgrade was installed. Frozen results/commit are in `../PROJECT_STATE.md`.

Next: compare a faster local speech/activity boundary on the same hashed inputs,
retaining lexical confirmation, explicit controls and uncertain-transcript review.
Use real overlapping/second-speaker recordings when available. Speech activity
cannot establish identity. Do not replace false-stop checks with a fast control
test; physical listening and all missing live provider gates remain open.

Reference: [Vosk streaming implementation](https://github.com/alphacep/vosk-api/blob/master/python/vosk/__init__.py).

## Text-only replies and echo

The local browser now tells the host whether a reply will be shown as
text or scheduled for speech. The one-time declaration is bound to the
active generation and request. A text declaration keeps the displayed
reply out of the echo comparison and rejects later playback credit.
An accepted speech declaration or an earlier playback acknowledgment
keeps echo protection in place. Older clients keep the conservative
comparison. Mic and transcript review settings follow the existing
capture rules. No transcript or presentation message authorizes an
action.

The same synthetic echo recording went through real Vosk and the
shipping page in isolated Chrome. On `b481140`, both text-only replays
lost the words as echo. On the current path, all three reached the
transcript review with those words. Three speech-mode replays still
ignored the same input as echo and saved the completed reply. The
text-only replays emitted no playback acknowledgment and saved no
assistant text as heard. There were no new user transcript history
entries or tasks. The installed speech engine was muted.

The WebSocket regression checks a wrong request, duplicated declaration,
contradictory heard credit and prevention of a later text declaration
overwriting speech mode. The browser source check verifies each
declaration and compatibility with an older host. The source command
uses the existing ignored Chrome harness and a fresh output directory.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-browser-speaker-mode.py .vance/NEW-presentation --repeats 3
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_interruption -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-presentation
```

The full pilot had 806 passes and two scheduler skips. All 119
packaged checks passed, including five extra repetitions of both
presentation regressions. Seven browser source suites, 55 focused
Python checks, Ruff, formatting, targeted typing, compilation and
dependency checks passed. No spend or live provider requests occurred.
The owner runtime stayed disabled, and the original SMS and
configuration hashes matched.

The [early control comparison](streaming-recognizer-comparison.md#shorter-vosk-control-windows)
evaluates lower-latency candidates on the existing fixtures and additional
pause phrases. Spoken latency and actual audio output remain open.

## A temporary word change in ordinary reply echo

A live ASR partial can change its last word as more audio arrives.
The classifier now waits when one trailing word differs after a
matching prefix of either the current reply or a spoken work update.
An explicit stop word, further distinct speech or a finalized
substitution can still interrupt. If the input may include echo, the
full transcript is available for review. Playback stop cannot
authorize or cancel an external action.

The preserved synthetic work-update clip was injected as ordinary
reply echo through the real Vosk WebSocket. On the previous wheel,
all four echo trials stopped falsely in two PCM and two phone-format
replays. The final segment transcript matched the reply. Updated
source and wheel kept playback on in all eight matched trials.
The genuine “wait actually Friday” clip still interrupted at 700
ms of source audio in both formats. The replay verified the retained
prefix and rejected late acknowledgment. These are synthetic media
and recognizer positions, with no physical speaker or listener
measurement.

The replay runner now waits for the actual recognition-ready event.
Its earlier run failed before capture with the decoder still preparing.
The separate packaged Calendar exercise verified the original event
through a read-only GET and accepted one fresh approval. It produced
one update to the same fixture event with matching voice and text.
Spending and live provider requests were zero.

The packaged build also matched all 11 original primary watch cases.
The one-sample tail passed. The two identical-waveform counterexamples
still fail because repeating the reply and speaking from a second
person cannot be distinguished by this gate alone.

The full pilot passed 972 tests with two scheduler skips in 236.58
seconds. The focused suite passed 34 tests. The wheel passed 118
checks and matched all 150 package paths. Ruff, targeted typing,
compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.vance\activity-env\Scripts\python.exe .vance/probe-ordinary-echo.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/ordinary-echo
.\.venv\Scripts\python.exe .vance/check-ordinary-echo-wheel.py
$vanceWheel = Get-ChildItem .vance/wheels/ordinary-echo/*.whl
$env:PYTHONPATH = $vanceWheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-ordinary-echo.py wheel
.\.vance\activity-env\Scripts\python.exe .vance/probe-ordinary-echo-calendar.py wheel
.\.vance\activity-env\Scripts\python.exe ops/probe_voice_interruptions.py --asr-model .vance/assets/vosk-model-small-en-us-0.15 --synthetic-waveforms .vance/interruption-baseline-waveforms.json --output .vance/NEW-watch-pcm.json
.\.vance\activity-env\Scripts\python.exe ops/probe_voice_interruptions.py --asr-model .vance/assets/vosk-model-small-en-us-0.15 --synthetic-waveforms .vance/interruption-baseline-waveforms.json --phone-only --output .vance/NEW-watch-phone.json
$vanceBaseline = Get-ChildItem .vance/wheels/natural-inflight-status/*.whl
$env:PYTHONPATH = $vanceBaseline.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-ordinary-echo.py baseline
```
