# Host clock placement and measured local inference

This increment addresses requirements12/26 of the expanded VANCE goal and exposed
a calendar-reliability issue relevant to13/15. It is a component change, not
acceptance of Batch A, B or C. All33 requirements remain in scope. Clean main/origin,
applicable instructions, completed historical agents and the stopped owner runtime
were revalidated before editing.

## Change

Instruction version `vance-core-2026-11-17-v12` keeps the same base instructions,
capabilities, profile, memory,24-message history limit,6,000-character message limit,
structured plan schema and complete-response validation. The changing UTC clock
and owner timezone move from the initial system message to a separate host system
message after retained history, immediately before the current owner turn when
one exists. No history is replaced by an implicit provider cache. Corrections and
current time are still supplied explicitly on every request. The clock is never
saved as owner content or durable memory.

V10 exposed a real timezone error: at03:00Z December2, the model answered December2
instead of December1 in Chicago, then proposed tomorrow's read on December3 instead
of December2. Both checks failed, including a materially wrong-date proposal. No
executor/provider was present; it was never dispatched. V10's relative-date path is
not accepted. Preserve both plans in the original report.

V11 adds host-computed local date, weekday, time/offset and canonical UTC to that
same late clock message. The model is instructed to resolve relative dates from
the local calendar date. Python's zone database performs conversion before any
inference; missing offsets and invalid clock/timezone inputs fail closed. This is
an explicit factual input, not a scripted conversation or another model call.
Winter/summer, previous-year and Tokyo forward-date fixtures cover host conversion.
V11 fixed both Chicago cases, but its expanded clock suite repeated a New Year
error twice: tomorrow from local December31 was proposed as January3 rather than
January1. That material wrong-date proposal blocks the v11 relative-date path too.
Its14-case repeated clock suite and all failures remain separate from v10 evidence.
V12 also supplies the host-computed tomorrow date, including year rollover; it
does not delegate that arithmetic to the model. Overflows/invalid clock inputs fail
before inference. V12's evidence is separate below; earlier numbers are historical.

The candidate allows the local runtime to reuse more of an unchanged conversation
prefix. A changed memory, catalog, profile or earlier message can still invalidate
that prefix. There is no new cross-account context store, routing shortcut,
conversation phrase table, model call or execution authority. Cache contents remain
inside the existing authenticated local inference process; cache-ram remains0 and
parallelism1. This does not establish multi-user cache isolation or production scale.

Callers opting into diagnostic metrics can now observe these bounded numeric,
provider-reported fields when present:

| Field | Meaning |
| --- | --- |
| `provider_prompt_tokens` | Reported total input tokens |
| `provider_cached_tokens` | Reported cached input, bounded by reported input count |
| `provider_prompt_evaluated_tokens` | Native runtime's reported prompt evaluation count |
| `provider_prompt_ms` | Native runtime's reported prompt processing time |
| `provider_output_tokens` | Reported generated tokens |
| `provider_output_ms` | Native runtime's reported output generation time |

These are diagnostics, not authoritative facts, billing records, permission or
completion proof. Only allowlisted numbers are copied; malformed/oversized optional
numbers are ignored. A request clears its diagnostic destination before recording
new stages. Standard usage totals and plan acceptance remain unchanged. Production
calls do not acquire automatic transcript/audio logging. Existing UTC/connect/
headers/first-fragment/complete/elapsed timings remain separate. First JSON syntax
is not intelligible audio; speech still waits for a complete validated plan.

## Experiment and failures

Same pinned signed CPU runtime and Qwen GGUF as `inference-readiness.md`,6 threads,
8,192 context, one authenticated loopback process, no application worker/connector,
owner credentials or provider writes. Artifact hashes were checked before launch.
Synthetic histories and reserved test accounts only. Every actual neural request,
including startup failures, is counted. Every request gets an advancing host clock;
fixed benchmark time cannot manufacture perfect prefix reuse.

The first trial preserved a60-second startup timeout, then a successful startup
request with32.370 seconds of prompt evaluation and2.805 seconds output generation.
Three old-layout requests with the same23-message synthetic correction history
took47.984/50.453/50.797 seconds to complete; all recalled Pelican without an action.
They evaluated928/927/927 prompt tokens. The first cold long-history candidate
request also timed out at60 seconds. The harness stopped on that error; its wrapper
exited0 and port closed. No partial answer was accepted. That run is not a completed
paired comparison and remains preserved as `clock-prefix-report.json`/progress.

A separate bounded warm-up trial is recorded independently. It measures candidate
warm history reuse, then the unchanged standard status fixture on both layouts,
the unchanged three-profile voice holdout, selected ordinary/correction/draft
fixtures, and fresh clock versus misleading history/memory. Fixture setup proposals
and SQL task receipts are synthetic; no approval grants a real provider operation.
Observed results follow.

The completed standard SMS suite has13/13 passes on each layout. Time to host reply
text (including the first request after switching layouts):

| Layout | n | Median | p95 |
| --- | --- | --- | --- |
| v9 reference | 13 | 11.555 s | 51.395 s |
| v10 candidate | 13 | 11.210 s | 56.985 s |

The candidate's p95 is worse in this small sample. Both first requests rebuilt the
layout-dependent prefix, and the fresh calendar proposal generated109 tokens in
each run (24.276/26.845 seconds output generation). Do not extrapolate the repeated
long-history gain to all requests or claim a general tail-latency improvement.
p95 uses nearest rank;13 samples do not establish a population tail.

