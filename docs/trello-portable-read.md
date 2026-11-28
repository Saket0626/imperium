# Trello independent delegated metadata (fixture-only)

## Feasibility and selected route

Reviewed current official docs on 2026-11-28. Trello's October 2026 OAuth 2.0 changes now offer an independent strictly read-only non-Power-Up app. The route is suitable for a private owner pilot, subject to actual app/consent/retention verification.

- [Trello free plan](https://trello.com/en/pricing): $0 existing Workspace plan for up to 10 collaborators. [App Admin Portal](https://developer.atlassian.com/cloud/trello/guides/power-ups/managing-apps/) supports app creation without Power-Up capabilities, iframe connector, or public hosting. New developer registration may require a Joint Development Agreement, permitted developer eligibility and Workspace administration; actual account, cost-free registration, app access, developer agreement and eligibility remain unverified. No registration, consent or purchase performed.
- [Current OAuth client configuration](https://developer.atlassian.com/cloud/trello/guides/rest-api/oauth-2-client-configuration/) and [confidential PKCE](https://developer.atlassian.com/cloud/trello/guides/rest-api/oauth-2-confidential-client-usage/) document user-authorized non-Power-Up clients with independently selected exact read scopes and one-hour default access token. **Power-Ups always require write:board:trello and read:board:trello; reject that route.** Use non-Power-Up confidentiality, exact read:member:trello and read:board:trello, finite OAuth access token, bearer Authorization header, no offline_access, refresh, migration or query tokens. The board scope can permit comments and other card content, but VANCE never reads them. Member scope can permit identity/contact metadata, but request only exact signed-in member ID. Scope proof must derive from actual provider token response and separately reviewed configured app; local success cannot establish scope.
- [Exact board API](https://developer.atlassian.com/cloud/trello/rest/api-group-boards/), [exact card API](https://developer.atlassian.com/cloud/trello/rest/api-group-cards/), [member API](https://developer.atlassian.com/cloud/trello/rest/api-group-members/) and [object definitions](https://developer.atlassian.com/cloud/trello/guides/rest-api/object-definitions/) document exact IDs, idOrganization, idBoard, idList, fields, closed, due, dueComplete, dateLastActivity. Use /members/me bearer identity pre/post, exact board workspace pin verified by response; do not claim board ownership/membership from read access or infer authority from public board visibility. User explicitly admits each target. [OpenAPI](https://dac-static.atlassian.com/cloud/trello/swagger.v3.json?_v=1.1274.0) additionally documents cardRole enum separator/board/mirror/link or null, mirrorSourceId nullable, Board enterpriseOwned and exact field projection. CardFields enum does not list those two new card type fields despite Card schema listing them; actual projection support is an explicit live gate: require both keys with null, never infer regular role from missing fields. [Card mirroring](https://support.atlassian.com/trello/docs/mirroring-cards/) documents free Workspace attempts becoming Link cards; reject mirror/link/board/separator and never traverse another resource. No collection/list enumeration because the documented list-card operation does not specify bounded selected fields and result limit reliably.
- [Atlassian Developer Terms](https://developer.atlassian.com/platform/marketplace/atlassian-developer-terms/) effective 2025-12-01, §9 consent/minimization, privacy statement and security; [data privacy guidance](https://developer.atlassian.com/platform/marketplace/data-privacy-guidelines/) calls for real need and deletion. [Trello GDPR](https://developer.atlassian.com/cloud/trello/guides/compliance/personal-data-storage-gdpr/) public app compliance registration, updates/deletion and 14-day polling for stored personal data apply if public deployment and retention threshold. A protected member ID may be identifying even if no readable titles are saved; do not claim no personal data. The private pilot elects transient-only fetched metadata, no counts, hashes, provider result IDs, names or timestamps in durable history. Future live route requires actual app classification, privacy registration/deletion obligations and revocation behavior, not a generic durable cache. No public app, polling, or broader compliance credential implemented.
- Confidential OAuth docs show https://auth.atlassian.com/oauth/token while the OpenAPI security scheme lists https://auth.atlassian.com/authorize/oauth/token; resolve using official current setup and registered app before implementing live exchange. Callback URL must match registered private controlled location; actual localhost registration not proved. No public ingress assumed.

Alternatives: [ClickUp OAuth](https://developer.clickup.com/docs/authentication) authorizes selected workspaces but documents no read-only delegated scope and currently nonexpiring tokens; no manual/personal-token fallback. [GitLab OAuth scopes](https://docs.gitlab.com/integration/oauth_provider/) read_api is genuine read access but broad project/group/package registry and overlaps existing GitHub; possible later distinct user/workspace admission. Todoist's previously recorded private identity response gate is unchanged. Trello is a distinct useful board/card metadata contract with no write scope.

## Closed contract and grants

- provider trello, namespace trello-read, app ID trello. New protected grant namespace/key and independent verified user consent. Token scope exact read:member:trello + read:board:trello, expiration maximum one hour from publication/operation, no token refresh.
- TrelloGrant fields: subject and workspace_id each canonical lowercase 24-hex ID; 1–20 exact board IDs; 0–20 separately selected exact CardBinding(board_id,card_id,list_id), each card unique and board already admitted. Token/expiry protected; no title, link, content, broad inventory, owner-email, refresh, or arbitrary URLs. Revision and admission/account epoch checked pre/post; peer revoke isolated.
- trello.board.get args {"board_id": literal}; trello.card.get args {"board_id":literal,"card_id":literal}. No short links, aliases, card numeric board-relative IDs or path/URL. Card's exact list pin is in protected grant, not model-inferred. Example confirmed literals: "Read Trello board metadata for board ID ..."; "Read Trello card metadata for board ID ... card ID ...".
- TrelloConnector(account_id,subject,workspace_id,revision,account_epoch,load_grant,*,transient_output=True,session=None,clock,monotonic). Default transient gate fails before grant lookup/network. Fixed HTTPS GET /1/members/me?fields=id, /1/boards/{exact id}?fields=id,name,closed,idOrganization,enterpriseOwned, /1/cards/{exact id}?fields=id,name,closed,due,dueComplete,dateLastActivity,idBoard,idList,cardRole,mirrorSourceId. All bearer credentials only in Authorization header; no token in URLs, no redirects, proxies, cookies, body, pagination, traversal/retry, comments, members, descriptions, attachments, links, writes or imports.
- Board GET 4 exact reads (identity, board twice, identity) verifies workspace and non-enterprise. Card GET 6 exact reads (identity, board, card twice, board, identity) verifies same full raw projected metadata and current exact board/list and explicit normal role/mirrorSourceId null. Revoked/wrong account, workspace mismatch, card moved between lists, changes even beyond clipped title, missing projected fields or unrequested nested fields, throttling/redirect and stale scope reject. Response bound 256 KiB, operation 45 s with permission/grant checks through streamed chunks. due is nullable exact UTC timestamp; dueComplete observed provider field is not inferred task completion or external action success. closed is observed archival status, not user approval.
- Evidence is transient only, source/proof and exact pins; receipt_matches verifies matching protected subject/workspace/board/card/list and revision/admission. Detached transient_display returns board and card metadata previews (512 characters max, original 4096 bound), due/calendar-independent exact timestamps, closed/due-complete and regular-card indicators, no provider IDs/links/source/hash/token. Durable audit strictly provider,operation,verified,retrieved_at,provider_metadata_persisted:false only. render_trello_receipt is transient-only generic verified wording.

## Fixture validation and next dependency

13/13 focused tests passed (1.670s): 10 actual disposable loopback Trello read/plan/receipt tests, 3 protected grant/CAS peer isolation tests. Real HTTP fixture assertions for exact host path/query, header-only auth, no redirects/retry or body, explicit member/workspace/board/list pins, role/type/null projection and extra nested fields, exact nullable due and observed completion, changed clipped name, revocation late response, finite expiry at publication/read, strict no-content/transient-only receipts, current protected binding and peer survival. Ruff and mypy passed.

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_trello_provider test_pilot_trello_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/trello_provider.py prototype/imperium/pilot/trello_connection.py prototype/imperium/pilot/trello_plan.py prototype/tests/test_pilot_trello_provider.py prototype/tests/test_pilot_trello_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/trello_provider.py prototype/imperium/pilot/trello_connection.py prototype/imperium/pilot/trello_plan.py

The host registers Trello only through strict local transient delivery and the
generic proof-only journal. An isolated owner-local confidential PKCE fixture
proves admission mechanics (below); actual registered app identity, protected
live setup-only client secret and actual provider token reply remain unverified.
Resolve actual $0 private app/admin/JDA/redirect, conflicting token endpoint and
read projection (including explicit card role/source) using authorized provider
evidence; no live setup command or connection claim. No live authorization,
credentials, provider requests, public ingress, purchase or spending.


## Fixture-only confidential PKCE admission

The new TrelloFixtureSetup deliberately cannot be used as a real connection entry. Neither Python main nor PowerShell launcher loads an owner configuration, provider key, client secret or browser; both return a clear disabled status. The setup class requires an explicit fixture-only flag, trusted transient-host and policy readiness checks throughout, a dedicated disposable OS temp synthetic journal (real Store type refused), synthetic app/secret/code/token prefixes, a simulated user agent callback, and fixed loopback HTTP origin for all token and metadata requests. Its authorization URL is under the reserved .invalid domain, delivered only to the synthetic callback function. The token exchange goes to /fixture/trello/token on the disposable loopback endpoint: neither conflicting official live endpoint is selected. No actual browser opener or real secret acquisition exists in the module.

Official confidential PKCE page reviewed again: its introduction and sample exchange use /oauth/token, while its procedural text and official OpenAPI security scheme list /authorize/oauth/token. This discrepancy exists within the same current primary documentation. Do not guess which endpoint works, try both, or accept an arbitrary live token URL. Provider registration, valid private redirect, exact no-write client and token reply, actual app/developer eligibility, cost and retention/deletion duties must be verified before implementing live setup.

Synthetic fixture profile:
- trello.enabled=true; metadata_retention="transient-only"; client_kind="non-power-up-confidential"; exact independent synthetic client_id; exact expected_subject and workspace_id; nonempty subset of trello.board.get/trello.card.get.
- Dedicated fixture-only key and app secret-reference names VANCE_TRELLO_FIXTURE_ENCRYPTION_KEY and VANCE_TRELLO_FIXTURE_CLIENT_SECRET. The setup class never opens environment secrets; accepts only supplied synthetic app secret. Reject matching client IDs or either protected key/secret reference in peer profile declarations (case insensitive). Actual private DPAPI setup-only client secret/key loading and symmetric existing-provider checks are not yet implemented, nor advertised.
- Protected disposable manager under trello/trello-read.sqlite3, existing synthetic owner route/worker lock and admission/revision/mirror checks. No actual owner state writing.

Three explicit one-use local reviews:
1. Before synthetic consent, exact admitted board and separately selected card/list binding, intended subject/workspace, confidential non-Power-Up app identity, exact read scopes and explicit replacement. Clearly disclose scope permits content/member data even though setup reads neither. No user/model inferred IDs.
2. After one-use exact registered loopback callback, HMAC-bound state including owner epoch/admission/revision, client/redirect and initial digest, PKCE S256 verifier and synthetic JSON confidential exchange. Exact scope response, no refresh or unknown fields, expiry at most one hour from exchange start. Exact /members/me with id only, explicit identity confirmation before any board/card read. Reject mismatched state/Host/path/duplicates, expiry, denial, wrong subject, broad or duplicate scopes. Secret and authorization proof consumed, no callback data in logs.
3. Fixed metadata-only board/card GETs, exact workspace and list pins, regular role/source proof, full pre/post read same metadata and member identity. Transient bounded review of selected names/closed/due/status only. Confirm digest once and compare full reviewed metadata again under original finite review deadline. No body/comment/member profile/linked/mirror card discovery. Revoked route, grant, policy or host, worker lock, moved card, changed clipped tail or wrong identity prevents publication.

Publish exact selected IDs, protected synthetic bearer token, subject/workspace, scope and original finite expiry only via revision/admission CAS. Fixture receipt clearly marks fixture_only=true and live_provider_verified=false; host booleans and counts of user-selected admissions only, no fetched metadata/count/IDs in durable result. All metadata, review, candidate and setup secret released when closed; prior live synthetic identity replacement requires explicit approval.

Verified fixture evidence: combined 21/21 (5.206s) provider/grant/setup/Windows gate run (13+7+1), then 3/3 additional (0.267s) actual disposable fixture-store guard, late policy revoke during streamed response and exact one-use proof tests; updated duplicate-scope case rerun 1/1 (0.333s). Total 24 distinct tests passed. Ruff and mypy passed for isolated source. All actual HTTP/PKCE callbacks were loopback against disposable synthetic records; no real Trello credential, provider request, consent, account, paid registration or spend.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_trello_setup test_pilot_trello_provider test_pilot_trello_connection test_vance_trello_setup_launcher -q

Live entry is deliberately hard-disabled; no command to connect a real account, no actual provider token endpoint selected.

## Integrated transient host and browser verification

Exact local account review supports a previously admitted board or separately
admitted exact board/card pair (lowercase 24-hex IDs); the masked chooser
supports twenty boards and twenty cards without auto-send. The host never
dispatches these operations from SMS/carrier or the ordinary worker. After
the existing current review authorization, validated full evidence remains in
memory and only the generic five-field audit is committed. Separate one-use
literal panel, no response content in durable Activity, history, model or
speech; private scope, end, expiry, Close and revoke retire the view. Three
focused host cases passed4.851s and 42 combined registry/read/provider/setup
source tests32.006s. Normal runtime protected independent DPAPI key and missing
retention policy cases passed, including all previously configured peer keys.

Actual authenticated Chromium completed all six stages on the first run:
restricted guide, exact masked editable pair chooser; card metadata literal
and generic status; board read then private entry and explicit end; fresh
normal rejoin/card read; out-of-band active grant revocation and rejoin with
unrelated Tasks grant preserved, no old literal; clean close. 16 synthetic
fixed REST GETs only after explicit reviews, no model or spend, no returned
literal in SQL, desktop and 390px mobile inspected without overflow. Due flag
is presented as provider metadata, not verified completed work. Exact report
`.vance/trello-transient-browser-20261128/report.json`. No real app, account,
credentials, token exchange, live API access or carrier action.
