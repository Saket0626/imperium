# Inference readiness and request lifetime

This increment continues the full33-requirement goal after implementation926f0c5/
checkpointe68f73e. The owner worker remains disabled; all Batches A/B/C stay open.
No provider access, money, power-policy change or owner configuration promotion.

The [slot recovery follow-up](model-slot-recovery.md) records authenticated
idle-slot checks and a prompt primer evaluated with the native runtime. The
managed candidates remain experimental after timing out on full readiness.
The [full startup check](startup-canary-speech.md) supersedes the original
three-attempt policy below. It gives startup one complete no-action probe and
preserves the separate user-turn deadline.

## Discard buffered answers when the model restarts

The supervisor publishes the verified inference generation with each
readiness heartbeat. Transport loss, wrapper replacement and a detected
resume invalidate the generation. Text and voice capture the generation
before inference and compare it after parsing the complete result. A changed
or unavailable proof returns the existing retryable `reasoning-not-ready`
error before a reply or tool proposal is handed back. A refreshed heartbeat
in the same generation keeps the turn eligible. A context-limit fallback
checks the generation before issuing a second request.

Unstamped readiness files from an older supervisor fail closed for a
managed client. Start the supervisor and managed clients from the same
package when applying this change. Standalone explicitly configured
clients still use their existing readiness behavior.

The regression held a valid Calendar proposal while the proof renewed.
The old adapter accepted it across both a transport recovery and a wrapper
replacement. The updated adapter rejected both and accepted the exact
same shape of proposal on a fresh turn. An ordinary heartbeat within one
generation preserved the in-flight result. Generation also advances on a
detected resume. The idle browser status check covers compatible proof
reading from a separate process state directory.

