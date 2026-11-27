# Google Drive and Docs: portable read integration

November 26 follow-up: the earlier conservative Canvas/Workspace mutual exclusion
is removed via independently admitted protected grants. Legacy credentials with
an unverifiable old admission are retired; current grants may coexist. A revoke
still increments global task/context epoch, requiring a fresh conversation and
approval; it does not revoke the other provider's grant. See
[simultaneous real-browser fixture](studio-memory-and-admissions.md).

**Evidence level:** disposable HTTP fixtures; no live Workspace grant, owner
connection, consent, account change, provider request, write, or spending.
The optional adapter is implemented and registered only in the explicitly
configured shared runtime and Studio. The earlier isolated adapter evidence
below precedes the integrated fixture record. Gmail and Calendar's existing
OAuth scopes and credentials are unchanged.

## Current official contracts (checked 2026-11-25)

| Operation | Provider request | Scope in addition to identity |
| --- | --- | --- |
| `drive.search` | `GET https://www.googleapis.com/drive/v3/files` | `https://www.googleapis.com/auth/drive.metadata.readonly` |
| `drive.metadata.get` | `GET https://www.googleapis.com/drive/v3/files/{fileId}` | same metadata-read-only scope |
| `docs.read` | `GET https://docs.googleapis.com/v1/documents/{documentId}` | `https://www.googleapis.com/auth/documents.readonly` |

