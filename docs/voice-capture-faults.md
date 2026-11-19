# Sequenced capture, phone audio and interruption faults

November 17, 2026. Partial Batch B implementation/evidence. All A/B/C acceptance
gates remain open. No owner microphone, carrier call, human listening or live Hume
acceptance is claimed. Automatic interruption has measured failures below.

## Capture contract

The actual loopback voice harness now advertises `vance-capture-v2`. Updated
`voice.js`, the worklet and `ops/probe_voice_lab.py` use it. Old unframed lab clients
must update; this does not change the existing Twilio Gather/Say provider route.

`mic-start` requires `type`, `auto` (boolean), a fresh24-character lowercase hex
`capture`, and `format` (`pcm16` or `mulaw8`). Capture IDs identify input streams,
not speakers. Replayed starts cannot reset recognition. At most256 capture/request
IDs are accepted per private session. `mic-finish`/`mic-cancel` carry the matching capture
ID; a stale finish cannot flush a later recording.

Binary packets have a25-byte network-order header:

| Field | Bytes | Meaning |
| --- | --- | --- |
| Magic | 4 | `VNC2` |
| Capture ID | 12 | Binary representation of the capture nonce |
| Sequence | 4 | Unsigned packet index, starting0 |
| Source sample | 4 | Unsigned contiguous source offset, starting0 |
| Flags | 1 | 0 normal;1 terminal packet, including a short tail |
| Payload | variable | mono s16le16-kHz PCM or8-kHz G.711 μ-law |

Ordinary PCM packets contain1600 samples/100 ms; phone packets contain160 bytes/
20 ms. A terminal packet may be shorter. The existing `PhoneMulawFrames` decoder
and continuous2× interpolation feed the same ASR/analysis path. The final held
sample is flushed; real tails are kept without padding or filling missing packets.
Output positions and capture-relative timestamps remain aligned. The first source
time is estimated from receipt minus packet duration, not measured acoustically.

Wrong-capture packets are dropped. Recent identical duplicates are dropped;
conflicting duplicates within the bounded32-receipt cache, missing/reordered
packets, inconsistent offsets, malformed frames, stale media and media-budget
violations retire capture. Older duplicates are ignored without reuse. There is
no media retry/reconnect, silent gap repair or implicit transcription of a partial
failed capture. Maximum capture duration is180 seconds; admission permits bounded
one-second clock/burst variation and at most10,000 packets. PCM buffers and receipt
metadata are transient, bounded and cleared at retirement. Raw audio is not journaled.

Capture failure clears the recognizer/analysis fragments and gives a plain text
fallback while keeping the authenticated session usable. It does not cancel an
existing proposal or assert that external work stopped. Manual transcript review
remains the default. ASR segment boundaries are partial display updates; only the
matching finish joins/flushed text and permits the final review/automatic turn.
All transcript events carry capture IDs; a late final cannot overwrite another
recording's review. Overlong/invalid final text is rejected, never truncated into
a different actionable request. Capture errors after hardware closure still reach
the text fallback.

GUI text requests also have fresh request IDs. `cancel-reply` targets an exact
request, including a generation whose first acknowledgement has not reached the
client or a queued replacement. Replies/errors/wait updates are scoped to that
request. Cancellation fences reasoning/late synthesis; persisted external work or
proposals are separate. Unscoped local probe text commands remain supported, with
the existing generation controls. The early-acknowledgement guarantee applies to
scoped requests used by the GUI and automatic capture.

## Recovering from decoder delay

Ordinary capture can decode ahead while the host handles earlier partial
updates. The queue holds at most eight recognition results with text and sample
positions. It contains no PCM. A full result queue, an ASR segment boundary,
and a final or failed result wait for the host. Interruption-watch frames still
wait for the host before the next decode, preserving the reset decision.

