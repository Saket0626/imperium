# GitHub bounded read connector

## Integrated shared executor and browser follow-up (November 26)

The adapter is now registered in the same closed per-provider admission
registry, catalog selector, signed intake, exact local/SMS review, receipt
renderer and privacy cleanup as the prior read providers. Actual Chrome
shows simultaneous saved GitHub, Canvas and Workspace fixture authorizations.
Unadmitted `other/repo` is refused without a model or HTTP; reviewed issue
`example/widget` #42 executes five disposable GETs (identity, repo, exact
issue, repo, identity). Natural receipt names the verified issue/state;
literal title/body are displayed as inert, readable source text in activity,
structured proof separate. No returned body in model history. Revoke purges
GitHub result and ends old session; Canvas/Workspace admissions unchanged;
new local session and exact fresh Canvas review verify one additional
peer GET. No Google/Gmail, carrier, live provider, code or write. Evidence
`.vance/studio-github-browser-final/report.json`; reproduce
`ops/test_voice_studio_github.py --output .vance/NEW-github-browser` using
the existing local activity environment and fixture paths.

The integrated test suite passed 133 tests plus targeted new namespace
migration, exact repo/PR/expiry, protected-key launch configuration and
source-claim guards. The saved protected grant and mirror must agree; route
changes, STOP, revoke and stale results fail closed. Use direct owner consent
and real exact repository allowlist only if authorized and free access is
verified; no live GitHub credential or provider consent was requested.

**Earlier adapter-only verification level:** independent provider and protected grant implementation
with automated tests against real disposable loopback HTTP and SQLite. No
live GitHub account or repository access has been requested or obtained. The
fixture token and IDs are invented and confer no provider access. Host
integration and an explicitly authorized owner setup are separate gates.

## Closed operation contract

| Operation | Exact model arguments | Provider endpoint | Result scope |
| --- | --- | --- | --- |
| `github.repository.get` | `repository`: `OWNER/NAME` | `GET /repos/OWNER/NAME` | ID, private/archived flags, default branch, bounded description |
| `github.issue.get` | `repository`, `number` | `GET /repos/OWNER/NAME/issues/NUMBER` | Exact issue ID, number, state, title, bounded raw Markdown text, update time |
| `github.pull.get` | `repository`, `number` | `GET /repos/OWNER/NAME/pulls/NUMBER` | Exact PR ID, number, state, draft/merged flags, base ref, title, bounded raw Markdown text, update time |

GitHub.com REST API version `2026-03-10` is pinned. All outbound operations
are GET with an admitted authorization header and JSON response. The adapter
uses no search, list, repository discovery, code/file/diff/patch access,
comments, reviews, commits, attachments, linked resources, downloads,
redirects, writes, or unauthenticated public fallback. The tool arguments
cannot specify a URL, authentication, query, arbitrary origin, repository
identifier other than the exact selected name, or extra fields.

## Provider permission and identity evidence

Current official GitHub documentation checked on November 26, 2026:

- [API versions](https://docs.github.com/en/rest/about-the-rest-api/api-versions):
  `2026-03-10` is supported; the explicit version header is the stable boundary.
- [Authenticated user](https://docs.github.com/en/rest/users/users?apiVersion=2026-03-10#get-the-authenticated-user):
  the endpoint supports fine-grained PATs without an extra permission. Its
  stable numeric user ID—not the mutable login—is the admitted subject.
- [Get repository](https://docs.github.com/en/rest/repos/repos?apiVersion=2026-03-10#get-a-repository):
  repository metadata read permission is the scope for this endpoint.
- [Get issue](https://docs.github.com/en/rest/issues/issues?apiVersion=2026-03-10#get-an-issue):
  issue read permission. GitHub also represents pull requests in the issues
  API; an issue adapter result with any pull-request marker is rejected.
- [Get pull request](https://docs.github.com/en/rest/pulls/pulls?apiVersion=2026-03-10#get-a-pull-request):
  pull request read permission is used here, not the broader Contents
  alternative offered by the API. Diff/patch media types are excluded.
- [Fine-grained tokens](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)
  and [token formats](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/about-authentication-to-github#githubs-token-formats):
  a proper setup selects individual repositories and read permissions. This
  slice admits only an expiring fine-grained PAT type, rejecting classic PAT,
  OAuth, App installation and other token types. The prefix is a type check,
  not proof of the token's actual permissions.

Important distinction: GitHub documents public repository/issue/PR reads as
possible without the corresponding fine-grained permission. A successful
public GET does **not** attest token scope or authorization to connect it to
VANCE. This host-only manager takes a separately verified setup attestation;
it does not acquire, introspect, refresh, expand or remotely revoke tokens.
The future setup path must verify the actual selected repository IDs,
identity, permissions and finite expiry before calling `publish`. No live
consent or credential creation is implied by these modules or fixtures.

## Admission, read and presentation

`GitHubConnectionStore` specializes `ExternalReadGrantStore`, uses the
independent namespace `github-read`, and stores a protected payload in a
namespace-specific encrypted SQLite database. The canonical credential
shape is `subject` (positive numeric user ID string), `scopes` (attested
VANCE labels `metadata:read`, optionally `issues:read` and
`pull_requests:read`), `repositories` (1–20 exact `{full_name, id}` pairs),
`access_token` and finite `expires_at`. The labels describe fine-grained
repository permissions, not OAuth scopes. Classically broad permissions,
arbitrary origins, wildcard names, duplicate names or IDs, and non-expiring
credentials are outside this contract. These host credentials must never
appear in model arguments, ordinary connection status or Git.

For host integration, use `Store.read_admission_epoch('github-read', account)`
as the current epoch callback and the shared namespace-specific journal
connection-change callback. The admission epoch in `GitHubGrant.account_epoch`
is not the shared task epoch. `GitHubReadConnector(account_id, subject,
revision, account_epoch, load_grant)` must be constructed from the exact
current grant, and the existing shared action/review executor supplies its
live authorization check. The host needs to select the named repository and
issue/PR number from the owner's literal request and bind exact approval,
provider revision, admission epoch, task epoch and result identity. In
particular, no guessed repository or issue from earlier external content
may grant authority. The adapter rejects a repository outside the admitted
allowlist before any provider call, even if that repository is public.

Every operation checks current local permission and protected grant before
and after each request. `/user` verifies the numeric identity both before and
after the bounded read. Repository metadata must match the admitted stable
numeric ID and canonical case-insensitive full name. An issue or PR adds a
second metadata check after the item, validates the exact number and
canonical API URL, and for a PR, the base repository's ID and name. Renames,
transfers, deleted/recreated names, wrong identities, stale grants, redirects,
malformed responses, or a revoked local permission cannot yield evidence.
These checks bracket a read; they are not an atomic cross-resource snapshot
of GitHub.

The response is bounded to 512 KiB and a 45-second requested read
budget checked at request/chunk boundaries; per-call connect/read timeouts
are also capped. This is not an atomic provider snapshot or a guarantee
against an indefinitely slow transport before the next chunk. No internal retry.
Rate, authentication, access, not-found-or-inaccessible and malformed
responses have safe categories. Each successful evidence result carries a
retrieval timestamp, the selected repo/number, provider response hash and
optional sanitized GitHub request ID. It binds `github_subject`,
`connection_revision`, `admission_epoch` (and legacy admission alias
`account_epoch`), `grant_namespace`, account and `untrusted_content=True`.

The repository description is a 2,048-character projection; issue/PR body
text is capped at 16,000 characters. Presence, original character count and
truncation are explicit. The adapter excludes fields outside that closed
projection, including foreign PR head repository data, arbitrary URLs and
profile details. Raw title/body/description must be presented as literal
text in the explicitly reviewed activity view; do not render HTML, follow
embedded links or feed these fields into the reasoner or permissions. The
`render_github_receipt` helper speaks only deterministic exact repository,
number, state and coverage facts, not source instructions or body content.
The host must still enforce current-grant/approval/privacy fences before
publishing or restoring the receipt.

## Reproduction and current evidence

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_github_provider test_pilot_github_connection test_pilot_external_read_connection test_pilot_google_workspace_provider test_pilot_canvas_provider
./.venv/Scripts/python.exe -m ruff check prototype/imperium/pilot/github_provider.py prototype/imperium/pilot/github_connection.py prototype/tests/test_pilot_github_provider.py prototype/tests/test_pilot_github_connection.py
./.venv/Scripts/python.exe -m mypy prototype/imperium/pilot/github_provider.py prototype/imperium/pilot/github_connection.py
```

The combined run passed **43 tests** (4.315 seconds), including ten new
provider checks and five protected-manager checks. The real disposable HTTP
fixture observed exactly three requests for repository metadata and five
for either issue or PR (both identity checks and repository bracketing).
Every fixture request was GET, had the pinned version and synthetic bearer
header, followed no redirect, and reached only the loopback socket. Revoke
the actual protected grant from inside the fixture handler after the item
response: the adapter refuses to publish, and the only three requests were
identity, exact repository and exact item. Unadmitted/malformed arguments,
wrong/expired permissions and changed local grant fail before HTTP; wrong
identity, item number, repository ID/URL/base and changed post-check
repository reject the result. HTTP denial/rate limit/redirect/content
errors, duplicate keys and excessive response size are also covered. The
multilingual title/empty body fixture confirms the exact Unicode title is
retained but not announced, absent body is clearly reported, and an
unexpected request-ID header is omitted.
Protected-manager publication survives a simulated lifecycle callback
failure, encrypts repository/token values, rejects invalid permission and
repository shapes, and locally erases payload on revoke. Ruff/format,
targeted mypy and related provider regressions passed. No live API call,
real user token, account data, paid access or remote mutation occurred.
