# Recognition-confirmed local interruption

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
