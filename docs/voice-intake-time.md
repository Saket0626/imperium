# Calendar dates bind to voice intake time

This continues the full updated VANCE goal fromff95946/75ea738. All Batches A/B/C
remain open. Owner runtime stays disabled, SMS allowance zero/public origin empty.
There is no foundation-model inference, live provider call, real audio, new consent,
ingress or spending in this increment. Preserve the original uncertain SMS/403.

## Verified problem

The browser fixture receives “tomorrow” just before Chicago's New Year midnight,
then waits behind another reply. The original saved proposal uses January2 instead
of January1 because messages.created comes from the later worker start. The signed
phone/PIN fixture reproduces the same wrong date: routing provenance exists at
callback intake, but the shared message is timestamped when the worker starts.
Both proposals are unapproved fixtures, with no provider side effect.

Phone input also reproduces context rebinding during that worker delay. The
corrected phone negative suite has two genuine failures. An earlier test edit put
browser methods under the phone class and produced unrelated fixture errors; that
source/log is preserved separately, not counted as product evidence.

## Intake contract

Browser intake captures a host clock value before reading context or queuing the
complete text/accepted transcript. The single bounded pending item carries that
time with its existing context snapshot. Begin validates a finite timestamp within
the current session's start and current host time, and rechecks it inside the write
transaction. Missing/invalid/future intake data is rejected rather than replaced
with a later date. Legacy direct begin calls that omit the new argument capture
their time at entry; explicit None is not a substitute for an unknown intake time.

For new accepted turns, messages.created is the intake time. local_voice_turns.created
remains the actual journal/processing start. The model's current clock remains
current; it does not get frozen to the earlier request. Existing calendar_plan
source/hash/approval/dispatch checks compile relative days from the persisted intake
anchor. Model output, memory or caller-supplied timestamp fields cannot grant it.

Phone routing similarly captures host time before its shared-Store write. New
voice_events rows also retain the host-read context generation; duplicate callbacks
never replace either value. The worker still requires the existing call/PIN/current
and account fences before storing text. It rejects future/invalid/stale provenance
or a changed context, then uses the original event time for messages.created.
voice_bridge_turns.created continues to report processing time.

The phone schema migration adds a nullable context_generation column under the
usual serialized migration lock. It never backfills an unknown old context from
current settings. Previously unprocessed legacy entries require a fresh utterance;
already completed, fingerprint-matched replies remain frozen and retain the prior
context replay checks. Follow the established stop-before-update/restart workflow;
this is not a mixed-version hot-update contract.

SMS already captures Store.receive's time before the durable intake transaction.
Its intake path is unchanged. No existing user message, approved payload, review,
receipt or uncertain journal is retimed. Reopen/expiry tests keep the exact saved
payload and require fresh review when its source expires; reconnect never advances
an approved relative date.

## Evidence scope

Eleven new methods cover browser and signed phone fixtures. Canonical payloads,
review content, source anchors, processing timestamps, approval/attempt state and
replay counts grade results. The cases include New Year/month/week boundaries,
both DST offsets, clock rollback, invalid intake, a clock change during transaction
entry, reopen/expiry, callback deduplication, phone context changes, old-schema
migration and completed legacy replay. Configured zone/explicit times are fixed
fixture inputs; these are not heard calls or live calendar bookings.

Focused78 tests pass, including the existing phone service, calendar compiler,
worker-context and contention cases. The first broad run collects664 tests and
reports one error/two skips: an older DST fixture rewinds the clock sixteen days
while reusing a session. Each independent DST sample now opens a fresh session;
the real clock-rollback rejection remains intact and explains that a new private
session is required. The original failed run is retained. Final affected73 pass;
the eleven new intake methods pass three runs (33/33 in40.253s) with actual
ChatReasoner calls forbidden and zero observed.

Four-file Ruff/format, both changed runtime modules' typing, compile and dependency
checks pass; whole-pilot typing retains the same57 prior diagnostics. The final
source archive matches45 files (43 packaged files plus two changed test modules).
The built wheel matches all43 package files. An actual isolated wheel-ZIP import
checks queued midnight anchoring, phone migration/context rejection and the
existing source/review/expiry and control boundaries. These are local fixtures.
Final broad664 collects662 passes/two existing scheduler skips in489.174s on
unchanged archived runtime sources. Commit evidence is recorded in PROJECT_STATE
and the private voice-intake-time evidence index. No unchanged-model sweep or second confirmation
model call is introduced. Browser JavaScript is unchanged; its prior62 VM groups
are historical evidence, not rerun in this increment.

Commands use the existing Python environment and PYTHONPATH=prototype;prototype/tests:
focused/new unittest modules, full test_pilot*.py discovery, repeated intake suites;
Ruff/format, targeted/whole mypy, compile/pip checks, isolated pip wheel and actual
-I wheel-ZIP smoke. Sources and all original negatives remain archived.

The [intake settings increment](intake-settings.md) separately reproduces and
addresses queued default-timezone and referenced-task changes. Time pinning alone
does not prove those cases; see that record's explicit acceptance limits.
Keep the original watch/stale-media causes, cold startup/slow turns, physical mic/
handset/native/carrier/Hume/human comfort/offline crew/scale gates separately open.
