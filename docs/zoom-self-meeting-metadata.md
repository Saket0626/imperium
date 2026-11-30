# Zoom — independently reviewed self-hosted meeting metadata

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
  scope and regional API origin, and one-hour access tokens. This fixture
  does not register an app, run OAuth or determine account eligibility.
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

**Evidence level: local synthetic-provider workflow and actual disposable
owner-local browser, not a connected Zoom account.** No actual provider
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
  the exact account/limit independently; limit must be 1–10. Neither the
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

## Explicit setup dependency

Studio shows a **Requirements** guide rather than a live connected claim or
an unproved OAuth wizard. An independently admitted trusted host may use a
non-secret ignored local configuration of the following shape:

```json
{
  "zoom": {
    "enabled": true,
    "expected_subject": "<verified Zoom user ID>",
    "expected_account_id": "<verified Zoom account ID>",
    "account_context": "user-managed",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_ZOOM_ENCRYPTION_KEY",
    "operations": ["zoom.meetings.list"]
  }
}
```

The owner launcher preserves only those runtime fields, loads a distinct
protected key, rejects peer-equivalent key material and excludes this
profile in offline mode. `ZoomConnectionStore.publish` is an internal
trusted host boundary; it is not an OAuth authenticator or scope proof.
Live use requires an existing eligible user-managed General app and
independently established exact scope/consent provenance (including scope
and API origin from the documented token response), approved self/account
and entitlement, protected short-lived access grant and verified
provider-specific authorization/revocation. No app registration or actual
account setup is performed here. Never paste a real token or client secret
into chat, source, browser form or config.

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