Two matched Windows runs used the pinned local Qwen3-4B, an authenticated
loopback SSE turn and the verified synthetic startup cache. The harness
held the complete model response, ended the owned wrapper by its process
handle and waited for a verified replacement before releasing the buffer.
The previous package returned the buffered answer after 13.95 s of recovery.
The updated package returned `reasoning-not-ready` after 16.63 s of recovery
and advanced from generation 1 to 3. The web and worker processes survived
both replacements. Fresh Qwen turns succeeded in both runs. A separate
signed RCS fixture verified one exact Calendar write per run after review
delivery and owner approval. Both supervisors exited normally, their
loopback ports closed, and the cache digest matched. These are two observed
local recovery timings with an artificial response hold and fixture effects.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/model-generation-fence
$wheel = (Get-Item .vance/wheels/model-generation-fence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k completed_reply_requires -k fresh_current_instance -k resume_and_transport_loss -k idle_company_status test_pilot_readiness test_pilot_local_voice
& $python -m unittest -q test_pilot_readiness test_pilot_reasoning test_pilot_model_runtime test_pilot_model_supervision test_pilot_supervision test_pilot_local_voice test_pilot_voice_service test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_privacy test_pilot_company_controls test_pilot_context_handoff
& $python -u .vance/probe-model-generation.py prior .vance/NEW-model-generation-prior
& $python -u .vance/probe-model-generation.py fenced .vance/NEW-model-generation-fenced
```

The private results are indexed in `.vance/model-generation-evidence.json`.
All 460 targeted packaged tests passed. Four focused cases also passed
three repeated runs. Ruff, formatting, targeted typing, compilation and
dependency checks passed. All 160 packaged runtime files matched source.
The owner database and protected configuration matched their recorded
digests. Owner runtime disabled, $0.
Live handset delivery and carrier playback remain open.

## Tell the owner when a model retry is queued

When a text model request times out and qualifies for another attempt,
the worker saves the retry and one status text in the same transaction.
The status uses the account's wording profile and the original route.
It can dispatch while the parent is still waiting and all contact and
grant checks pass. A finished, expired or revoked request leaves the
status out. The notice has its own journal identity and describes only
queued reasoning.

The managed worker checks its authenticated local slot before counting
another inference request for the same turn. Busy and unreadable slots
leave the turn waiting without using an attempt or the daily model
allowance. The recovery window is 75 seconds from the saved deadline.
The worker reads the same time after restart and uses the existing
timeout reply if the window has elapsed. The startup probe, voice
deadline and external action stage keep their own timing and authority.

An isolated run used the pinned local Qwen3-4B and forced the first
ordinary request to a one-second deadline. The slot reported busy
2.34 seconds into the test and idle at 7.52 seconds. The second
inference took 22.13 seconds and the full fixture turn completed in
29.77 seconds. The signed Bandwidth fixture saw one retry notice and
one final answer. It counted two inference requests and zero actions.
This is one owned local model run with simulated messaging, following
a separate startup inference.

The previous wheel produced no retry notice in the two matched
message tests. The updated fixtures exercised restart during recovery,
bounded waiting, quiet-time suppression, native grant revocation,
and a resumed exact Gmail draft. The draft stayed proposed until the
native review was delivered and the owner fixture gave fresh approval,
then produced one exact fixture send. Source passed 57 focused tests,
the exact package passed 309 and all 158 runtime paths matched source.
Owner task disabled and $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -u .vance/probe-model-deadline-retry.py model-deadline-retry-repeat --prefill --managed-catalog
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/model-deadline-retry
$wheel = Get-Item .vance/wheels/model-deadline-retry/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.engine as e; assert '.whl' in e.__file__; unittest.main(module=None)" -q test_pilot_service test_pilot_messages test_pilot_readiness test_pilot_reasoning test_pilot_model_runtime test_pilot_model_gateway test_pilot_calendar_plan test_pilot_bandwidth_integration test_pilot_local_voice test_pilot_rbm_runtime
```

The private report is
`.vance/handset-native-model-deadline-retry-source/report.json`.
The local model wrapper exited 0 and its listening port closed. Next,
measure ordinary warm and cold model-dependent requests separately from
slot wait and keep the live handset acceptance gate open.

## Application behavior

The managed runtime now distinguishes authenticated model transport from one
validated inference. `InferenceReadiness` runs one bounded background probe worker,
at most three attempts per model identity/generation. The synthetic prompt has no owner
history/memory, requests no action, and uses the public tool schema. A returned
action is rejected, never executed. Logs/proofs contain lifecycle/timing/token
metadata and bounded error categories, not the response or API key.

Readiness uses the owned process object, request cancellation and a generation
fence. A model replacement, transport loss or supervisor polling gap over15seconds
invalidates the proof; a late old worker cannot publish success. A fresh probe is
required. Three failures stay failed until the identity/generation is reset rather
than generating an unbounded retry queue. This proves one inference, not all
future questions, connected-account access or task completion.

Supervised callers require an atomic proof bound to the runtime instance and
per-run key digest, with a10-second wall-clock freshness window. Missing, stale,
future, malformed or mismatched proofs fail closed. Plain manual adapters retain
their explicit setup contract; standalone model HTTP health is not inference proof.
Model results also recheck the original inference generation before returning.
Availability is separate from approval and dispatch authority.

The worker continues running independently during warmup. Only model-dependent
SMS conversations defer for5seconds, without consuming their task retry/model
allowance. One queued acknowledgment is idempotent and cannot dispatch after its
parent finishes/expires or loses context. Voice/company gets an honest loading
reply; controls, exact factual fast paths and local company routines remain usable.
Existing external actions keep their independent permission/receipt lifecycle.
Task expiration, account epochs, context generations and dispatch checks still apply.

The supervisor publishes transport and inference status separately and reports
`starting` during the probe. The background start command allows up to210seconds
for the bounded startup phase; it still fails if readiness never completes. This
change does not enable the scheduled task or modify its registration/power settings.

## Request boundaries and instrumentation

`ChatReasoner` has one budget beginning before transport, covering headers, body,
validation and the final readiness check. Monotonic and wall-clock budgets prevent
a backward clock adjustment from extending a request and reject results following
a long suspend even on clocks that exclude sleep. Owned loopback SMS and voice
share cancellable SSE; bounded incremental reads prevent a dripping incomplete
line from resetting the budget. Headers consume the same budget as body reads.
Response and connection handles are explicitly closed on success/failure/cancel.
No partial plan is spoken, journaled as an answer or given execution authority.

External/injected request sessions retain their transport contract, with one
acceptance deadline across headers/body/validation. A sleeping CPU cannot enforce
a wall timer while suspended; results are rejected when execution resumes. This
is not a claim of preempting the operating system or stopping remote compute.

Optional content-free metrics include actual UTC start/end, connect, headers,
first nonempty model fragment, validated completion and total duration. The first
fragment may be JSON syntax; it is not intelligible speech. The work-status benchmark
now records these and actual UTC turn boundaries separately from its fixed prompt/
receipt clock. They are not durable personal memory. SYSTEM v9 puts the common tool
catalog before variable wording/channel settings to improve reusable prefix length;
facts, schema, permissions and voice preferences remain unchanged.

### Complete the framed read before rejecting its media type

The owned loopback gateway reads the body of an authenticated chat
request with valid, bounded framing before deciding whether its media
type is supported. This gives an ordinary Windows HTTP client the
HTTP 400 response after it finishes sending the body. The gateway
rejects invalid framing during header validation. Only an accepted
JSON request can reach native inference.

A local fixture that sent headers first and the body later reproduced
the premature response on the prior code. The rebuilt package received
the full body, returned the JSON error and made zero native requests
for that case. It also passed 20 repetitions of the combined SSE and
media-type check. All 150 wheel files matched source.

## Actual local evidence

The signed Ollama-bundled native server and the same pinned Qwen GGUF were reused
through real supervisor/web/worker processes with empty accounts and no provider
configuration. Startup probes were real local model requests. Both runs stopped
through their owned supervisor and all children exited0 without forced termination.

The first prototype held the worker until inference was proven; that startup policy
was replaced to preserve independent work. Its source is frozen separately. Transport
appeared at35.968s; full readiness115.156s after one expired probe and one17.516s
completed probe. The frozen three-profile holdout produced23/24: all completed
responses pass. One Friend verified-state turn crossed a long standby interval:
21:47:20.565Z→21:55:59.677Z. The request trace shows headers62ms, first fragment
15.672s, then `reasoning-deadline-exceeded` at515.937s. Windows power events confirm
Modern Standby during that interval. The late incomplete plan produced no effect.
It remains a failed uninterrupted-turn benchmark case, not a fabricated success.

The final policy starts the independent worker before model proof, while whole
runtime readiness stays false. Transport19.016s; one expired probe followed by a
27.797s completed probe; full readiness107.422s. An explicit proof-guarded real
three-turn conversation follows one synthetic mail task through proposed→uncertain
→verified,3/3 correct, no new business action or provider call. Reply-text n3
median10.431s/p9510.649s. The first holdout's successful n23 median12.528s/
p9532.448s. These are small, uncontrolled populations, not a causal speed comparison.
There is no measured subsecond first audio, physical microphone, handset, real call,
Hume, human comfort or scale acceptance. Startup remains slow.

A separate real local-executor check with an explicitly injected persisted approval
schedules one synthetic reminder while `ready()` is false, without calling the model
or a provider. This is evidence of independent local work, not an owner approval or
proof of real Google/SMS sending. The evaluated neural turns total27; initial startup
attempts and at least one resume re-probe are separate. The prototype did not retain
an exact cumulative probe counter across reset, so total inference requests are a
lower bound (at least32), not an asserted exact count.

The final freshness/cleanup-only follow-ups reject a valid plan after proof loss,
close HTTP responses explicitly and clear managed health on shutdown, including a
stop before the first health tick. These are exercised by focused regressions;
the recorded model trial outputs retain their original snapshots/categories.

## Verification and next gate

Focused coverage includes actual fragmented/dripping loopback SSE, shared header/
body budget, wall/monotonic clock changes, lost readiness, old-identity proof rejection,
bounded attempts, proof expiry/nonce/key validation, queued conversation recovery,
late/expired/stale work, no extra approval, stale wait-ack suppression, voice controls
and immediate managed shutdown. The initial full run found one old coordination
fixture equating transport with readiness; it now models both signals independently
and proves the worker remains available. Initial failure/socket warnings are retained.

Final default regression580 collected:578 passed/two existing scheduler skips,
500.096s;19 new tests. Initial579 run had one failure and socket warnings; final
report has no ResourceWarning. Focused reasoning27/readiness11/loopback3/model
coordination2 checks pass; the existing13 real process-lifecycle tests also pass.
Lint/format on13 changed Python files, compile, dependency check and PowerShell AST
parse pass. Whole-pilot mypy retains exactly the same57 diagnostics in six files/
37 modules (one new module); the changed reasoning/readiness/benchmark modules
type-check cleanly. This is not a clean whole-project type check.

The wheel's42 pilot Python/HTML/JS files match source byte-for-byte. Actual isolated
ZIP import checks SYSTEM v9, readiness fallback, factual controls and no action
creation. Wheel SHA256:
`93ee331d2707228b4c69ea94bcbac38381937aa0263ffd85869d97f519c1bd51`.

Reproduce with the existing environment:

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.venv\Scripts\python.exe -m mypy prototype/imperium/pilot
.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/readiness-wheel-verified
```

Private evidence uses `readiness-*`: managed/final-managed runtime reports and
conversation data, real UTC/transport traces, power events, held-worker source ZIP,
focused reports, initial and verified regression/type/build/package reports. All
synthetic setup calls and startup attempts are distinct from evaluated model turns.
The original uncertain SMS journal and distinct provider403 are unchanged.

Next: controlled latency profiling and voice continuation against the same complete
turns, preserving power interruptions and failed cases. The owner runtime still needs
its independent activation/live transport gates; local inference proof is not live
Gmail/Calendar/SMS/phone acceptance. Never promote an entire batch from this component.

## Recover long conversations within the local context limit

At `6cd3e1b`, the pinned owned Qwen3-4B accepted the two short control
turns. The same requests with twenty older synthetic history rows were
rejected. A separate native probe observed HTTP 400 with
`exceed_context_size_error` for 17,450 and 17,451 prompt tokens against
the configured 8,192-token context. The previous application surfaced a
generic request rejection. Both long fixtures put the correction in the
latest prior exchange.

The local client now recognises that exact bounded JSON error and
makes one shorter attempt inside the original request deadline. It keeps
the most recent prior owner turn and its following replies, the current
owner request, retained account data, the host clock, planning rules,
and the original structured response schema. The host tells the model
to ask for details missing from the shorter context. Stored history is
untouched. The restricted model gateway passes only the typed error
marker and strips native diagnostic fields. Other model and transport
failures still follow their existing paths.

If the smaller request yields an action, the host records an exact
approval requirement for that proposed action. The standing grant alone
cannot dispatch it, including after an expired approval. Voice retains
its exact SMS review requirement. If the context still cannot fit, the
wording profile asks the owner for the key details and no work starts.

| Voice fixture | Baseline short prompt and reply time | Baseline long prompt | Recovered long prompt and reply time |
| --- | ---: | ---: | ---: |
| Corrected workshop name | 2,918 tokens, 12.55 s | 17,450 tokens, rejected | 2,956 tokens, 13.04 s |
| Exact Gmail draft | 2,919 tokens, 12.82 s | 17,451 tokens, rejected | 2,957 tokens, 12.70 s |

The recovered reply used `ORCHID-42`. The draft had the exact expected
recipient, subject and body and stayed unapproved. These are individual
voice-text measurements after isolated prefill, with simulated playback.
They establish recovery for these fixtures. Broader relevance selection
and content that is still too large for a shorter request remain limits.

The baseline and diagnostic probes, then the fixed-source voice probe,
ran as follows. Each uses a separate synthetic state directory and owned
local process. Choose a fresh output directory on repeat.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-retained-context-probe.py baseline
.\.venv\Scripts\python.exe -u .vance/run-retained-context-diagnostic.py diagnostic
.\.venv\Scripts\python.exe -u .vance/run-retained-context-probe.py recovery
```

The final source regression passed 195 checks. The exact wheel passed
194 checks and all 155 packaged paths matched source. Ruff, formatting,
compilation and dependencies passed. Targeted runtime typing has the
same one pre-existing engine diagnostic as `6cd3e1b`. An initial
no-build-isolation attempt lacked `bdist_wheel`. The normal isolated
build succeeded.

```powershell
.\.venv\Scripts\python.exe -m unittest test_pilot_reasoning test_pilot_model_gateway test_pilot_model_runtime test_pilot_request_deadline test_pilot_draft_review test_pilot_service test_pilot_local_voice test_pilot_profile_threads test_pilot_presence test_pilot_reply_benchmark -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/retained-context-final
.\.venv\Scripts\python.exe -u .vance/check-retained-context-final-wheel.py
```

The final wheel also ran the actual local model through the signed SMS
fixture. A direct send request arrived with a standing grant and the
same long history. It produced the exact corrected draft in 15.46 s
through the synthetic review submission, with zero connector effects.
The successful inference used 2,968 prompt tokens. A fresh signed exact
approval caused one fixture connector effect, the task reached verified,
and replaying the same approval created no additional effect. Three
outbound fixture submissions were recorded. No external transport or
connected account took part. The first harness run stopped on a status
summary without task arguments. The corrected run reads the full task
journal. Both owned wrappers closed cleanly.

```powershell
$wheel = Get-Item .vance/wheels/retained-context-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-retained-context-sms-wheel-final.py sms-wheel-final
```

The owner service stayed disabled, the earlier Bandwidth receipt and
owner config hashes matched, and spending was $0. The private evidence
index links the two native errors, recovery records, package hash and
the signed fixture counts to the published revision. The next input-size
check should cover a single very large prior exchange that leaves too
little room even after older turns are removed.

## Select relevant context in oversized turns

At `ef0ef82`, a dense prior exchange and an older correction buried in
twenty archival rows both reached the 60-second reply deadline. A third
turn with twenty unrelated saved records reached the context limit and
asked for details despite having the requested fact. The dense exchange
used synthetic UTF-8 data within the normal per-message character bounds.

The owned local route now compacts before inference when the newest
prior exchange exceeds 8 KiB of UTF-8 or the input crosses the transport
frame limit. The typed native rejection still permits one attempt with
reduced context. The original provider deadline remains in force and a
context rejection on a compact request returns the normal clarification.

The compact request keeps the unchanged current turn, tool schemas,
host instructions and turn-bound records. A 2 KiB budget covers optional
prior messages and saved facts. Whole prior messages are selected from
the best matching owner exchange and the latest exchange. Saved fact
names are compared with the current user text. Stored history and facts
remain intact. This is a local lexical heuristic, so paraphrases and
older references can still require clarification. The action derived
from reduced context still requires exact review.

The first selection probe kept the saved fact but the model treated the
question as a previous task's status. A recovery instruction then
distinguished the value of a saved fact from the status of earlier work.
The next matched source run answered all three synthetic questions and made
no action proposal. Results show reply text after isolated prefill, one
observation per case per build, with simulated playback.

| Case | `ef0ef82` | Final source |
| --- | --- | --- |
| Dense prior exchange, general question | Timed out at 60.09 s | Explained the compass in 13.55 s |
| Saved fact among unrelated records | Asked to repeat details | Recalled ORCHID-42 in 17.21 s |
| Older correction among archival rows | Timed out at 60.06 s | Recalled the ORCHID-42 correction in 19.08 s |

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-context-relevance-probe.py baseline
.\.venv\Scripts\python.exe -u .vance/run-context-relevance-probe.py recovery
.\.venv\Scripts\python.exe -u .vance/run-context-relevance-probe.py grounded
```

The three native reports share the same recorded fixture. Repeating the
historical arms requires their corresponding source and fresh output
directories. The source and package tests also check that the complete
current input survives compaction and the restricted model gateway
preserves the typed context-limit path.

The first wheel ran the signed SMS fixture with a long conversation and
twelve unrelated saved facts. The pinned model produced the exact Gmail
draft in 16.58 s through the fixture review submission. The standing
grant caused zero effects before review. One fresh exact approval reached
verified in the fixture and replay produced no additional effect. No
live carrier or connected account took part.

An omitted introduction still prompted the model to select task status.
The packaged model run reproduced that selection and correctly selected
task status for a real question about earlier work. The host now asks for
the missing reference when a compacted turn selects task status and the
journal resolves no task, unless the owner supplied an exact task ID.
All six native decisions replayed through the final wheel, including
both unresolved cases and the exact signed approval. The final wheel
contains the same reasoning source as the native run. Replay verifies
the host changes with identical model output. It introduces no new
inference or provider requests.

The focused source passed 207 tests and the final wheel passed 198.
All 155 final wheel paths matched source. Ruff, formatting, compilation,
targeted typing and dependencies passed. The owner task stayed disabled,
the prior SMS receipt and owner config hashes matched, and spending was $0.

```powershell
.\.venv\Scripts\python.exe -m unittest test_pilot_reasoning test_pilot_model_gateway test_pilot_model_runtime test_pilot_request_deadline test_pilot_draft_review test_pilot_service test_pilot_local_voice test_pilot_profile_threads test_pilot_presence test_pilot_reply_benchmark test_pilot_status_benchmark -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/context-relevance-dialogue
$wheel = Get-Item .vance/wheels/context-relevance-dialogue/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-context-relevance-dialogue-wheel.py dialogue-wheel
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/context-relevance-published
.\.venv\Scripts\python.exe -u .vance/check-context-relevance-published-wheel.py
$wheel = Get-Item .vance/wheels/context-relevance-published/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/replay-context-relevance-published.py
```
