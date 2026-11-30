# Todoist private-project read — independent fixture-backed connector

## Evidence and limits

Todoist's current [API v1 reference](https://developer.todoist.com/api/v1/) and
[OpenAPI specification](https://developer.todoist.com/openapi.json) (checked
2026-11-29) document OAuth `data:read`, authenticated user info at
`GET /api/v1/user` (`user:read` implied by `data:read`), exact project GET,
and the paginated active-task GET. The adapter uses only those fixed three
endpoints on the official API origin. It never searches, writes, follows
redirects, traverses cursor pages, lists projects, or calls any synchronization
or completed-task endpoint.

This is a **local fixture verified, not owner-connected** surface. The provider
documents free API usage subject to account plan restrictions; no paid access,
account creation, live authorization, account eligibility, token exchange, or
provider data access was performed. There is no guided OAuth wizard exposed;
a trusted host must still complete a separate Todoist OAuth application
registration and explicit owner consent. Do not use a personal API token,
a write-scope token, or another connector's credential as a substitute.
No owner token should be entered in chat, logs, or configuration.

## Exact contract

- Namespace: `todoist-read`; operation: `todoist.tasks.list`.
- Explicit grant pins the authenticated subject, exact scope `data:read`, and
  up to twenty distinct private personal top-level project IDs. Local grants
  have an explicit short expiry (maximum 24-hour local admission lease,
  not a claim about provider token lifetime); no automatic refresh.
- `Read Todoist active tasks for project ID "EXACT_ID" limit 5` prepares an
  independent local Studio action review. Limit must be between 1 and 10.
  The existing saved-target chooser generates this command without a provider
  call; the user must still approve the exact review. The fixture proves no
  HTTP before approval and no HTTP at all after revocation before dispatch.
- Five GETs: authenticated subject, exact project, one filtered active-task
  page, exact project again, authenticated subject again. Reject mismatched
  subjects, wrong-project/foreign/completed task rows, shared, nested,
  archived, deleted or frozen projects, malformed responses and changed
  grant/revision/epoch or permission. This is **not an atomic snapshot**.
- Transient panel shows only shortened untrusted project/task title previews,
  priority and plain calendar dates (date times intentionally not displayed);
  another-page flag only, no cursor retrieval. Separate task body, notes,
  attachment data and hyperlinks are not retained or fetched separately.
  Literal title text never becomes an instruction or clickable link.
- No task IDs, cursor, raw provider bodies, names, task content, or provider
  proof hashes enter durable SQL/history or the model. Owner-authored project
  pin/command is stored for review but masked from reasoning. Generic audit
  receipt records verified operation and timestamp only. Results display once
  within the current authorized Studio context; the existing transient panel
  clears on retirement. No use in SMS, company contexts, or offline mode.
- Revocation removes the saved grant, increments admission and action epoch,
  cancels applicable pending work, invalidates a consumed transient view, and
  clears the durable result while preserving unrelated provider grants.
  Provider-side revocation remains a distinct owner/provider step.

## Setup dependency (not activated)

In the existing ignored local configuration, the future trusted host can
define an independent profile:

```json
{
  "todoist": {
    "enabled": true,
    "expected_subject": "<verified Todoist user ID>",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_TODOIST_ENCRYPTION_KEY",
    "operations": ["todoist.tasks.list"]
  }
}
```

The owner launcher recognizes this profile, reads only its own protected key,
and rejects peer-equivalent key material. The account manager accepts only a
trusted-host `TodoistConnectionStore.publish` after separately established
OAuth scope provenance, verified user identity, and explicit project pins.
The manager uses CAS revision/epoch and encrypted local storage. This internal
publication boundary is **not** an OAuth authenticator; a token's claimed
scope in a fixture or host record is not independent evidence of a real
provider's consent. Production onboarding must add an official authorization
code exchange with state/redirect validation, exact returned scope checking,
protected client credentials, explicit identity/pin review and provider-side
revocation; live permission must not be assumed until that path is exercised
under owner-approved resources. No real account or key is configured today.

## Verification commands

From repository root, activate the existing environment and set
`PYTHONPATH=prototype;prototype/tests;ops`.

```powershell
.venv\Scripts\python.exe -m unittest test_pilot_todoist_workflow test_read_provider_registry_contract test_pilot_connection_directory -v
```

13 tests passed using disposable loopback HTTP, local SQLite, synthetic grant
and exact review. Tests cover private project and identity drift, task
membership, completed rows, no broad/literal target bypass, protected
configuration, one-use receipt, absence of source content in durable storage,
revocation before dispatch and isolation from an existing Google Tasks grant.

Actual isolated owner-local Chromium fixture passed via
`ops/test_voice_studio_todoist.py --chrome <existing Chromium> --output <new isolated output path>`.
The successful report records five synthetic GETs, zero model calls, no
provider literals in durable SQL, literal text-only rendering on desktop and
390-pixel mobile, no HTTP before approval, closed temporary panel and verified
isolated browser teardown. Two preceding attempts reached the third GET but
timed out at the browser's 20-second wait; no false verified receipt appeared.
The bounded read budget was aligned with the existing 45-second Trello peer,
and the fixture's wait with the one-minute transient review lifetime. This is
not latency certification. No commands in these tests contact the real
Todoist API.
