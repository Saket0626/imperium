# Model-selected status evaluation

## Require a completed model decision

A voice turn can return a useful explanation after a model deadline.
The previous grading code counted that ordinary-chat fallback as a
passing model answer. The grader now requires a completed plan in
addition to checking the rendered reply and durable state. A regression
replays the actual voice fallback and verifies that the grader records a
failure.

The separate voice reply benchmark accepts a verified model-free Calendar
proposal when its owner intake and exact saved review pass the same
validation. The New Year fixture previously failed just because the
direct availability path made zero model calls. It now checks the
compiled January 1 window, fresh review and zero dispatch in that path.

The [recall and status fixture](../prototype/tests/fixtures/conversation_recall_status_v1.json)
seeds a corrected name alongside proposed mail. It checks that ordinary
recall uses the corrected name, then that an English status question
and a Spanish follow-up read the same task before and after the fixture
changes its state. Declared transcript rows and journal states are
synthetic. The new fixture passed with injected decisions on both host
paths and with the actual v23 Qwen model on the local voice path.
[Signed SMS and native-model evidence](batch-a-evidence.md#distinguish-conversational-recall-from-work-status).

## Earlier status evaluations

The next increment adds managed inference proof, request lifetime enforcement and
SYSTEM v9 prefix layout. See [inference readiness](inference-readiness.md). The v7/v8
records below remain historical evidence, including failed cases.

This increment evaluates the actual configured Qwen3-4B weights against saved task
state through both shared SMS and local voice. It extends the model-selected
`task.status` implementation; all33 requirements and Batches A/B/C remain open.

`ops/benchmark_work_status.py` creates temporary synthetic accounts, uses declared
fixture decisions to seed real shared-core proposals, then switches to the caller's
actual reasoner for evaluated turns. Fixture seed calls are counted separately and
are not claimed as model inference. Synthetic journal/receipt states are independent
test inputs, not real Gmail, Calendar or carrier outcomes. No SMS adapter, connector,
owner configuration, provider credential or executor worker is attached.

The frozen `work_status_threads_v1.json` covers pending/verified/uncertain work,
ambiguous mail, calendar among mail, no prior work, disconnected data, untrusted
memory, ordinary chat and an exact fresh Calendar read proposal. It includes
English, Spanish, Japanese and French status follow-ups.13 turns per profile/channel.

Each record preserves the raw model context/plan, before/after SQL snapshots,
structured host status evidence, response, timing and failed checks. Safe error
categories are captured without arbitrary exception text. Grading requires the
right tool, owner-linked task and saved state; a plausible-looking answer alone
cannot pass. Existing action payloads/state/approvals must remain unchanged; no new
action or review is allowed for status/chat. A fresh read must instead create the
exact unapproved proposal with no dispatch. Receipt facts/delivery uncertainty are
checked against fixture expectations. Only simulated played prefixes enter voice
history; no raw unplayed reply is journaled.

Five harness tests include deliberately wrong task/state, changed recipient,
duplicate action/review, bounded error categories and task state changing behind
conversation history. Their fixture decisions are not evidence of model quality.

## Baseline and instruction change

The previous goal turn was progress (implementation114193a/checkpointce81e42).
This turn rechecked clean main/origin, instructions, full goal and stopped owner
runtime before work. The signed Ollama-bundled llama-server and same pinned Qwen
GGUF are reused with the existing authenticated/offline/Windows job wrapper.
No Windows policy or owner config changed; no installer/Ollama server was started.

Actual SYSTEM v7 baseline:20/26 checks pass across Friend SMS/voice. One early SMS
request fails `reasoning-transport-unavailable`. Five responses fail because the
model returns action:null and answers from conversation or denies status access:
Japanese SMS, Spanish/Japanese voice and both ambiguous-mail cases. The negative
“not sent” wording happens to agree with the seeded pending state but is not a
current journal read, and the ambiguous reference was not resolved. These failures
remain in raw reports; they are not relabeled as successful tool use.

SYSTEM v8 explicitly requires current saved status rather than inferring positive
or negative outcomes from previous replies, including repeated/non-English turns.
It explains omitted IDs/host ambiguity and adds versioned examples for ambiguous
drafts and a Japanese request. These are model instruction examples; no production
phrase matching or canned conversational answers are added. Tool/execution authority
and deterministic receipt rendering are unchanged.

The same v1 suite under v8 returns23/26 passing checks. All23 completed model
responses pass; three early SMS requests fail `reasoning-transport-unavailable`.
The recorded durations are109.115s,847.425s and937.727s despite the configured60s
request timeout. Windows System events record Modern Standby, hibernation and
resume during the run. These are host-resume-confounded failures, not measured
model startup latency; no laptop power settings were changed. Preserve them.
The v7 baseline's first error is60.045s. The v8 run's successful reply-text n23
median10.134s/p9536.300s versus v7 n25 median9.511s/p9535.505s includes different
success populations and uncontrolled host load; it does not prove a speed change.

`work_status_holdout_v1.json` has unseen Spanish/Japanese/code-switching wording,
ordinary science, a distinct fresh Calendar read, and a pending→uncertain→verified
synthetic journal transition behind unchanged conversation history. The latter
requires reading the same task again, not repeating an old assistant reply.
Eight turns per profile/channel; the holdout wording is not in the prompt examples.

Actual v8 holdout:23/24 across Friend/Butler/Robotic voice. All nine journal-state
observations across the three profiles follow the same target from proposed to
uncertain to verified; no earlier assistant reply substitutes for the updated row.
One first Robotic request fails `reasoning-invalid-response` at60.330s. The other
23 requests pass, including unseen multilingual wording, ordinary chat and exact
fresh read proposals. No provider write, new status action or approval consumption.

The separate diagnostic replays that exact Robotic fixture three times with a
bounded observer wrapping the original strict JSON parser, without changing its
inputs/results. First attempt again fails; its24 parsed SSE events contain105
characters of a syntactically valid partial task.status plan and no finish signal.
The next two attempts complete/validate and pass. Thus partial content remains
rejected; the first attempt is not counted as successful tool use.

A deterministic valid-SSE-line/expired-clock test reproduces a diagnostic defect:
the deadline branch reports `reasoning-invalid-response`. The final code separates
`reasoning-deadline-exceeded`; connection cleanup, incomplete-plan rejection and
the existing non-retryable policy remain unchanged. The test fails before the fix
and passes afterward. Historical model reports retain their original categories.
This fixes error classification, not cold/profile-switch latency. The diagnostic
wrapper's exit0 means it completed recording, not that its2/3 evaluation passed.

Both holdout/diagnostic wrappers explicitly run two synthetic startup calls before
evaluation: first transport error at about60s, second complete at40.078s/38.047s.
Returned plans are never executed. These are four extra real model requests,
separate from79 evaluated turns (83 requests total across all runs). Fixture setup
uses41 injected decisions, counted separately. All four owned wrappers exit0 and
authenticated readiness is false after cleanup. No owner configuration changed.

Holdout successful reply-text n23 median10.502s/p9528.634s; diagnostic successful
n2 median6.482s/p956.727s. These small, differently warmed populations are not a
controlled latency comparison or proof of the subsecond first-audio target.

## Running and interpreting the probes

Start an explicitly owned authenticated loopback model with the existing supervisor
and a synthetic configuration pinned to the trusted native executable and same
weights. Keep the owner messaging worker disabled. With its ephemeral key in the
environment, reproduce the evaluation:

```powershell
.venv\Scripts\python.exe ops/benchmark_work_status.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --runs 1 --profiles friend --channels sms voice --output .vance/status-threads-new.json
.venv\Scripts\python.exe ops/benchmark_work_status.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --runs 1 --profiles friend butler robotic --channels voice --suite prototype/tests/fixtures/work_status_holdout_v1.json --output .vance/status-holdout-new.json
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_status_benchmark.py -q
```

The CLI refuses existing report paths, restricts the model endpoint to IPv4
loopback and records the fixture hash, instruction version and source hashes at
the start. The v7 baseline has a separate38-file frozen source map; preserve it
alongside the later source-map-bearing reports. Reports contain synthetic content.

Readiness of health/model endpoints is separate from first successful inference.
Early transport errors and host sleep/resume remain an unresolved readiness gate.
The holdout research wrapper may perform explicitly recorded synthetic startup
probes before evaluated turns to distinguish warmed tool accuracy from startup
failure. These calls count separately, never execute a returned plan and are not
a shipped startup fix or proof of cold readiness. Do not silently exclude failed
attempts from the overall record or claim that warmed success fixes startup.

Latency ends at reply text. There is no microphone, synthesis, audible playback,
carrier, Hume, human comfort, true first-audio or scale acceptance. The first
observed request is not a controlled warm/cold benchmark; host load is uncontrolled.
Keep model/provider/human evidence distinct and preserve exact failed cases.

## Final verification

Default regression561 collected:559 passed/two existing opt-in scheduler skips,
420.336s; six new tests. Focused benchmark5/5 and reasoning22/22 pass. Ruff lint/
format on four changed Python files, compile, dependency check and two-module
mypy pass. Whole-pilot mypy retains the same57 existing diagnostics in six files/
36 modules, compared after removing line positions; it is not a clean type check.

The final wheel matches41 packaged Python/HTML/JS source files byte-for-byte and
passes actual isolated ZIP import/shared-voice/read-tool checks with SYSTEM v8.
SHA256 `5cbf72362f36a7cccba4b169d4204df621fb99198d4ec1cd9f8fce5f962cb9a4`.
The pre-deadline-fix wheel/report is preserved separately. The private v8 evaluation
source ZIP freezes41 files from the model trials; final package/index source hashes
distinguish the later error-category-only fix.

Private evidence: `status-threads-{baseline,refined,repeat,diagnostic}.json`, their
runtime/progress files, `status-threads-diagnostic-stream.json`,
`status-threads-power-events.json`, `status-threads-regression.txt`,
`status-threads-final-mypy.txt`, `status-threads-final-package.json` and the separate
v7 baseline source map/v8 evaluation ZIP. Preserved failing deadline regression:
`status-threads-deadline-baseline.txt`. No transcript/raw report is silently revised
to match the final code or declared a live owner/provider success.

Next independent gate: add actual per-request UTC timing and diagnose inference
readiness, first-request failures and stale work across host sleep/resume. Distinguish
controlled startup probes from power-interrupted runs. Keep owned supervision and
Windows policy intact; do not start owner messaging. Re-run frozen suites before
promoting the signed runtime into owner configuration. Provider403/$0 restrictions
and the original uncertain SMS journal still apply.
