# Owner corrections — execution contract and evidence

This increment implements state-aware corrections across authenticated owner SMS,
the shared phone voice core and the browser voice lab. It preserves the full
[VANCE goal](VANCE_UPDATED_GOAL.md). Local contract evidence is available; the
handset → correction → approved Google action → verified handset reply path is
still unaccepted because outbound Build SMS returns HTTP 403. No new live Google writes,
carrier call, public ingress, paid resource or Hume audio were used.

## Recover a correction after Google rate-limits the original write

If a correction arrives while Google is responding to an approved
write, VANCE holds the original until its outcome can be checked. A
saved HTTP 429 for that exact operation lets the correction proceed.
The old action is marked failed with Google’s rejection in activity.
The correction gets a new review and requires fresh approval after
delivery. The correction worker uses the local proof without a second
Google request, including when the access token would otherwise need
refresh.

The proof must match the operation ID, payload and connected Google
identity. A revoked scope or connection blocks use of the proof. An old
rejection for a replaced reservation cannot settle a newer attempt.
The existing read-only path still checks accepted or unresolved writes.

The signed phone and RCS fixture held the Calendar POST until the owner
corrected Friday to Saturday. The prior wheel kept the action uncertain
after the fixture returned 429. The updated wheel recorded the
rejection and prepared a separate Saturday review. Replaying the
original approval and approving the replacement before delivery made
zero Google requests. A fresh RCS approval created exactly one
Saturday event and returned the matching text receipt.

