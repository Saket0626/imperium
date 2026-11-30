# Open Library — reviewed public ISBN catalog lookup

## What this is

One owner-selected public ISBN (ISBN-10, including a valid X check digit, or
ISBN-13 with 978/979 prefix and checksum) retrieves Open Library's selected
catalog record. The normal online owner Studio can open **Books & textbooks
→ Open Library ISBN lookup**. The exact composer request
`Read Open Library metadata for ISBN "9780140328721"` opens the same
preparation path; it does not send an internet request. Hyphens and ASCII
spaces in the entry are normalized for a visible exact final review.
A valid local review and a separate checked consent/confirm are required.

Fields shown are the selected OL edition ID, literal title, optional subtitle,
literal publication-date label, optional page count, up to eight author names
and four publisher names in supplied order, with exact reported/omitted counts.
Missing metadata is shown as not reported. This is not a unique-edition claim,
book availability or price, ownership/borrowing, citation-quality assessment,
or independent verification. An ISBN may be reused in a catalog. No general
search, purchase, preview, full-text, excerpt, cover or account endpoint is
invoked. No returned URL or content is followed.

## Provider contract

Official [Open Library API use and rate limits](https://openlibrary.org/developers/api)
describe the public low-volume API and anonymous one-per-second rate limit.
[Books API reference](https://openlibrary.org/dev/docs/api/books) documents
the exact ISBN keyed JSON shape and `jscmd=data` author/publisher metadata.
The chosen endpoint is a documented **legacy** API; future retirement must
disable this route rather than silently substitute an approximate work search.
The preferred search API produces work/edition-relative results and is not
silently used as a fallback.

One request: fixed HTTPS GET `https://openlibrary.org/api/books`, query
`bibkeys=ISBN:<canonical>`, `jscmd=data`, `format=json`. No account grant,
private contact, credential, cookie, proxy/environment credential, redirect,
retry or pagination. TLS verification remains enabled. No automatic refresh.
The default application-only user agent and conservative shared one-per-60s,
single-in-flight process gate keep this narrow human-triggered use low volume
without inventing the owner's contact info. A 429 enforces at least the
provider Retry-After and the local rate interval; 403 blocks further requests
in this process. No bulk backend or claim of production-scale entitlement.

Only exact returned key, exact ISBN in the corresponding identifier list,
and a canonical OL edition ID from the provider's book URL are accepted.
A contradictory returned edition identifier fails closed. Unknown response
fields never enter the output projection; the legacy metadata object may
contain unsolicited excerpts, links or cover/ebook metadata, so they are
ignored in the bounded response and never displayed or stored. No separate
book-content or media request is made. Bounded UTF-8 JSON (262,144 bytes),
unique JSON keys, exact content type, no compression, 20s bounded read,
revision/generation and authorization rechecks before dispatch, between
response chunks and before publication. Malformed, wrong ISBN, missing,
timeout, denied and stale replies do not become success.

The owner review is RAM-only, single-use, non-replayable, digest-bound to exact
session/scope/generation/request/material and expires in two minutes.
Normal local owner only; offline, crew/shared access, Company, hidden, new
turn/work, priority/mute, stale generation and retired frames cannot publish.
The ordinary model/tool executor has no authority here. The authenticated host
rechecks the review and normal scope before generic activity audit and sends
only the bounded temporary projection for at most 60s display. No ISBN, title,
name, raw body, review IDs or metadata are stored in messages, tasks, memories,
routine activity or browser storage. No real owner data/resource was used in
development. Public metadata is rendered as literal DOM text, never HTML or
links.

## Evidence

- 9/9 isolated Python provider and host-panel tests use actual disposable HTTP
  on loopback and verify exact one-request shape, checksum/format, no extra
  headers or redirects, no reuse, malformed/wrong-target rejection, projection
  and generic audit, cooldown, revocation, preview/approval, stale review and
  result retirement. No live Open Library request.
- 17/17 exact production JavaScript panel groups ran under V8, including input
  editing, distinct unchecked then checked confirmation, exact review binding,
  missing/revoked/hidden/private/offline/generation/timeout controls, bounded
  inert markup and display expiration. Host and in-app fixture verification
  are separate evidence.

Run:
```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_openlibrary_public_provider test_pilot_studio_openlibrary_public test_pilot_studio_public_research_intent
```

### Actual integrated Studio fixture

Source-pinned authenticated Chrome, `.vance/studio-openlibrary-isbn-fixture-20261202/report.json`,
completed all six stages with exit 0, exact 12 source files unchanged and
strict owned browser close. The normal Studio composer retained the original
formatted ISBN until its exact local suggestion opened the normalized entry.
Zero provider requests before separate checked confirmation; exactly one GET
was captured at the expected HTTPS origin/route with fixture HTTP 200 JSON.
The displayed record retained literal synthetic markup as text, the canonical
edition ID, exact publication date and page count, 8 of 10 catalog author
entries (2 omitted), provider/publisher fields, and a 60-second temporary
display. No real HTTP, owner data, model invocation, tasks, memory, external
work, retry or durable ISBN/metadata/confirmation IDs; Stop removed the
ephemeral view and End closed the session. Actual 390px review/result
screenshots have no horizontal overflow and were visually inspected.
Provider, no-credential network policy, and source contract are fixture proof,
not live Open Library availability or an owner-connected account.

Final related suite: 54/54 Python tests (4.920s), including existing NWS,
Wikipedia, Crossref and composer paths. Ten new focused Python tests;
20/20 exact new V8 groups with the existing producer source and provider
validator, and existing public-research suggestion suite 5/5.
Run the actual disposable Chrome workflow with:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_openlibrary_public.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-openlibrary-isbn-fixture-NEW
```
