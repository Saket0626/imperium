# Google Forms independent ephemeral metadata read

## Selection and feasibility

Official documentation reviewed 2026-11-28. Google Forms selected instead of Microsoft Planner because the [Forms API quota/pricing documentation](https://developers.google.com/workspace/forms/api/limits) explicitly states there is no additional API charge, including exceeding quota limits; [Planner get plan](https://learn.microsoft.com/en-us/graph/api/plannerplan-get?view=graph-rest-1.0) supports delegated Tasks.Read for work/school accounts only, not personal Microsoft accounts. Existing Planner subscription/tenant access has not been verified and no purchase or trial is proposed.

- [Forms get](https://developers.google.com/workspace/forms/api/reference/rest/v1/forms/get) documents GET /v1/forms/{formId}, empty body and forms.body.readonly as an accepted scope. [Scope listing](https://developers.google.com/identity/protocols/oauth2/scopes) describes this as access to Forms broadly; it is not a per-form provider scope. Local grant is narrower and must disclose that distinction. No Drive/drive.file/drive.readonly, forms.body write, responses.readonly, Google Calendar, Gmail, or other peer scope. [Forms overview](https://developers.google.com/workspace/forms/api/guides) documents exact edit-form ID using letters, digits, hyphen and underscore. The owner must explicitly select one or more actual form IDs; responder/sharing URLs and /d/e identifiers are not treated as edit-form evidence. No URL parsing, search or form discovery.
- [Forms performance](https://developers.google.com/workspace/forms/api/guides/performance) documents partial response using fields, including explicitly nested selectors. Fixed mask formId,info(title,documentTitle),publishSettings(publishState(isPublished,isAcceptingResponses)). The [Form schema](https://developers.google.com/workspace/forms/api/reference/rest/v1/forms) distinguishes responder-visible title and Drive documentTitle and documents that publication settings can be missing on legacy forms. Required Boolean fields in a returned publishState are validated when explicitly present; absent flags remain unknown independently, never infer false/true. Contradictory explicit unpublished+accepting responses fails. An explicit empty title remains empty, absent title remains unavailable; no fabricated display fallback. No items/questions/answer keys, descriptions, response/grade/respondent metadata, revision identifiers, linked sheet ID, responder URI, Drive/permissions/ownership, or writes.
- [Google OIDC](https://developers.google.com/identity/openid-connect/openid-connect) documents subject and UserInfo. Use the same independently protected identity mechanism as other Google adapters: openid and userinfo.email plus forms.body.readonly only; exact verified email subject before/after (email/hosted domain never stored in receipt). forms.get establishes accessible exact admitted form and current identity, **not ownership or editor/share authority**. No additional Drive scope to infer ownership. Actual owner consent, OAuth scope returned at setup, form access, legacy payload and field-mask behavior must be proven live before enabling production access. [Troubleshoot authorization](https://developers.google.com/workspace/forms/api/troubleshoot-authentication-authorization) identifies desktop credentials and sensitive-scope verification gates. No bypass of consent, Google app verification, school/domain admin policies or account eligibility is attempted.
- [Google API terms](https://developers.google.com/terms/) Section 5 prohibits permanent copies and caching beyond provider headers absent permission, and [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy) requires disclosed appropriate user-facing use/security. Provider metadata is transient owner-session only; no durable fetched result/hash/count/ID, history, model context, logs, imports, background sync or cached inventory. Selected owner-admitted exact IDs and protected grant fields can persist, not fetched titles/status. Actual cache header/retention behavior, privacy policy, applicable Google scope verification and explicit consent remain separate live gates.

## Closed operation

- Provider google-forms, namespace google-forms-read, app ID forms. GoogleFormsGrant(account_id, subject, exact scopes {openid, userinfo.email, forms.body.readonly}, 1..20 exact form_ids, revision/admission epoch, finite protected access token/expiry). Reject duplicate IDs, invalid URL/alias/traversal, broader scopes, refresh tokens. No auto-rebind or refresh.
- forms.form.get args {"form_id": literal}, local 1..256 characters from documented alphabet. Explicit phrase "Read Google Forms metadata for form ID <ID>". The plan masks literal exact ID in model-facing text, requires direct owner phrase and current admitted ID, validates exact receipt/grant revision/subject/admission and no extra payload.
- GoogleFormsConnector(account_id,subject,revision,account_epoch,load_grant,*,transient_output=True,session=None,clock,monotonic). Default transient gate fails before grant/network. Fixed 4 GETs: identity, exact masked form, same exact masked form and identity. Full title/documentTitle and explicitly returned publication flags must match pre/post including clipped tails; no claim of atomicity. No unapproved target, dynamic URL/fields, redirect, retry, provider pagination, inferred result, credentials in URL, or response contents.
- Each response <=64 KiB and operation <=30s, strict JSON/content type/closed fields, no duplicate JSON names or unknown raw payload. Permission, grant, expiry and deadline rechecked before/after and during response streaming. Title previews up to 512 Unicode characters, full title <=4096; explicit availability/empty distinction. Field flags nullable, never inferred. Durable audit exactly provider, operation, verified, retrieved_at, provider_metadata_persisted:false after host verifies current grant. Detached transient display title/document title and publication bools only, no source identity/object IDs, authority, hashes or receipt details. Generic receipt says metadata checked, no questions/responses retrieved; no title/status in model or routine message.

## Status

The host registers the provider only through the strict exact local transient
read and generic audit. Independent fixture Desktop OAuth app/profile/key and
admission do not establish actual free account eligibility, verified consent,
form access, cache retention and policy acceptance. No real registration,
sign-in, credential or provider access, external write, response content or
expenditure.
## Fixture evidence

12/12 focused tests passed in 1.085s: 9 provider/plan/receipt tests against actual disposable loopback HTTP and 3 protected grant/revision/admission tests. Exact four GET method/path/mask/headers and no body, current identity before/after, exact admitted target only, legacy and individually omitted publication unknown, explicit empty title distinct from absence, contradictory/invalid publication refused, extra descriptions/items/links/wrong ID rejected, whole clipped title/status drift rejected, bad scope/expiry and unadmitted no calls, provider access/rate/redirect refusal with no retry, mid-response grant/permission fence, strict serialized receipt + host epoch and detached transient projection, audit no fetched metadata, encrypted grant/key/peer independence and stale CAS. Ruff/mypy pass.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_google_forms_provider test_pilot_google_forms_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/google_forms_provider.py prototype/imperium/pilot/google_forms_connection.py prototype/imperium/pilot/google_forms_plan.py prototype/tests/test_pilot_google_forms_provider.py prototype/tests/test_pilot_google_forms_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/google_forms_provider.py prototype/imperium/pilot/google_forms_connection.py prototype/imperium/pilot/google_forms_plan.py
## Desktop admission fixture and key independence

The [Google installed desktop OAuth flow](https://developers.google.com/identity/protocols/oauth2/native-app) and closed shared local PKCE implementation now include the single Forms profile: exact scope set openid, https://www.googleapis.com/auth/userinfo.email, https://www.googleapis.com/auth/forms.body.readonly, online access only, one-use state/exchange proof, loopback /forms/oauth/callback and clean /forms/oauth/complete, exact registered desktop client. Cross-profile proofs cannot be exchanged and unsupported/custom scopes are refused. The Forms setup fixture requires explicit fixture_only=True, independently checked transient host + policy, applicable workspace-managed access gate, exact synthetic client/secret/email/token, named immediate temp fixture client JSON, separate fixture key ref, injected synthetic consent/exchange and response transport, and disposable non-Store journal under a dedicated temp directory. No production configuration or actual credentials were opened; no actual browser sign-in or external provider requests.

- google_forms_setup.validate_profile accepts only synthetic Desktop profile, transient-only retention, exact operations, fixture key reference and sentinel client path/id; checks distinct peer refs/client paths and IDs without opening peer files. acquire_desktop_candidate verifies exact scope, synthetic token and finite expiry; fixture tests exercise real local callback and form-encoded token exchange in the shared profile. No refresh token accepted.
- setup_owner_forms uses explicit initial selection/scope review (broad provider scope disclosed), account review prior to any form metadata, then final transient metadata review. Fixed UserInfo and exact field-mask Forms metadata only, no ownership or response authority. Exact verified email/subject, workspace context when applicable, full canonical metadata fingerprint and final repeated metadata plus identity before/after; owner/admission/revision/deadline/policy checked at every request and streamed chunk. Publish selected form IDs, subject, exact scopes, finite protected token/expiry only via CAS and verify protected mirror; replacement is explicit and subject cannot silently rebind. Titles/state/fingerprints are in-memory review fields only, never durable history or grant. Proof is synthetic and output explicitly says live_provider_verified:false.
- Existing Sheets, Contacts, Tasks and Slides setup paths now reject Forms client path/id/key reference collision in both directions; shared Python helper retains existing Classroom behavior and adds Forms. Existing wrappers also reject actual loaded key value alias (only current process values, no peer credential file opened). Classroom fixture already checks all profile peer paths/IDs/refs.
- Both Python main and ops/vance-google-forms-setup.ps1 immediately fail closed without config/key/browser/network. A live route remains gated on separate verified actual desktop app/consent, Forms API enablement and current $0 account eligibility, provider terms/privacy retention acceptance and managed access where applicable. No command to perform actual consent is advertised, and fixture code cannot publish to the real Store.

11/11 standalone setup tests passed in 1.545s. Combined existing and new Google setup/peer suite **89/89 passed in 50.679s** including actual copied Windows PowerShell + disposable DPAPI wrappers, explicit same path/client/ref/loaded value refusal without key creation or child launch, independent existing setup functionality, actual local PKCE callback cleanup, exact scope/online exchange and cross-profile rejection, synthetic three-review identity/metadata/CAS, fixture-only non-Store gate, invalid scope/token/managed identity, policy/revoke/owner/review expiry, final metadata drift, and hard-gated real PowerShell entry. Ruff and mypy pass on setup/profile.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_google_forms_setup -q
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_google_sheets_setup test_pilot_google_contacts_setup test_pilot_google_contacts_picker_setup test_pilot_google_tasks_setup test_pilot_google_slides_setup test_pilot_google_classroom_setup test_pilot_google_forms_setup test_vance_google_forms_setup_launcher test_vance_google_sheets_setup_launcher test_vance_google_contacts_setup_launcher test_vance_google_tasks_setup_launcher test_vance_google_slides_setup_launcher test_vance_google_classroom_setup_launcher -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/google_forms_setup.py prototype/tests/test_pilot_google_forms_setup.py ops/test_vance_google_forms_setup_launcher.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/google_forms_setup.py prototype/imperium/pilot/google_sheets_oauth.py

## Integrated transient host and browser verification

Exact owner-local approved metadata read, one masked exact form ID chooser
up to twenty admitted forms, no model-guessed ID or automatic dispatch.
Full checked provider proof exists only in memory; generic five-field audit
commits before one temporary literal view. No returned title/state in durable
Activity/history/model/speech/carrier, no replay or ownership inference.
Root combined46 registry/exact-read/provider/setup/host cases passed29.025s;
three host plus three independent normal DPAPI key/retention gates passed
7.714s. All previously configured peer keys preserved.

Actual authenticated Chromium first run passed all six stages: exact masked
form chooser and restricted Requirements guide; one-use literal title/
document title and explicit publication/acceptance status; separate legacy
absent publication and blank title (not guessed); private entry/end; normal
rejoin fresh accepting status; revoke active view/rejoin without replay and
unrelated Tasks grant intact; strict closure. 12 exact checked synthetic GETs
(6 identity, 6 Forms metadata), no model, spend or provider literal in SQL,
mobile390 no overflow. Actual access only, explicitly not ownership or
sharing authority. `.vance/studio-forms-transient-20261128/report.json`.
No actual app/consent, live provider/response/question contents or external
actions. Live setup remains hard-disabled.
