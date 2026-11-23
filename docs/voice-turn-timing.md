# Whole-turn timing and patience — partial Batch B evidence

Follow-up: [speech stage accounting](speech-pipeline-timing.md) adds capture-local
decoder diagnostics and separate browser synthesis-event intervals.

This extends the [local timing](local-speech-activity.md) and
[recognition/capture](recognition-interruption.md) work. It does not accept voice,
an actual call, human comfort or a live tool workflow. All A/B/C remain open.

## Implemented behavior

The local lab advertises `vance-asr-endpoint-v1`. With experimental automatic
finish selected, the browser suggests an endpoint after silence; the server checks
the received ASR/capture state before suggesting finish. The browser keeps sending
audio while waiting. It still performs the normal worklet tail flush and explicit
`mic-finish`; a server suggestion cannot submit a transcript or execute an action.

The policy can defer while recognition is still changing (250 ms) or an English
phrase ends with a filler, conjunction, preposition or a small set of pause phrases.
Adaptive phrase waiting adds800 ms, capped at3 seconds total. This is a fallible
heuristic: a complete question such as “what is that for” gets an unnecessary
delay. It neither rewrites the words nor establishes completion/intent/identity.

Explicitly choosing the silence time overrides adaptive waiting and analysis
extras. Manual Finish stays immediate. Matching capture/check IDs, source cursor,
bounded/idempotent receipts and a browser speech revision reject stale decisions
after new speech or text. Checks are capped at32; failure falls back to manual
Finish. Invalid checks stop capture into authenticated text fallback. Recognized
words enable a lower activity floor for quiet speech; late ASR revisions do not
repeatedly restart the silence timer once speech is established. The separate
local detector stays observational and cannot authorize finish/playback/actions.

A genuine local reply still generating after two seconds can send one request/
generation-bound status: “I'm still working on your reply.” It is a status display,
not extra speech or a claimed tool receipt. Replacement/Stop fences it and late
answers. No additional language-model call is made. An actual tool wait and a
spoken progress update remain separate work.

## Actual replay and evidence boundaries

`ops/probe_voice_turns.py` prepares an authenticated loopback server, real Vosk,
optional real shadow detector and temporary synthetic owner Store. It never reads
the owner config or starts an account/provider worker. `ops/probe_voice_turns.mjs`
connects the actual browser/worklet source in a Node VM to that WebSocket. This
uses mocked DOM/microphone/playback, **not a browser automation workaround**. The
prior CUA URL-confidence safety stop and missing native recheck remain intact.

The frozen baseline is source from commit `c415047`, verified by hash. Both modes
use identical hashed synthetic inputs. The original hesitation clip's internal
zero run is replaced by exactly1.4 seconds for the longer-pause case. Seeded short
impulses form keyboard noise after speech. The annotation is the last sample above
the fixture's small signal threshold, excluding injected keyboard noise. It is
not a human judgment of semantic or acoustic speech completion.

There are18 audio replays plus a status/replacement session. Clean, quiet and
1.4-second-pause inputs repeat twice per mode; ordinary hesitation/keyboard inputs
run once per mode, plus explicit500/2000-ms current-policy cases. The server checks
the complete message history, not just the default24-row recall window: every
fixture audio session must retain exactly the simulated two-character `A ` prefix,
with no unplayed tail. Task/language-model usage counts must both be0.

The fixture reply is injected; the2.2-second delayed-reply case is a controlled
local reply delay, **not an external tool wait**. Its real generating status arrives
before a replacement, and the obsolete reply is dropped. No calendar/inbox effect,
approved action, handset follow-up, actual Qwen answer or full carrier call is
established by these tests. Existing execution/approval/correction gates remain.

The first full export only included the last24 history rows. That verification
gap was fixed, given explicit tests and rerun; earlier `turns-verified`/`turns-final`
files remain preserved. The current probe also corrects a raw timing label from
`first_packet_to_reply_ms` to `capture_start_to_reply_ms`: its clock starts before
the simulated microphone starts. The older raw reports were not rewritten.