Source: [Drive schema and list endpoint](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/list),
[Drive metadata get](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/get),
[Drive scope classes](https://developers.google.com/workspace/drive/api/guides/api-specific-auth),
[Docs get](https://developers.google.com/workspace/docs/api/reference/rest/v1/documents/get),
[Docs scopes](https://developers.google.com/workspace/docs/api/auth).
Drive metadata read-only is classified as restricted, and Docs read-only
as sensitive. Future public deployment requires the applicable verification;
server storage or transmission of restricted-scope data also has assessment
requirements. These are future enablement dependencies, not permissions inferred
from an existing Google account or an app catalog.

The independently admitted grant uses `openid` and
`https://www.googleapis.com/auth/userinfo.email` for the identity check; Google
requires an OpenID authentication request to include either email or profile
with `openid`. Only the stable Google `sub` is compared and retained; no email
address or profile contents enter the receipt. The fixed UserInfo URL follows
the endpoint already used by the pilot. During future consent, the manager must
verify issuer, client ID, expiry, signature, state/nonce as appropriate, and
actual awarded scopes against Google's [OpenID Connect guidance](https://developers.google.com/identity/openid-connect/openid-connect).
No implicit incremental consent, token refresh, or Gmail token reuse occurs in
this adapter.

## Operation semantics

- `drive.search`: `{"name_prefix": "Quarterly", "max_results": 20}`.
  A literal title prefix, not arbitrary Drive query syntax or full-content
  search. The adapter escapes apostrophes and backslashes inside a fixed
  non-trashed user-corpus predicate. It requests metadata fields only; up to
  three pages of up to ten files, with exact bounded count and pagination
  coverage. Missing `incompleteSearch`, provider-incomplete search or an
  unconsumed page token means the result cannot claim completeness. A complete
  result is limited to that provider search and not a snapshot of all drives.
  [Search-term semantics](https://developers.google.com/workspace/drive/api/guides/ref-search-terms)
  · [Literal escaping](https://developers.google.com/workspace/drive/api/guides/search-files).
- `drive.metadata.get`: `{"file_id": "exact-owner-confirmed-id"}`.
  Validates exact returned ID and non-trashed status. Returns ID/name/MIME type,
  optional modified time and version. No file bytes, permissions, owners,
  thumbnail, document link or export; no shared-drive mode or redirect.
- `docs.read`: `{"document_id": "exact-owner-confirmed-id"}`.
  Projects the first tab's main-body paragraph and table-cell text only.
  `includeTabsContent=false`; this intentionally is **not** a complete-document
  retrieval. Headers, footers, comments, footnotes, images, embedded links,
  chips, layout and other tabs are omitted. Document text is returned as
  inert untrusted data; no link traversal or tool instructions. At most
  16,000 text characters, with observed and returned projection lengths and
  explicit truncation/omission counts. The provider's suggestions view and
  possible inline changes are recorded without assuming final accepted text.
  A missing optional revision ID is not invented. [Document resource](https://developers.google.com/workspace/docs/api/reference/rest/v1/documents)
  · [Tab behavior](https://developers.google.com/workspace/docs/api/how-tos/tabs).

## Adapter interface

`imperium.pilot.google_workspace_provider` exposes `CAPABILITIES`,
`WorkspaceGrant`, `GoogleWorkspaceConnector`, and pure
`render_workspace_receipt(operation,args,evidence,profile=...)`.

The protected host, not the model, supplies an already admitted
`WorkspaceGrant(namespace='google-workspace-read', account_id, subject,
revision, account_epoch, scopes, access_token, expires_at)` with an explicit
current grant loader. A connector is bound to the exact expected account,
subject, connection revision and epoch. `execute(operation,args,operation_id,
authorized)` rechecks the scoped grant and the host authority before and after
each GET, performs a provider subject check before the data read and again
before returning evidence, refuses changes to the exact grant during a read,
and returns standard `Evidence(provider='google-workspace', ...)`. Evidence
includes its retrieval time, response hash(es), current account and grant
revision/epoch, and bounded coverage. The host must still bind the receipt to
the immutable approved action and recheck the current grant and privacy context
before durable publication. The adapter neither stores a grant nor grants or
executes actions on behalf of the model.

Only HTTPS official endpoints are used by production transport, no redirects,
no proxy/environment auth, no ambient cookies, no automatic retries; a 45-second
operation budget, finite per-request timeouts and 262,144-byte response cap
bound work. These are cooperative I/O limits, not hard real-time guarantees.
HTTP errors and provider response content never become public exception text.
The optional fixed receipt renderer says what was actually retrieved, identifies
partial results and does not repeat arbitrary document text in spoken/SMS
confirmations; complete bounded text belongs in an explicitly authorized
activity view. Erasure and revocation in that view remain a host integration
gate before any owner deployment.

## Verification

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -v test_pilot_google_workspace_provider
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/google_workspace_provider.py prototype/tests/test_pilot_google_workspace_provider.py
.\.venv\Scripts\ruff.exe format --check prototype/imperium/pilot/google_workspace_provider.py prototype/tests/test_pilot_google_workspace_provider.py
```

Nine tests pass with production Requests transport mapped explicitly to a
disposable loopback HTTP server. They verify exact escaped search query and
page-token handling, coverage limits, exact metadata/document identity, text
projection and omissions, receipt wording, wrong provider subject before/after
reads, wrong or merged grant/namespace, expired or rotated credential, revoked
permission during a response, late revoke during final identity verification,
malformed/duplicate JSON, response limits, network status handling and redirect
rejection. No Google API, OAuth endpoint, owner credential or external provider
was contacted by this fixture suite. Live consent with a separate protected
Workspace grant; catalog, durable journal and cache retirement; and actual
owner-side receipt acceptance remain separate from this evidence.

## Reusable protected read-grant lifecycle

`external_read_connection.ExternalReadGrantStore` is the provider-neutral,
host-only publication boundary for later opt-in read adapters. The constructor
requires a fixed namespace, an independently supplied protected key and directory,
a provider credential validator and typed grant materializer, and two trusted
shared-journal callbacks. The Workspace specialization is
`google_workspace_connection.WorkspaceConnectionStore`.

```python
manager = WorkspaceConnectionStore(
    private_workspace_directory, independently_supplied_key,
    current_epoch=owner_epoch, on_change=apply_external_read_change,
)
# Only after an independently verified owner consent, from trusted host code:
# manager.publish(account_id, expected_revision=..., expected_epoch=...,
#                 subject=..., scopes=..., access_token=..., expires_at=...)
# grant = manager.load(account_id)
```

The callback contract is
`apply_external_read_change(namespace, account_id, expected_epoch, revision, event)`.
It must advance the authoritative owner epoch, fence old queued/running actions,
remove the retired provider's content and any derived context, reject stale
namespace/revision events, and be idempotent for recovery. It returns the
resulting epoch or `None` on refusal. The credential stage is committed first,
so neither a pending connection nor a pending revoke can load a credential.
Recovery replays only the saved pending revision; a superseding revoke removes
the credential payload even if decryption is unavailable. Connect and revoke
use compare-and-swap on the exact local revision and owner epoch. The typed
grant includes that revision and resulting epoch for subsequent adapter checks.

The encrypted envelope binds namespace, account, revision, epoch and closed
provider-specific credentials. Namespaces have separate database filenames;
Workspace has no fallback to Gmail/Calendar's credentials or configuration.
The future host must supply a separate key through its protected configuration.
Status contains only namespace, connection state, epoch/revision, granted scopes
and expiry; credentials and the Google subject are excluded. An expired grant
or changed owner epoch cannot load, even before local retirement completes.
Local tombstoning does not revoke an external OAuth token, delete unrelated
backups or grant VANCE execution permission. Those are separate host/provider
operations. Existing Canvas storage remains unchanged; any future migration
needs its own compatibility and recovery tests.

The provider-neutral suite (`test_pilot_external_read_connection`) passed nine
scenarios: protected round trip, original Google store byte-for-byte unchanged,
strict independent scope validation, pending publication and revoke recovery,
crash after the shared fence, competing publishers and superseding revoke,
wrong key or row/revision tampering, expiry and epoch change, another provider's
validated namespace including cross-namespace ciphertext rejection, and a
managed-grant Workspace GET followed by in-flight revocation over the existing
loopback fixture. This does not yet install the shared-journal callback in the
live runtime.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -v test_pilot_google_workspace_provider test_pilot_external_read_connection
```
## Integrated shared workflow — November 25

The opt-in Workspace adapter and protected independent grant are now wired
through the same scoped catalog, signed owner review, durable executor,
natural receipt and authenticated local Studio. Three read-only contracts
are implemented: literal Drive file-name prefix search, exact Drive file
metadata, and exact Google Docs first-tab main-body text. The host rejects
unknown or ambiguous IDs, unconfirmed literal query/limit, missing scopes,
stale revision, private or off-context requests and changed connection.
No action authority comes from document content or model prose.

Nine shared signed-SMS fixture tests covered actual HMAC intake, bounded
ChatReasoner action schema, exact separate approval, actual disposable
HTTP GETs with pre/post OIDC subject verification, natural receipts,
scope/identity/expiry, wrong IDs, queued/in-flight/pending revoke and
reconnect without replay. Old Gmail/Calendar token database and unrelated
verified outcome remained intact. Two local Studio tests plus **real
Chromium** explicitly approved an exact document ID; three GETs (identity,
document, identity) produced the receipt and inspectable inert literal
text, with no body injected into the assistant prompt or executed as
instructions. Revocation removed stored result and visible detail. No
real account, Gmail request, outbound message or mutation.

Optional configuration (the key and grant must already have been
independently provided through a future supported consent/setup flow):

```json
{"google_workspace":{"enabled":true,"operations":["drive.search","drive.metadata.get","docs.read"],"encryption_key_env":"VANCE_WORKSPACE_ENCRYPTION_KEY"}}
```

Only the explicit provider namespace/operation scopes are admitted; the
existing Gmail/Calendar grant cannot substitute. Studio forwards the
separate key only to the authorized voice child; offline owner mode
forwards none. The full worker still rejects this profile alongside
native RBM until egress fencing extends to that transport.

**Transitional admission limitation:** Canvas and Workspace currently bind
their grants to the global owner epoch. Connecting/revoking either retires
an older external-provider grant conservatively; it does not silently
rebind a credential. Google remains independently connected where its
actual authorization is valid. Tests prove no cascade that invalidates
the newly connected provider and no old-task replay, not simultaneous
Canvas+Workspace. Next migration: separate per-provider admission epoch
from global task/context epoch; owner identity/route revocation must still
fence all providers and preserve exact revision and task provenance.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_google_workspace_provider test_pilot_external_read_connection test_pilot_workspace_workflow test_pilot_workspace_studio
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_workspace.py --out .vance/studio-workspace-browser-proof
```

These are fixture-verified Drive/Docs operations, not live connections.
