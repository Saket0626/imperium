# Figma — independently admitted exact Design-file metadata

## Current evidence and access requirements

Official sources checked November 29, 2026:

- [File endpoint reference](https://developers.figma.com/docs/rest-api/file-endpoints/) documents `GET /v1/files/:key/meta` and the granular `file_metadata:read` OAuth scope.
- [User endpoint reference](https://developers.figma.com/docs/rest-api/users-endpoints/) documents `GET /v1/me` and `current_user:read`. The published [OpenAPI contract (beta)](https://github.com/figma/rest-api-spec/blob/main/openapi/openapi.yaml) distinguishes file metadata from full content, image and node APIs. Provider user IDs are opaque numeric-looking **strings**, which must not be coerced into JSON/JavaScript numbers.
- [OAuth app documentation](https://developers.figma.com/docs/rest-api/oauth-apps/) requires an independently registered app associated with a team or organization, configured scopes and a registered callback. Draft apps are limited to creator/plan-admin testing; private apps are restricted to the associated team/organization; public distribution requires Figma review. Token exchange requires the protected client secret and documented callback binding; authorization codes expire after 30 seconds. The documented token response does not independently enumerate returned scopes; live setup must bind the exact configured grant request/consent and returned user identity, not infer grant scope from successful GETs.
- [Rate limit reference](https://developers.figma.com/docs/rest-api/rate-limits/) states that quotas depend on resource plan, seat and endpoint tier. The endpoint pages and current rate-limit table classify metadata and user reads as Tier 3 (one example in the rate-limit prose still calls metadata Tier 2). The table reports up to 10 requests/minute for View/Collab seats, across Starter, Professional, Organization and Enterprise, with actual limits potentially lower. Higher-seat quotas vary; none is assumed or purchased. The adapter uses only three GETs per reviewed read, and returns a sanitized failure for throttling without automatic retry or upgrade.
- [Figma Developer Terms](https://www.figma.com/legal/developer-terms/) (May 5, 2026) are separately applicable to real integrations. The terms provide a limited development license, permit future fee/limit changes, and require additional consent, clear privacy disclosures and safeguards for public integrations processing user data. Account eligibility, the actual approved app's scopes, appropriate consent and policy review remain live prerequisites. No imported data is used for model learning or training in this connector.

**Evidence level: local fixture verified, not a connected Figma account.**
No asset was opened, exported, rendered or copied; no app registration,
provider token exchange, actual account read, paid service or plan upgrade
was made. Current free-seat eligibility for a particular owner/account
has not been independently checked. No real credentials or links were
obtained or transmitted.

## Read contract

- Independent namespace `figma-read`, operation `figma.file.get`.
  Only exact OAuth scope set `current_user:read` + `file_metadata:read`.
  Neither broad legacy `files:read`/`file_read`, content scopes, PAT,
  plan access token nor write scope is acceptable.
- The protected host grant separately pins VANCE account, verified Figma
  user ID string, one to twenty exact Design file keys, revision, admission
  epoch and finite local lease (at most 24 hours remaining, not an assertion
  about Figma token lifetime). No refresh.
- Only explicit literal `Read Figma metadata for file key "EXACT_KEY"`
  prepares a local owner Studio review. Its saved-target chooser knows only
  independently admitted exact keys; it never inventories Figma. Approve
  the separate exact-digest review before any request.
- Three fixed requests, all GET with Bearer: authenticated `/v1/me`,
  `/v1/files/{exact reviewed key}/meta`, then fresh `/v1/me` again. No
  requests to `/files/{key}` content, images, nodes, links, project/folder
  listings, branches, comments, exports, writes or arbitrary URLs.
- The metadata response lacks a dedicated file-key field. Require the
  provider-returned canonical `https://www.figma.com/design/{key}/...`
  or legacy `/file/{key}/...` URL to match the exact reviewed key in
  memory. The URL is never followed, displayed or retained. The published
  OpenAPI schema marks role and URL optional; if missing, unknown or not
  exact, this narrow adapter declines verification. Restrict to
  `editorType=figma` (Design), accepted documented roles owner/editor/viewer,
  and valid UTC modification time. Reject a returned unexpected content
  field, wrong key/role/editor or account drift. Exact-key access and the
  provider role do not prove ownership, privacy or authority to write.
- Only literal temporary title preview (bounded to 240 characters), last
  modification timestamp, Design editor type and reported access role
  appear in Studio's one-use panel. A title is untrusted text, never a
  command, link or rendered markup. Folder name, creator/last editor
  identity, photo, email, thumbnail, URL, version and other raw metadata
  never enter the panel, ordinary thread, model, browser storage or
  durable provider results. Raw provider response/proof hashes are used
  transiently for verification and discarded.
- Owner-authored exact key command/action pin is retained for review, but
  masked from reasoning. Generic durable receipt only reports verified
  operation and retrieval time; no provider metadata retention or
  authority inference. No offline, private company or SMS read.
- Local removal cancels and fences pending work, retires a transient result
  and clears the saved protected grant independently of Google or other
  integrations. This does not assert provider-side revocation; that requires
  its own actual owner/provider evidence.

## Explicit setup gate

Studio exposes a **Requirements** guide, not a live connect button or an
unproved OAuth wizard. A future trusted operator can configure the
independent ignored profile:

```json
{
  "figma": {
    "enabled": true,
    "expected_subject": "<verified Figma user ID string>",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_FIGMA_ENCRYPTION_KEY",
    "operations": ["figma.file.get"]
  }
}
```

The protected owner launcher recognizes this profile, preserves only its
non-secret subject pin when minimizing configuration for the voice child,
and rejects peer-equivalent encryption keys. The internal
`FigmaConnectionStore.publish` boundary accepts a reviewed grant only from
a trusted host. It is not a token authenticator or consent flow. Live
access requires an eligible existing Figma OAuth app, protected secret,
registered callback, explicit exact scopes and consent provenance,
verified user ID and file pins, provider-specific OAuth verification and
provider-side revocation. These are deliberately not performed here. No
token should be entered in a browser form, chat or raw config as a workaround.

The shared minimized child configuration also now retains Todoist's
expected subject alongside Figma's, fixing a previously missing parent
launch handoff; the fixture verifies separate keys and offline exclusion.

## Verification

From repo root using the existing environment, set
`PYTHONPATH=prototype;prototype/tests;ops` and run:

```powershell
.venv\Scripts\python.exe -m unittest test_pilot_figma_workflow test_figma_owner_profile test_read_provider_registry_contract test_pilot_connection_directory -v
.venv\Scripts\python.exe ops/test_voice_studio_figma.py --chrome <existing Chromium> --output <new isolated output path>
```

The focused tests verify exact owner review and independent grant removal,
malformed/wrong-target response, identity drift, broader/missing scope,
wrong editor/role, no content/traversal, no request before approval, no
request after predispatch revoke, one-use projection, no SQL/model leakage,
protected independent key filtering and preservation of peer grant. The
browser fixture is an actual disposable owner-local Chromium session with
synthetic Figma HTTP responses; it is not live Figma access.

Recorded result: 12/12 workflow, registry and directory tests passed (28.25s),
plus the independent minimized owner child-profile test. The actual Chromium
browser fixture passed the read-only Requirements guide, masked saved-target
chooser, no HTTP before approval, exact three GETs, desktop and 390px mobile
literal display, absence of source literals in durable SQL, one-use panel
retirement, and verified isolated browser closure. Zero model calls and zero
real provider calls; $0 spent.
