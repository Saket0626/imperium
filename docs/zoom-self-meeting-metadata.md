# Zoom â€” independently reviewed self-hosted meeting metadata

## Current evidence and provider requirements

Official sources checked November 29, 2026:

- [Zoom Meetings REST API](https://developers.zoom.us/docs/api/meetings/)
  documents the user-managed self path `GET /users/me/meetings` with
  `meeting:read:list_meetings` (not the admin variant). It lists only
  unexpired scheduled meetings; `type=upcoming` includes some live meetings
  and returns at most six months of data. The first-page response carries
  host ID, numeric meeting ID, type, topic, start time and duration **and**
  broader raw fields such as agenda, join URL and PMI. The endpoint has no
  documented response-field mask. The connector does not request the
  single-meeting detail endpoint, which can return host-start credentials
  and passcodes.
- [Zoom Users REST API](https://developers.zoom.us/docs/api/users/)
  documents `GET /users/me` for user-managed apps and granular
  `user:read:user`. The response includes opaque user ID, account ID, active
  status and plan type (1 Basic Meetings, 2 Licensed, 4 unassigned without
  Meetings Basic). This adapter requires an exact active self user/account
  and Basic or Licensed entitlement before and after the read; successful
  API access remains required separately. No actual account's eligibility
  is inferred from the documentation.
- [OAuth General app creation](https://developers.zoom.us/docs/integrations/create/)
  and [developer role requirements](https://developers.zoom.us/docs/build-flow/role-permissions/)
  describe individually user-managed General apps, configured developer
  permissions, independent app credentials for development/production,
  registered callback and minimal required scopes, local testing on the
  developer's own account, and Marketplace review for wider distribution.
  [OAuth 2.0](https://developers.zoom.us/docs/integrations/oauth/) describes
  user authorization, exact registered redirect, state, a protected
  confidential-client exchange or the documented PKCE option, returned
  scope and regional API origin, and one-hour access tokens. The local guided setup now verifies this documented public-client flow with disposable fixtures. No actual app registration, provider OAuth or account eligibility check occurred.
- [Current rate limits](https://developers.zoom.us/docs/api/rate-limits/)
  classify self-user identity as LIGHT and meeting list as MEDIUM. The
  Free account table reports LIGHT 4/s and 6000/day and MEDIUM 2/s and
  2000/day, shared across apps/users on an account. Pro and Business+
  limits differ. The three-request fixture does not certify actual plan
  reachability, consume a live quota or retry/upgrade when throttled.
- Actual consent, provider app configuration, applicable
  [Zoom API License and Terms of Use](https://explore.zoom.us/docs/en-us/zoom_api_license_and_tou.html)
  and Marketplace agreement, account permissions and available resources
  must be independently checked before live use. The API terms place
  responsibility for necessary privacy notices, consents and safeguards on
  the integration. No provider-derived data is used for model training.

**Evidence level: local synthetic-provider setup, read workflow and actual
disposable owner-local browser, not a connected Zoom account.** No actual provider
call, registration, live OAuth consent, meeting link access, participant
or recording access, provider write, paid service or plan upgrade occurred.

## Exact reviewed contract

- Namespace `zoom-read`; operation `zoom.meetings.list`. Exact user-managed
  read-only scope set `user:read:user` + `meeting:read:list_meetings`.
  No admin/master, server-to-server, Meeting SDK, general legacy all-meeting
  scope, detail, participant, invitation, transcription, recording or mutation
  scope is accepted. The independent encrypted host grant pins one VANCE
  account, exact Zoom user **and** account IDs, sole self target, revision,
  admission epoch and finite local lease (at most one hour, no auto-refresh).
- Explicit literal `Read Zoom upcoming hosted meetings for user ID "EXACT_USER_ID" limit 5`
  prepares a local owner Studio review. The masked saved-target chooser
  provides only the admitted self, not user/team discovery. The user reviews
  the exact account/limit independently; limit must be 1â€“10. Neither the
  model nor a received provider title has execution authority.
- Three fixed HTTPS GETs on `api.zoom.us/v2`: `/users/me`,
  `/users/me/meetings?type=upcoming&page_size=N`, then `/users/me` again.
  The literal user ID is only a pin; the provider path is always `me`.
  Both identity reads must match the user/account and active Basic/License
  type. Every returned meeting must have the exact host ID; duplicate or
  unknown/malformed row types, foreign host, entitlement drift or unexpected
  raw credential/participant/recording fields reject verification.
- The raw documented result can contain join URLs (some carry embedded
  passcodes), agenda, PMI, opaque meeting IDs and a continuation token;
  the identity response can contain email, names and PMI. These unavoidable
  raw fields are processed only transiently in the bounded response and
  discarded before receipt/projection. No join link is opened, shown, logged,
  persisted or used as a model input. Never follow a cursor. No host-start
  URL, invitation, participant, transcript, recording, detail or join API
  request is made.
- Only future-start type-2 nonrecurring scheduled rows without the returned
  PMI marker are eligible for temporary display. Live/elapsed starts,
  recurring or personal-room rows are omitted with an explicit count, not
  expanded or interpreted. If a start elapses during the identity recheck
  it is also omitted. The displayed title preview is bounded, untrusted text;
  copied URL patterns are hidden, and explicit credential-like topic
  literals are withheld. Only title preview, validated UTC scheduled start,
  duration minutes, omitted-row count and another-page indicator appear.
  This is neither complete schedule/availability nor a verified live-meeting
  status, invitation or ability to join.
- No provider identity/profile, title, agenda, join URL, passcode, PMI,
  participant item, meeting/cursor ID, raw provider body or proof digest is
  retained in durable provider results, thread, routine logs or model;
  the owner-authored literal self pin is retained only for review and
  masked from reasoning. The durable audit receipt contains only verified
  operation/time, no provider metadata. The temporary panel is one-use
  current-session only; no SMS/private company/offline path.
- Local removal independently advances the authorization epoch, fences
  pending work and retires any temporary result, without changing other
  connectors. No claim of provider-side revocation; remove the actual app's
  authorization in Zoom separately when it exists.

## Guided owner-local PKCE development setup (no real registration)

The current [Zoom public-client PKCE documentation](https://developers.zoom.us/docs/integrations/PKCE/)
explicitly supports an HTTP numeric loopback redirect for eligible public
PKCE/native clients. Register the exact host/path with the public client's
redirect URL or shared allow list; Zoom matches scheme, host, path, query and
user info, ignoring only the port. It specifically recommends a new
ephemeral port and disallows the `localhost` DNS name in this flow.
VANCE binds only `127.0.0.1:0` before opening an external system browser,
reads the OS-chosen port, and uses the fixed registered path
`/vance-zoom`. The one-use callback is retired before token exchange.
This is an explicit local development/test route, not production app
registration or a published service.

Prerequisites for a separately authorized local test:

1. Existing eligible *development* user-managed General OAuth app with the
   necessary developer/account permissions and Basic or Licensed Meetings
   entitlement. Select exactly `user:read:user` and
   `meeting:read:list_meetings` on its Scopes page. No admin/server-to-server,
   SDK, content, participant or mutation capabilities. Enable
   **Use Public Client OAuth**, copy its separate public client ID and
   register `http://127.0.0.1/vance-zoom` for that public client or shared
   allow list (not just the confidential client). Do not create an app,
   upgrade a plan or assume existing account eligibility without approval.
2. Existing provisioned VANCE owner/database, independently verified exact
   Zoom user/account IDs and an independent protected Fernet key in VANCE's
   existing provider secret store. No key/account initialization or shared
   key. No Zoom secret, refresh/access token, cached port or arbitrary
   redirect in configuration.
3. User explicitly signs in and grants the configured scopes in the system
   browser. The fixed HTTPS token endpoint `https://zoom.us/oauth/token`
   receives only the public client ID, one-use code, its S256 verifier,
   identical ephemeral redirect and authorization-code grant type in
   form-encoded body, without Basic Authorization/client secret. The exact
   two scopes must be verified from the returned scope field and the API
   origin must be `https://api.zoom.us`; no regional/arbitrary endpoint
   substitution. Accept only finite access token expiry up to 3600s;
   discard the refresh token rather than retain/use it.

Use the existing ignored local owner configuration:

```json
{
  "zoom": {
    "enabled": true,
    "expected_subject": "<verified Zoom user ID>",
    "expected_account_id": "<verified Zoom account ID>",
    "account_context": "user-managed",
    "public_client_id": "<pre-existing development public client ID>",
    "public_client_oauth": true,
    "public_redirect_uri": "http://127.0.0.1/vance-zoom",
    "oauth_local_test": true,
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_ZOOM_ENCRYPTION_KEY",
    "operations": ["zoom.meetings.list"]
  }
}
```

The owner launcher minimizes the normal voice runtime to its required
non-secret pins (setup-only registration fields remain outside the child).
It loads a distinct protected key and excludes Zoom offline. Use the
dedicated Windows setup launcher first in no-network PlanOnly mode:

```powershell
.\ops\vance-zoom-setup.ps1 -Config <ignored-local-config> -Account <owner-id> -PublicClientId <existing-public-id> -ExactSelfMeetings -PlanOnly
```

The plan reports the exact registered numeric path, ephemeral-port and
scope requirements without reading a key, starting a child/browser or
contacting a provider. Studio's Zoom Requirements guide points here and
does not expose an unproved production connect action.

For a separately authorized test, close Studio/worker, then run the same
command without `-PlanOnly` in a private interactive terminal. The
launcher requires an existing protected key and passes only that selected
key to its child. It claims the existing runtime lock before sign-in;
explicit `READ ONLY` consent is required before opening the external
browser. The temporary callback binds only the numeric loopback interface,
an OS-assigned fresh port, exact Host/path, unique state and S256 proof;
wrong host/path/state/duplicate fields or denial cannot produce a usable
grant. One successful code is consumed once and the listener is closed
before token exchange. No automatic retry or refresh.

First review confirms the exact authenticated Zoom user, account and
active Basic/License entitlement; the second separate digest-bound review
admits only that exact self target. It then makes one bounded
`/users/me/meetings?type=upcoming&page_size=1` proof with identity checks
before/after, discards all raw fields including join URL, agenda and PMI,
and saves only the independently encrypted access grant and scope/identity
pins with the protected central CAS. Empty but valid page is acceptable;
foreign host, changed account/entitlement, scope or owner/admission epoch
fails closed. Central owner context/admission/revision advance exactly
once; an unexpected postcondition fences only the newly published exact
revision. No blind retry.

Existing revisions, even revoked/expired, require explicit
`-ReplaceExisting` to re-authorize. Local Studio removal independently
revokes the local grant and associated context. Zoom documents provider
public-client revocation using its own token-revoke endpoint, but this
connector does not automatically invoke it or claim provider-side
revocation; remove the actual app authorization separately through Zoom
and independently verify that outcome. No real provider consent,
eligibility or revocation was performed here.

## Verification

From repo root using the existing Python environment, set
`PYTHONPATH=prototype;prototype/tests;ops` and run:

```powershell
.venv\Scripts\python.exe -m unittest test_pilot_zoom_workflow test_zoom_owner_profile test_read_provider_registry_contract test_pilot_connection_directory -v
.venv\Scripts\python.exe ops/test_voice_studio_zoom.py --chrome <existing Chromium> --output <new isolated output>
```

Synthetic loopback GETs and real owner Studio fixtures check exact scope,
user/account/host and entitlement mismatch, forbidden raw response shapes,
one bounded first page, no prior/revoked dispatch, omitted invalid scheduled
rows, title-only projection, independent key filtering, no credential/model/
SQL leakage, and independent revocation. The actual disposable Chromium
fixture checks the Requirements guide, masked self chooser, review, three
GETs, desktop and mobile literal metadata, one omitted-row count, no
browser storage/raw credential leakage and closure. All external Zoom access
remains unverified; no live call or spend. The recorded combined workflow,
minimizer, registry and directory suite passed 15/15 (10.31s), including
an explicit verified empty-page case, and the PowerShell owner launcher
parsed without syntax errors.

### Guided setup verification

```powershell
.venv\Scripts\python.exe -m unittest test_pilot_zoom_setup test_vance_zoom_setup_launcher -v
.venv\Scripts\python.exe ops/test_voice_studio_zoom_setup.py --chrome <existing Chromium> --output <new isolated output>
```

Nine disposable PKCE/loopback tests passed, covering exact ephemeral
numeric callback and closure before token exchange, wrong state/path/Host,
duplicate fields, denial, wrong scope/origin/expiry/user/account/target,
entitlement drift, separate exact reviews, owner/revocation epoch fence,
protected publication and local revoke. The real interactive CLI fixture
also exercises the ignored config, actual isolated runtime lock, protected
grant manager and two terminal confirmations (no live transport). An initial
CLI fixture transport-patching error was corrected before this passing run.
Five Windows copied-launcher
tests passed (6.0s) with synthetic DPAPI key protection, isolated child
arguments/environment, no-network plan and conflicting keys/invalid
redirect/cached-port refusals. Actual isolated Chromium synthetic consent
passed: one synthetic exchange, four fixed GETs, exact account/self
review, protected publication, local revocation, no proof data persistence,
callback closure before exchange and verified browser shutdown. No live
registration, account calls or money spent.

The final combined setup/launcher/read/minimizer/registry/directory suite
passed **29/29** (30.96s).
