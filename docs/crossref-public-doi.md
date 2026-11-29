# Crossref exact public DOI metadata

In normal owner Studio, open **Connections → Public research → Public DOI
metadata**, enter a bare public DOI, review it locally, then acknowledge and
confirm the exact public transmission. The result is a temporary literal
bibliographic view, not the paper, a research summary or independent
verification of any claims. It does not use a model, connect an account or
send anything before the explicit confirmation. Offline and Company do not
have this public lookup. Stop, new input, context changes or End retire it.

## Official evidence and limits

Checked November 30, 2026. Crossref's [REST API overview](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) describes public metadata access without registration and states the metadata is generally reusable; abstracts may have separate copyright. Its [access and authentication documentation](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/) identifies the free unauthenticated public pool, an optional contact-identified polite pool, and paid Metadata Plus. The [July 21, 2026 rate update](https://community.crossref.org/t/refining-rest-api-limits-for-improved-stability-and-reliability/16137) distinguishes single-record public requests (5/s) from list/filter requests (1/s); public concurrency is one. The [official tips](https://www.crossref.org/documentation/retrieve-metadata/rest-api/tips-for-using-the-crossref-rest-api/) recommend minimizing selected fields and request repetition, and [Crossref's public-pool description](https://community.crossref.org/t/rest-api-pools-which-to-use-and-when/15317) notes that the provider can log IP and request contents. This slice uses public access, one selected DOI per reviewed read, and no owner contact identifier, token or paid product. The initial isolated adapter stage used no actual lookup or account; the later single public probe is recorded below.

The direct `/works/{doi}` singleton returns an entire record and does not support the field selector, as explained by [Crossref's support response](https://community.crossref.org/t/how-can-i-only-return-a-few-metadata-fields-instead-of-all-of-them-when-i-look-up-a-doi/4798). The safer documented alternative is a fixed `/v1/works` list endpoint with [exact `doi` filter](https://www.crossref.org/documentation/retrieve-metadata/rest-api/rest-api-filters/), `rows=1`, and field selection `DOI,title,author,issued,container-title,publisher`. Verify both exact result count and returned DOI; no title search, fuzzy matching, pagination, alternate agency or DOI-resolution follow-up. The [provider response schema](https://github.com/Crossref/rest-api-doc/blob/master/api_format.md) describes the deposited title array, contributor names, container/publisher and partial issued date (earliest print or online publication). Missing fields are possible and remain unknown. Author objects may contain affiliations, ORCID, roles and other data even under the `author` field selection: these are discarded, not claimed absent on the wire. No abstract, full-text, references, paper content, affiliations, author contact info, links or claims are projected or followed.

## Isolated adapter contract

- `crossref_public_provider.py` / `crossref_public_plan.py`; `crossref.doi.get`, provider `crossref-public`, namespace `crossref-public-doi`, **not an account integration or protected credential grant**. A bare DOI in the [documented modern Crossref syntax](https://www.crossref.org/documentation/member-setup/constructing-your-dois/) is canonicalized to lowercase, prefix `10.` + 4–9 digits, ASCII alphanumeric plus `-._;()/` suffix up to 200 characters, no empty/dot traversal segments. Unusual historical characters, URLs, percent escapes, query delimiters, whitespace and inferred DOI are unsupported. Don't silently strip punctuation, guess identifiers, or transmit a DOI obtained from memory/model without explicit owner review.
- `admit(session_id,scope,generation,{"doi":...}, public_doi_reviewed=True, now=monotonic())` is a trusted local host's 120-second, one-use, RAM-only admission, independent of all provider scopes, with a unique review ID. Host must establish that the user intentionally submits the selected public DOI, including disclosure of its transmission and associated provider logging. `CrossrefDoiConnector(admission,user_agent,shared_rate_gate)` performs exactly one fixed GET with only the DOI filter, rows and selected fields. Fixed nonpersonal app user agent; no API key, billing/registration, user contact parameter, cookies, proxy/environment credentials, redirects or arbitrary URL. One start per five seconds and one in-flight request per shared process; validated optional limit headers can only slow this gate. A 429 applies at least 60-second local cooldown and valid Retry-After; 403 blocks further automatic use of this process gate. No retry, background request or refresh. Bound streamed decoded JSON at 256 KiB, 20-second operation checkpoint budget and bounded connect/read timeouts. Cancellation/expired admission/clock reversal checked before transmission and while receiving, and again before returning projection. Socket cancellation is bounded by the underlying connect/read timeout; no instantaneous cancellation claim.
- Positive list response must be `status=ok`, `message-type=work-list`, `message-version=1.0.0`, total results exactly one, one record with exact canonical DOI, no unexpected top-level work fields or continuation. Zero results / 404 is unavailable in this exact Crossref lookup, not proof that the DOI is invalid or absent in every agency. Literal first title and container title (up to 768 UTF-8 bytes each), counts of deposited titles (not all displayed), publisher (up to 512 bytes), issued year (or unknown), first eight author entries in deposited order, each given/family/group name (nullable, up to 256 bytes each), exact reported and omitted author counts. Missing authors distinct from explicitly empty list; no fabricated author or year. Oversized/malformed projection fails closed. Markup stays literal text, never HTML or clickable links.
- `receipt_matches(admission,args,evidence)` checks the review ID, exact scope/generation and DOI, plus the entire closed projection. `transient_display(operation,args,evidence,now=...)` emits provider source, DOI, record, observed UTC retrieval time and a 120-second local display expiry. That expiry is a local privacy/fresh presentation bound, **not** proof the publisher's record is current or accurate. No paper was accessed; these are publisher/depositor metadata, not an independent fact-check or citation-quality/retraction/open-access determination. The generic `durable_audit_receipt` excludes DOI, metadata, names, counts, review ID and raw payload; routine reply has no source text. No persistent source cache or inference.

## Host integration gate

Later use the same explicit, normal owner, review-gated public-read pattern as NWS rather than modifying the credentialed ReadProvider registry, adding a fake connected account, or exposing a general web/model tool. The current fixture-only adapter has no live host route. Use exact local owner confirmation, one-use current scope/session/generation, shared rate gate; no private/Company/crew/offline provider call, no retries, no automatic lookup for pasted DOI, no stored DOI or output in conversations, memories, browser storage or routine logs. Recheck slot and current authorization before each boundary and while presenting, retire on turn/mute/private/end/hidden/expiry. Keep record labels and content inert literal DOM text. Actual provider eligibility/shape, host integration and user consent remain separate acceptance gates. Public-pool rate limits are not a production-scale capacity guarantee or an entitlement to upgrade/spend.

## Verification

Eight initial disposable HTTP fixture tests cover exact selected GET, no credential/URL traversal, one-use admission, exact DOI and list verification, unknown fields and bounded projection, unexpected abstract/links, malformed/duplicate/oversize/redirect responses, timeout/revoke, rate cooldown/concurrency/403 and tampered receipt. No real DOI request, account, credential, external write, paid call or model inference occurred in those fixtures.

Four additional host review/retirement tests and 17 exact production-panel
V8 cases passed. Related Crossref/NWS regression: 28 tests in 2.369s;
NWS existing 16 V8 cases, saved briefing five and schedule controls seven
also passed against integrated production source. Browser fixture
`.vance/studio-crossref-public-fixture-20261130/report.json`: five actual
authenticated Chromium stages, no request before separate consent, one
captured exact GET, literal markup, 8/10 authors with 2 omitted, transient
60s display, generic audit, no saved DOI/content or task/model/provider
access, 390px no overflow, strict closure, eight monitored source hashes.

**One actual public read:** a distinct authenticated disposable Studio
session used the public DOI published by the [original APS article record](https://journals.aps.org/pr/abstract/10.1103/PhysRev.47.777),
not a real owner's search or private identifier. Zero HTTP before the
exact reviewed confirmation. One actual bounded HTTPS GET returned HTTP 200,
JSON, Date header present, 812ms. The exact returned title, all three author
family names and publication year 1935 matched the independent publisher
record; no paper/abstract/link was requested. Retrieved at
2026-11-29 19:09:42.975 UTC, three of three authors, no omissions, 60s
temporary display. Generic audit only; no durable identifier, title,
confirmation IDs or other work; no credentials, model, carrier or spend.
Strict owned Chrome closure and eight source hashes unchanged. Original
report `.vance/studio-crossref-public-live-20261130/report.json`. This is
one historical live public metadata retrieval, not continuous availability,
an owner-connected app, or evidence about paper claims.

Exact source-only archive `4fd9449e155c2b942b22301f1e15d99acc6ac785`:
366 runtime byte matches, exact wheel import, 36 related tests in 11.927s,
2.500s build; wheel SHA256
`35ec0837215e0cc33a1f207b90c8f6260cea34973db3b5bc4d83492f6845729a`.
Report `.vance/archive-crossref-public-20261130/report.json`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_crossref_public.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/crossref-fixture-NEW
# Explicit one-read live research probe; never part of offline tests:
.\.venv\Scripts\python.exe ops/test_voice_studio_crossref_public.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/crossref-live-NEW --live-synthetic-doi
```

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_crossref_public_provider -q
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/crossref_public_provider.py prototype/imperium/pilot/crossref_public_plan.py prototype/tests/test_pilot_crossref_public_provider.py
.\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/crossref_public_provider.py prototype/imperium/pilot/crossref_public_plan.py
```