The worker-loss fixture simulated exit after saving the 429 in the
encrypted operation journal and before updating the action. Reopening
the journal after lease expiry recovered the rejection and prepared the
Friday correction with zero provider calls and no event in the fixture.
Connector checks used expired credentials, revoked access and a changed
payload. A newer accepted Gmail attempt reconciled to its own receipt.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/gmail-spoken-status/*.whl).FullName
$focus = '-k','recovers_a_rate_limited_write','-k','reconcile_exact_rate_limit','-k','saved_rejection_after_worker_restart'
$suites = 'test_pilot_google','test_pilot_revisions','test_pilot_bandwidth_voice'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus @suites

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-correction-rate-limit
$wheel = (Get-Item .vance/wheels/calendar-correction-rate-limit/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q @focus -k explicit_rate_limit_can_retry @suites
& $python -m unittest -q test_pilot_google test_pilot_revisions test_pilot_google_review test_pilot_calendar_plan test_pilot_receipts test_pilot_reply_evidence test_pilot_voice_service
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_privacy test_pilot_presence test_pilot_service test_pilot_context_handoff
& $python -m unittest -q -k calendar -k reconciliation -k status_lineage test_pilot_bandwidth_voice
& $python ops/probe_phone_delivered_calendar_clock.py --source wheel --model .vance/vosk-acoustic-window/6 --output .vance/NEW-calendar-correction-rate-limit-native.jsonl --race-reviewed
```

All three new cases failed on the previous wheel. The final wheel passed
679 related tests, including 50 signed phone tests. Four focused checks
passed three additional runs. Lint, formatting, targeted typing,
compilation and dependency checks passed. All 160 packaged runtime files
matched source.

All eight local phone-audio runs passed with Vosk and Windows SAPI,
including two at the rate-limit boundary. The quiet first correction
required a restatement in every run. Each rate-limit run preserved the
failed original and verified one corrected event after fresh approval.
The private evidence record is `.vance/calendar-correction-rate-limit-evidence.json`.
The owner runtime stayed disabled, spending was $0, and live carrier and
handset verification remain open.

## Resolve an explicit corrected week at intake

A correction such as “Friday this week, same time” or “Friday next week,
same time” uses the authenticated correction turn's timestamp and saved
timezone. The reviewed event supplies the clock times, time zone and
unchanged details. “Friday of that week” continues to refer to the
reviewed event's week.

If the signed send time, intake time or relevant time zones disagree on
the requested calendar date, VANCE asks for the exact date. It can do
this without starting another model request. A complete choice retires
the earlier review and creates a replacement for its own approval.
A correction alone never dispatches the update.

The local voice fixture moved an existing draft to the requested current
and following week without using the draft's later week. The signed
Bandwidth text fixture straddled the start of the calendar week and
returned a clarification with zero new actions or connector writes.
The earlier wheel fell back to inference in both cases.

## Send one text outcome for a completed Calendar refresh

The original correction turn and its Calendar read can become runnable
together. When the read completes first, VANCE uses the already queued
outcome or exact review on the same route. It records that association
without sending a second status text. A definitely failed outbox reply
leaves the ordinary fallback available. Later owner questions can still
ask what happened.

A read waiting to retry can produce a short acknowledgment. The outbox
rechecks that the same read is still pending immediately before
submission. If the read finishes or another correction supersedes it,
the unsent acknowledgment stays out of the thread. A sent acknowledgment
can still be followed by the outcome. Model history treats the status as
working activity. Exact Calendar approval continues to require the
delivered review.

Signed RCS fixtures compared fast successful and failed reads, a
rate-limit retry, and a definite terminal send failure. A contact pause
held the progress text while the read settled. A separate signed
correction superseded the read after the progress text was reserved.
Both fixtures withheld the stale message. The approved calendar update
still used one conditional PATCH in the success case.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/stale-guest-calendar/*.whl).FullName
$focus = '-k','stale_guest_calendar_refresh','test_pilot_bandwidth_voice.BandwidthVoiceTests'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-refresh-notice
$wheel = (Get-Item .vance/wheels/calendar-refresh-notice/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object {
    & $python -m unittest -q @focus
    if ($LASTEXITCODE) { throw 'The focused Calendar tests failed' }
}
& $python -m unittest -q test_pilot_google test_pilot_receipts test_pilot_revisions test_pilot_google_review test_pilot_calendar_plan test_pilot_bandwidth_integration test_pilot_rbm.RbmTests test_pilot_profiles test_pilot_profile_threads test_pilot_privacy test_pilot_service test_pilot_context_handoff test_pilot_presence test_pilot_rbm_runtime test_pilot_sms_parts
& $python -m unittest -v -k calendar -k stale_event test_pilot_bandwidth_voice.BandwidthVoiceTests test_pilot_voice_service.VoiceServiceTests
```

All 591 related tests and 39 Calendar call tests passed, for 630
distinct packaged tests. The seven focused cases passed three runs.
Five of those cases reproduced failures on the previous package. All
159 packaged runtime files match source. Formatting, lint, compilation,
dependencies, and typing for revisions and the store passed. The known
engine type diagnostic reproduced.

The test service recorded provider requests and inspectable event
state. The saved Bandwidth outbound 403 still gates handset verification.
Owner runtime disabled, $0.

## Recover a stale Calendar reschedule after an RSVP

When a date-only update fails because the event changed, a fresh read
can recover the proposal if the complete guest list matches what the
owner reviewed. A changed guest response can produce a new event version
without changing the guest addresses. The refreshed review keeps the
exact addresses and notification setting. It needs its own delivery
receipt and owner approval before dispatch. [Google Calendar event read](https://developers.google.com/workspace/calendar/api/v3/reference/events/get)
· [Conditional modification](https://developers.google.com/workspace/calendar/api/guides/version-resources)

A read that still shows the rejected version leaves the change on hold.
If the current guest addresses differ, VANCE asks the owner to confirm
the guest list for a new review. A partial response also holds the
change. RSVP comments and unreviewed guest addresses stay out of the
text reply. [Google Calendar attendee fields](https://developers.google.com/workspace/calendar/api/v3/reference/events)

The signed RCS fixture made an initial booking and then refused a stale
reschedule before any PATCH. With the model offline, the next owner
request read the new version and produced a fresh review. An early
approval left the event untouched. A new approval after delivery
produced one PATCH against the fresh version, preserved the RSVP and
optional flag, and confirmed the saved time in the reply. Changed and
incomplete guest fixtures made no PATCH.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/calendar-update-attendees/*.whl).FullName
$focus = '-k','stale_guest_calendar_refresh','-k','rejects_the_rejected_event_version','test_pilot_google','test_pilot_bandwidth_voice.BandwidthVoiceTests'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/stale-guest-calendar
$wheel = (Get-Item .vance/wheels/stale-guest-calendar/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object {
    & $python -m unittest -q @focus
    if ($LASTEXITCODE) { throw 'The focused Calendar tests failed' }
}
& $python -m unittest -q test_pilot_google test_pilot_receipts test_pilot_revisions test_pilot_google_review test_pilot_calendar_plan test_pilot_bandwidth_integration test_pilot_rbm.RbmTests test_pilot_profiles test_pilot_profile_threads test_pilot_privacy
& $python -m unittest -v -k calendar -k stale_event test_pilot_bandwidth_voice.BandwidthVoiceTests test_pilot_voice_service.VoiceServiceTests
```

All 430 related tests and 35 Calendar call tests passed, for 465
distinct packaged tests. The four focused cases passed three runs.
All 159 packaged runtime files match source. Lint, formatting,
compilation, dependency checks, and typing for the connector and
profiles passed. The engine type check reproduced its existing
`isinstance` diagnostic on both packages.

These runs used signed message fixtures and the Calendar connector
against a fixture service. The saved Bandwidth outbound 403 still gates
handset verification. Owner runtime disabled, $0.

## Preserve guest details during an approved Calendar update

The Calendar review keeps the exact guest addresses and event version.
If a complete Google read shows the same addresses, the conditional
PATCH omits the attendee array. Google retains the existing records,
including RSVP status and optional-guest flags. A reviewed change to the
guest list still sends the full replacement list. The connector checks
the event identity, ETag and complete attendee list before dispatch,
then verifies the expected addresses and written time on readback.
[Google Calendar patch](https://developers.google.com/workspace/calendar/api/v3/reference/events/patch)
· [Conditional modification](https://developers.google.com/workspace/calendar/api/guides/version-resources)

A partial attendee read before dispatch holds the update. After provider
acceptance, a partial read leaves the outcome uncertain. The connector
can settle the existing operation with a complete read using the saved
operation marker. A lost PATCH response does not cause another write.

The prior package lost guest details on a time update and two spoken
corrections. It also issued a PATCH after a partial preflight read and
confirmed a result using a partial readback. The updated fixtures
preserved the accepted RSVP and optional flag after a lost response and
token-journal reopen, held an update before submission, recovered a
partial readback with GET only and kept explicit list replacement usable.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/calendar-time-handoff-release/*.whl).FullName
$focus = '-k','calendar_update_preserves_guest','-k','incomplete_guest_snapshot','-k','complete_guest_snapshot','-k','exact_guest_list_change','-k','actual_google_connector_reconciles','-k','same_week_correction_reconciles','test_pilot_google','test_pilot_revisions'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-update-attendees
$wheel = (Get-Item .vance/wheels/calendar-update-attendees/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object {
    & $python -m unittest -q @focus
    if ($LASTEXITCODE) { throw 'The focused Calendar tests failed' }
}
& $python -m unittest -q test_pilot_google test_pilot_receipts test_pilot_revisions test_pilot_google_review test_pilot_calendar_plan test_pilot_bandwidth_integration test_pilot_rbm.RbmTests
& $python -m unittest -v -k calendar -k stale_event test_pilot_bandwidth_voice.BandwidthVoiceTests test_pilot_voice_service.VoiceServiceTests
```

The Calendar connector used a fixture service with recorded HTTP
requests and inspectable event state. All 350 related tests and 32
Calendar call tests passed, for 382 distinct packaged tests. All six
focused cases passed three packaged runs. The 159 packaged runtime
files match source. Formatting, lint, targeted typing, compilation
and dependency checks passed. The saved outbound Bandwidth 403 still
gates handset verification. Owner runtime disabled, $0.

## Recheck authority immediately before Google submission

Google checks current action authority after the token-store revision
read and request setup. The worker checks the current task lease after
checking the message route and applicable grant. That lease read also
checks for a recorded owner cancellation and a pending revision hold.
An owner cancellation during the issuing stage fences further dispatch.
An effect that already reached the provider still requires a receipt
or reconciliation before VANCE can describe its outcome.

The previous wheel sent one fixture Gmail message, created one extra
Calendar event, and patched an existing event when permission ended
during the final token-store read. It also returned authority for a
running action after the owner cancellation committed during the route
check. The new wheel made none of those three provider writes, left the
existing event intact, and withheld authority for the cancelled task.
The refused Google writes retained reservations without verified
receipts.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-last-authority
$wheel = (Get-Item .vance/wheels/google-last-authority/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k late_authority_loss test_pilot_google test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_calendar_plan test_pilot_privacy
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_leads test_pilot_service
& $python -m unittest -q test_pilot_bandwidth_voice
```

The source passed 213 cases. The exact wheel passed 572 distinct cases,
including 155 from the Bandwidth phone suite, which ran in four shards.
Both authorization regressions passed three packaged runs. All 158
packaged runtime files matched source. Lint, formatting, dependency
and compilation checks passed. Mypy passed on the connector and store.
One phone shard initially hit a Windows temporary SQLite cleanup error.
The full shard passed on retry, and the affected fixture passed three
isolated runs on each wheel.

The existing Bandwidth Build HTTP 403 still gates a handset reply.
Use the saved request correlation to establish free-trial outbound
authorization before running a new authorized handset probe. The
original uncertain SMS journal stays intact. Local fixture evidence
is indexed in `.vance/google-last-authority-evidence-index.json`.

## Keep uncertain Calendar writes read-only

The Calendar connector reserves a create or update before its first
write. An existing reservation can use the exact provider receipt
check. An absent record, stale event or mismatched result leaves the
outcome uncertain. A definitive rate-limit rejection keeps the
existing retry path. A fresh operation uses its own reservation.

The prior wheel repeated a create after the provider fixture committed
it, the response timed out, and a later GET found the event gone. It
also attempted a second PATCH from a stale pre-update view. The
updated wheel issued only GETs in both replays. A fresh read of the
updated record confirmed the first PATCH. In a separate exercise,
two connectors using independently reopened encrypted stores overlapped
on the same operation. They recorded one POST and one event. The second
connector later read the saved verified receipt.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-replay-fence
$wheel = (Get-Item .vance/wheels/calendar-replay-fence/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k committed_timeout test_pilot_google
& $python -m unittest -v -k committed_update test_pilot_google
& $python -m unittest -v -k loses_reservation test_pilot_google
& $python -m unittest -v -k definite_rejection test_pilot_google
```

The source suite passed 211 cases and the exact wheel passed 570,
including 155 Bandwidth phone-suite cases. Five focused cases passed
three additional packaged runs. All 158 runtime files matched source.
These tests used a local Calendar fixture. The owner runtime stayed
disabled and spending was $0. The saved Bandwidth 403 still needs
provider authorization before the live handset test. Local evidence
is indexed in `.vance/calendar-replay-fence-evidence-index.json`.

## Recheck a reserved review after OAuth

An exact review is checked when the outbox reserves it and again before
the Bandwidth or configured RCS message POST. Its action must still be
a current, unexpired proposal. A saved digest must match. A superseded
review is retired. If a signed owner correction temporarily holds
the proposal while details are unresolved, the reserved review waits.
Delivery callbacks for work previously submitted continue through the
existing receipt path.

In the prior wheel, the configured Bandwidth client posted the old
review when a correction arrived during OAuth. It also posted when
an ambiguous correction put the action on hold. The configured RCS SDK
posted an exact review with the old subject after a signed correction
cancelled it. With the new check, those credential exchanges still ran
in the fixtures and the message POSTs were withheld. The invalid
reviews could not authorize their earlier proposals.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/review-after-oauth
$wheel = (Get-Item .vance/wheels/review-after-oauth/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k after_oauth test_pilot_bandwidth_integration
& $python -m unittest -v -k correction_during_sdk_oauth test_pilot_rbm_runtime
```

The source suite passed 181 cases and the exact wheel passed 536,
including 155 Bandwidth phone-suite cases. Three focused cases passed
three additional packaged runs. All 158 runtime files matched source.
These tests used local fixtures. The owner runtime stayed disabled,
the saved carrier evidence matched and spending was $0. The live
handset still needs outbound access on the existing Bandwidth trial.
Local evidence is indexed in `.vance/review-after-oauth-evidence-index.json`.

## Keep a topic stop out of work correction

An exact “let’s drop it” or “drop it” closes conversational focus,
including after “actually.” Voice uses the same leading acknowledgment
rule as spoken corrections. Matching treats
straight and smart apostrophes alike. It leaves the original transcript,
body text in an email draft, and exact action arguments intact. Pausing
or changing speech behavior also stays outside work correction.

In the previous wheel a signed RCS “Actually, let’s drop it” put the
existing review on hold and asked which action should change. In the
SMS fixture it reached the model and generated another Gmail proposal.
The updated wheel handles both controls deterministically. The
RCS proposal and its delivered review survived a journal reopen. A
later exact approval verified one fixture email with the original
recipient, subject and body. The text fixture preserved its existing
review under Butler, Robotic and Friend. Voice fixtures kept the review
available after the same stop, including after a leading backchannel.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/topic-stop-punctuation
$wheel = (Get-Item .vance/wheels/topic-stop-punctuation/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k smart_punctuation_topic_stop test_pilot_rbm
& $python -m unittest -v -k controls_do_not_cancel test_pilot_revisions
& $python -m unittest -v -k preserve_review test_pilot_profile_threads
```

The source suite passed 158 cases. The exact wheel passed 503, including
155 signed phone and media fixture cases. Four focused cases passed three
additional packaged runs. All 158 runtime files matched source. These
tests used synthetic transport and Google state. The owner runtime stayed
disabled, the saved carrier evidence matched, and spending was $0. The
live handset still needs outbound access on the existing Bandwidth
trial and a distinct approved test. Local evidence is indexed in
`.vance/topic-stop-punctuation-evidence-index.json`.

## Keep a delayed correction from changing newer work

Authenticated timed texts such as `Actually, Friday` and `REVISE`
check for newer accepted owner input across channels before entering
conversation or selecting a task. The check uses the earlier of
recorded intake and a trusted provider send time. The callback for an
older correction records a stale receipt and deduplicates later delivery
of that provider ID. The correction stays out of model history and
leaves the newer proposal in place.
Ordinary messages and standalone interaction controls keep their
existing routing and freshness checks.

The prior wheel let a delayed signed SMS cancel a newer RCS Calendar
request while it was waiting for its first review. In the reverse
direction, a delayed signed RCS `REVISE` followed the original task ID
and cancelled the newer SMS replacement. The updated wheel preserved
both. Replaying the stale SMS with a newer timestamp after a database
reopen had no effect. A fresh correction then received exact review
over SMS, verified all review parts, accepted a fresh approval and
created one Friday event at 2–2:30 p.m. America/Chicago. No Thursday
event was created. A separate fixture confirmed that a later callback
for an older RCS request still allows a correction authored after it.

```powershell
$wheel = Get-Item .vance/wheels/cross-channel-correction/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v -k cross_channel_correction test_pilot_bandwidth_voice
```

The signed inputs, callbacks and Calendar provider are local fixtures.
The exact wheel passed 567 distinct tests. The three focused checks
also passed four repeat runs. Ruff, typing, compilation, dependencies
and the comparison of all 158 runtime files passed.
The wheel hash, test commands and results are in the private
`.vance/correction-order-evidence-index.json`. The original uncertain
SMS and saved Bandwidth `403` remain preserved. Live handset acceptance
is open and spending was $0.

## Stop an earlier request before its first review

An authenticated material correction can arrive while the immediately
preceding work request is waiting for inference, retrying or still in
the model. If that request is current and has no linked proposal, intake
cancels the old conversation task and any retry notice that has yet to
dispatch. These changes happen in the transaction that records the
correction. An old model result loses its lease and cannot publish work.
If the first proposal has already been committed, the existing action
correction and review checks apply.

When the edited fields are unclear, VANCE acknowledges the stopped
request in the current wording profile and asks for the full corrected
request. A request to pause speech leaves the pending work available.
An ordinary chat turn and a separate Company context stay outside the
pending work match.

The prior package ran the model retry after a signed Friday correction
and sent the old Thursday email to the fixture mailbox under a
standing grant. Updated source cancelled the old task and unsent
notice, then reopened the Store before draining it. There were zero
Thursday effects. A separately reviewed Friday draft sent exactly
once after fresh approval, including duplicate approval delivery.
A local voice correction also arrived while a text model call was
held open. The old result returned after cancellation and created
zero proposals. The ordinary-chat and speech-pause controls stayed
available. All messages and Google effects in these tests use fixtures.
Source passed 73 focused tests and the exact package passed 356.
All 158 packaged runtime paths matched source.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_draft_review test_pilot_revisions
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/preproposal-correction
$wheel = Get-Item .vance/wheels/preproposal-correction/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.revisions as r; assert '.whl' in r.__file__; unittest.main(module=None)" -q test_pilot_revisions test_pilot_draft_review test_pilot_service test_pilot_messages test_pilot_rbm_runtime test_pilot_bandwidth_integration test_pilot_calendar_plan test_pilot_local_voice test_pilot_company_controls test_pilot_privacy
```

The owner task remained disabled. Live handset verification and the
physical call remain open. Spend was $0.

## Correct one exact mail field before the first review

When the pending email already has a literal address, quoted subject
and quoted body, a single quoted edit can produce a fresh review.
For example, after a pending email request, send
`Actually, body exactly: "Friday works for me."`. The host rebuilds
the draft from the two authenticated turns. It preserves the address
and unchanged field verbatim. A quote or address inside the new body
stays in that body. The owner must approve the new review even when
an earlier standing grant could have sent the first request.

The proposed action stores digests of the original request, correction
and outgoing payload. These are checked when queueing the review,
sending it, approving the action and dispatching the email. Erasure
of the source before the review blocks the text. Erasure after approval
blocks the email. A plain or incomplete correction still asks for
the full request. A voice transcript can use the same exact quoted
syntax. Hearing and transcribing that syntax on a live call remain
separate acceptance checks.

The earlier wheel asked for the full request in both matched cases.
The updated signed text fixture recovered from an earlier model
deadline and prepared the exact body edit without another model
request. Duplicate input and approval produced one write to the
fixture mailbox. Local voice preserved the original recipient and
body on a subject edit. Separate cases exercised missing fields,
source erasure after approval, a withheld queued review and erasure
during native endpoint preparation. All provider effects were
synthetic. Owner runtime disabled and spend was $0.

The first packaged run exposed a compatibility issue in the RCS
authorization check. It supplies a compact lease row. The review
guard now reads the current task's saved marker with that lease.
The native erasure fixture also checks that it removed exactly one
source row before grading the outgoing review.
Source passed 133 focused tests and the exact package passed 340.
All 158 packaged runtime paths matched source.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/exact-pending-mail-repair-final
$wheel = Get-Item .vance/wheels/exact-pending-mail-repair-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.revisions as r; assert '.whl' in r.__file__; unittest.main(module=None)" -q test_pilot_draft_review test_pilot_revisions test_pilot_messages test_pilot_service test_pilot_rbm_runtime test_pilot_bandwidth_integration test_pilot_local_voice test_pilot_privacy test_pilot_google_review test_pilot_calendar_plan
```

## Correct an exact Calendar date before the first review

A date-only correction can keep the exact times from a pending
primary-calendar check or a simple booking. The earlier request must
already name a full date and an unambiguous start and end. The
correction can give a full date or a weekday anchored to the original
week, as in `Actually, Friday of that week.` The new review shows the
exact date, clock times and UTC offsets. A simple booking keeps its original
title and uses the existing defaults for guests and notifications.
The new proposal always needs fresh approval.

A bare weekday leaves the full request clarification available.
Week-boundary ambiguity and a change in elapsed duration across a
clock change prompt for the exact detail. If the original used the
account default zone, that zone must still agree with both saved turns.
The host recompiles the payload from both sources at review, approval
and dispatch. A deleted source can stop both the queued review and the
approved operation before provider submission.

The earlier wheel failed to prepare either of the matched text and
voice reviews. The new source fixtures verified an exact booking and
an exact availability read after approval. A local voice transcript
changed Thursday to Friday in one turn, preserved the clock, and
produced one Calendar fixture event after an exact iMessage review
and fresh approval. No model request was needed in those fixtures.
An erased origin held a native review after endpoint resolution, and
erasure after approval held the provider call. These checks use
fixture transport and provider state. The actual call and handset
remain open. Owner task disabled and spend was $0.

Three additional signed Bandwidth fixture runs each retired the
original request and verified one FreeBusy read for the exact Friday
window after approval. The local median to delivered fixture review
was 158 ms with the model unavailable.
Source passed 135 focused tests and the exact package passed 349.
All 158 packaged runtime paths matched source.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/exact-pending-calendar-repair
$wheel = Get-Item .vance/wheels/exact-pending-calendar-repair/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe .vance/benchmark-pending-calendar-repair.py .vance/pending-calendar-repair-repeat.json
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.calendar_plan as c; assert '.whl' in c.__file__; unittest.main(module=None)" -q test_pilot_calendar_plan test_pilot_revisions test_pilot_draft_review test_pilot_messages test_pilot_service test_pilot_rbm_runtime test_pilot_bandwidth_integration test_pilot_local_voice test_pilot_privacy test_pilot_google_review
```

The [signed phone-audio rehearsal](speech-pipeline-timing.md#correct-a-pending-text-request-during-spoken-playback)
exercises this correction with playback interruption, an exact bound
RCS review and a separate tool wait.

## Change a reviewed Calendar booking by phone

After a Calendar booking has an exact review, the owner can say
“Actually, Saturday of that week, same time.” VANCE resolves the weekday
against the reviewed booking's local start date. It preserves the event
title, attendees, time zone and local clock times. If Sunday could refer
to either end of the week, VANCE asks for a calendar date. The existing
checks still ask about daylight-saving gaps, folds and duration changes.

The signed loopback started with an RCS booking request, a delivered AM/PM
question and a spoken answer. It then delivered the Friday review and
accepted its exact RCS approval before the Calendar worker ran. The
spoken correction cancelled that queued booking. Repeating the Friday
approval and approving the Saturday proposal before its own review was
delivered both left the Calendar fixture empty. The fresh approval after
delivery created exactly one Saturday event, from 3 to 4 p.m. Central,
and the verified receipt went to the same RCS route. The previous wheel
sent the same-week correction to reasoning. With inference disabled in
the test, the call ended at its reasoning limit.

The Google crash fixture covers the other side of the dispatch boundary.
After the prior create reached the provider fixture and the worker exited,
VANCE first recovered the event with provider reads. It proposed an update
bound to that event and its ETag. Fresh approval produced one update and
there was still only one event.

Four packaged replays used Windows David and Zira at normal and
53% correction gain, signed loopback phone media and local Vosk. Three
accepted the correction on the first pass. The quiet Zira clip asked for
a fresh utterance. Friday remained queued until the clearer restatement
was admitted. The fixture deliberately held the worker at this boundary.
Every replay ultimately wrote one Saturday event, following delivery and
fresh approval. This is synthetic audio and provider-fixture evidence.

The focused source run passed 121 tests. The exact wheel passed 321 tests,
including the check on the date in the receipt. All 158 runtime files
matched source. No owner runtime activation or spending occurred.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_calendar_plan test_pilot_bandwidth_voice.BandwidthVoiceTests.test_correct_approved_calendar_window_during_same_call
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/reviewed-calendar-correction-final
$wheel = Get-Item .vance/wheels/reviewed-calendar-correction-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade test_pilot_profiles
./.vance/activity-env/Scripts/python.exe ops/probe_phone_delivered_calendar_clock.py --source wheel --model .vance/vosk-acoustic-window/6 --output .vance/reviewed-calendar-correction-replay.jsonl --correct-reviewed
```

## Correct a booking while the Calendar worker is active

The signed phone fixture pairs a delivered RCS approval with a quiet
spoken correction and a clearer restatement. It holds the real worker
at three points while the caller corrects the date. The quiet attempt
asks for a repeat and keeps the prior action's state until the restatement
is admitted.

| Where the worker was held | Outcome before the replacement approval | Final Calendar fixture state |
| --- | --- | --- |
| After claim, before issuing | Friday was cancelled with zero Calendar requests. | One Saturday create. |
| After issuing, before the connector reserved a write | The outcome check found no write reservation. Friday was cancelled with zero Calendar requests. | One Saturday create. |
| After Google accepted the create | The action became uncertain, then a provider read verified the Friday event. The new review identified that event and its ETag. | One create and one update. The same event moved from Friday to Saturday. |

Each case requires a fresh approval after delivery of the replacement's
review. Repeating the earlier approval or approving the replacement early
initiates no Google work. The verified RCS receipt shows the corrected
date. In the two outcome-check cases VANCE explains that it is checking
whether Google Calendar saved the original booking. If the check has
ended without verification, it says the change is on hold. The wording
follows the selected profile and channel. The verified state and payload
are the same across profiles.

This uses synthetic Windows Zira audio at 53% gain for the first utterance,
Vosk, signed test carrier and RCS sessions, and the Google HTTP fixture.
Two runs at each of the three positions passed. Every quiet attempt needed
the clearer restatement. The worker was deliberately held at the named point.
Live carrier, handset and permitted human-speech evidence remain open.
The saved Bandwidth outbound Build SMS response is HTTP 403.

Focused source passed 135 tests. The exact package passed all 325 selected
cases across the full sweep and the focused rerun. The sweep's only failures
were in the revisions module, which still asserted the earlier wording.
All 45 revision tests passed on the same wheel after the shared assertion
was updated. All 158 packaged runtime files matched source. A replay of the
previous wheel passed 267 tests before the wording change.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_calendar_plan test_pilot_profiles
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-correction-worker-race
$wheel = Get-Item .vance/wheels/calendar-correction-worker-race/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade test_pilot_profiles
./.vance/activity-env/Scripts/python.exe ops/probe_phone_delivered_calendar_clock.py --source wheel --model .vance/vosk-acoustic-window/6 --output .vance/calendar-correction-worker-race-replay.jsonl --race-reviewed
```

## Keep the original receipt visible while waiting for a repeat

The signed fixture releases the Calendar worker after VANCE has asked for
a repeat. The original Friday booking is verified and its receipt reaches
the RCS fixture before the caller repeats the correction. The first spoken
attempt contributes no action or saved owner turn. The clearer correction
proposes an update to the same event and carries the event version from the
receipt. VANCE says the original booking was saved and points the caller to
the exact update review. An approval for the original or a replacement
approval sent before the new review's delivery produces zero Calendar work.

When the event version still matches, fresh approval moves the original
event to Saturday. There is one create and one update. When an outside edit
changes the event version after review delivery, VANCE keeps the outside
edit and performs no update. The RCS reply and a spoken status question
both explain that the event changed in Google Calendar and needs a new
review. Replaying the stale approval has no effect. The status question
reads the saved outcome through the model's read-only tool and makes no
additional provider request.

The previous wheel gave the caller a generic replacement notice in both
cases. The updated voice tells the caller the original booking was saved.
These checks use signed loopback media and RCS, synthetic Windows Zira
audio, Vosk, a fixture model selecting `task.status` for the ordinary
status question, and the real Google connector against an HTTP fixture.
There was no live Google write, carrier call or handset receipt in this run.
All four synthetic calls asked for a clearer repeat. Two verified the
update and two kept the outside edit with zero updates. Vosk recognized
the spoken status question in all four calls.

Focused source passed 154 tests. The exact wheel passed 369 tests and
all 158 packaged runtime files matched source. The existing engine type
diagnostic at line 78 reproduced with both the current and baseline file.
The other touched runtime modules passed type checking.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_profiles test_pilot_calendar_plan test_pilot_service test_pilot_bandwidth_voice.BandwidthVoiceTests.test_spoken_calendar_restatement_updates_booking_verified_during_readback test_pilot_bandwidth_voice.BandwidthVoiceTests.test_spoken_calendar_restatement_reports_stale_review_without_overwriting
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-verified-during-readback
$wheel = Get-Item .vance/wheels/calendar-verified-during-readback/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade test_pilot_profiles test_pilot_google
./.vance/activity-env/Scripts/python.exe ops/probe_phone_delivered_calendar_clock.py --source wheel --model .vance/vosk-acoustic-window/6 --output .vance/calendar-verified-during-readback-replay.jsonl --finish-during-repeat
```

## Recheck the current Calendar event after a stale review

After an update fails because the event changed, repeat the date-only
correction in the same thread or send `REVISE <task ID>: Saturday of that
week, same time.` VANCE reads the exact event from the failed proposal.
It keeps the failed proposal and approval in the journal and offers a
fresh review for the current event version. The read cannot dispatch an
update. Delivery of the new review and a new approval are required.

The retry preserves the current title and leaves the description in
Calendar. This checkpoint originally handled confirmed, timed,
nonrecurring events without guests. The
[later guest checkpoint](#recover-a-stale-calendar-reschedule-after-an-rsvp)
also handles an unchanged, complete guest list. A changed time or time
zone that would change the intended move asks for an exact new request.
Recurrence, an all-day event, or missing proof leaves the change on hold.
At dispatch the connector uses the newly reviewed version, with an
`If-Match` header when it sends the patch.
[Google Calendar version rules](https://developers.google.com/workspace/calendar/api/guides/version-resources)
· [Calendar event read](https://developers.google.com/workspace/calendar/api/v3/reference/events/get).

The previous package did not reread the event when the owner repeated
the stale correction. The signed fixture now verifies the new read, the
fresh approval, the event's exact final time, and preservation of an
outside title and description edit. It also checks a changed clock,
disconnection while the read is in flight, and disconnection after review.
Disconnect clears the saved read receipt and cancels the queued review.
The read receipt records provider, event, version and retrieval time.

Five signed loopback audio replays passed on the exact package. Two refreshed
the review and updated the same event after approval. Three controls made
zero updates. Focused source passed 138 tests and the packaged regression
passed 410, with all 158 runtime files matching source. The existing engine
type diagnostic reproduced on the baseline. Actual handset and carrier-call
verification remain open.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/stale-calendar-refresh-final
$wheel = Get-Item .vance/wheels/stale-calendar-refresh-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade test_pilot_profiles test_pilot_google test_pilot_privacy
./.vance/activity-env/Scripts/python.exe ops/probe_phone_delivered_calendar_clock.py --source wheel --model .vance/vosk-acoustic-window/6 --output .vance/stale-calendar-refresh-replay.jsonl --refresh-stale
```

## User behavior

After a request, `actually, Friday`, `make that Friday`, or `change that to Friday`
can start a correction. The host binds it to the immediately preceding owner
request's action, an active correction, or a bounded recent context. Ambiguous
targets trigger a focused question and temporary dispatch holds. Use
`REVISE <task ID>: <correction>` to select the exact work. Cross-account IDs cannot
select work or disclose another account's actions.

The model cannot select the target or change an approved payload in place. A new
payload gets a new task ID and exact SMS review, including every required delivered
part on Bandwidth. The old approval never approves the replacement, even if an old
review callback arrives late. A correction supplies no execution permission.

An explicit full date with “same time” can use the deterministic fast path. It
preserves local clock times, original facts and notification policy; checks the
weekday/date; and asks about nonexistent/ambiguous daylight-saving times or a
changed elapsed duration. Other changes use the existing Qwen behind a schema for
the applicable operation. AM/PM or timezone uncertainty is clarified first.
Omitted unchanged fields are carried forward; unexpected recipient/field changes
are rejected. Exact JSON-quoted body/subject/description text is preserved at the
payload boundary, even if the model shortens it. An ambiguous literal boundary
asks for quotes. Critical status and approval wording come from the host.

“Wait,” “give me a second,” “just listen,” “talk slower,” “text me instead” and
“let's drop it” keep their separate interaction meanings, including after
“actually.” Stopping speech does not cancel external work. Ordinary questions can
continue while an operation is held. `New request: ...` leaves correction focus
without releasing a dispatch hold. A sent email can instead have an explicitly
requested follow-up draft, with its own approval.

## State and recovery

| State at correction intake | Result |
| --- | --- |
| Proposed, queued, or leased before issuing | Cancel old task/pending review descendants; invalidate its approval; propose replacement for fresh review. |
| Issuing, interrupted after issuing, or outcome uncertain | Hold retries/approval; queue a read-only reconciliation. No replacement while outcome remains unknown. |
| Exact Google connector has no durable write reservation, old lease is fenced | Record non-dispatch, cancel old task permanently, then allow a new reviewed proposal. This is stronger than an external404. |
| Original Calendar effect verified | Bind replacement to the receipt's same event ID/calendar/etag and use conditional update. A create or mismatched ID/etag is rejected. |
| Original Gmail send/reply verified | The sent message is immutable. Ask about a separately reviewed follow-up; do not resend/change the original. |
| Completed read | Correct the query without business-write reconciliation. |
| Local reminder/briefing schedule | Stop future pending schedule work before replacing it. Already issuing contact cannot be claimed undone. |
| Multiple possible actions | Hold dispatch, ask which action, and release only the unrelated ambiguity holds when the owner explicitly selects the target. |

All external connector writes, including Calendar creates, now cross the executor's durable
`issuing` marker. Deterministic event IDs support reconciliation; they do not prove
an operation is unsent. Permission is checked again at provider dispatch. A
correction that arrives after acceptance can stop further authorization/verification
and leave the action uncertain; it cannot undo the accepted effect.

Reconciliation calls the connector's read-only `reconcile`, never `execute`.
Receipt operation, target, calendar, times, attendees and mail recipient/subject are
checked. Absence of an event, wrong receipt, stale/revoked access, or missing
evidence does not release a replacement or replay the original. Google reads that
cross a disconnect/correction boundary cannot become fresh verified receipts.
Accepted write responses still reach their durable acceptance journal first.

Replacement lineage follows the same work, so another correction invalidates its
pending replacement rather than creating a second eligible draft. Superseded model
results roll back. SMS intake applies correction fences before slow conversation
processing, and duplicate/conflicting receipts do not create additional revisions.

The activity/status view includes revision IDs, state, target, replacement, errors
and source event. Revision metadata references immutable operation payloads rather
than duplicating message bodies. Only necessary receipt fields enter model context.
Forget clears correction focus/context links and cancels pending reconciliation
responses; existing audit retention still applies. Account epochs fence disconnected
context and late results. Raw audio/expression scores are not involved.

## Verification

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python -m unittest prototype.tests.test_pilot_revisions -v
.\.venv\Scripts\python -m mypy prototype/imperium/pilot/revisions.py prototype/imperium/pilot/voice_conversation.py prototype/imperium/pilot/local_voice.py prototype/imperium/pilot/reasoning.py
.\.venv\Scripts\python -m ruff check prototype/imperium/pilot prototype/tests/test_pilot_*.py ops/benchmark_vance.py
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m pip wheel --no-deps --wheel-dir .vance/dist .
```

Final portable regression: **318 collected, 316 passed, two opt-in scheduler skips**.
The 31 new revision tests exercise the three pending states, acceptance/crash/lease
loss, repeated phrasings, actual Google connector code against its in-memory HTTP
fixture, exact inbox/calendar state and recipients, one create followed by one
conditional update, sent-mail immutability, stale model results, old review parts,
wrong receipts, ambiguity, deletion/revocation, conversational controls, DST and
all three wording profiles. The benchmark tests separately verify that raw model
failures remain visible when deterministic host handling succeeds.

The Google connector fixture proves a POST acceptance/crash followed by GET-only
reconciliation, fresh exact approval and a PATCH to the same event: one event,
correct Friday time and Sam attendee. The sent-mail fixture retains the original
Thursday body and sends a distinct Friday follow-up only after a new approval.
These are synthetic external states, not live inbox/calendar or handset acceptance.

Lint/format, four-module targeted mypy, compile, dependency and wheel checks pass.
Built modules match final source bytes. Whole-package mypy remains ungreen with
the same57 normalized existing diagnostics in six files; no new categories.

## Local Qwen observations — preserved failures

All probes used the same existing local Qwen and isolated empty runtime state,
with no provider execution, account grant or paid model. Instructions are version6.
Original fixtures/reports remain available; results were not overwritten.

| Run | Outcome | Meaning |
| --- | --- | --- |
| Raw revision v1, 8 attempts | 0/8 exact-plan checks | One timeout; missing unchanged fields, invented time/etag and shortened literal body. |
| Original thread regression, 12 requests | 12/12 contract checks | Existing ordinary/action behavior passed; human text/style review remains required. |
| Host v2, 8 cases | 7/8 final checks | Routing/field preservation/literal boundaries improved results; first request still timed out at60 s. |
| Host v3, 10 cases over two runs | 10/10 final checks | Four deterministic date changes, two deterministic ambiguity questions, four actual model calls including complex edits. |

The v1 unquoted email-body boundary was ambiguous. V2 explicitly quotes that same
intended literal and preserves the old fixture/report. V3 adds a multi-field
date/time/duration/title change that still requires the model. Raw model plans
and final host payloads are graded separately: **3/4 raw model plans** passed in
v3; one shortened the literal, which the host restored from owner input before
approval. This is evidence for the combined path, not a claim that Qwen alone is
reliable. The six deterministic cases made no model call.

V3 model-assisted planning: n=4, median39.094 s/p9556.045 s. The first model request
took56.045 s; subsequent requests took17.048–39.172 s. Deterministic date planning:
n=4, median0.199 ms/p953.883 ms; deterministic ambiguity checks n=2, median0.043 ms.
These are planner/router timings, excluding Store, tools, microphone, synthesis,
transport/playback and human listening. They do not establish acoustic targets or
OS-cold/warm cache conditions. Slow model delivery remains a material voice gap.

The final input-disambiguation and wording guards were added after the live model
probes. A final-source replay of all10 recorded plans/routes passed with zero new
inference/provider calls. Its report retains both source/final contract hashes.
The final regression/provider fixtures then passed on the frozen source.

Reproduction uses the existing `ops/benchmark_vance.py` with an explicitly local
endpoint/key environment and a new ignored output file:

```powershell
.\.venv\Scripts\python ops/benchmark_vance.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --api-key-env VANCE_LOCAL_MODEL_KEY --suite prototype/tests/fixtures/vance_revisions_host_v3.json --revision-host --runs 2 --output .vance/benchmarks/new-revision-report.json
```

Use the already documented isolated model supervisor/key setup, not the owner's
background worker. Reports distinguish deterministic routes, model calls, raw
plans, final payloads, provenance hashes and latency cohorts. Text, comfort and
whole-thread personality still require review.

## Remaining acceptance

No batch is complete. Live correction through owner SMS/voice, corrected Google
state and matching handset reply remain unverified. Build SMS403, native iPhone
channel eligibility, owner microphone/listening, actual phone audio/call, Hume
access/benefit, and companion/offline analog gates remain open. This parser covers
documented correction cues and a bounded context; uncertain targets ask instead
of guessing. Cross-calendar moves and broad dialogue/context separation need
separate contracts. Preserve the original uncertain SMS journal; do not resend it.
The pushed implementation checkpoint is recorded in `../PROJECT_STATE.md`.
