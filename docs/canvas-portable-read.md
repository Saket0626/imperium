# Portable Canvas read connector — fixture evidence

The adapter is wired into the optional shared Pilot and authenticated Studio, not a real school account. It uses the existing desktop Canvas identity, bounded JSON, timestamp, institution-origin and verified TLS primitives without importing the Windows-incompatible desktop broker. A separate encrypted grant store implements protected local lifecycle. No real OAuth exchange, token refresh, submission, email, Canvas mutation or live school consent is implemented.

## Integrated workflow (November 25)

An actual signed fixture SMS thread selected exactly one Canvas operation in
the existing ChatReasoner schema, created an exact durable review, verified
a distinct signed approval, performed the corresponding disposable HTTP GET,
and returned an evidence-based receipt through the fixture carrier. Actual
authenticated local Studio/Chrome independently selected and reviewed
`canvas.assignments.list` for exact course 42, made **two** approved GETs
(verified enrollment then assignment list), rendered the fixture Lab report
and its reported due date, exposed read-only detail, and retired result data and
visible details on revocation. No pending/duplicate/off-context read, replay,
real school connection or SMS from Studio. Actual local owner startup can
use an independently saved Canvas grant without Google; no credential or
consent is created by starting Studio. Google-only behavior is unchanged.

The optional config uses a separate explicit profile:

```json
{"canvas":{"enabled":true,"operations":["canvas.courses.list","canvas.assignments.list"],"encryption_key_env":"VANCE_CANVAS_ENCRYPTION_KEY"}}
```

The key must already be protected and provided locally, with an existing
host-managed, consented, identity-verified grant in the exact account state.
This snippet is not a login or authorization and does not establish a live
connection. Before any live school read, implement and verify the supported
provider consent/principal-binding flow; never save a token in Git or chat.
The full worker profile currently rejects Canvas + native RBM because native
egress revocation is not yet integrated. Owner-local Studio starts no carrier
worker, and the launcher forwards only the configured provider key(s) to the
voice child, not the model or renderer.