The final `turns-frozen/client-report.json` separates annotated source-to-finish,
actual finish-send-to-fixture-reply, synthesis request count and null first-
intelligible-audio measurement. Simulated synthesis callbacks/played prefixes
never prove hearing or acoustic latency. The private server report contains full
state verification and worker cleanup; the ready file's ephemeral token stays
private and is not copied into public records.

The frozen full run has19 sessions/38 message rows and verifies all18 simulated
prefixes against actual SQL state. Across eight current/default audio runs there
are0 false cutoffs and0 manual fallbacks. Annotated source-to-finish observations:

| Input |Baseline |Current default |Runs per mode |
| --- | --- | --- | --- |
| Clean |959 ms |1395 ms |2 |
| Quiet |Manual fallback |1159 ms |2 |
| Original hesitation |1057 ms |1325 ms |1 |
|1.4-second internal pause |Cuts1239 ms before speech ends |1261 ms after end |2 |
| Keyboard after speech |2611 ms |2695 ms |1 |

The clean-turn436-ms cost is retained, not counted as a speed improvement. Removing
a redundant ASR timer reset improved the quiet case from the earlier1459 ms to
1159 ms; those earlier reports remain intact. The explicit500-ms pause case still
cuts1739 ms before the final speech; explicit2000 ms preserves it but waits2061 ms
after the annotated end. These do not establish good conversational timing.

Actual finish-send→fixture-reply is median53.95/p9577.05 ms,n8. This includes local
ASR flush/transport/fixture response; it is not language-model latency, synthesis
or first intelligible audio. The fixture reply replaces inference, so the previous
real Qwen5–32-second observations are not improved or superseded here.

## Remaining failures and reproduction

Quiet/default long-pause cases improve over the baseline, but clean turns have
additional waiting, keyboard noise delays finish, and the explicit500-ms setting
still cuts off the1.4-second pause. The complete-preposition heuristic also delays
a complete question. These remain limitations. Default-policy silence already
uses much of or exceeds the one-second first-audio budget before synthesis; the
initial target is not achieved by this evidence. Automatic modes stay off and
unaccepted. The existing700–900-ms interruption, speaker/echo ambiguities, actual
microphone/carrier/Hume/comfort/voice-continuity gates remain open.

Use the existing research environment/assets and a fresh private directory:

```powershell
.\.vance\activity-env\Scripts\python ops/probe_voice_turns.py --private-directory .vance/NEW-turns --synthetic-bundle .vance/voice-evaluation-verified --synthetic-clean .vance/voice-lab-synthetic.wav --asr-model .vance/assets/vosk-model-small-en-us-0.15 --activity-model .vance/assets/silero-vad-066409f/silero_vad.onnx --seconds 240
```

Run the Node driver concurrently. In this environment the existing Node REPL uses
the private test-only `ws` package through CommonJS `createRequire`. For a normal
Node development installation, `npm ci --prefix ops` uses the checked-in lock and
`node --input-type=module -e "const m=await import('./ops/probe_voice_turns.mjs'); await m.run('C:/ABSOLUTE/PRIVATE/DIRECTORY')"`
runs the driver. No Node/owner-runtime upgrade was installed for this experiment.
The driver's stop file ends the bounded server and preserves reports on failure.

`test_pilot_voice_endpoint.py` covers policy, cursor/idempotency bounds, actual
transport, real generating-state progress and complete-history grading. Nine new
source-VM groups cover the client/tail/stale-decision/quiet/explicit/manual/status
paths. Frozen full-suite/build results and commit are in `../PROJECT_STATE.md`.

Frozen498 collected:496 passed/two existing scheduler skips,113.320 s;18 new
Python tests and50 source-VM groups (nine new). Ten-module mypy/lint/format/build
pass; whole-package mypy retains57 normalized existing diagnostics in six files,
33 modules checked. All38 packaged Python/HTML/JS files match source; actual
isolated ZIP import verifies endpoint policy/explicit settings and three assets.
Wheel SHA256: `8bd937caeacb866aeffd83c868e39e175830c07b752f6377bd815cb4605a71d2`.
All19 fixture sessions closed; all18 activity workers cleaned up with zero stale
inputs. The final comparison uses2,788 local activity-model windows, with no new
language-model/connected-service calls or spending. Owner runtime/config stays
unchanged, task Disabled, SMS allowance0/public origin empty; original uncertain
SMS/recorded403 are preserved.

