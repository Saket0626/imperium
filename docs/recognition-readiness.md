# Prepare recognition while text stays available

Reference `d2c6197`. Partial Batch B work; full goal and Batches A/B/C remain open.
This continues [the bounded recognition worker](recognition-worker.md), preserving
its failed captures and original evidence. Existing local resources only; no
provider writes, real microphone/audio upload, spending or owner promotion.

## Measured problem and comparison

The prior actual pipeline rejected the first greeting when a decoder call took
1,106.918 ms and filled the eight-operation queue. The next clock transcript had
an extra word. These are failures, not evidence of an acceptable voice experience.

A matched local comparison replays exactly the same synthetic PCM and mu-law
bytes through the authenticated connection and real Vosk decoder. Three sessions
per configuration alternate the order of unprepared and prepared decoders. Each
session attempts clean greeting, clean clock, mu-law clock and paused/noisy clock.
Preparation feeds ten 3,200-byte frames of zero PCM, then flushes and resets.
It contains no user audio, speech prompt or expected-answer vocabulary.

| Configuration | Completed | Exact expected transcripts | Connection to ready, median / p95 |
| --- | --- | --- | --- |
| No preparation | 10/12 | 8/12 | 716.732 / 760.532 ms, n=3 |
| One second of synthetic silence before ready | 12/12 | 12/12 | 2,225.928 / 2,322.644 ms, n=3 |

Preparation itself takes 1,436.810 / 1,498.225 ms, n=3. Capture feed calls measure
2.172 / 204.287 ms, n=233 unprepared, versus 2.333 / 166.821 ms, n=261 prepared.
These per-feed distributions are not whole-turn latency; rejected captures have
fewer calls. A large unprepared call and subsequent transcription errors recur.
Small samples, fixed English synthetic inputs, host/cache variability and one
local Vosk model limit inference. This does not prove a universal fix or identify
the cause of every earlier failure. Both raw comparison arms remain preserved.

## Runtime contract

The runtime prepares once on the existing decoder worker, rather than holding
the connection handler until preparation finishes. Authentication/decoder
construction precede the initial `ready` message. That message enables text and
Stop while reporting `asr: false` and `recognition.state: preparing`. Once the
worker finishes, `recognition-state` reports ready and the browser enables its
microphone button. It never acquires a microphone automatically.

An early capture is rejected with a fixed preparation error, with zero user media
queued. Preparation output is discarded and per-capture timing resets. The
worker records preparation time separately; subsequent capture resets do not
repeat preparation. Existing one-second media freshness, sequencing, eight-item
queue bounds, cancellation, context isolation and action permissions remain.

The synthetic input is bounded to one second. A five-second work budget is
checked between native calls and after flush. This cannot forcibly interrupt a
native call already running. Stop/text remain available during that call, and
disconnect fences the worker immediately. A new decoder cannot replace it until
the old thread is terminal. Exceptions produce fixed unavailable state, keep
text usable and do not publish decoder exception text or preparation transcripts.

The browser rejects unknown readiness states/protocols and late readiness after
session closure. Loss of recognition stops owned capture. A readiness update
does not overwrite the status of a pending reply. Its user-facing setup message
is “Getting the microphone ready. You can type now.” This changes local interface
state, not the model's conversational wording or execution authority.

## Verification record

Final frozen Python regression collects 724 cases: 722 pass, with the same two
scheduler skips, in 441.646 s. The comparison above is an experiment against the
preceding runtime, distinct from verification of the integrated worker's
asynchronous preparation.

Three actual Vosk startup sessions verify both Stop acknowledgment and a factual
text reply inside the real preparation interval, without an artificial hold.
Stop acknowledgment is 1.824 / 2.374 ms, n=3; text reply is 54.727 / 70.897 ms,
n=3. All initially report preparation, subsequently announce readiness and release
the decoder on closure. Preparation takes about 291–386 ms in these sessions;
host/cache conditions differ from the matched comparison, so these figures do
not demonstrate a separate optimization. Fixture SQL has no tasks, model usage
or unplayed assistant history. These are software controls, not acoustic timing.

