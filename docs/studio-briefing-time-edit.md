# Daily briefing time corrections (owner-local exact review)

**Use:** Activity → Daily briefing → Inspect → choose the exact enabled schedule's
**Review new daily time**. Enter a different 24-hour clock and select **Check new
time**. Review the old and new times, the current saved account timezone, the
exact next UTC occurrence and schedule suffix. Only **Approve new daily time**
changes anything. **Keep schedule**, close, or an expired/context-retired
preview make no change. The original verified schedule receipt stays immutable
and its ID stays the same; an independent append-only revision receipt records
the new time. The verified recurring schedule is not itself evidence that a
message was delivered.

## Execution and correctness

- Normal, current authenticated owner Studio only. The browser carries a
  single-use exact scoped preview; private/crew/offline, muted, stale generation,
  expired review, unchanged clock, already-due schedule, wrong source, revoked
  route or invalid receipt fail closed.
- Exact preview includes source action digest, revision-chain digest, old and
  new clocks and next UTC timestamps, route and preference digests, scope and
  generation. Confirm rechecks all of these under the same SQLite
  `BEGIN IMMEDIATE` that appends a revision/audit and compare-and-swaps
  the schedule. Rollback prevents partial mutation; the response additionally
  checks the committed chain. The original receipt and any existing queued,
  issuing or terminal occurrence remain unchanged.
- A verified existing schedule's ordinary explicit revision request points to
  this exact review rather than passing authority to the model or cancelling
  the old schedule. A new schedule is a separate existing work operation.
- The scheduler uses the existing IANA-zone recurring clock calculation.
  Daylight saving repeated wall clocks choose the first occurrence; nonexistent
  wall clocks shift to the first valid minute. The next UTC occurrence is
  shown before approval. A later account timezone change blocks revised
  scheduler execution until a fresh exact review; if the old slot is already
  due, inspect and use the existing reviewed stop/new schedule flow instead.
- Any already generated briefing linked to the schedule suppresses a second
  run on that calendar day, including prior/current review and intake zones.
  Existing queued occurrences are never re-issued or silently removed. A
  revised schedule skips a due run if contact preferences no longer permit
  it. Invalid revision evidence or changed route blocks new execution.
- The revision chain binds an exact owner/service/provider route digest and
  independently rechecks native message binding where present. The revised
  future occurrence checks the current route at scheduler, provider-work
  boundary and existing SMS authorization transaction. Pre-revision
  occurrences retain their original existing behavior. No provider access,
  additional categories or contact-policy override is granted by editing the
  time. Existing queued work retains its prior authorization constraints.
- The legacy stop flow still performs a separately reviewed cancellation of
  future schedule/pending local work; it does not retract a sent/issuing
  message. No cancellation is asserted by a time change.

## Validation

Focused SQLite/host tests:
`python -m unittest test_pilot_studio_briefing_time.BriefingTimeTests -v`
with `PYTHONPATH=prototype;prototype/tests;ops` on Windows. The cases exercise
restart and repeat edits, invalid chain, no-op, expired/due-crossing review,
atomic rollback, scheduler concurrency, one occurrence per day, changed
contact policy, route changes before queue and before provider work, explicit
correction without cancellation or new action, DST spring gap and first
fall fold, and a post-review timezone change.

Actual authenticated Chromium disposable signed-SMS fixture:
`python ops/test_voice_studio_briefing_time.py --output <new-temp-directory>`.
Final proof: `vance-briefing-time-route-chrome-1796030784980/report.json`.
Four stages passed: no automatic mutation/no-op, cancellation and rejected
stale frame, exact separate approval on a 390px mobile viewport with unchanged
original receipt and no overflow, and verified owned browser/job closure.
Desktop and mobile screenshots and all nine relevant runtime SHA-256 pins are
in the report directory. Zero actual provider calls/spend, no post-setup model
calls, one durable local revision. This is fixture evidence, not a real carrier
or delivery test. Existing separately authorized send/Google access remains
subject to its current provider contracts.

Both exact synthetic browser report/screenshot sets copied and hash verified from original task-owned temp under `.vance/studio-briefing-time-20261202/` and `.vance/studio-briefing-time-20261202-final/`; final SHA256 `b70d6d81d4077b52ce23ea25b3eb700658f11ee9a638b8ed169307f54f6dab25`.