Next: compare actual existing local-model and deterministic response latency with
these same turn boundaries and permission gates. Keep the clean-turn latency cost,
noise delay, fast-patience cutoffs and missing first-audio evidence visible; do not
tune one clip into a broad voice acceptance claim. The $0 cap and live gates remain.

Reference: [ws primary implementation](https://github.com/websockets/ws),
[Node module API](https://nodejs.org/api/module.html).

## Work status during a Calendar wait

The authenticated browser lab shows one inline update when the action proposed
in the conversation has been observed running under the same worker lease for
at least two seconds. Proposed and queued work stay quiet. The notice says the
work is still in progress and the result is pending. It clears when that evidence
stops being current or a new turn starts. An unanswered side question pauses
updates. Once VANCE answers, a still-pending update can follow in the new turn.
The worker can finish independently.
The browser renders this notice as text outside the conversation transcript.

A matched loopback probe held the Calendar response while a worker used the
production Google connector with fixture Calendar. Signed fixture SMS review
delivery and owner approval used the Twilio request validator. The previous
package showed no automatic update in three four-second observation windows.
Updated source and package showed exactly one update in each of three runs per
build. Taken together, the six updates arrived in 2.58 seconds median and
2.61 seconds nearest-rank p95 from fixture Calendar ingress. In four updated
runs, a separate typed question returned a fixture model reply before Calendar
was released. Every run verified one exact Calendar read, a saved busy window
of 9:00–10:00 a.m. Central, and a matching fixture text. Replaying approval
left the provider-read count at one.

The browser tests exercise update scoping and clearing. The Python tests also
check the current lease, wrong action, cancellation and Stop. The probe used
typed input and a synthetic model reply. Audible progress, live provider
timing and a call heard by the owner remain open. Spending was $0.

Run the focused source tests with the project virtual environment:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest test_pilot_local_voice test_pilot_reply_evidence test_pilot_voice_timing test_pilot_voice_interruption test_pilot_voice_endpoint test_pilot_context_handoff -q
```

Private matched replay commands and reports are in
`.vance/foreground-work-evidence-index.json`.

## Spoken work updates

The browser offers **Speak work updates** for the current private session
when local reply speech is enabled. The option starts off. The next scoped
notice can play through the selected installed voice after the main reply
ends, subject to recent speech activity and the current microphone state.
The browser asks the host to check the same action and lease again before
speech. A delayed grant, expired lease, finished action or new turn suppresses
playback. The visual update is still available with speech off.

The update does not create an assistant history entry or a playback
acknowledgment. Stop, recognized interruption, human mute and context change
retire its local playback. The speech recognizer can compare a partial transcript
with the progress words to avoid reacting to its own output. If the same
capture contains new words after matching playback, the transcript requires
review. The durable action continues under its own policy.

The loopback comparison uses signed fixture SMS and the production Google
connector against held fixture Calendar. Updated source and package each
granted two current playback requests and rejected six wrong, duplicate or
retired requests across three cases. Each run verified one Calendar read and
one matching fixture text. No progress words reached the saved conversation.

The native Chrome probe uses the actual installed voice at volume zero and
records browser synthesis and cancellation events. It checks the ordinary
reply, local progress, continued typed conversation before release, and
the final Calendar receipt. The baseline browser displayed the visual
notice. Source and package each played two progress updates and skipped
one when Calendar finished before the deferred playback check. Across
four starts, the synthesis request to browser start event was 101 ms
median and 111 ms nearest-rank p95. The Stop click to the return of the
browser cancel call was 0.30 ms median and 0.40 ms p95.

A local Vosk replay exposed a false interruption while the decoder
temporarily heard “verified” as “very.” The gate now waits for more
evidence when the last word in a work-update echo is still changing.
Explicit interruption words remain eligible immediately. Across two
authenticated transport replays of the synthesized clips, the corrected
gate dropped the echo and confirmed “wait” after 11,200 input samples
(0.7 seconds of audio) while Calendar still waited. The complete “wait
actually Friday” transcript stayed available for review. Both replays
verified the original Calendar result once. Microphone audio, acoustic
stop time and an owner hearing the update remain unmeasured.

Private replay commands and report hashes are in
`.vance/audible-work-evidence-index.json`.

### Answer a side question before the work update

The browser keeps following the original action while answering an unrelated
question. The original owner turn, action and worker lease supply the evidence.
The latest answered turn supplies the generation and request for the visual
update and any playback request. Typing over a spoken reply saves only the
heard portion and lets the next answer carry the watch. Opening the microphone
defers updates until a new answer can carry them. The notice names the
earlier request, plays after the ordinary reply if opted in, and stays outside
chat history. A newer proposal, a quiet command, an explicit Stop, or a private
context change can retire the watch without cancelling approved work.

In the matched loopback, the previous wheel at `a2919e3` answered the side
question while Calendar was held but showed no update in the next 3.5 seconds.
Source and the final wheel each ran five cases using a signed SMS fixture for
review and approval and the production connector against fixture Calendar.
Each showed one action-specific notice in the two eligible cases and stayed
quiet after Stop, listening-only, or loss of the worker lease. The final
wheel's side answers took 46–62 ms, with eligible updates 2.03 seconds after
question submission. A stale playback request and a repeat grant were denied.
Each run verified the exact saved Calendar result, a matching fixture text and
one connector read after approval replay. Two additional packaged runs stayed
quiet after moving into and out of a private context, or after pressing Stop
and asking another ordinary question. These timings use an injected model.
The browser source contract covers typing over speech and stale update playback.
A WebSocket capture fixture also withheld the notice during manual capture and
allowed it after the recognized side question was answered.
Actual microphone input, acoustic timing, and owner phone acceptance remain open.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -v test_pilot_local_voice.LocalVoiceTests.test_loopback_work_update_follows_side_question_after_playback_interruption
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/browser-earlier-work-final
.\.vance\activity-env\Scripts\python.exe .vance/probe-browser-earlier-work.py wheel confirmed
.\.vance\activity-env\Scripts\python.exe .vance/probe-browser-earlier-work.py wheel boundary-final
```

The matched reports and package checks are listed in
`.vance/browser-earlier-work-evidence-index.json`. The owner runtime remained
disabled, the earlier Bandwidth records stayed intact, and spending was $0.

### Replay the side question through local recognition and synthesis

An authenticated browser socket replayed two paced 16 kHz speech clips during
an exact Calendar availability check. One used manual capture. The other
interrupted the proposal reply through the real Vosk recognition gate. A signed
SMS fixture delivered the review and authorized the read. The production Google
connector used a held fixture response with a verified time range.

With the same input waveforms, the `a2919e3` wheel answered both questions but
gave neither update after the answer. The `59c3f41` wheel released a fresh
playback grant in both runs. Windows SAPI rendered both work updates to WAV,
and offline Vosk recognized the Calendar reference and the lack of a verified
result in both renders. The interruption was confirmed at 14,400 input samples
(0.90 seconds from the start of the clip). The old reply kept only the simulated
played prefix in the journal. The progress wording stayed out of history.

A separate run released the provider response while the manual input was still
arriving. The side question got its own answer and no in-progress notice. Each
run verified the same 9–10 a.m. Central busy window, exactly one fixture read,
and a matching fixture text. No carrier or Google traffic ran. Synthetic input,
file synthesis and simulated playback acknowledgments leave acoustic playback,
the 300 ms interruption target, and a call heard by the owner open.

#### Use the local model for the side question

The v20 instruction answered the shorter question on Intel Vulkan and asked
for the kind of workshop on the longer question. That longer recording asks
for a general explanation and names no specific event. The CPU run also asked
for clarification and timed out on its first Calendar proposal. Version 21
added a general-question instruction and passed the interrupted case, but its
first Vulkan Calendar proposal crossed the original 60-second deadline.

The shorter v22 instruction directs the model to answer self-contained general
questions even when earlier work is pending. It preserves clarification for
specific people, events, records and current facts. With the same Vosk input
files, the final wheel and Qwen3-4B on isolated Intel Vulkan passed both
complete paths. The model proposed each exact availability check and answered
each spoken question without another action. The signed fixture approved each
proposal, each read ran once, and each update and verified text matched the
saved state. The first Calendar proposal still spent 57.56 seconds in model
inference. The second spent 12.50 seconds.

| Final local replay stage | Median | Nearest-rank p95 | Samples |
| --- | ---: | ---: | ---: |
| Clip end to final transcript | 72 ms | 77 ms | 2 |
| Clip end to side reply text | 13.98 s | 16.76 s | 2 |
| Clip end to progress offer | 14.41 s | 17.46 s | 2 |
| Side reply text to SAPI WAV completion | 77 ms | 85 ms | 2 |

WAV synthesis happened in a separate file-render step after the reply. The
table leaves first audible output unmeasured. Timings include synthetic input
and local transport. The small samples and uncontrolled cache state support
neither a latency target nor a production configuration change.

```powershell
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/browser-spoken-work-final
$python = '.\.vance\activity-env\Scripts\python.exe'
& $python .vance/probe-browser-spoken-work.py baseline
& $python .vance/probe-browser-spoken-work.py wheel settled
& $python .vance/probe-browser-spoken-work.py final --qwen-vulkan
```

The private index at `.vance/browser-spoken-work-evidence-index.json` retains
the earlier timeout and grading failures, input and output hashes, and the
final passing runs. Next, measure the same turn over an approved microphone
and compare it with observed handset playback and verified follow-up text
when the carrier route can be exercised.

### Give the saved Calendar result after the current reply

The private browser session can show the verified result of the availability
check it is following. If the worker finishes during a side question, the
answer goes first. With **Speak work updates** enabled, the browser waits
for ordinary reply speech to finish and requests a fresh playback grant for
the same action and turn. The host rechecks the exact provider window and
saved receipt. A changed or withdrawn result loses its grant and the browser
clears the offer. Stop retires the notice while the approved action can
continue. The work update stays outside the saved conversation.

The previous wheel at `3f1a765` completed the check and saved a result
without announcing it in the browser. Four packaged cases used the production
Google connector with held fixture responses and authenticated SMS review and
approval. The browser showed three results about 0.94–0.99 seconds after
fixture release. One waited until the side answer was ready. One was withdrawn
before playback when the saved fixture lost its provider window. Stop kept
the fourth case quiet. Each case verified one Calendar read and a matching
fixture text. A stale request and duplicate playback request were refused.

A separate speech fixture completed the same read while a synthetic question
was arriving. Real Vosk recognized the question, then the browser received the
answer and the saved busy window. Windows SAPI rendered the optional update,
and offline recognition read back “busy from nine to ten.” Speech input was
synthetic, and playback timing and owner hearing remain open. Phone voice
continues to use its existing work-progress path and text fallback.

```powershell
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/browser-calendar-result
$python = '.\.vance\activity-env\Scripts\python.exe'
& $python .vance/probe-browser-calendar-result.py baseline
& $python .vance/probe-browser-calendar-result.py wheel
& $python .vance/probe-browser-result-spoken.py final settled
```

Reports and package hashes are listed in
`.vance/browser-calendar-result-evidence-index.json`. The owner runtime stayed
disabled, the earlier Bandwidth evidence was preserved, and spending was $0.

## Interruption followed by a Calendar correction

The previous revision intake missed the transcript “wait actually
Friday.” The pending-action tests reproduced a live old approval and
an extra proposal after the fixture provider had already accepted the
original. Revision intake now recognizes an interruption preface when
the same authenticated utterance explicitly continues with a correction.
A standalone “wait” still pauses speech. The correction keeps its normal
rules for material details and approval.

The isolated browser WebSocket probe sent pre-rendered 16 kHz clips
through the installed Vosk recognizer while the production Calendar
connector awaited a fixture response. The fixture already held the
approved Thursday event. The progress echo made no interruption. The
next clip produced “wait actually friday” and the host acknowledged the
interruption while the original remained running. The transcript
required review. Submitting it linked the correction to the original
operation and queued read-only reconciliation with no replacement yet.

After the fixture released its response, the worker verified Thursday
with one GET. The owner then supplied the exact Friday date and kept the
time. That produced a new exact review for an update to the same event.
A fresh signed fixture approval moved it to Friday, December 4 at
2:00 p.m. Central and kept the same attendee. The fixture had one
Calendar create, one update, one surviving event and one matching
result text. A saved voice status read used the same receipt. Replay
of either approval made no additional effect. Work-progress speech
stayed out of conversation history. The initial proposal used the
fixture planner. Reconciliation and the exact-date review used the
journal and existing Calendar rules.

Signed fixture SMS callbacks used the production adapter. An independent
in-memory Calendar fixture sat behind the production connector.
Audio came from local WAV files. No microphone, physical playback or
carrier delivery was measured.

The source and wheel replays each confirmed the interruption
after 11,200 input samples, or 0.70 seconds. Across the two runs, the
WebSocket interrupt request to host acknowledgment took 200.32 ms
median and 200.38 ms nearest-rank p95. The progress notice arrived
2.77 to 2.86 seconds after fixture Calendar acceptance. These
measurements cover protocol timing. Acoustic stop time remains open.

The full pilot passed 948 tests with two scheduler skips in 197.14
seconds. The wheel passed 150 tests, matched all 150 package paths
and passed the same audio workflow. Lint, formatting, targeted typing,
compilation and dependency checks passed. Spending was $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_revisions -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/wait-repair
.\.venv\Scripts\python.exe .vance/check-wait-repair-wheel.py
.\.vance\activity-env\Scripts\python.exe .vance/probe-wait-repair-voice.py source
.\.vance\activity-env\Scripts\python.exe .vance/probe-wait-repair-voice.py wheel
```

## Exact Calendar correction survives reconciliation

When a reviewed correction supplies a full date and explicitly keeps
the original time, the worker can prepare the new review after it
resolves the old operation. A verified event becomes a proposed update
to the same event ID and ETag. If the worker proves an original create
never dispatched, it can prepare a new create. Both require fresh exact
approval before a provider write.

The original receipt, replacement review and reconciliation job finish
in one database transaction. Throwing immediately before commit rolled
back both the receipt and review. After the lease expired, a fresh read
committed one review. Dropping the topic, changing context, supplying
newer bound details or adding an unresolved condition prevents the old
turn from automatically making a review. A native turn keeps its bound
route and cannot approve the new review with a plain SMS token.

The source and wheel browser WebSocket replays used installed Vosk with
a pre-rendered correction clip. Vosk heard “wait actually Friday.” The
exact date and same-time instruction were entered during transcript
review and submitted once. The existing operation remained running
until the Calendar fixture returned. One read-only reconciliation
produced the new review without a second inference. A fresh signed
fixture SMS approval produced one update
to the original event. Voice and text then reported the same verified
Friday outcome. The fixture recorded one create, one update and one
remaining event. This replay used no microphone, carrier or real Google
requests and spent $0.

On the prior code, the focused regression found no replacement review
after the original Calendar effect was verified. The updated revision
suite passed 35 tests. The full pilot passed 952 tests with two scheduler
skips in 201.35 seconds. The wheel passed 164 tests and matched all 150
package paths.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_revisions -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-resume
.\.venv\Scripts\python.exe .vance/check-calendar-resume-wheel.py
.\.vance\activity-env\Scripts\python.exe .vance/probe-calendar-resume-voice.py source
.\.vance\activity-env\Scripts\python.exe .vance/probe-calendar-resume-voice.py wheel
```