Eight shared workflow tests covered valid/invalid signatures, exact approval,
wrong/ambiguous course, scoped read, pending/late revoke, expiry, reconnect,
unlinked/private task and preserved independent Google outcome. Three local
Studio tests covered exact read, rejoined detail, wrong course/revoke and
authenticated WebSocket/receipt. Real browser proof command:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_canvas_workflow test_pilot_canvas_studio
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_canvas.py --out .vance/studio-canvas-workflow-proof
```

This is fixture-verified app support, not a third live owner connection.

## Provider contract (documentation checked 2026-11-25)

Instructure documents the current user's course collection and a specific course's assignment collection as paginated GET endpoints. Requests authenticate with an Authorization bearer header over HTTPS. Pagination URLs come from the `Link` header; this connector accepts only an exact same-origin, same-resource, unchanged-filter next cursor in a conservative supported subset, and refuses malformed or unsupported links rather than claiming completeness.

- [Course API](https://developerdocs.instructure.com/services/canvas/resources/courses#method.courses.index)
- [Assignment API](https://developerdocs.instructure.com/services/canvas/resources/assignments#method.assignments_api.index)
- [Pagination](https://developerdocs.instructure.com/services/canvas/basics/file.pagination)
- [Canvas authentication](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth)
- [Developer key scopes](https://developerdocs.instructure.com/services/canvas/oauth2/file.developer_keys)

| Capability | Arguments | Required provider scopes |
| --- | --- | --- |
| `canvas.courses.list` | `{}` | `url:GET\|/api/v1/courses` |
| `canvas.assignments.list` | Exact canonical `course_id` string (positive signed 64-bit) | Course scope and `url:GET\|/api/v1/courses/:course_id/assignments` |

The assignment operation first confirms the requested ID in a fresh student-course collection. It does not assume that a course ID proposed by a model or stored in a conversation remains admitted. Both collections request ten records per page and stop at four pages, returning explicit partial coverage when more results are available. Large, inconsistent, duplicate or malformed payloads refuse the result. Reported due dates preserve missing, null and literal timestamp/offset distinctions; do not infer submission, grades, attendance or a student's final applicable deadline. Descriptions, rosters, submissions, SIS IDs and course URLs are not returned.

## Integration seam and limitations

`CanvasConnector(account_id, origin, canvas_user_id, load_grant)` takes the institution and verified principal from trusted host configuration, not model input. `load_grant(account_id)` must consult protected account state on every call and return `CanvasGrant` or `None` following disconnection. Grant replacement, revocation or identity change must advance the authoritative grant revision; a securely saved and identity-verified provider grant is required at actual integration. The connector rechecks the operation's authorization and identity/revision/epoch before and after each GET and before returning the evidence. It has no token or response cache. An already-dispatched read cannot be recalled, but a changed grant prevents its evidence being published by this adapter.

`execute(operation, args, operation_id, authorized)` returns the existing `Evidence` contract with provider `canvas`, operation, verified observation timestamp and an exact course ID for assignment lists. Data includes institution, VANCE account, Canvas principal, grant revision and account epoch, projected items, bounded collection coverage, page observation times/counts and SHA-256 digests of the original provider-shaped payload. These are observations, not proof of real-world enrollment after retrieval or independent deadline validation. Shared routing, receipt rendering and local revocation/deletion have fixture evidence above; live OAuth consent, identity binding and actual institution access remain open. The per-request socket timeout and operation deadline are not a hard real-time cancellation guarantee for a slow remote server.

## Protected grant lifecycle (local fixture)

`CanvasConnectionStore(directory, key, current_epoch=..., on_change=...)` stores only encrypted credential metadata in `canvas.sqlite`, using an externally provided Fernet key. Integer revision and owner epoch, account ID and lifecycle state are local metadata; institution, principal, scopes, token and expiry are inside the authenticated ciphertext. The ciphertext is bound to its exact account/revision/epoch and rejects row substitution. No provider response, private course content or model-produced authority belongs in this database.

- `publish` takes a host-verified grant, exact expected revision and exact owner epoch. A compare-and-stage transaction prevents stale or simultaneous replacement. Scope input is limited to the two read endpoints; course access is a prerequisite.
- `revoke` advances the revision and immediately destroys the active encrypted payload in the staged row even if shared cleanup is unavailable. It leaves a tombstone and prevents stale publication. Secure deletion is requested in SQLite; this is not a promise that old backups or filesystem copies disappear.
- `on_change(account_id, expected_epoch, revision, event)` is a trusted, atomic, idempotent shared-store callback. It must fence previous Canvas-derived data/actions and return the resulting account epoch, or `None` if stale/unavailable. The callback runs outside the local credential transaction to avoid cross-database lock ordering. Pending connections are never loadable; `recover` retries the exact staged event after a crash without authorizing a new grant. A newer revocation may supersede a pending connection. If unrelated account epoch changes prevent publication, current grants remain unavailable, and the host must explicitly reconcile/revoke the current revision.
- `load(account_id)` rereads authoritative epoch and active encrypted grant; a missing, disabled, stale, expired, pending or revoked connection is unavailable. `status` returns only sanitized metadata. Runtime and presentation layers must also fence old cached receipts while a change is pending, including if the cleanup callback failed or is still running.

This is a local storage/publication contract, not a real Canvas consent or identity-verification flow, and token replacement is not an OAuth refresh or encryption-key migration. Grant publication is host management only. Current credentials are never displayed to the user or saved in the normal assistant record.

## Reproduce

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest -q test_pilot_canvas_provider test_pilot_canvas_connection
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/canvas_provider.py prototype/tests/test_pilot_canvas_provider.py
.\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/canvas_provider.py
```

Twenty test methods (multiple fixture cases) passed on Windows. Ten HTTP tests call the actual production request code against a disposable loopback server by substituting only the HTTPS socket constructor, verify every method/path and bearer header, and exercise pagination, partial coverage, exact course/account/institution/principal selection, revocation before or during requests, grant replacement, wrong-course rows, unauthorized scope, expired credentials, malformed or excessive payloads, redirect refusal and safe errors. Ten protected-grant tests exercise actual disposable encrypted SQLite, access/rotation/reconnection, races, torn callbacks and recovery, tombstones, wrong keys, cross-account ciphertext substitution and owner epoch changes, plus a connector boundary with simulated transport. The shared-store callback in this suite is a fixture, not adoption by the live account. No real TLS delivery or Canvas access, real credentials, carrier/owner worker activation, or spending.
