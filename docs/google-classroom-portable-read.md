# Google Classroom â€” student-only exact active course and coursework metadata

## Official scope, role, privacy and access evidence

Verified current public documentation on 2026-11-28.

- [Classroom authorization scopes](https://developers.google.com/workspace/classroom/guides/auth) and [coursework guide](https://developers.google.com/workspace/classroom/guides/manage-coursework): student reads use classroom.courses.readonly and classroom.coursework.me.readonly. The latter scope also permits own grade/submission access at the authorization layer, so consent must disclose that breadth, even though this adapter **never calls grade or submission endpoints, requests fields or exposes them**. No teacher/student-wide coursework scope, roster/profile-email, grading, write, guardian, announcements or broad scope. Existing Google OIDC identity scopes openid and userinfo.email provide independently verified stable subject and email_verified; own identity email/hosted domain only transit the identity check, not metadata or audit.
- [courses.list](https://developers.google.com/workspace/classroom/reference/rest/v1/courses/list) explicitly supports studentId=me with courseStates filter, first-page bound and courses.readonly scope. That permits proof of the authenticated user's own positive enrolled-student membership without a roster call or requesting another user's information. [courses.get](https://developers.google.com/workspace/classroom/reference/rest/v1/courses/get) accepts exact course ID or alias; VANCE only accepts exact nonzero canonical decimal-string Classroom-assigned IDs (conservative supported subset, no alias). [Course schema](https://developers.google.com/workspace/classroom/reference/rest/v1/courses) specifies active state, name 1â€“750 characters and updateTime.
- [courseWork.list](https://developers.google.com/workspace/classroom/reference/rest/v1/courses.courseWork/list) supports student own readonly scope and notes that students only view published coursework. Request PUBLISHED explicitly, one bounded first page, updateTime desc requested order, provider-returned order preserved. [Coursework schema](https://developers.google.com/workspace/classroom/reference/rest/v1/courses.courseWork) documents exact courseId/id, title up to 3000 characters, workType, state, updateTime and optional dueDate/dueTime in UTC. Never request descriptions, graded points, assignment details, answers, student folder, individual assignee IDs, links, materials or submissions. [Partial response guide](https://developers.google.com/workspace/classroom/best-practices/performance) supports exact fields selections including nested selectors.
- [Classroom prerequisites](https://developers.google.com/workspace/classroom/guides/onboarding/prerequisites) expressly says no paid Google Cloud features are needed for Classroom API and normal Gmail accounts support Classroom (school-specific behaviors require managed demo domain). [Account types](https://support.google.com/edu/classroom/answer/7582372?hl=en) distinguish personal outside-school and school-managed accounts. [Current Workspace API pricing](https://developers.google.com/workspace/guides/quota-pricing) specifies Standard Tier default no charge/no billing account; [Classroom quotas](https://developers.google.com/workspace/classroom/reference/limits) specify default per-minute/per-user limits. No paid tier, billing account, quota increase, domain purchase, trial, admin demo-domain, preview API or premium access. Actual user eligibility, separate project/app, institution permissions and consent unverified.
- [Classroom admin controls](https://developers.google.com/workspace/classroom/guides/key-concepts/admin-actions) say school administrators must configure third-party app access for under-18 managed users; this cannot be done programmatically by developers. If school policy blocks access, stop: no alternate account/domain, guardian/admin impersonation or bypass. [Classroom scope selection](https://developers.google.com/workspace/classroom/guides/auth) also documents public-app verification requirements. No actual school data/consent/license or age inferred.
- [Google Workspace user data and developer policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy) expressly limits user data use/transfers to disclosed user-facing purposes and prohibits permanent copies and caching beyond cache-header allowance. Classroom data is highly sensitive. This implementation deliberately allows **no persistent response content or counts/proofs derived from response bodies**, even if a provider sends a positive cache lifetime. No model context, training, import, advertising, analytics, sharing, cross-account or data aggregation.

## Explicit host retention gate â€” fixture-only

Do not register this connector in the generic persistent Evidence/Activity path yet and do not advertise live setup. GoogleClassroomConnector requires keyword transient_output=True; default construction rejects even before a grant lookup. This is an explicit host contract, not magic enforcement against a careless host. The returned Evidence contains transient literal projected metadata and response digests only for a current authenticated owner display; it must never be serialized to durable journal, log, memory, model proposal, activity cache, conversation history, browser storage, offline copy, audio transcript or cross-channel message. Do not persist a routine count-bearing reply (it is also provider-derived). Discard all content immediately after authorized presentation or on session close, privacy/mute, revocation, account-generation change, stale response or disconnect. No recovery/replay of raw prior receipt or count. No data retention window granted by positive Cache-Control; fixture confirms no-store regardless of headers.

The closed transient_display(operation,args,evidence) helper returns a detached JSON projection only: metadata_retention, course title/state/updated time, coursework_retrieved; coursework reads additionally return bounded rows of title/state/work_type/update/due date and time, count, max_results, coverage/complete/partial_reason. No provider identifiers, subject, source proof, raw response, authorization or token in this view. It is authenticated-owner ephemeral display only, never durable serialization.

The closed durable_audit_receipt(operation,args,evidence) helper validates transient receipt structure, then returns only {provider,operation,verified:true,retrieved_at,provider_metadata_persisted:false}. These are host dispatch/proof status and host timestamp (not provider content). No course/work/subject IDs, metadata, counts, source hashes, due dates, continuation, private fields or raw evidence. The host must also verify current exact grant/admission/revision using plan.receipt_matches before taking this audit projection. The projection is not an Evidence result and cannot render as a new count-bearing receipt. Store the user's independently authorized operation/task reference and a generic host-only acknowledgment if needed, not provider content or the derived count. Authorized ephemeral display + proof-only durable journal integration and disposal tests are real prerequisites for live enablement. Document user-visible disclosure, deletion and retention handling before real consent; no claim of complete policy review or actual live compliance yet.

## Exact read contract

Proposed provider google-classroom, app operation prefix classroom, runtime/config google_classroom, namespace google-classroom-read, isolated protected directory google-classroom and VANCE_GOOGLE_CLASSROOM_*ENCRYPTION_KEY. GoogleClassroomGrant binds exact Google subject, approved 1â€“20 exact canonical nonzero decimal string course IDs (1â€“64 digits), exact openid, userinfo.email, classroom.courses.readonly and classroom.coursework.me.readonly, finite OAuth access token/expiry, protected namespace/revision/admission. No application, domain-wide delegation, refresh, personal-token fallback or peer Google credentials. Actual scope consent must come from later trusted dedicated acquisition; GET success alone is not scope attestation.

- classroom.course.get args {course_id}. Example: Read Google Classroom metadata for course ID 1111111111111111.
- classroom.coursework.list args {course_id,max_results}; default 10, range 1â€“25. Example: Read Google Classroom coursework from course ID 1111111111111111 limit 2.

The live student-membership-conditioned operations do only:
1. Google UserInfo GET with exact subject + verified own email; raw email/hosted domain discarded.
2. GET https://classroom.googleapis.com/v1/courses with studentId=me, courseStates=ACTIVE, pageSize=50, fields=courses(id),nextPageToken. Require exact admitted ID **present** in that bounded first page. A missing ID is unverified (including if another page reported); no retry, fallback or continuation. Other course IDs and tokens never projected. Duplicate IDs or unexpected fields reject. This proves positive student enrollment without reading a roster, another student's identity or teacher status.
3. GET /v1/courses/{sameExactId}?fields=id,name,courseState,updateTime. Require ACTIVE and matching exact ID. Metadata projection: course_id, bounded literal name preview, state, updated_at.
4. For coursework only: single GET /v1/courses/{sameExactId}/courseWork with courseWorkStates=PUBLISHED, orderBy=updateTime desc, pageSize exact reviewed limit, fields=courseWork(courseId,id,title,state,workType,dueDate,dueTime,updateTime),nextPageToken. Verify exact courseId for every row, unique exact work ID, allowed PUBLISHED state and documented assignment/short-answer/multiple-choice workType. No question choices or answers. Re-GET exact course metadata; require unchanged full bounded title/state/time.
5. Reverify positive bounded student membership and same Google identity. Five fixed GETs for course metadata, seven for coursework page.

Every call authenticates using exact independent finite access token, checks grant/revision/admission/user authorization before/after and during response chunks. No arbitrary egress, URLs, redirects, cookies, proxy, parameters, queries, writes, retries or traversal. Strict duplicate-free JSON, reject error/extra/unprojected fields or invalid nested values, max 256KiB response and 45s total; provenance SHA-256 and host retrieval timestamp per call transient only, never raw body or error/log.

Coursework transient projection: exact coursework_id/course_id, title literal max3000 preview512, PUBLISHED state, work_type, last modification timestamp, UTC due date YYYY-MM-DD or null and exact UTC due_time_utc HH:MM:SS[.nine digits]Z or null. Proto3 omitted zero-valued clock components mean zero (empty object midnight); invalid/partial impossible dates, time without date, offsets/local timezone/unknown members refused. Provider docs describe 23:59 default when date exists without supplied time; if a read omits the dueTime member, projection leaves time null rather than guessing actual returned time. No timezone conversion, overdue, completion, submitted state or grade inference. First page always explicitly incomplete; provider continuation boolean only (opaque tokens never follow/store). Zero result or no next token is not full course inventory or absence of assigned work. Titles and metadata untrusted, never executed, rendered as HTML or passed to a model. Routine ephemeral reply reports verified bounded published coursework count and coverage, not title/IDs, grade/completion status.

## Integration hooks and fixture results

The host implementation now registers both operations as `transient-only`.
It uses a distinct exact local review path: no SMS/carrier, ordinary background
worker, or model-driven fallback; the executor validates the complete in-memory
provider result, commits only the five-field generic audit receipt, and offers
one session-bound display for at most 60 seconds from capture. The browser
requires a matching verified review and closed Classroom display schema. The
temporary result cannot enter the normal conversation, speech, Activity detail,
clipboard controls or durable state. A verified audit does not imply that the
temporary panel was seen. See [the transient host contract](transient-reviewed-read-contract.md).

GoogleClassroomConnector(account_id,subject,revision,account_epoch,load_grant,*,transient_output=True,session=None,clock,monotonic); GoogleClassroomConnectionStore(directory,key,current_epoch,on_change,clock); GoogleClassroomGrant.course_ids; protected fields subject,scopes,course_ids,access_token,expires_at. The registry identity is `(subject,)`, restricted to the transient host path. CAPABILITIES, canonical_arguments, google_classroom_plan.exact_arguments, mask_literals, matches_admitted, receipt_matches, details_reply, CLARIFY, NOT_ADMITTED; render_classroom_receipt, transient_display and durable_audit_receipt accept exact Evidence/serialized equivalent and optional host task_epoch. Do not use generic durable renderer path.

Transient evidence external_id=course_id; data.course_id, account_id, google_subject, grant_namespace, connection_revision, admission_epoch/account_epoch, source, untrusted_content, metadata_retention=transient-only, identity_before/after, enrollment_before/after positive proof/first page/continuation, course_before_response, course={course_id,name:{text,characters,truncated},state,updated_at}, coursework_retrieved, grades/submissions/roster/descriptions/materials/answers_retrieved=false, recipient_authorized=false, auto_import=false. List adds coursework:[{coursework_id,course_id,title:{text,characters,truncated},state,work_type,updated_at,due_date_utc,due_time_utc}], coursework_count, max_results, page_response, course_after/response, coverage, complete=false, partial_reason. None of these provider content fields may persist under this contract.

16/16 tests passed (2.632s; 13 actual disposable Google HTTP/plan, transient display and audit tests, 3 encrypted grant/CAS peer isolation). Exact destinations/GET/auth/params, own identity and current enrolled student proofs pre/post, unadmitted and missing/partial membership, other IDs/token drop, ACTIVE/PUBLISHED/closed schema, wrong course/assignment type, no grades/roster/answers/materials/links, UTC due date/nanosecond precision, empty/partial no completeness, clipped title drift, duplicate/response bounds, 429/redirect/no retry, authorization revoke/late grant, no generic connector construction, audit-only no persistence data, closed detached transient display with no provider IDs, forged serialized receipt, strict protected independent grant and peer revocation. Ruff + three-module mypy passed. No actual Google access, account, credential, school record, OAuth consent, setup/client registration, public ingress, trial, paid domain or spending.

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.venv\Scripts\python.exe -m unittest test_pilot_google_classroom_provider test_pilot_google_classroom_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/google_classroom_provider.py prototype/imperium/pilot/google_classroom_connection.py prototype/imperium/pilot/google_classroom_plan.py prototype/tests/test_pilot_google_classroom_provider.py prototype/tests/test_pilot_google_classroom_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/google_classroom_provider.py prototype/imperium/pilot/google_classroom_connection.py prototype/imperium/pilot/google_classroom_plan.py

## Fixture-only desktop admission

The setup proof now has a separate closed Google Desktop authorization-code/PKCE profile, `classroom`, fixed loopback paths `/classroom/oauth/callback` and `/classroom/oauth/complete`, exact scope set above, online-only short-lived bearer token, and single-use local code. It cannot exchange another profile's proof. It reuses the existing Sheets/Contacts/Tasks/Slides protocol primitives, not any existing app, token or key. Actual UI and PowerShell/Python setup entrypoints still hard-fail before loading configuration, accessing keys or starting consent. This is intentionally **not a runnable live setup guide**.

Future host profile requires these exact settings:

- `google_classroom.enabled: true`; `metadata_retention: "transient-only"`
- `operations`: nonempty subset of `classroom.course.get` and `classroom.coursework.list`
- `account_context`: `personal` or `school-managed`
- independent public OAuth `client_id`, absolute private desktop `client_secrets_file` outside checkout and state, independently named `VANCE_GOOGLE_CLASSROOM_*ENCRYPTION_KEY` (protected CurrentUser DPAPI in future launcher).
- actual peer client/key independence checked before consent; existing Google setup paths reject matching Classroom client path, public client ID and known shared process key/reference. Never read peer credential files.

The fixture-only host workflow takes owner literal numeric course IDs, explicit intended email, protected manager and trusted transient-host readiness callback. In school-managed mode a separate trusted applicable school-policy gate must be true throughout (not a user-provided checkbox). A provider-verified account must match expected email and exact subject; observed Google hosted-domain presence must match the chosen account context (it is not itself evidence of school approval). No account age, school policy or authorization is inferred. Three local explicit reviews:

1. Exact course IDs and scopes, operations, replacement and transient-retention policy before closed consent, including disclosure that Google's own coursework scope also covers the student's grade/submission data even though VANCE never requests those endpoints/fields.
2. Verified intended identity before any course read.
3. Bounded metadata-only transient review of each selected ACTIVE enrolled course. Verify positive current student membership before and after exact metadata reads, exact same account again, within a closed finite deadline. Re-read complete reviewed metadata (including clipped-name tail fingerprint) before protected revision+admission-epoch publication. No coursework/content reads occurs in setup. No picker, grade/roster/submission endpoints, pagination or imports. Owner route change, replacement without explicit approval, different live principal, lost school/host gate, deadline, revoked grant or changed metadata prevents new publication.

Only selected user-entered exact course IDs and grant security binding may persist (protected subject/token/scopes/expiry/revisions), not fetched names, unrelated IDs, inventory, fingerprints, continuation values, email copies, course timestamps or details. The setup return has host verification booleans and the **owner-selected** admission count, not provider result count. No raw OAuth token logging, refresh token, or background reconnect.

Current official prerequisites and policy evidence:

- [Classroom prerequisites](https://developers.google.com/workspace/classroom/guides/onboarding/prerequisites): personal Gmail accounts can use normal Classroom; Education-specific demo environments are separate and not required for these fixtures.
- [Classroom administrator actions](https://developers.google.com/workspace/classroom/guides/key-concepts/admin-actions): applicable organizational policy and under-18 Workspace restrictions require administrator decisions; Classroom/host account evidence cannot replace those decisions.
- [Workspace API user data policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy): Limited Use and cache/retention constraints apply to scoped data. In particular, do not permanently copy API data or exceed provider cache-header limits. This implementation retains **no fetched Classroom metadata** regardless of cache headers; a future host must verify actual policy applicability, transient disposal, no re-render/replay and approved handling before any live consent.
- [Classroom Python quickstart](https://developers.google.com/workspace/classroom/quickstart/python): when registering a client used by an AI-powered agent, select the appropriate client registration designation; the actual app registration/consent path remains unverified. [Native application OAuth](https://developers.google.com/identity/protocols/oauth2/native-app) documents installed Windows desktop loopback with PKCE; no public callback or out-of-band code paste used.
- [Workspace quota pricing](https://developers.google.com/workspace/guides/quota-pricing) describes Standard usage; no billed service, plan upgrade, domain, actual app registration or consent has been created here.

Exact next dependency: verify the application of retention and disposal policy
to real account data, separately registered agent OAuth client, school/admin
consent where applicable and protected owner setup runtime. No live setup or
provider call is authorized here. All setup tests use synthetic OAuth and actual
disposable loopback HTTP/SQLite, not Google network or real accounts.

## Integrated host/browser acceptance (disposable fixtures)

Combined 179 source tests passed in 126.825 seconds, including registry, exact
reads, local approval, provider/setup, DPAPI launcher, local voice and original
claim corpus. The additional authenticated wire private-enter/exit test also
passed. The production Classroom JS deterministic-DOM test proved closed
projection and audit, exact binding, commit before display, one-use, TTL, literal
rendering, no copy and restricted setup guide.

Actual authenticated Chromium: six stages passed on the third instrumented
attempt, nineteen fixed synthetic HTTP GETs after distinct explicit approvals,
zero model calls, no provider literal in SQL, desktop and 390px mobile panel,
literal inert markup, one-use/close and status/Activity generic-only outcome,
private entry/exit and late-frame refusal, active view removed when grant revoked,
then normal rejoin without old result and with unrelated Tasks grant intact.
Exact browser job retired 11→0. Report
`.vance/classroom-transient-browser-20261128-diagnostic/report.json`.
The first two browser runs each safely closed the session after private entry
before the next command, so private session continuity has an unresolved
intermittent limitation; the third run and wire reproduction passed without
weakening the privacy gate. Earlier evidence preserved in
`.vance/classroom-transient-browser-20261128` and `-retry`.
No real school record, connector consent, model, carrier or spending.
