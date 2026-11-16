# Owner Google workflow evidence — 2026-11-16

These are real Google connector checks using the owner's saved OAuth grant,
invoked by the private setup runner. They do not establish the complete live
SMS → reasoning → authorized action → phone reply path. No placeholder phone
account or standing runtime grant was created to perform them.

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
