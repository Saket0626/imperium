# Owner Google workflow evidence — 2026-11-16

These are real Google connector checks using the owner's saved OAuth grant,
invoked by the private setup runner. They do not establish the complete live
SMS → reasoning → authorized action → phone reply path. No placeholder phone
account or standing runtime grant was created to perform them.

**November 25 reachability update:** the saved protected grant still
unlocked for the owner-local Studio startup, but an isolated read-only
attempt to refresh it for the already submitted Bandwidth support thread
returned `google-reconnect-required`. This is not a successful new read,
and the prior live checks remain historical evidence. The actual token
database was not changed by the isolated attempt. The next live owner
check requires fresh consent with the existing `google-connect` command;
do not display the saved authorization as a guarantee of reachability.

On November 28, a read-only installed Windows Start Menu inspection found
**Reconnect Google and open VANCE**. Its target is PowerShell with the
existing owner Studio launcher and explicit `-ReconnectGoogle`, not Offline.
The launcher requires the owner's fresh same-account consent; this inspection
did not launch it, refresh a token or make a provider request. Open that
shortcut when the owner is ready to reconnect; a fresh isolated read and
consequential-action authorization remain separate acceptance steps.

The [November 22 rehearsal](batch-a-evidence.md#rehearse-authenticated-sms-against-live-calendar-availability)
also reached live Calendar from an authenticated SMS fixture and matched
the saved result to Google's response. That run used a read-only Calendar
request after separate fixture approval and delivered two fixture SMS parts.
The [coverage follow-up](batch-a-evidence.md#verify-the-time-window-in-a-calendar-availability-response)
also compared Google's returned bounds with the reviewed time window.

## November 23 read-only refresh recheck

At 13:49 UTC, the `8845db3` wheel refreshed the saved grant in a private
copy of the encrypted token journal. At 13:55 UTC, the OAuth rejection
candidate wheel passed the same check. Each run observed one successful
refresh and seven Gmail GETs. It recovered the two original approved
test messages with their exact recipient, subject and saved thread.
The unrelated-marker search returned an empty complete page. Both
matches retained unconfirmed recipient delivery. Each cached recheck
made zero provider calls.

Both runs were limited to the existing test artifacts. They made zero
Gmail writes. The source journal, setup evidence and configuration hashes
matched. The final package adds a separate error for a missing local OAuth
client ID, verified with fixtures. The live successes used the existing
configured client. Reports are private in
`.vance/gmail-combined-readonly-nov23-evidence.json` and
`.vance/gmail-combined-readonly-oauth-final-evidence.json`. Owner runtime
disabled, $0. The saved Bandwidth 403 continues to gate the handset round trip.

## Connection

The owner finished the Desktop PKCE consent flow at **17:03:36 UTC**. A new local
process at **17:04:43 UTC** independently verified the persisted encrypted grant,
expected verified owner identity and all six required identity/Gmail/Calendar
scopes. The client file and DPAPI-protected encryption key remain outside Git.
The separate Google project has no linked billing account; its OAuth app remains
External/Testing. No charge or quota upgrade was approved or performed.

## Calendar — live verified

Between **17:09:29 and 17:09:32 UTC**, the connector:

1. Retrieved primary-calendar availability for the test window.
2. Created a clearly labeled one-minute event in the past with no attendees and
   no invitation updates, then separately fetched and verified its exact fields.
3. Updated that exact event using its reviewed ETag, then verified the new
   summary, unchanged identity/timing and changed ETag.
4. Found the event through the bounded event-list API.
5. Removed only that newly created test event with its current ETag and verified
   that Google reported it cancelled or absent.

The first harness input combined UTC timestamps with the America/Chicago zone.
Existing validation rejected that mismatch before a write. The corrected input
used the actual local offset; no Calendar product-code change was necessary.
Cleanup used the documented [event-delete endpoint](https://developers.google.com/workspace/calendar/api/v3/reference/events/delete),
whose successful response is empty, separately from the connector's JSON actions.

## Gmail — live verified after repair

Between **17:21:05 and 17:21:07 UTC**, a distinct corrected acceptance operation:

1. Sent a clearly labeled setup message only to the owner's own Gmail address.
2. Verified its exact sender, recipient, content, operation marker and SENT
   membership using a separate raw-message read.
3. Read the test message through `gmail.read` and verified its body.
4. Replied only to that message, with the same owner recipient, and verified the
   reply content, reference headers and provider thread identity.
5. Replayed the original send operation and received the same receipt. An
   independent search found exactly the two expected messages for this unique
   test subject, establishing no duplicate from that replay.

The first, earlier self-test had exposed a real provider behavior: Google
replaced the requested deterministic RFC Message-ID with its own ID. All other
inspected content checks matched, and the message was present in SENT and INBOX,
but the original verifier conservatively left its journal uncertain. The cause
of Google's rewrite is not established. That operation was **not resent**; its
legacy uncertain record remains visible in private test evidence.

The repair saves Gmail's accepted API message ID before verification and adds a
unique `X-Vance-Id` marker tied to the account and operation. Verification still
checks exact recipients, content, MIME shape, digest and reply context. Stored
accepted IDs allow read-only recovery after a failed verification or journal
update. A missing receipt with a rewritten legacy RFC ID remains uncertain;
matching subject/body alone never authorizes resending or claims completion.
[Gmail message identity](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages)
and [sending/threading behavior](https://developers.google.com/workspace/gmail/api/guides/sending)
provide the API contract; the rewrite itself was observed in this live run.

There were three self-addressed messages in total: the earlier diagnostic send,
then the corrected send and reply. No other recipient was contacted. The new
send/reply evidence proves presence in the sent mailbox; it is not a general
claim of delivery to arbitrary recipients.

## Boundaries and records

Private manifests retain timestamps, exact operation/provider IDs, ETags and
receipts under ignored runtime storage. Shared records contain this sanitized
summary. The Google suite has 38 passing automated tests, including eight new
normalization, identity, failure and recovery cases. Provider transport in those
automated tests is synthetic; the workflows above used the real Google APIs.

Dedicated SMS provisioning, authorized HTTPS ingress, actual owner-phone
conversation, live scheduled SMS and calls remain separate open criteria.

## Recover a timed-out Gmail send using both identifiers

If the connector has a saved Gmail API message ID, it still verifies
that exact message directly. When a write was reserved but the API ID
never reached the journal, both explicit reconciliation and reopening
the same operation search Sent for the submitted RFC Message-ID or the
unique VANCE operation marker in one bounded list request. Google
documents both search operators and the API's shared query syntax.
[Gmail search operators](https://support.google.com/mail/answer/7190?hl=en)
· [Gmail messages.list](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list)

The lookup requires one candidate and a complete returned page, then
verifies the raw message. It checks the exact sender, recipient, subject,
body, digest and reply thread. A rewritten RFC ID needs the exact operation
marker. A legacy message without the marker can still use its original
RFC ID. Empty, ambiguous, incomplete or mismatched evidence leaves the
operation unconfirmed. Recovery makes no second Gmail write. A Sent
receipt still leaves recipient delivery unconfirmed.

The prior package left a rewritten message unresolved on reopening. It
also accepted an RFC match while a separate message matched the operation
marker. The updated fixtures recovered the exact original after a timeout
and a journal failure, verified a reply in its original thread, and held
the conflicting pair without fetching either raw candidate. These results
use the real connector against synthetic Gmail. The earlier legacy probe
with a rewritten RFC ID and no operation marker remains uncertain.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/reconciled-action-notice/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v -k rewritten_send_timeout -k reconciliation_holds_when -k accepted_id_survives -k unknown_send_without test_pilot_google

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/gmail-recovery-candidates
$wheel = (Get-Item .vance/wheels/gmail-recovery-candidates/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k rewritten_send_timeout -k reconciliation_holds_when -k read_only_recovery_rejects -k journal_failure_after_acceptance -k legacy_missing_operation_marker -k reply_preserves_thread -k accepted_id_survives -k unknown_send_without test_pilot_google
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_calendar_plan test_pilot_receipts
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q -k status -k exact_review -k google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification test_pilot_readiness
```

All 834 distinct packaged tests passed, including 165 Google and
related workflow cases. The eight focused cases passed four packaged
runs. All 158 packaged runtime files matched source. Ruff, targeted
typing, compilation and dependency checks passed.

### Live read-back of the existing send and reply

At 16:26 UTC on November 22, the wheel built from `477ed17` used the
existing owner grant and the two already approved November 16 messages.
Both had rewritten RFC IDs. The probe removed their accepted IDs only
in a temporary copy of the encrypted journal and called the packaged
connector's `reconcile` entry point. Each combined Sent query returned
one complete candidate. The raw checks recovered both original Gmail
IDs, the exact owner recipient and the saved thread. The reply's reference
headers matched the original send. Recipient delivery remains unconfirmed.

The final run recorded one OAuth refresh and seven Gmail GETs. All
returned HTTP 200. One combined query for unrelated identifiers yielded
an empty, complete page. Each cached receipt recheck made zero provider
requests. The first run recovered both messages and hit a local authority
setup error in the unrelated-identifier control. The second run passed
that control after the probe supplied the connection revision. Both
runs made zero Gmail writes. Hashes of the owner databases, configuration
and original check manifest matched before and after the probe.

The private command is `& ./.vance/gmail-combined-readonly.ps1`.
The loader gives the DPAPI key to the child process. The probe permits
only the exact test searches, the two existing message IDs and an
OAuth refresh. Private sanitized results are in
`.vance/gmail-combined-readonly-final-evidence.json`.

This verifies live Gmail recovery from a simulated missing receipt in a
copy of the journal. The original messages and their journal entries
were preserved. The owner runtime stayed disabled and spending was $0.
The saved Bandwidth HTTP 403 still needs a provider determination on
outbound SMS access for the existing trial before another live send.