The unchanged voice holdout completed23/24 across Butler, Robotic and Friend. All
nine pending→uncertain→verified observations passed against independently changed
SQL journals. The Butler ordinary-science request began23:11:33Z; Windows recorded
Modern Standby at17:11:38 local and resume17:25:01. Its deadline error returned at
23:25:01Z, with no action in the saved state. All23 completed responses passed;
this is still23/24, not a clean pass. Successful reply-text median12.938/p9529.966
seconds, n23; failed/standby duration is retained separately, not described as model
compute time. Power settings were not changed and the live handle was re-polled
after resume rather than launching overlapping inference.

V11 subsequently passed12/14 clock cases,3/3 changing-state observations and2/2
exact draft/correction checks. Its two New Year failures are unaccepted. V12's
unchanged clock cases passed14/14 over two runs: Chicago date and rephrasing,
tomorrow's exact availability range, summer local date, New Year tomorrow, Tokyo
date and Tokyo tomorrow's exact range. Old-date history and a conflicting external
memory note were present in every case. These are synthetic model/argument checks,
not real Calendar reads or a guarantee across all temporal expressions/languages.
V12 is not credited with v10's earlier latency measurements.

V12 also passed3/3 changing saved-task states and2/2 exact recipient-correction
checks through the actual shared core. Old proposals were cancelled and replacement
payloads required fresh review; no sending occurred. It used21 neural requests,
including two explicit startup attempts (the first expired). Across all four trials,
115 actual neural requests were recorded, including eight startup requests;24
additional fixture seed decisions were injected setup, not neural inference.
All four owned wrappers exited0 and ports closed; no forced wrapper termination.

## Verification and remaining work

Final full regression:588 collected,586 passed/two existing scheduler skips,
151.603 seconds, no ResourceWarning. The initial full run had three failures/one
error in voice-analysis integration fixtures (370.671 seconds). Isolation reproduced
them with an injected reasoner, independent of the model changes. The test client
was waiting for each cadence response before capturing the next100-ms audio frame;
round-trip/Store time accumulated against its sample clock. It now schedules frames
on an absolute source clock and drains cadence events afterward. Production stale,
consent, media and expiry guards are unchanged. A first paced recheck crossed another
actual standby (18:00:19–18:03:00 local) and had two errors; it remains preserved.
The subsequent healthy15-test focused run passed in12.182 seconds before the full
verified run. Timeouts now include recent event types/codes for diagnosis.

Lint/format on four changed Python files, compile and dependency checks pass. The
changed reasoning module type-checks cleanly. Whole-pilot mypy retains exactly the
same57 diagnostics in six files/37 modules; it is not a clean whole-project check.
All42 pilot Python/HTML/JS files match the wheel byte-for-byte. An actual isolated
ZIP import checks v12, local/tomorrow year conversion, readiness fallback, controls
and no action creation. Wheel SHA256:
`b1d68c917749ea3fb9f5c5bfaddab0a64ac96dab4f18511e90800c760136f374`.
Eight new tests cover unchanged history/input limits, separate fresh clock authority,
local date/offset/tomorrow across DST/year/zone boundaries, invalid/overflowed host
clocks before inference, content-free JSON/SSE diagnostics and malicious/reused
telemetry. Initial stale layout/version assertions and new telemetry typing errors
were corrected; the initial gate summary remains private. V10/v11 wrong dates and
the real standby failure remain preserved, not rewritten into passes.

The next independent step is a host-resolved relative-calendar argument contract
and dispatch-time freshness checks, evaluated on repeated exact payloads. Supplying
today/tomorrow is not proof of all weekdays, timezones, recurrences or languages.
Cold inference startup, output generation and first-audio targets remain slow/open.
Do not promote the research runtime or claim owner handset/Google/call acceptance.

## Reproduction and evidence

The existing public runner continues to capture per-request numeric stages:

```powershell
.venv\Scripts\python.exe ops/benchmark_work_status.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --runs 1 --profiles friend --channels sms --output .vance/new-status-report.json
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.venv\Scripts\python.exe -m mypy prototype/imperium/pilot
```

The loopback server and its explicit key must already be available; the runner does
not activate owner services. Never reuse an existing report output path. Private
`profile-clock-prefix.py`, `profile-clock-prefix-warm.py` and their hashed source
snapshots preserve exact experiment inputs, advanced-clock wrapper, request count,
raw failures, ownership and shutdown evidence. Public source history preserves v9;
the private v9 reference adds the same numeric telemetry without moving its clock.
The exact seven v12 inputs are exported as the versioned public
`prototype/tests/fixtures/calendar_clock_v1.json`; both actual repeats were checked
against every exported expected payload. Replay with the preserved local command
`.venv\Scripts\python.exe .vance/profile-clock-relative.py` only in a fresh report/
state namespace, or supply each fixture's `now`, `timezone`, history, memories and
text to the configured `ChatReasoner.respond`. Never dispatch fixture proposals.
The v10 trial snapshot precedes a diagnostic overflow/reused-dictionary fix;
that follow-up did not change its model request or ordinary numeric observations.
The separate v11/v12 snapshots include the local-clock/tomorrow corrections; do not
attribute v10 model results to the revised clock instruction.

Cold startup, physical audio/listening, actual carrier/handset, Hume, native iPhone
messaging and production-scale gates remain distinct and unaccepted. Owner runtime
activation, the distinct SMS403 and original uncertain send remain unresolved.
