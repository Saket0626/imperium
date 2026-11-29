# Google Calendar uncertain outcome: read-only owner recheck

If VANCE reports an uncertain Calendar creation, the write may already have
reached Google. Do not submit the identical event again. Exact Calendar entry
blocks an identical unresolved payload across owner sessions.

## Existing owner interaction

In a current normal connected Studio conversation, after the exact reviewed
Calendar create attempt, say or type **Please check Google again.** If VANCE
needs clarification or this is a later session, use the original local action
ID displayed in Activity: type `status <local-action-id>`, then **Please check
Google again.** This selects the existing action, not a new event. It does not
renew the original write approval. A new owner/session scope, disconnected or
changed Google identity, private Company context, revision hold, source erasure,
or lack of an exact protected operation may make a recheck unavailable. A
provider mismatch or missing event remains uncertain; it is not proof that no
write ever occurred.

## Direct Activity check

For an uncertain exact personal Calendar form, open **Activity → View details → Check original event**. This explicit button submits a single genuine local owner `RECHECK <action-id>` turn, not a new event or approval. It is offered only when the historical immutable local review, exact owner source and protected original Google operation can be validated under the current account, scope, subject and Calendar authorization. An old write approval may have expired. Missing or changed proof does not trigger a provider read. The button is scoped to the current selected detail and generation, never overwrites an unsent draft, and retires on use, close, filter, new turn, hidden/private/mute/end or stale state. The same original action is updated only if the read-only exact evidence verifies it. A verified detail no longer offers another check.

Standalone Studio now runs the read-only Google outcome check within the current cancellable owner turn instead of queuing it to a general worker the launcher deliberately does not start. Other supported background paths keep their existing queue. Google authentication may still refresh its authorized token separately; no new Calendar creation, title search or write is used for reconciliation.

## Existing implementation and proof

- `work_status.capture_recheck`, `queue_spoken_recheck`, `recheck_spoken` and
  `_recheck` select and check the authenticated source turn and current owner
  task, preserve context and original action ID, and compare exact returned
  evidence before committing the central outcome. No model is consulted.
- `GoogleConnector.reconcile` in `google.py` requires the existing protected
  journal record under the exact operation/arguments/current Google subject
  digest. It never reserves a missing operation or invokes Calendar create.
  `_reconcile_calendar` reconstructs the stable event ID from the original
  account and operation ID and checks one exact primary-calendar event GET and
  its original payload/private digest. No calendar title search or pagination.
- With a currently valid, unexpired access token, the observed recheck issues
  one exact Calendar GET after a committed POST timeout. Existing Google
  authentication may independently refresh an expiring access token by an OAuth
  POST; this is not a Calendar mutation or a new consent. A future strict
  GET-only Activity option can choose to require a fresh existing token instead.
- `revisions.receipt_matches` independently checks operation, provider, exact
  event metadata and attendees. Current verified receipt updates only that
  original action; neither its literal form nor approval is renewed. A protected
  verified receipt already journaled before a crash can be recovered without
  another Calendar request.

Seven focused synthetic tests prove the exact direct normal-owner recheck, a
fresh owner session after original write approval expiry (`status` then
recheck), missing protected operation, mismatching provider event, private
Company context, replaced Google subject, and a subject change during the exact
GET. For the successful cases the disposable provider sees `GET, POST` (original
attempt), followed by precisely one `GET /calendars/primary/events/<original-id>`;
there is one event and one create count, unchanged original action arguments and
approval, no new model call, and no carrier outbox. Missing protected record,
private scope or changed subject causes zero additional provider requests.
Mismatching returned event or identity change during GET does not convert the
central uncertain outcome to verified.

Reproduce with the existing project environment:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_calendar_uncertain_recheck
```

These are fixture checks, not a live owner calendar test or a guarantee that an
SMS/phone session is connected. No real credential or provider access occurred.

**Actual standalone Chromium** `.vance/studio-calendar-outcome-20261129/report.json`: six stages, prior approved committed timeout, fresh browser session after original write approval expiry, current exact detail offer with no HTTP, unsent composer retained and no request, explicit one-button owner turn and exactly one additional GET by stable original external ID. Original action args/digest/approval unchanged, `GET, POST, GET` cumulatively, one disposable event, no model, carrier, external HTTP or general worker/job. Verified detail/no stale replay, 390px mobile, strict owned browser11→0. Twelve focused workflow checks preserve natural, direct, queued, missing journal, tampered digest, private scope, changed identity and late mismatched outcome; eight V8 exact selected-detail/one-use/stale/empty-composer controls. No real owner event was checked or created.