A separate integrated capture run uses the actual asynchronous worker/readiness
protocol across three sessions, attempting the four unchanged synthetic inputs
once per session. All 12 complete with exact transcripts. Connection to text-ready
is 195.373 / 210.180 ms, n=3; connection through microphone-ready is 670.618 /
680.232 ms, n=3. Preparation is 444.543 / 484.712 ms, n=3, and actual capture feeds
measure 2.155 / 113.894 ms, n=261. All decoders close; fixture SQL has zero tasks,
messages and usage. These sessions perform recognition/manual review only, with
no language model, synthesis, playback or actual phone connection.

The owned same-Qwen speech-pipeline replay fails before any inference request:
local transport does not become ready. The driver exits one; the model wrapper
exits zero and its port is closed. All 57 recorded source/archive hashes match.
The failed report, private configuration, model state and logs are retained.
No capture pipeline is attempted in that run. Its cause is unproved; the empty
wrapper log is not sufficient to distinguish loading, health, authentication or
other startup failure. Prepared recognition with the model resident therefore
remains unverified. The preceding checkpoint's successful model runs do not
substitute for this missing result.

The subsequent [instrumented replay](model-startup-speech-replay.md) reached
transport readiness and completed all eight attempts with exact transcripts.

Eight new Python cases exercise bounded zero input/output disposal, deadline and
exception reset, Stop/settings/text during held preparation, early capture
rejection, sanitized failure/text fallback, disconnect/reconnect ownership and
once-per-worker preparation. Eight actual-source browser VM suites cover 73
groups. Seven new readiness groups pass in three fresh kernels, 21 observations.
The older lab fixture needed an explicit readiness event before simulating
microphone clicks; the original failure is retained. A report collector initially
assumed every suite exported metadata; the timing suite emits console JSON, which
the corrected collector captures. These are harness failures, not audio results.

New Python cases repeat three times: 24/24, 1.744 s, with HTTP/native inference
forbidden and zero calls. Held synthetic preparation Stop acknowledgment is
1.205 / 1.815 ms, n=3; not acoustic stop. Frozen source contains 108 runtime/test/
browser-test files. An actual isolated wheel imports the packaged implementation
and passes 47/47 recognition/control/capture/timing cases in 4.766 s; HTTP/native
inference calls zero, 44 packaged files match. Changed runtime typing/lint/format
pass; whole typing retains the same 57 prior diagnostics.

Wheel SHA-256:
`9372af7d79a455ddb1bb3b38c920e76ee48923074a1393763610384b10372e8e`.

Commands use the existing environment:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_recognition_preparation test_pilot_recognition_worker test_pilot_recognition_control test_pilot_voice_timing -v
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot*.py' -v
.venv\Scripts\python.exe -m mypy prototype/imperium/pilot/recognition.py prototype/imperium/pilot/local_voice.py
.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/recognition-readiness-rebuild
```

Run `ops/test_voice_readiness.mjs` and the seven existing voice suites using Node.
Private evidence includes `probe-asr-preparation.py`, `asr-preparation/report.json`,
the frozen source/archive, browser/focused/repeated/full/type/package records,
`probe-asr-ready-controls.py` and the owned same-model pipeline helpers. These
contain fixture audio/state and remain outside Git. The preceding sealed evidence
index preserves the original SMS journal and earlier failures. No resends occur.

Next add bounded, sanitized startup/health observations to the owned model
experiment, diagnose its readiness failure without weakening pins or deadlines,
then repeat the same eight-input speech pipeline with the configured model
resident. Retain transcript quality and control responsiveness. Keep model delay,
first-intelligible audio, acoustic interruption, native microphone, actual phone
conversation, Hume/human comparison, offline crew and scale acceptance separate.
