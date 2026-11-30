# Todoist private-project read â€” independent fixture-backed connector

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
account creation, live authorization, account eligibility, live token exchange
or provider data access was performed. An owner-local **test-only** guided OAuth
launcher and actual disposable callback proof are now available. Live
eligibility and an independently registered public app still need confirmation.
Do not use a personal API token, a write-scope token, or another connector's
credential as a substitute. No owner token should be entered in chat, logs,
or configuration.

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

## Guided owner-local test setup (no registration performed)

The [official authorization guide and dynamic client registration reference](https://developer.todoist.com/api/v1/)
documents the authorization code flow, the public-client authentication
method `none` with PKCE, and HTTPS redirects with a localhost exception
**for testing**. Client-ID metadata documents additionally require a publicly
reachable HTTPS document; we do not expose a server or use that route. This
launcher is therefore restricted to a pre-existing independent, eligible
dynamic public client (`tdd_` client ID) at an exact localhost test redirect.
It is not a production callback design.

Prerequisites for an authorized test host:

1. An existing independently registered Todoist dynamic public client with
   exact registered `http://localhost:8796/vance-todoist` (or a separately
   registered matching port), `token_endpoint_auth_method: none`, scopes
   limited to `data:read`, and authorization-code/refresh-token grant types.
   The provider's token endpoint must issue a finite bearer token (at most
   3600 seconds). VANCE discards refresh credentials and never refreshes.
   Legacy long-lived token responses and broader returned scopes are refused.
   No DCR request, client registration, consent or account creation is
   performed by any code here. This is a local testing prerequisite, not a
   claim that arbitrary localhost clients are eligible for live production.
2. An existing provisioned VANCE owner account/database, verified exact
   Todoist subject ID, and one to three already-known private root project
   IDs. The setup has no provider inventory or project-discovery endpoint.
3. An independent protected Fernet key in the existing VANCE provider secret
   store. No key initialization, shared key, PAT, client secret, browser
   credential field, or raw configuration credential is permitted.

Example *non-secret registration metadata* for separately authorized test
registration; this describes the required existing client, and is not
executed by the launcher:

```json
{
  "client_name": "VANCE Local Read Test",
  "redirect_uris": ["http://localhost:8796/vance-todoist"],
  "scope": "data:read",
  "grant_types": ["authorization_code", "refresh_token"],
  "response_types": ["code"],
  "token_endpoint_auth_method": "none"
}
```

Use the existing ignored local configuration:

```json
{
  "todoist": {
    "enabled": true,
    "expected_subject": "<verified Todoist user ID>",
    "client_id": "<existing tdd_ public client ID>",
    "callback_port": 8796,
    "oauth_local_test": true,
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_TODOIST_ENCRYPTION_KEY",
    "operations": ["todoist.tasks.list"]
  }
}
```

Configuration and launcher reject a reused client/key reference, raw tokens,
wrong owner/client/port, peer-equivalent protected key material, and setup
without the explicit local-test setting. The existing owner launcher then
reads only the selected protected key for Todoist. First run the no-network
plan (replace placeholders with the existing local configuration and public
client ID):

```powershell
.\ops\vance-todoist-setup.ps1 -Config <ignored-local-config> -Account <owner-id> -ClientId <tdd_public_client_id> -ExactProjects -PlanOnly
```

The plan validates non-secret configuration and reports the precise callback,
scope and grant requirements. It loads no credential, opens no browser, does
not launch the child and contacts no provider. Studio's Todoist Requirements
guide links this record and deliberately does not present a production
connect button.

For a separately authorized existing local test, close Studio/worker and
run the same command without `-PlanOnly` in a private interactive terminal.
It locks the existing runtime, gathers one to three exact known project IDs,
then requires explicit `READ ONLY` consent before opening the sign-in.
A fixed listener bound only to numeric loopback accepts the registered
localhost Host, exact path, single-use code and state with S256 PKCE, then
exchanges once at the fixed HTTPS token endpoint. Wrong host, path, state,
duplicate fields, denial or malformed returned scope cannot publish a grant.
It retains the short-lived access token only in memory until two explicit
digest-bound account and target confirmations; identity and personal root
project membership are checked before and after up to one active-task proof
per selected project. All task proof content is discarded. Publication CAS
uses the real central admission and protected grant stores; account context
and namespace epochs advance exactly once, independently verified after
publication. A changed postcondition fences that exact just-published
revision when possible; no blind retry.

A prior local revision (even if revoked/expired) requires explicit
`-ReplaceExisting`. VANCE locally revokes the saved grant through the
existing Studio removal review; this retires local context and queued work,
never claims provider-side revocation. The documented API revocation
endpoints require a client secret and are not used by this public-client
test setup. Remove the relevant authorization in Todoist's Settings >
Integrations via the provider's own UI; the provider documents that path in
its [integration removal guidance](https://www.todoist.com/help/todoist/todoist-and-ai/use-todoist-in-chatgpt-ZvyCjjtmj).
Re-authorize explicitly after expiry;
there is no refresh. Production callback eligibility, actual owner account
consent and provider-side revocation must be independently verified before
calling this connected live.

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

### Guided setup verification

```powershell
.venv\Scripts\python.exe -m unittest test_pilot_todoist_setup test_vance_todoist_setup_launcher -v
.venv\Scripts\python.exe ops/test_voice_studio_todoist_setup.py --chrome <existing Chromium> --output <new isolated output path>
```

The Windows launcher tests exercise synthetic DPAPI protection, isolated
child environment, exact argument binding, no-network plan and refusal of
wrong owner/port, reused client or peer-equivalent key. The disposable OAuth
fixture verifies exact PKCE exchange, returned scope and finite expiry, wrong
identity/redirect/state/digest checks, explicit decision ordering, actual
protected central publication and local revocation. The Chromium test
navigated an actual synthetic consent page and clicked its local callback,
then completed review, one synthetic token exchange, six exact GETs,
encrypted publication and local revocation, with independent browser
teardown. No live registration, provider account, credential or spend.

The combined setup, launcher, registry and directory suite passed 20/20
(155.65s in the recorded development run). The separate Studio read browser
fixture also passed again with the new test-only Requirements guide: it
showed the scope, localhost restriction, PlanOnly path and reference without
a production command template, made no provider request before approval,
then completed the exact five-GET read on desktop and mobile and retired
its one-use display. These are fixture and actual disposable browser results;
they do not certify the real provider's current account eligibility.
