# Queued requests retain their interpretation boundary

This continues the full VANCE goal from `be86d5a`. All Batches A/B/C remain open.
Owner runtime stays disabled, SMS allowance zero and public origin empty. There
is no real model inference, provider write, audio transmission, consent, ingress,
runtime promotion or spending in this increment.

## Verified failures

The archived baseline runs against the actual prior runtime ZIP, with current
synthetic tests. A calendar request without a named zone acquires the newer
default timezone while waiting. An older queued correction selects and cancels a
later unrelated proposal instead of its original work. A separate SQL probe proves
the baseline leaves the original proposed and the later unrelated task cancelled.
No actual account data or provider effect is involved.

The first fixture used a stale clock for the original proposal; that source
timing was corrected and both failures repeated against the archived baseline.
The initial focused command also named a nonexistent test module. Those failed
logs remain separate from the verified baseline and final regression evidence.

An intermediate fix also accepted a zone mentioned only in quoted payload data,
and an older queued correction overwrote a newer correction's follow-up focus.
Both additional failures have retained negative logs and final regression cases.

## Host interpretation boundary

New user-message rows carry two nullable metadata fields: `intake_timezone` and
`prior_message_id`. The latter is the account's greatest persisted message ID at
intake, including zero for an empty history. It distinguishes same-clock intakes;
a timestamp alone cannot reliably order them. Model and channel request fields
cannot supply this snapshot. It adds no permission or execution authority.

Authenticated SMS captures it inside its intake transaction. The browser's single
bounded pending item carries the host snapshot through worker delay. Signed phone
routing stores it with its existing event provenance; duplicate callbacks cannot
replace any intake fields. Each path persists the metadata with the user message.
Existing account, session, context generation, time and privacy checks still apply.

New turn-specific history excludes later user input and replies to that later
input, then appends the current turn. Replies to earlier input remain available
even when persisted late. That relationship uses direct source events, persisted
conversation-task input IDs or owned action links, never model-selected aliases.
Only persisted heard prefixes enter local voice history. Unscoped activity/history
views retain their prior behavior.

## Timezones and work references

If a calendar plan's default zone changed while waiting, VANCE asks which timezone
to use and creates no new payload. A model-supplied zone cannot hide that change
unless the owner actually names the exact zone outside quoted/explicit payload
data. Explicit zones continue to compile to exact local offsets and require the
existing review. Unknown legacy message zones request fresh source information;
they are never inferred from today's preferences. This is a narrow factual guard,
not a general semantic interpretation of multilingual or negated zone instructions.
Current proposal/dispatch checks still independently reject later default changes.

Correction lookup uses the intake message boundary and its original freshness
window. Newer messages/focus cannot redirect an older correction. An old correction
cannot follow a replacement created after its intake; it asks for an exact task
instead of cancelling that new work. Creating or clearing an older focus cannot
overwrite a newer one. Legitimate date repairs still create exact, unapproved
replacements for the original action, with no inherited approval or dispatch.

Implicit status lookup uses the same prior-message boundary to identify the work,
then reports that work's current state and verified receipts. Explicit task IDs
keep the existing owned/current-context checks. Status reads do not execute work.

## Migration, tests and limits

Store and phone migrations add nullable columns under their existing serialized
migration locks. They do not backfill unknown metadata. Previously unstarted phone
events missing any new interpretation metadata require a fresh utterance. Completed
fingerprint-matched legacy replies stay frozen under the existing replay/context
checks. Old stored message-reference order remains compatible; existing approved
payloads, reviews, receipts and original uncertain journals are not rewritten.
Use the established stop-before-update/restart workflow, not mixed-version writers.
Message metadata follows existing message deletion; phone provenance retains the
same routing/replay journal role and is not personal-memory or expression data.

Eleven new methods grade actual payloads, SQL states, history, callback duplicates,
same-clock ordering, focus and replacement protection, default/explicit/quoted
zones and unknown legacy phone metadata. Initial repeats pass33/33 in17.541s. The
first broad675 run has672 passes, one continuity failure and two skips in407.498s:
the initial boundary loses an earlier request's reply when it completes late.
A first direct-event repair still misses SMS replies keyed by conversation-task
ID; that failure remains too. Final source-correlated history keeps the existing
continuity test unchanged and passes all24 intake/adversarial tests. Strengthened
fixtures include later assistant replies as well as later user input. Final
repeats include the eleven new methods and that existing continuity case, three
times:36/36 in18.847s, actual ChatReasoner calls forbidden/zero. Earlier affected91
tests pass before final focus/history strengthening. Final frozen675:673 pass/two existing scheduler skips in370.987s; all runtime
sources match the final v3 archive through completion. Commit is in PROJECT_STATE.

Seven-file Ruff/format, five changed-module mypy, compile and dependency checks
pass. Whole-pilot typing retains the same57 old diagnostics. The final v3 44-file
archive includes all43 package sources/resources and the strengthened test module. The first
39-file archive also contains all38 runtime Python files and matches the frozen
first broad-run runtime; v2 adds the five unchanged nested browser resources.

The built wheel matches43 package files. Actual isolated wheel-ZIP imports verify
old message-column migration without backfill, queued timezone clarification,
history/correction ordering and late-reply source correlation, plus prior intake-time/context/control/source/
review/expiry checks. The first smoke reused an unfinished session; its script/log
remain. The corrected harness closes it and opens a fresh session, with runtime
unchanged. Wheel SHA is recorded in the private evidence index. JavaScript and
foundation instructions/weights are unchanged; no extra neural sweep is needed.

Commands use the existing Python environment and `PYTHONPATH=prototype;prototype/tests`:
focused/new/full `test_pilot*.py` unittest runs, repeated new module with ChatReasoner
forbidden; Ruff/format, targeted/whole mypy, compile/pip check, isolated pip wheel
and actual `-I` wheel-ZIP smoke. Private `intake-settings-*` artifacts preserve
baseline ZIP, original negatives, SQL probe, sources and final verification.

Next return to measured whole-turn voice/ASR timing on this shared executor. The
original watch and older stale-media causes, cold start/slow model, physical mic,
handset/native/carrier, Hume access/consent/retention/budget, human comfort, offline
crew and production-scale gates remain open. These tests do not prove any of them.
