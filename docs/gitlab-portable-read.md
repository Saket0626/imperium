# GitLab.com independent transient project and issue metadata

## Feasibility and scope

Reviewed current official sources 2026-11-28. This is a private owner fixture, not a connected GitLab account:

- [GitLab pricing](https://about.gitlab.com/pricing/) and [GraphQL getting started](https://docs.gitlab.com/api/graphql/getting_started/) identify ordinary GraphQL on Free GitLab.com. [User-owned OAuth applications](https://docs.gitlab.com/integration/oauth_provider/) support separate user-created apps and explicit OAuth scopes, with authorization/token endpoints and PKCE documented in [OAuth API](https://docs.gitlab.com/api/oauth2/). Actual account, app registration, existing source permissions, policy and consent not verified. No GitLab Duo, AI credits, runners, storage expansion, marketplace billing, subscription upgrade or remote writes in this contract.
- The documented read_api scope supports read API access across all accessible groups/projects and other metadata (not a project-specific provider scope). This broad scope must be explicitly disclosed and confirmed before real consent. [GraphQL authorization](https://docs.gitlab.com/api/graphql/) says read_api suffices for queries and api is required for mutations. Require only read_api; no api, read_repository, write scopes, admin, impersonation, service account or PAT fallback. The VANCE exact local allowlist is narrower than the provider scope. Fixed GitLab.com endpoints only; no self-hosted URL, token in URL, clone/repository/file/package/security/runner reads or arbitrary query.
- [OAuth token info](https://docs.gitlab.com/api/oauth2/#retrieve-the-token-information) documents Authorization Bearer GET /oauth/token/info with resource_owner_id, scope, expires_in, application.uid, created_at and optional deprecated aliases. Validate current exact read_api, positive resource owner mapped to User GID, distinct registered app UID, finite remaining <=7200 and original expiry/created consistency; require same creation marker pre/post. Alias fields, if present, must exactly agree. Null/unknown expiry and other app/user/scope fail. No token values or app credentials in URLs, logs or receipts. Current OAuth defaults two hours; local protected grant also rejects longer. No refresh/reconnect.
- The [GraphQL query reference](https://docs.gitlab.com/api/graphql/reference/queries/#projects) documents projects(fullPaths, membership, minAccessLevel, active), with membership restricting to current member and active excluding archived/deletion-marked projects. Use one exact full path, membership:true, minAccessLevel:REPORTER, active:true, first:1. Require exactly one returned stable Project GID and case-exact admitted path, no next page; no ownership claim and no acceptance based solely on public visibility. [Objects](https://docs.gitlab.com/api/graphql/reference/objects/#currentuser) document currentUser.id, bot, human, state. Require exact active regular human and no bot, before issue read and after; do not request profile/email/permissions list. Reporter threshold is a deliberate narrower local admission, not broad authority.
- [Project issues fields](https://docs.gitlab.com/api/graphql/reference/objects/#project) and [Issue](https://docs.gitlab.com/api/graphql/reference/objects/#issue) document bounded connection, confidential filter, types, title, projectId, id, iid, state, dueDate, updatedAt, hidden, moved. [Enums](https://docs.gitlab.com/api/graphql/reference/enums/#issuetype) distinguish ordinary ISSUE from incident, task and other types. Query one bounded first page with confidential:false and types:[ISSUE], separately validate exact project membership of every item, ordinary nonconfidential, not hidden/moved. No descriptions/HTML, notes, links, attachments, participants, vulnerabilities, source code, comments, search, arbitrary filters, full counts, identity data, cursors or continuation. Fail closed on null required proof, unexpected fields, partial data/errors. Some security-related classification fields are nullable in schema: require explicit false for hidden/moved rather than infer benign from null. Actual production field behavior is a live gate.
- [GitLab API Terms](https://handbook.gitlab.com/handbook/legal/api-terms/) §1.3 requires secure tokens, rate-limit compliance, prohibits bulk/systematic scraping, security testing and competitive benchmarking, requires a separate integration EULA; §3 references personal data policy and §7 requires cessation on termination. Official API terms do not specify a general fixed metadata cache TTL in reviewed text; VANCE chooses **transient-only** for fetched metadata and audit-only host evidence, no background sync/aggregation/model history. Actual app agreement/EULA, privacy and data deletion/retention must be verified before live approval.

## Closed contract

Provider gitlab, namespace gitlab-read, app ID gitlab. GitLabGrant(account_id, subject User GID, client_id app UID, exact scopes ["read_api"], 1–20 protected ProjectBinding(full_path, project_id) pairs, finite access token and expiry, revision/admission epoch). Full path is exact case-preserving narrow ASCII namespace/subgroup/project path at most 256 characters, 2–6 segments, no URL/alias/traversal. Project GID is canonical gid://gitlab/Project/<positive integer>, limited to GraphQL Int range to verify Issue.projectId; user and issue GIDs canonical and bounded. No fetched names, issue IDs, inventory, refresh, other grants or arbitrary URL stored. Duplicate path, case-equivalent path or GID refused. Provider can rename/reuse paths; exact path+GID both must continue matching, never rebind.

- gitlab.project.get args {"project_path": literal}
- gitlab.issues.list args {"project_path": literal,"max_results":1..25} default 10
- Exact literal examples "Read GitLab project metadata for project path GROUP/SUBGROUP/PROJECT" and "Read GitLab issues from project path GROUP/PROJECT limit 5". No guessed path or arbitrary query/filter.
- GitLabReadConnector(account_id,subject,client_id,revision,account_epoch,load_grant,*,transient_output=True,session=None,clock,monotonic). Default transient gate fails before grant/network. /oauth/token/info GET and /api/graphql fixed read-query POST only, no auth token in URL; path as JSON variable, no interpolation. Recheck local grant/admission/permission throughout streamed response.
- Project read 4 exact calls: token info, exact membership+identity query, recheck same membership+identity/project, token info. Issue read 5 calls: token info, project membership/identity proof before any issue metadata request, same membership/identity query with one bounded nested page, recheck project/identity metadata, token info. Full project name and metadata compared pre/page/post, including clipped tail. No repeat issue page or cursor follow, no automatic retry/redirect, no untrusted scope. 256 KiB response bound and finite 45s operation. Membership and client proof does not authorize writes or imply ownership.
- Issue projection title preview 512 of at most 4096 characters, observed state opened/closed/locked, nullable exact date/time due value and updated timestamp. Exact projectId, issue GID/iid and type/classification validated but never displayed/durably stored. No inference of completeness or task success; coverage always bounded non-atomic first page, complete=false even without continuation. Metadata and provider hashes/counts/IDs transient-only; detached transient_display excludes identifiers, source hashes and authority; durable_audit_receipt exactly provider,operation,verified,retrieved_at,provider_metadata_persisted:false. receipt_matches pins current protected subject/client/project/path/revision/admission. No title/topic enters routine reply, model, memory or logs.

## Current status

The host registers this provider only through the strict transient local
review and generic audit lifecycle. The separate fixture-only OAuth admission
does not establish actual project membership, provider schema, scope and token
expiry, client registration, policy, $0 account eligibility or handset
delivery. No real provider request, registration/consent, credential access,
write, cloning or spending.


## Focused fixture evidence

14/14 tests passed (2.096s): 11 actual disposable loopback GET token-info and fixed GraphQL read POST/plan/receipt tests, 3 protected grant/CAS tests. Exact path/verb/body/variable/header assertions, no token in URL/query or arbitrary GraphQL/body, positive member project and active human before/after, exact app/user/scope/finite expiry and token aliases, no public-only/project path/GID rebind, unadmitted no calls, no confidential/incident/hidden/moved/other project issue, unknown body/comment/link or partial GraphQL data/error, duplicate/count bound/extra cursor, partial/empty no completeness, nullable due, changed clipped project label, post-read member loss/token change, mid-response revocation, 429/redirect no retry, strict serialized receipt/host task_epoch, no raw metadata/counts/ID in audit, detached display excludes source proof, protected independent grant/peer revoke and expiry. Ruff and mypy pass.

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_gitlab_provider test_pilot_gitlab_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/gitlab_provider.py prototype/imperium/pilot/gitlab_connection.py prototype/imperium/pilot/gitlab_plan.py prototype/tests/test_pilot_gitlab_provider.py prototype/tests/test_pilot_gitlab_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/gitlab_provider.py prototype/imperium/pilot/gitlab_connection.py prototype/imperium/pilot/gitlab_plan.py
## Desktop admission (fixture only)

The official [authorization-code PKCE documentation](https://docs.gitlab.com/api/oauth2/#authorization-code-with-proof-key-for-code-exchange-pkce) supports a public client without sending a client secret. The documented endpoints for GitLab.com are HTTPS /oauth/authorize and /oauth/token; the code exchange sends a form with exact client_id, code, grant_type=authorization_code, redirect_uri and code_verifier. The redirect must exactly match the original authorization request; GitLab documents HTTP for development, not production. Real registration of an exact private loopback redirect and public app with only read_api on this owner's existing account has not been attempted or verified. No arbitrary redirects, SAML root namespace selection, group/trusted/admin app, self-managed instance, browser token paste, PAT fallback, or scope widening.

The documented access-token response includes a refresh token, finite expiry, creation time and bearer type; the illustrated response omits scope. Fixture admission accepts only the synthetic response shape, with optional scope if exactly read_api. It immediately removes the refresh field and never stores or uses it (not a claim of memory zeroization), then independently requires exact scope, app UID, numeric user identity, active regular human and same creation marker via token info before and after each identity query. Expiry remains capped at 7200 seconds and the earlier of original exchange/creation clocks. There is no refresh or automatic reconnect.

- gitlab_setup.GitLabFixtureSetup requires fixture_only=True, explicit transient host and policy probes, synthetic sentinel public client UID, dedicated test encryption-key reference and a disposable synthetic journal with named temporary directory. It refuses actual Store instances, other state locations, peer client/key aliases, existing active worker, unknown token/secret config, wrong identity or implicit replacement. It owns a bounded loopback callback, one-use HMAC state bound to initial reviewed selection and owner/admission/revision, PKCE S256, exact Host/path/state checks; rejects duplicate/wrong callback and does not echo code/state. The authorization URL is deliberately .invalid, and the token exchange and both read-only proof endpoints are simulated by actual local disposable HTTP.
- Explicit initial review of broad read_api scope, operations and exact selected project path+GID pairs precedes simulated authorization. An independent account review precedes all project metadata. Final selection review shows bounded transient exact project metadata; the same positive active membership, Reporter-or-higher filter, exact GID/path, active human, token scope/app/creation, whole metadata (including any clipped tail) and grant fence are rechecked before CAS publication. No project discovery, issue page or repository/content query during setup. Only selected path/GID pins, finite access token, exact app/subject/scope and independent revision/admission persist encrypted; names and fetched metadata never enter stored state. Setup output is explicitly synthetic and not live verified.
- Both Python module main and ops/vance-gitlab-setup.ps1 are hard-gated before reading configuration, keys, credential or browser/network access. They report the live registration/redirect, membership and retention requirements; no runnable live setup is advertised. Real setup requires exact separate owner-created public app and loopback confirmation, independent protected key lifecycle, disclosed broad scope, existing Free eligibility (no upgrade), owner consent, accepted integration/API terms and EULA/privacy/retention, and proven live field/membership/expiry behavior. No live sign-in, credential access, provider request, external effect or expenditure performed.

13/13 focused setup tests passed in 4.338s (including actual private HTTP callback/exchange, malformed callback and one-use proof, explicit initial/account/final reviews, no project before account review, exact fixed query/form/headers, mandatory introspection despite omitted response scope, synthetic refresh discarded, finite original expiry, invalid app/user/creation/scope/aliases, inactive/wrong membership/GID/path/body, clipped-tail review drift, mid-stream policy loss, owner fence/revision/expiry, protected publication/replay, explicit replacement, worker lock, real-store refusal, and actual Windows PowerShell hard gate ignoring arguments). Ruff and mypy pass.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_gitlab_setup -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/gitlab_setup.py prototype/tests/test_pilot_gitlab_setup.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/gitlab_setup.py

## Integrated host and browser verification

The exact owner-local review admits only a previously selected case-exact
full project path and independently pinned Project GID. The masked chooser
prepares one of twenty admitted targets with project metadata or ten-issue
metadata page; no automatic dispatch, no model-derived path. The actual
host validates the complete transient provider proof and commits only the
generic verification audit; no result content in durable Activity, model,
speech, carrier or history. Scope changes, Close, revoke and expiry discard
the temporarily presented literal. Root combined38 provider/admission/host/
directory and normal Windows key regression tests passed16.655s; an earlier
fixture used an incorrect connector class name, corrected before verification.

The first actual authenticated Chromium run passed six stages: exact masked
path chooser and inert Requirements guide; one-use literal issue page and
generic-only status; project-only view then private entry/end; fresh normal
rejoin/issue page; active revoke, rejoin without replay and unrelated Tasks
grant intact; strict closure. 14 fixed checked synthetic HTTP reads after
explicit approval (6 token-info GETs and 8 fixed GraphQL query POSTs), zero
model calls or spend; no returned provider literal in SQL/browser storage/
history/Activity; inspected desktop/390px mobile, no overflow. Strict owned
Chrome job active11→0. `.vance/studio-gitlab-transient-browser-20261128/report.json`.
No actual GitLab app/consent/account/provider request, repository access or
write; live setup remains hard-disabled and clearly labeled unavailable.
