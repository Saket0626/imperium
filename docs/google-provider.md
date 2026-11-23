# Google provider boundary

This guide describes the connector contract and fixture tests. Separate
owner-authorized Gmail and Calendar checks are in [live Google evidence](google-live-evidence.md).

## Distinguish invalid grants from OAuth client failures

The token refresh path uses Google's `invalid_grant` response to determine
that the saved grant needs reconnection. For that decision it reads a bounded
JSON error from the token endpoint. A confirmed `invalid_grant` tombstones
only the connection revision that made the request. If a newer connection
was published during the refresh, the old operation stops with
`connection-changed`. The replacement grant stays usable. [Google Desktop OAuth errors](https://developers.google.com/identity/protocols/oauth2/native-app#authorization-errors)

An OAuth client rejection fails the request before Gmail or Calendar is
called. The account's existing authorization and working context remain
available. Missing local client configuration has its own activity reason.
Malformed, duplicate-field, non-JSON and oversized error bodies fall back
to the HTTP error category. Throttled and transient refresh responses use
the existing bounded backoff. A resource-server HTTP 401 still runs the
existing cleanup. No raw error text reaches the conversation. [Google OAuth client errors](https://developers.google.com/identity/protocols/oauth2/web-server#authorization-errors)

The previous wheel disconnected on a generic token-endpoint HTTP 400 and
reported that a newer connection needed reconnecting when its older refresh
returned an invalid grant. The fixture now preserves the valid revision
through client and generic HTTP errors, then reads Gmail after a successful
refresh. A confirmed invalid grant still retires the current connection
and clears old working context. The signed RCS fixture approved an exact
Gmail draft, received the connection setup failure, and recorded one model
call, one token request and zero Gmail calls. The activity view kept the
specific category. A read-only live probe exercised the successful path in
a copy of the owner journal. [Live check](google-live-evidence.md#november-23-read-only-refresh-recheck)

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$old = (Get-Item .vance/wheels/bandwidth-throttled-recovery-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$old;$parser;prototype/tests;ops"
& $python -m unittest -v -k stale_invalid_grant -k refresh_only_cleans -k oauth_client_rejection test_pilot_rbm test_pilot_google test_pilot_privacy

$candidate = (Get-Item .vance/wheels/google-oauth-rejection-final/*.whl).FullName
$env:PYTHONPATH = "$candidate;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_privacy test_pilot_draft_review test_pilot_receipts test_pilot_calendar_plan test_pilot_leads test_pilot_revisions test_pilot_presence test_pilot_reply_evidence test_pilot_context_handoff
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth_integration test_pilot_profiles test_pilot_profile_threads test_pilot_service
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service
& $python -m unittest -q -k google_disconnect -k exact_review -k status test_pilot_bandwidth_voice.BandwidthVoiceTests
& ./.vance/gmail-combined-readonly-oauth-final.ps1

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-oauth-rejection-verified
$wheel = (Get-Item .vance/wheels/google-oauth-rejection-verified/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_privacy test_pilot_rbm
& $python -m unittest -q -k oauth_client_rejection -k refresh_rejections -k stale_invalid_grant -k missing_local_client -k refresh_only_cleans -k unauthorized_revokes -k refresh_cannot_revive test_pilot_rbm test_pilot_google test_pilot_privacy
```

All 940 related candidate tests passed, including 15 signed phone cases.
The final package differs only in the error for a missing local client ID.
It passed all 210 related Google, privacy and RCS checks, with seven focused
checks repeated three times. All 160 runtime files matched source. Ruff,
formatting, compilation, dependencies and targeted Mypy checks passed.
`engine.py` retains the prior `isinstance` typing diagnostic. Owner runtime
disabled, $0. Saved Bandwidth HTTP 403 still gates the live handset round trip.

## Verify a Gmail subject that starts on a continuation line

The mail serializer can start a long subject on the next line. The
parser retains the separator in that case, so the connector accounts
for that one space or tab before comparing the subject to the exact
approved value. Further whitespace remains part of the comparison.
The outgoing header also gets checked before the write is reserved. A
new send stops if the format would lose approved spacing. Previously
submitted operations remain eligible for read-only reconciliation.
[Internet Message Format, header folding](https://www.rfc-editor.org/rfc/rfc5322.html#section-2.2.3)

The signed handset fixture delivered the exact long-subject review,
required fresh approval after a body correction and found one exact
message in the Gmail fixture. The verified result text included the
subject and kept recipient delivery unconfirmed. The Gmail reply
fixture verified the same subject and correct thread. Changed words,
an extra leading space and an extra internal space all left the
operation unverified.

A separate two-build replay reopened two encrypted operation journals
created by the previous release. Both prior submissions had accepted
API IDs and uncertain task outcomes. The folded subject recovered
with one GET and a later replay used the saved result. The case whose
approved spacing was lost remained uncertain after one GET. Each
mailbox still held the one original message with unchanged raw bytes.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/verified-action-outbox-final/*.whl).FullName
$focus = '-k','folded_subject','-k','first_continuation','-k','unrepresentable_subject','-k','reply_preserves_thread','-k','signed_handset_thread'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q @focus test_pilot_google test_pilot_bandwidth_integration
& $python .vance/probe-folded-gmail-legacy.py seed .vance/NEW-folded-subject-cross-wheel

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/gmail-folded-subject
$wheel = (Get-Item .vance/wheels/gmail-folded-subject/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python .vance/probe-folded-gmail-legacy.py recover .vance/NEW-folded-subject-cross-wheel
& $python -m unittest -q @focus test_pilot_google test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_google test_pilot_receipts test_pilot_google_review test_pilot_revisions test_pilot_privacy test_pilot_presence test_pilot_reply_evidence
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_rbm_runtime test_pilot_context_handoff test_pilot_messages test_pilot_sms_parts test_pilot_mac_messages
& $python -m unittest -q test_pilot_voice_service
& $python -m unittest -q -k gmail -k mail -k rate_limited test_pilot_bandwidth_voice
```

The final wheel passed 609 related tests, including 52 voice cases.
Five of the six focused test methods exposed failures on the prior
wheel. All six passed three final packaged runs. Lint, formatting,
targeted typing, compilation and dependency checks passed. All 160
wheel runtime files matched source. The private evidence index is
`.vance/gmail-folded-subject-evidence.json`. Owner runtime disabled,
$0. The message and handset checks used local provider fixtures.

## Preserve a Google rejection when retries end

The managed worker records a terminal rate-limit rejection when the
actual Gmail or Calendar mutation returns HTTP 429 and the bounded
retry policy stops. Earlier 429 responses keep the existing retries.
The task keeps the failed state, the Google error and the saved dispatch
result. SMS, voice status and the activity view use that record. A
rate limit during preparation or verification retains its own outcome.
[Gmail API errors](https://developers.google.com/workspace/gmail/api/guides/handle-errors) ·
[Calendar API errors](https://developers.google.com/workspace/calendar/api/guides/errors).

The signed SMS fixture returned three 429 responses and stored zero
messages. VANCE reported the rejection in its reply and in status
after reopening the journal. Repeating the old approval had no effect.
A correction kept the original recipient and subject, required a new
exact review and produced one fixture message after fresh approval.

A separate Company fixture exercised the terminal attempt and voice
status, disconnected Google, then cleared and erased the draft. It
removed the local content and fenced the original operation without
calling Google again. The older package failed both new checks. The
existing tests still hold writes with unverified outcomes for reconciliation.
Older tasks without the terminal receipt retain their saved evidence.
When the connector commits the 429 and the task update is interrupted,
the Home worker can recover the rejection from the exact original
operation. [Restart and storage evidence](home-link-recovery.md#recover-a-committed-rejection-after-a-torn-task-update).

The package passed 460 tests and matched all 160 runtime source files.
Both focused regressions passed three additional packaged runs. Ruff,
compilation and dependencies passed. Six affected runtime modules pass
typing. With the engine included, both revisions report the same existing
diagnostic.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-rate-limit-rejection
$wheel = (Get-Item .vance/wheels/google-rate-limit-rejection/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
$python = './.vance/activity-env/Scripts/python.exe'
& $python -m unittest -v -k exhausted_google_rate_limit -k company_erases_a_rate_limit test_pilot_draft_review test_pilot_privacy
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_draft_review test_pilot_privacy test_pilot_reply_evidence test_pilot_profiles test_pilot_presence test_pilot_revisions
& $python -m unittest -q test_pilot_service test_pilot_bandwidth_integration test_pilot_context_handoff
```

The voice and SMS results are fixture evidence. The owner
runtime stayed disabled, and there was no live Google write or spending.

## Supported workflows

`imperium.pilot.google.CAPABILITIES` exposes JSON argument schemas for these operations:

| Operation | Arguments | Provider evidence |
| --- | --- | --- |
| `gmail.search` | `query`, optional `max_results` (1–10) | One bounded result page, message IDs/headers, retrieval time, explicit incomplete-page flag |
| `gmail.read` | `message_id` | Existing Gmail plain-text decoder output, source digest, headers, body parts, coverage/omissions; attachments are not downloaded |
| `gmail.send` | `to`, `subject`, `body` | Exact sent-mailbox verification; recipient delivery remains unknown |
| `gmail.reply` | `message_id`, `to`, `subject`, `body` | Source-matching recipient/subject, reply headers and thread ID; sent-mailbox verification |
| `calendar.availability` | `time_min`, `time_max`, optional `calendar_ids` | Selected calendars' busy intervals; missing/error calendars fail rather than imply availability |
| `calendar.list` | `time_min`, `time_max`, optional `calendar_id` | Up to 50 upcoming events; selected-calendar coverage and incomplete-page flag |
| `calendar.create` | `summary`, offset-qualified `start`/`end`; optional `timezone`, `description`, `calendar_id`, `attendees`, `send_updates` | A subsequent GET confirms event ID, exact content, attendees, times, operation marker and ETag |
| `calendar.update` | Create fields plus `event_id`, reviewed `etag`, and explicit `attendees` | Conditional PATCH followed by GET verification; a stale ETag refuses the write |

Calendar windows are bounded to 31 days and event duration to seven days. Default calendar is the authenticated user's `primary` calendar. Calendar actions are limited to owned calendars by scope. Attendee email addresses require explicit `send_updates: "all"`; invitation delivery remains unknown. The executor must separately enforce owner/test recipient and calendar permissions. A connection or capability schema does not authorize an action.

Mailbox and calendar text is marked untrusted data. The connector cannot grant permissions or follow instructions in that content. Reply recipients are supplied in the approved action and compared with the source `Reply-To`/`From`; a changed recipient or subject refuses the reply.

Sent-mail evidence must contain exactly one approved From/To, unique identity/action/MIME headers, no additional Cc/Bcc or resend routing, and exactly one UTF-8 plain-text body matching the approved content. Extra recipients, duplicate headers, attachments, multipart alternatives or altered reply headers remain unverified. Calendar update preserves an omitted description; an explicit empty description clears it. Malformed post-write Calendar evidence remains uncertain rather than being reported as an ordinary failed/no-effect action.

## Setup API

The setup CLI can call:

```python
store = EncryptedTokenStore(private_directory, externally_supplied_fernet_key)
authorize_google(account_id, downloaded_desktop_oauth_client_file, store, expected_email=owner_email)
connector = GoogleConnector(account_id, store)
evidence = connector.execute(operation, args, stable_operation_id, authorized=current_owner_grant)
```

OAuth requires an owner-authorized Google Cloud Desktop OAuth client, enabled Gmail and Calendar APIs, consent configuration and an eligible test account. The browser uses PKCE and a temporary IPv4 loopback callback. The setup call prints neither tokens nor callback URLs; user interaction has a 180-second timeout, and token requests have bounded timeouts. It verifies Google's user-info subject, verified email, expected email when supplied, and actual returned scopes. Missing granted scopes leave the corresponding capability unavailable. An offline refresh token is required.

For Aarav's November 16 no-spending constraint, use a project verified to have billing disabled and keep API usage within standard quotas. Do not attach a billing account, activate a paid trial or request paid quota increases. Google's current documentation says standard API use has no additional cost and describes future charges above standard limits; this is not an unlimited-free guarantee. [Gmail usage and pricing](https://developers.google.com/workspace/gmail/api/reference/quota), [Calendar usage and pricing](https://developers.google.com/workspace/calendar/api/guides/quota)

Observed November 16 console setup is complete in the separate **Vance Pilot** project (`vance-pilot`). Gmail API was enabled earlier; Calendar now explicitly shows **Enabled**. The OAuth app remains External/Testing, and the saved audience shows **1 user (1 test, 0 other)**. Billing was reverified after setup and explicitly shows **This project has no billing account**. No billing change, paid quota increase or upgrade occurred.

The **Vance Pilot Local** Desktop client was created with the AI-powered-agent option selected. Its existing details page still offered **Download JSON** after the original creation dialog closed; that download succeeded, so no duplicate client or replacement secret was needed. The downloaded installed-app configuration was validated against the expected project/client and official OAuth endpoints, then moved outside the checkout to the private LocalApplicationData/Vance/secrets directory. Only the ignored `pilot.local.json` references it. Google describes the agent designation as identification of automated tool workflows; it grants no additional scopes. [Agent client guidance](https://support.google.com/cloud/answer/15549257?hl=en#agentic-client)

The console confirmed **Data access changes saved** for exactly `openid`, `userinfo.email`, `gmail.readonly`, `gmail.send`, `calendar.events.owned` and `calendar.events.freebusy`, with no profile or Cloud-platform scope. All these console changes were in the already-approved free setup. A fresh control session and closing a stale Find overlay recovered the earlier browser failures; fresh screenshots supported coordinate input when indexed input geometry was unavailable. The old manual-download request is superseded. Fresh launcher diagnostics now report both `google_key_configured: true` and `google_oauth_client_configured: true`.

The owner completed a fresh OAuth session on 2026-11-16 at 17:03:36 UTC. A separate process verified the persisted connection, expected owner identity and all six required scopes. The generic setup API verifies this connector before SMS provisioning; `google-connect` in the full service still requires a real account, and no placeholder/shared phone mapping was created. Tokens and detailed provider receipts remain private. Live Calendar availability/create/update/list and cleanup of a no-guest test event succeeded; current Gmail verification evidence is recorded in [project state](../PROJECT_STATE.md).

The earlier user-stopped attempt expired without a grant. Its old callback URL must not be reused. The successful fresh session supersedes that blocker; no additional console setup or consent is required while the saved connection remains valid. Future desktop sign-ins still have a bounded 180-second callback and print no tokens or callback URLs.

Scopes are `openid`, verified email, Gmail read-only and send, Calendar owned events, and Calendar events free/busy. These are actual permissions requested from the owner; they do not establish business verification, unrestricted quotas, production OAuth approval or paid allowances. [Google desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app), [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes), [Calendar authorization](https://developers.google.com/workspace/calendar/api/auth)

`EncryptedTokenStore.status(account_id)` returns connection status, email, Google subject, actual scopes, revision and expiry, without credentials. The executor should bind its own action approvals to the intended Google identity and invalidate pending approvals on disconnect/reconnect. The token-store revision also changes on ordinary refresh, so it is not a durable standing-permission identifier.

Tokens and action receipts are Fernet-encrypted in `google.sqlite`, scoped by VANCE account. Supply the encryption key independently through a protected environment or secret manager; never put it beside the database or in Git. On Windows the chosen directory must inherit the intended user's private ACL; this module does not claim OS-user isolation merely because data is encrypted. Database and key backup/restore must be coordinated; deletion of the operation ledger removes duplicate-send protection.

`ops/vance-local.ps1` provides a Windows PowerShell 7.2+ setup path. With the configured `VANCE_...` environment name, it uses an existing supplied key or loads a CurrentUser DPAPI-protected 32-byte key from the user's LocalApplicationData/Vance/secrets directory. Explicit `-InitializeGoogleKey` creates a key only when no key file or Google database/recovery files exist. The launcher never overwrites a key, never regenerates corrupt data and preserves the child CLI's argument boundaries and exit status. It injects the key into the child process environment without changing the parent, user or machine environment. [Microsoft DPAPI](https://learn.microsoft.com/dotnet/api/system.security.cryptography.protecteddata), [child process environment](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.processstartinfo.environment)

DPAPI recovery depends on the original Windows user/profile context. Copying only the encrypted blob to a new user or Linux host is not a portable secret backup. Migration/export and backup restoration need a separately protected procedure; this launcher does not provide one. Losing the original encryption key can make both tokens and action receipts unreadable. Do not delete or recreate it to resolve an OAuth error.

At the earlier November 16 key-only checkpoint, the owner's local key was initialized outside the checkout, and diagnostics reported `google_key_configured: true`, `google_oauth_client_configured: false`. The later client setup above supersedes that missing-client status. Seven actual Windows launcher tests pass, covering process restart, repeat initialization, corrupt/missing keys, existing database/recovery files, supplied environment keys, unconfigured Google diagnostics, and child failures/argument boundaries. A test worker initialized the real encrypted token-store component without a provider connection. The first test run had an incorrect expectation about an unknown account's status command; the harness was corrected to use preferences lookup. An example-config probe also exposed optional-field handling under PowerShell StrictMode, which was fixed and covered. These are local key/runtime checks, not Google authentication or workflow evidence.

`revoke_google(account_id, store)` immediately tombstones the local connection, then requests provider revocation. The result separately reports whether Google confirmed processing with HTTP 200, including an empty response; the response body is not consumed. Redirects are not followed. A refresh or browser login that began before the local disconnect cannot revive it. `store.revoke(account_id)` alone is a local disconnect and does not revoke Google's grant. Google notes that full provider revocation may take time after successful processing. [Google token revocation](https://developers.google.com/identity/protocols/oauth2/web-server#tokenrevoke)

## Recovery and accuracy

The caller supplies the same stable operation ID after a worker restart. The connector binds the ID to exact arguments and Google subject; reusing it for different content or another Google account fails.

`connector.reconcile(operation, args, operation_id, authorized)` is the dedicated recovery entry point. It requires a previously recorded mutation and only reads provider state (plus token refresh if needed); it never sends mail, inserts an event or patches an event. A missing journal reservation returns `operation-not-recorded` with an uncertain outcome. An absent sent item/event also stays uncertain. This prevents an executor crash before connector reservation from being treated as permission for a fresh write.

The connector reserves a Gmail send before the network request and
assigns a deterministic RFC Message-ID and a unique `X-Vance-Id`
account/operation marker. It journals the accepted Gmail API ID before
verification. A separate raw Sent read checks the API identity,
operation marker, content digest, approved recipients and body, MIME
shape and reply context. Evidence preserves both the requested and
observed RFC IDs. A failure during verification or the final journal
write stays uncertain. A definite rate-limit rejection can be retried
by the bounded scheduler. The Sent receipt carries recipient delivery
as unknown. [Live evidence](google-live-evidence.md) · [Message identity](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages) · [Threading requirements](https://developers.google.com/workspace/gmail/api/guides/threads)

For a recorded operation without an accepted API ID, the connector
first looks for the exact RFC Message-ID. The dedicated read-only
reconciliation entry point can follow an empty result with a bounded
Sent lookup for the operation's custom header. The result needs exactly
one candidate and a complete page. Raw verification then requires the
exact operation marker and all original payload checks. A missing,
ambiguous or partial search stays uncertain. A live read-only check
found exactly the previously approved test message by its custom
header after the original RFC lookup returned no results.
Socket-loss recovery and raw verification were exercised on a loopback
mailbox. [Live search and recovery evidence](home-link-recovery.md#live-gmail-search-and-saved-home-status) · [Search operators](https://support.google.com/mail/answer/7190?hl=en) · [Gmail API filtering](https://developers.google.com/workspace/gmail/api/guides/filtering)

Calendar create uses an account/operation-derived ID and checks for an existing matching event before submission. A lost response can be reconciled by GET. Update uses the reviewed ETag in `If-Match`; concurrent edits produce a conflict instead of overwriting them. The connector preserves unrelated private event metadata. These checks provide an application recovery boundary; real provider duplicate and notification behavior still needs live acceptance. [Calendar resource versions](https://developers.google.com/workspace/calendar/api/guides/version-resources), [Calendar event IDs](https://developers.google.com/workspace/calendar/api/v3/reference/events)

All API requests use fixed Google hosts, bearer headers, TLS, no automatic redirects or mutation retries, response byte limits and connect/read timeouts. Refresh and each subsequent read/write recheck the caller's current permission and local connection. Provider exceptions expose category codes, not URLs, tokens or response bodies. A verification failure after a write is explicitly uncertain, even when the verification GET failed transiently.

### Read-only recovery after reconnect

The explicit owner-local `reconcile ACCOUNT TASK_ID` command can recover
an uncertain write after reconnecting the original Google identity. The
connector's encrypted journal binds the reservation to the exact operation
ID, original arguments and Google subject. The command checks the current
account epoch, subject, saved payload and uncertain state during provider
reads and again before journal commit. It checks the returned receipt
against the task's original arguments.

The command records historical evidence in local activity with the
original epoch. New writes use current authorization. A scoped erasure
that had been waiting on the provider outcome can then resume. A changed
Google subject, a changed or unverified provider record, and an absent
reservation leave the outcome uncertain. The tests use the existing
connector code and synthetic provider HTTP state.

The prior wheel refused historical Gmail and Calendar recovery at the
epoch check. The updated CLI test recovered the original email and then
completed the scoped erasure. The Calendar test verified the original
event ID, title and times after first refusing an altered title.

Six matched source and wheel runs reopened the normal CLI Store and used
one fixture token refresh plus two Gmail GETs per run. They found one
exact email each. In three prior-wheel runs the task stayed uncertain.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_management test_pilot_privacy test_pilot_google -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe .vance/probe-google-recovery-reconnect.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-recovery-reconnect
```

### Keep one connection for an attempt

Each Google operation now holds the connection revision it starts with.
Access-token refresh performed by that attempt advances its own revision.
A conflicting connection change ends the attempt before it can use the
replacement credentials. Cached and newly verified results also check
the bound revision. The credential store tests that revision in the same
transaction that writes a verified receipt.

Two matched repetitions per operation exercised the point after
reservation and before dispatch. The prior wheel sent two fixture emails
and created two fixture events using a replacement connection. The new
source and exact wheel each made zero writes at that boundary. A second
boundary switched the connection after the independent provider read.
The old wheel returned verified results. The new code kept the outcome
uncertain and retained the operation. Reconnecting the original fixture
identity and explicitly reconciling found each original effect with one
GET and one total business write. Refresh within the same attempt still
successfully sends once.

The source passed 134 focused tests. The exact wheel passed 213 and
matched 155 paths. Six separate abrupt child-exit trials recovered
the original synthetic Gmail message after its acceptance. Each kept
one exact send and used only GET for recovery.

These tests use synthetic credentials and mailbox/calendar contents.
The owner connection and its existing live evidence are recorded
separately. [Live Google evidence](google-live-evidence.md)

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_google test_pilot_receipts test_pilot_google_review test_pilot_management test_pilot_presence test_pilot_privacy -q
.\.venv\Scripts\python.exe .vance/probe-google-connection-fence.py
.\.venv\Scripts\python.exe ops/probe_recovery_handoff.py --runs 2 --output .vance/google-connection-fence-crash-new.json
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-connection-fence
$env:PYTHONPATH = '.vance/wheels/google-connection-fence/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-google-connection-fence.py
```

### Publish a verified connection

The owner setup command keeps the current connection usable while the
browser consent is open. If the browser flow fails, the current
credentials and pending reviews remain available. After verified consent,
VANCE records a durable publication marker and retires the prior
connection's approvals and imported working context in one journal
transaction. The marker holds Google reads, grants, proposals and writes
while the new encrypted credentials are being saved.

The stored credentials carry the marker's identifier. If the publisher
exits after saving, the next worker synchronization or explicit
reconciliation can match the identifier and clear the marker. If it
exits before saving, the previous token stays suspended. A completed
consent can then publish the replacement. Local work queued during the
hold survives its release. Issuing work keeps its uncertain outcome and
existing read-only reconciliation path.

On startup the main journal also repairs older retired reply copies
before loading the worker. This covers a reconnect completed by an
older package and a pending publication whose credentials still need
to be matched. [Startup evidence](privacy-lifecycle.md#repair-retired-replies-when-the-journal-opens)

In three matched trials the prior wheel sent an old review's email from
the replacement mailbox. The new source and exact wheel made zero sends
with that review. Each allowed one exact send after a fresh review.
Three separate cancellation trials per build demonstrated that an
unfinished consent preserves existing reviews on the new build. Two
abrupt child exits, one on each side of the credential save, exercised
the persisted marker. Competing stale consent and the verified identity
check have independent fixture coverage.

The source passed 155 focused tests and the exact wheel passed 225,
including the voice service and signed Bandwidth voice suite. The wheel
matched 155 source paths.

This used real local CLI, encrypted SQLite and worker paths with synthetic
OAuth responses and a fixture mailbox. The owner's existing connection
and prior live evidence retain their scope.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_management test_pilot_google test_pilot_google_review test_pilot_receipts test_pilot_presence test_pilot_privacy test_pilot_adversarial -q
.\.venv\Scripts\python.exe .vance/probe-google-publication.py
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-publication
$env:PYTHONPATH = '.vance/wheels/google-publication/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-google-publication.py
```

## Reproducible checks and next proof

From the repository root:

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype\tests -p test_pilot_google.py -v
.\.venv\Scripts\python -m ruff check prototype\imperium\pilot\google.py prototype\tests\test_pilot_google.py
```

The tests cover encrypted restart/account isolation, revoked-refresh and consent races, actual OAuth scope/identity validation, unauthorized actions, duplicate workers, send-timeout reconciliation, missing/wrong sent evidence, definite rate-limit retry, threaded replies, source-recipient changes, Calendar creation recovery, conditional updates, invitation/timezone validation, incomplete availability and sanitized error states.

An authorized Google login, mailbox read and reply, and test-calendar availability,
creation and update are recorded in the [live Google evidence](google-live-evidence.md).
After the carrier authorization gate clears, the next live check is a distinct
owner-authorized action from the handset with matching provider evidence and a
reply in the same thread. Keep provider IDs, timestamps and account content in
private evidence.