Finish is a single control command behind accepted audio and does not take one
of the eight PCM slots. An end check for audio awaiting recognition can remain
pending for up to 350 ms. A timeout returns `recognizer-pending`. Checks beyond
the received cursor remain invalid. A stale frame or a full media queue retires
the capture and preserves the authenticated text fallback. A partial transcript cannot
become a review or an action after retirement.
[End-check timing](speech-pipeline-timing.md#answer-the-same-end-check-after-decode).

Six paired runs used the same synthetic 46-frame clip, real local Vosk,
authenticated loopback WebSockets and an injected delay on the tenth
decode. Each delay was tested with analysis off and with the overlap fixture.

| Injected delay | Exact transcripts on prior wheel | Exact transcripts on updated source |
| --- | ---: | ---: |
| 480 ms | 0 of 2 | 2 of 2 |
| 720 ms | 0 of 2 | 2 of 2 |
| 1,250 ms | 0 of 2 | 0 of 2 |

All six prior runs reached recognition backlog. On updated source, both
1,250 ms runs retired capture and returned the exact typed style preview in
154–247 ms, with zero late finals observed before the text reply. The four
recovered captures returned the exact reviewable transcript in 108–142 ms
from Finish, with a median of 115 ms and nearest-rank p95 of 142 ms (n=4).
These are local protocol times from synthetic replay. The no-model native
PowerShell launcher independently verified the exact synthetic transcript
and three exact style previews. No model calls, external actions or provider
requests were made.

A separate held-decoder replay returned the typed preview before the decoder
was released. The browser session did not receive a final transcript from
that retired capture after release. Five browser source suites passed, plus
a targeted VM replay that deferred and retried the same end check.
The full pilot passed 848 tests with two scheduler skips. The isolated wheel
passed 122 tests and matched 143 source paths. A concurrent wheel run had
two cue-timing assertions fail when a fresh cue was unavailable by reply time.
Those assertions passed in the isolated run.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_recognition_worker test_pilot_recognition_preparation test_pilot_voice_endpoint test_pilot_voice_capture test_pilot_voice_analysis test_pilot_voice_contention test_pilot_voice_interruption -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-stall
```

## Worklet and microphone lifecycle

Worklet packets carry capture/source positions. Finish requests flush the last
partial PCM frame before the final control message; the previous code could lose
up to100 ms at the end. Cancelled worklet callbacks, stale finishes and old capture
packets cannot enter a new turn. A missing finish acknowledgement cancels capture
after300 ms and offers text, without dispatching a partial transcript. Barge-in
preserves contiguous recent idle preroll; old owned-capture packets are excluded.

Microphone acquisition/worklet setup now have a generation fence. A permission
result or loaded worklet arriving after close/replacement stops its own track and
closes its own audio context. Old asynchronous cleanup cannot reset a new capture's
UI. This is tested using actual browser/worklet source with controlled promises;
no real browser permission was accepted or microphone recorded for this evidence.

## Reproduction

Use existing assets/environment and a **new** report path:

```powershell
.\.venv\Scripts\python ops/probe_voice_faults.py --asr-model .vance/assets/vosk-model-small-en-us-0.15 --synthetic-audio .vance/voice-lab-synthetic.wav --expected-text 'hello vance tell me a short story about the moon' --output .vance/my-new-streaming-report.json
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p test_pilot_voice_capture.py -v
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
```

The probe creates separate synthetic accounts/databases and actual authenticated
loopback WebSockets, reuses real offline Vosk and loads no connector/model worker.
μ-law fixture generation uses Python3.11's `audioop` oracle after a two-sample box
average; production decoding does not depend on audioop. This is an8-kHz μ-law
round trip, not a full carrier bandpass/room simulation. The source VM modules
`ops/test_voice_capture.mjs` and `ops/test_voice_lab.mjs` run in the existing Node
test runtime; they do not automate a browser or request microphone access.

## Actual streaming evidence

The final private report is `.vance/voice-capture-streaming-final.json`.
Eight cases used real Vosk through the actual voice WebSocket and shared history:

| Synthetic case | Observed transcript difference / fault | ASR frame median / p95 ms | n |
| --- | --- | --- | --- |
| Clean PCM | Exact expected phrase |1.11 /75.60 |46 |
| μ-law8-kHz | “Vance” became “badge”; WER0.10 |1.24 /62.75 |46 |
| Phone with bounded timing jitter | Same “badge” error; WER0.10 |1.03 /104.00 |46 |
| Seeded noise | “Vance” became “beds”; WER0.10 |0.95 /129.14 |46 |
| First100 ms clipped | Exact expected phrase in this clip |1.21 /79.91 |45 |
|700-ms internal silence | Exact phrase, joined across ASR segments |1.02 /68.31 |53 |
| Missing phone packet | `capture-media-gap`; no final transcript submitted |1.14 /1.14 |1 |
| Reordered phone packets | `capture-media-gap`; no final transcript submitted |0.82 /0.82 |1 |

Per-case ASR flush timings and client-send timings are retained separately. These
are small sequential synthetic runs with one source phrase, not general accuracy,
cold/warm model latency, end-of-speech-to-audio or phone-network measurements. The
recognition errors are preserved. No name normalization hides them; critical names
and details still need read-back/explicit review.

Every case kept unreviewed ASR out of shared history, created0 tasks/model-usage
rows, retained only an acknowledged five-character assistant prefix after a typed
deterministic greeting, and rejected a late full-playback acknowledgement. The
typed fallback was not a response from a model to the audio. Twenty new Python
tests additionally cover exact μ-law/tail positions, stale captures/finishes,
duplicates, capture-only failure, unchanged existing proposals and a streamed
Thursday→Friday repair: only Friday becomes a new unapproved proposal. These
proposal tests use controlled recognition/plans, not real Google writes. They
include final-text rejection and cancellation before a client
acknowledgement/while queued.

## Automatic interruption remains unaccepted

The next [recognition-gated increment](recognition-interruption.md) compares the
same waveform hashes through real ASR and phone decoding. It preserves this RMS
baseline and reports its own latency and counterexample failures separately.

Thirteen new source-VM groups exercise real worklet/main source, tail-before-finish,
nonce/sample framing, microphone promise races, old playback/capture events,
contiguous preroll and synthetic control timing. The existing15 browser contract
groups still pass. A separate waveform replay deliberately exposes failures:

| Sustained-speech setting | Missed intended interruptions | False interruptions | Source-start→control on detected intended clips |
| --- | --- | --- | --- |
|240 ms |1/4 (quiet clip) |3/3 (backchannel, injected echo, continuous noise) |376,392,408 ms (n3) |
|600 ms |2/4 (quiet, correction) |2/3 (echo, noise) |768,1192 ms (n2) |

The fixture labels describe test intent, not inferred human identity or inner
state. This source-VM replay injects post-capture PCM and does not model browser
echo/noise cancellation or measure acoustic stopping time. Raising patience alone
does not solve these failures. Raw evidence is
`.vance/voice-capture-detection-final.json`; do not substitute the passing
pure-tone control test for this broader failure matrix. Automatic barge-in/end
turn remain experimental/off by default; Stop speaking and text stay available.

Frozen full-suite/build results and commit are recorded in `../PROJECT_STATE.md`.
No new model inference, provider call, human rating, owner setting/deletion or
spending. Original uncertain SMS/recorded403 and $0/narrow permissions are intact.

Next: compare local speech/activity confirmation against these same waveform cases
and preserve both missed/false interruptions, without giving transcripts or cues
tool authority. Keep manual capture usable. Physical-mic listening, authentic
speakers/accents, carrier call/action/follow-up, live Hume access/retention/consent/
$0 eligibility and native-browser recheck remain separate gates.

## Keep a typed turn when microphone setup is delayed

If you send text while the microphone is still starting, the browser
retires that startup and sends the typed turn immediately. If a capture
device arrives late, the browser stops its track. If a track and audio
context already opened, the browser releases them once. A late worklet
completion or error leaves the typed request and its status alone. You
can explicitly start the microphone again after switching to text.

The comparison used the previous packaged build and current source in
Chrome. The driver held either the permission return or the worklet load
until the server had received the typed request. A fixture reasoner held
the reply until the browser processed that late startup result.

| Late startup result | Typed replies shown before the change | Typed replies shown after the change |
| --- | ---: | ---: |
| Permission returned | 0 of 3 | 3 of 3 |
| Worklet loaded | 0 of 3 | 3 of 3 |
| Worklet failed | 3 of 3 | 3 of 3 |

The previous build cancelled six requests and started the microphone
after the user had chosen text. In the failure trials, the typed reply
arrived, but the stale startup error replaced the pending status and
each track and context received two disposal calls. The updated build
preserved the typed request and pending status in all nine trials.
Each typed turn had exactly one journal entry and one fixture reasoning
call. The browser sent no audio packets or late capture starts, and no
trial produced outbound tasks. The browser source suite also verified an
explicit restart while the retired worklet was still pending.

Three separate Chrome replays verified that the crew priority control still
stops playback and an already-open synthetic capture track during a write
lock. The last digital render signal arrived at 144.0 ms median and
145.4 ms p95 after Enter in that replay.

The driver used Chrome's synthetic input. Its permission and worklet
delays were controlled, and it used a fixture in place of the local model.
This verifies the browser and loopback fallback path. Physical microphone,
carrier, and listening evidence remain open.

```powershell
$env:PYTHONPATH = '.vance;.;prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -X faulthandler .vance/probe-mic-text-fallback.py baseline
.\.venv\Scripts\python.exe -X faulthandler .vance/probe-mic-text-fallback.py current
node ops/test_voice_capture.mjs
```

The baseline driver uses the retained `crew-signal-verified` wheel from
`a6006e0`. Use fresh report directories for both variants.
