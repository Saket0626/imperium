# Outlook Contacts — isolated exact transient read

Official API sources checked 2026-11-29:

- [Get contact (Graph v1.0)](https://learn.microsoft.com/graph/api/contact-get?view=graph-rest-1.0): delegated `Contacts.Read` supports existing personal and work/school accounts; explicit `$select` is supported. `Contacts.Read` is a mailbox-contact read grant, broader than a single contact. VANCE restricts host use to exact separately admitted IDs.
- [Outlook immutable identifiers](https://learn.microsoft.com/graph/outlook-immutable-id): contact IDs can be requested as immutable per request with `Prefer: IdType="ImmutableId"`; these are case-sensitive and stable within the same mailbox, not across archive/re-import.
- [Get user](https://learn.microsoft.com/graph/api/user-get?view=graph-rest-1.0): delegated `User.Read` permits the signed-in `/me` identity with `$select=id`.
- [Organization identity](https://learn.microsoft.com/graph/api/organization-get?view=graph-rest-1.0) and [list organizations](https://learn.microsoft.com/graph/api/organization-list?view=graph-rest-1.0): limited organization ID read with `User.Read` in a compatible work/school role. Personal tenant identity is instead bound by separately verified setup consent; no organization lookup in that case.
- [Microsoft Graph metered APIs](https://learn.microsoft.com/graph/metered-api-overview): standard APIs depend on an existing eligible user license. This does not establish that this owner's subscription, app registration, consent, or tenant role exists. No paid enablement or billing was performed.

## Closed contract and boundaries

Namespace `outlook-contacts-read`; separate exact scopes `User.Read` and `Contacts.Read`; no `Contacts.ReadWrite`, shared contact permission, cross-mailbox path, broad search, directory/People API, application authority, or manual-token setup. Only one operation: `outlook-contacts.contact.get` and exact `{contact_id: <immutable ID>}`. The trusted setup must attest delegated identity and tenant and explicitly admit one to twenty exact, case-sensitive immutable IDs. The protected grant store/publication CAS, owner-local OAuth setup, launcher and normal Studio exact reviewed read are implemented. Acquisition of known immutable IDs, actual registered client, eligible account and current consent remain necessary before real access. See [owner setup](outlook-contacts-owner-setup.md).

The connector allows only these fixed paths on Graph v1.0:

1. `GET /me?$select=id` (and for work/school `GET /organization?$select=id`).
2. `GET /me/contacts/{exact immutable ID}?$select=id,displayName,givenName,surname,companyName,jobTitle`, with the immutable-ID preference applied. The opaque ID is independently encoded as one path segment. This is the authenticated user's mailbox contact item, not a verified real-world identity or recipient.
3. Repeat exact identity checks and compare current grant/revision/admission epoch before releasing evidence.

No email addresses, phone numbers, postal addresses, unselected contact fields, notes, photos, links, birthdays, messages, directory, other person's object, writes, refresh, continuation traversal, redirects or automatic retry. Response is bounded to 64 KiB and a 30-second overall deadline. Non-200, malformed JSON, unexpected fields (including an unexpected credential or contact destination), changed subject/tenant, exact ID mismatch, expiry or revoked permission fail closed. Provider labels are untrusted literal strings, not instructions or evidence of the human's identity, and absent versus blank values are distinct. No inferred recipient authority, auto-import or aliases. Runtime display is transient-only, detached from raw IDs, provenance hashes and provider credentials; durable audit contains provider/operation/verified/retrieved time and `provider_metadata_persisted:false` only. Host must integrate this via the existing transient read transport before offering in Studio.

## Verification

Eleven focused tests passed against disposable loopback HTTP and separate encrypted local SQLite grant fixture; Ruff/format and mypy passed, including explicit transient-host constructor admission. Tests verify exact selected fields/header/path/identity brackets (five GETs work/school, three personal), literal hostile markup, optional unknown values, no raw content/identifiers in routine reply or audit, serialized host receipt, scope/expiry/owner/tenant and ID mismatches, invalid/oversized/duplicate JSON, unexpected private fields, 401/403/404/429/redirect without retry, late revoke/revision change, grant encryption/CAS/tombstone and peer independence.

Actual authenticated normal owner Chrome + disposable loopback HTTP `.vance/studio-outlook-contacts-20261129-fixture-1/report.json`: six gates, three exact reviewed reads, 15 fixture GETs (12 identity, three selected metadata), no provider metadata in SQL/model, no automatic dispatch, one-use literal transient view including null/blank differentiation, 390px mobile without overlap, exact scope/revoke/rejoin retirement and peer preservation. Strict Chrome11→0 exit0. Six host workflow tests and six focused V8 tests passed, plus related transient/chooser/Contacts privacy regressions and cross-layer registry audit. Setup uses 8 exact scoped OAuth tests, 7 copied actual Windows DPAPI launcher tests, 63 shared Microsoft setup regressions, and 5 normal Studio provider-key launcher checks (Contacts-only key/no setup credentials, transient-only requirement, offline isolation and peer keys). No real Microsoft account, credential, consent, app registration, data, real request, purchase or native model was used. This does not establish live account reachability, account ownership or recipient authority.

Reproduce:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_outlook_contacts_provider test_pilot_outlook_contacts_connection test_pilot_outlook_contacts_setup test_pilot_outlook_contacts_workflow
```
