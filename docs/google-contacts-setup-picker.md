# Google Contacts setup-only picker

## Why this exists

The exact Contact read path requires a Google Person resource name and its CONTACT source ID. An owner often knows the person's name but not those opaque identifiers. This isolated helper allows a finite, reviewed **setup** lookup to find candidate bindings. It is not a general assistant search tool, a contact importer, an alias resolver, authorization to contact someone, or an active provider grant. The current runtime capability remains one exact previously admitted `people.contact.get`.

## Official Google interface

- [People `searchContacts`](https://developers.google.com/people/api/rest/v1/people/searchContacts) is a GET to `https://people.googleapis.com/v1/people:searchContacts`, requiring `query` and `readMask`, with up to 30 results. It matches prefixes across several contact fields, not just names. This implementation requests only CONTACT sources and a limit of 10 actual results.
- [Read and Manage Contacts — search the user's contacts](https://developers.google.com/people/v1/contacts#search_the_users_contacts) describes an empty-query cache warmup and a delay before the real query (its example waits five seconds). The picker makes that warmup explicit in the same reviewed operation: one metadata-only result at most, discard immediately; wait at least five measured seconds while checking context/expiry; then one literal name query. Documentation examples use the same field mask for both requests, while this implementation minimizes warmup fields to metadata. Actual live acceptance must verify the narrower warmup behaves as expected; fixture proof alone is not a live freshness guarantee.
- [SearchResponse](https://developers.google.com/people/api/rest/v1/SearchResponse) returns result wrappers containing `Person` objects. No additional pages, continuation links or arbitrary endpoints are followed.
- [Person source and metadata](https://developers.google.com/people/api/rest/v1/people) explain merged data, resource changes and per-field source information. Every returned record must have exactly one valid CONTACT source and matching per-field source IDs, no deleted or linked/merged resources. A bad row invalidates the bounded search rather than silently selecting from an incomplete trusted-looking subset.

## Owner-local contract

`google_contacts_discovery.pick_owner_contacts(candidate, account_id, expected_email, subject, query, *, confirm_search, select_candidates, current, session=None, clock, monotonic, sleep)` is trusted setup code only. It accepts the finite Contacts-specific OAuth `TokenCandidate` from the existing closed desktop PKCE exchange, exact scope set (`openid`, `userinfo.email`, `contacts.readonly`), verified/pinned Google subject and expected email. It accepts no refresh token, arbitrary scopes, saved peer token or model proposal. The caller must hold the existing owner-worker lock and use the same live owner/route, namespace admission and revision fence as current Contacts setup; `current()` must be exactly true at each checkpoint. There is no grant manager, SQLite write, model call or actual recipient confirmation in this module.

1. Owner enters one literal name phrase, 2–80 characters including at least two Unicode letters. Letters/combining marks, spaces, apostrophes, periods and conventional hyphens are supported. Digits, emails, URLs, wildcard punctuation, newlines, bidi/control characters and leading/trailing whitespace are refused rather than transformed. Single-character names and unsupported punctuation can use the existing exact-ID path; this limitation is deliberate. The provider receives the exact typed string, not a normalized or model-rewritten query.
2. The initial private review contains the exact literal query, expected Google account/principal, read-only scope, warmup/search masks and bounds. It must receive explicit confirmation **before any HTTP request**.
3. Fixed UserInfo verifies the expected Google subject and verified account email, then one empty-query metadata-only warmup (limit 1) and bounded five-second wait, then one exact query with `readMask=metadata,names,emailAddresses,phoneNumbers`, `sources=READ_SOURCE_TYPE_CONTACT`, `pageSize=10`. Fixed UserInfo verifies the same identity again. Revocation, changed owner context, token expiration, timeout or any malformed/unrequested response aborts. No redirect, retry, refresh, arbitrary URL, write or pagination. The total network operation has a 45-second budget and 128 KiB response bound per reply.
4. Validate all result Person/source/field metadata (reuse exact Contacts read validation), including duplicate binding rejection. Because Google's query can match organization/address/etc., only candidates whose literal display-name phrase has the requested casefolded/NFC prefix at a word boundary can be selected. Disclose total returned count and excluded non-name count. If all 10 results are returned, indicate it may be capped; never imply that lower counts are exhaustive. The local candidate list is transient: exact resource/source pins, literal name, **masked** address/phone hints (at most three per kind) and field counts. No full email or phone value is returned, no provider primary/verified flags become preference. A raw display name is untrusted text; never render as HTML or interpret instructions in it.
5. Owner explicitly chooses one or more one-based row numbers from this exact review; no automatic selection even for one hit. None/empty tuple cancels without selecting. Reject duplicates, out-of-range or noninteger selections and recheck the owner/consent/expiry fence plus 120-second review limit. Return only the exact selected `ContactBinding` tuple to the trusted setup caller. No raw names, address strings, hints, query, result body or token in the returned selection or any durable data. Private review values are excluded from repr; callers must not persist or log them. Normal SDK/provider logs should remain disabled for the private setup process; Google receives the reviewed query and has its own provider-side data handling.
6. After selection, the existing exact metadata-only admission review independently verifies each selected resource/source and repeats the checks immediately before local CAS publication. Picker selection itself is not permission to read or send in the runtime. The local recipient/alias confirmation workflow remains separate.

## Guided local setup

`-PickContact` is an explicit alternative to the exact `-ContactBinding` option. It reuses the existing separate Contacts OAuth profile, key lifecycle, state/worker lock, initial read-only consent and final reviewed CAS. It does **not** put the typed name query on the command line (which could persist in command history). Run the launcher in a private interactive terminal without transcript logging; the picker prompts for the literal name, then confirms the intended Google account and separate `SEARCH READ ONLY` operation. The verified subject obtained after consent is pinned throughout the picker and subsequent metadata checks; a connected replacement must match its prior subject. The final `CONNECT` review still confirms the exact selected resource/source IDs. Expired/unselected/cancelled results never publish a grant.

```powershell
.\ops\vance-google-contacts-setup.ps1 -Account 'fixture-owner' `
  -PickContact -ExpectedEmail 'fixture@example.test' `
  -Config 'C:\private\vance-owner.json'
```

The example uses fixture names. Existing separate key/config requirements and explicit `-InitializeEncryptionKey` for empty state or `-ReplaceExisting` for an existing authorization are unchanged; both `-PickContact` and `-ContactBinding` together are refused. The picker prints only bounded literal names and masked hints in the private terminal; nothing is saved except explicitly selected pins after metadata verification. This is not a Studio/model/general lookup route. Live consent, client setup, provider behavior and account access remain independent gates under the $0 budget.

## Focused fixture evidence

`prototype/tests/test_pilot_google_contacts_discovery.py` (9 methods) exercises actual disposable HTTP mapping to the two known official endpoints (no Internet provider call), a virtual clock for the five-second warmup and review deadlines, exact literal/query/mask/source/limits, identity before and after, masked hints and explicit selection, no automatic binding, result bounds, non-CONTACT/merged/duplicate source rejection, malformed/duplicate JSON, rate limit/redirect/no retry, context revocation during the wait/search/review, token/review expiry and no search after an incomplete warmup. `test_pilot_google_contacts_picker_setup.py` (6 methods) verifies the full 11-GET consent-seam → picker → exact metadata confirmation/recheck → encrypted CAS path and refusal on changed source, changed context, no selection, invalid mode or prior-principal mismatch. The copied Windows launcher suite adds one method verifying the isolated picker flag, no query argument and mutual exclusion with exact binding. No owner credentials, owner state, provider writes, local contact import or spending.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_google_contacts_discovery test_pilot_google_contacts_picker_setup test_pilot_google_contacts_setup test_pilot_google_contacts_oauth test_vance_google_contacts_setup_launcher -q
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/google_contacts_discovery.py prototype/tests/test_pilot_google_contacts_discovery.py
.\.venv\Scripts\mypy.exe prototype/imperium/pilot/google_contacts_discovery.py
```

Combined source 55/55 passed (25.289s), including existing Sheets setup and
launcher regressions. Exact committed `013ae46e73f8520f370d8edccebd0e08d2277a02`
offline wheel matched 231 runtime paths, all 29 selected packaged discovery,
picker, exact setup, OAuth and copied launcher cases passed (15.915s). The
Studio guide now points to `-PickContact` and explains `-ContactBinding` as
the alternative; updated deterministic production V8 guide/privacy contract
passed. This is not an actual new provider-consent or live-search result.
