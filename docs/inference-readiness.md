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
Model results also recheck readiness before returning. Availability is separate
from approval/dispatch authority and cannot grant it.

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
