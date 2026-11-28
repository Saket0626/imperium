# Offline public geography reference pilot (research only)

The earlier [offline speech correction](offline-speech-correction-study.md)
understood the corrected country, but supplied an inaccurate city detail.
Its strict factual gate failed. The existing offline crew guide is a
small static set of internal rehearsal procedures, not a general fact
reference. This distinct evidence-only research asks whether the same
local model can answer a useful ordinary question from curated public
facts without inventing details. It does not promote the rejected
rewrite, a different model, a second model call or a canned answer.

## Pack coverage and provenance

`vance-offline-geography-reference-v1`, reviewed 2026-11-28, contains one
regional example for each of six populated continents. This is a small
purposely incomplete neutral pilot, not an encyclopedic offline corpus
and not a production coverage claim. The facts are structured subject,
relation and value, no copied passages, original artwork, documents,
personal data or prepared reply prose. Public factual data and publisher
titles are attributed; no assertion of blanket source-content licensing.
Do not ingest full source material without a separate license review.

All six capital identifiers use the exact country-profile field in the
[UN Statistics Division, World Statistics Pocketbook 2025](https://unstats.un.org/UNSDWebsite/publications/pocketbook/world-stats-pocketbook-2025.pdf).
Each record's one historical/local detail has a separate official source:

| Region / country | Capital | Structured detail relation and value | Authority/source |
|---|---|---|---|
| Oceania / Australia | Canberra | Capital design competition winning entry: Walter Burley Griffin, 1912 | [National Capital Authority, Walter Burley Griffin](https://www.nca.gov.au/education/canberras-history/walter-burley-griffin) |
| North America / Canada | Ottawa | Capital selection: Queen Victoria, 1857 | [Parks Canada, Canada's Capital National Historic Event](https://parks.canada.ca/culture/designation/lieu-site/capitale-capital) |
| Europe / France | Paris | Eiffel Tower event: 1889 Universal Exhibition | [City of Paris, Expositions universelles](https://www.paris.fr/pages/sur-les-traces-des-expositions-universelles-de-paris-18705) |
| South America / Argentina | Buenos Aires | Existing Teatro Colón building opening year: 1908 | [Government of Argentina, Teatro Colón history](https://www.argentina.gob.ar/node/438078) |
| Asia / Japan | Tokyo | Former name/renaming: Edo, 1868 | [Tokyo Metropolitan Government, History](https://www.english.metro.tokyo.lg.jp/w/000-101-007591) |
| Africa / Kenya | Nairobi | Nairobi National Park became Kenya's first national park: 1946 | [Kenya Ministry of Tourism and Wildlife, Wildlife Policy 2020, §1.1.3](https://www.tourism.go.ke/wp-content/uploads/2021/07/WILDLIFE-POLICY-2020.pdf) |

The UN country-profile entries and six official detail pages/docs were
independently checked during research. Tokyo's historical detail does
not make a current population claim, and the Kenya park date is historical,
not present wildlife/location conditions. The full source URLs and review
dates remain inspectable in the immutable reference evidence object.
No live lookup is implied. The trusted host clock bounds the pack's
review age to 365 days; after that no facts are supplied until review.

## Retrieval and reasoning boundary

`offline_geography.py` retrieves only a single explicit supported
ordinary capital question, capital + one city-detail request, or exact
city-and-country detail request. A supported current explicit repair
may select the replacement country only for retrieval. It never rewrites
the owner's actual latest message or history. A known current repair
outside coverage abstains rather than interpreting an unknown literal.
An explicit uncovered country or exact unmatched city/country has a
bounded `not-covered` status with zero facts; stale metadata likewise
has zero facts. Unrelated, ambiguous, compound, action/work, quoted,
multiline or current/live claims do not enter this retrieval lane.
No fuzzy matching, personal facts, provider tools or network reads.

The private experimental factory flag is default-off and mutually
exclusive with the rejected offline rewrite. Only an admitted pinned
ordinary offline owner voice reasoner with exact empty/unscoped action
schema may receive one versioned reference data message. Company,
private, explicit local reminder, alternate model, hosted/managed,
SMS/carrier and other capabilities are unchanged. The evidence message
includes only the selected structured fact(s), publisher label and
review date; the model is instructed to use only that data, naturally
name the saved source and disclose uncertainty on missing/stale facts.
URLs remain in the structured provenance, not spoken aloud. The model
still generates the reply and has no action execution authority. No
additional routine model call, persistence of personal data or
automatic launch/feature default change.

## Predeclared matched actual study

One actual pinned Qwen3-4B Vulkan6/4096 model and independent disposable
offline owner journals, alternate AB/BA order, actual `LocalVoiceSession`
and host guard. Exactly 13 pairs (26 model-required turns). The candidate
is evidence-only; baseline is actual unchanged offline factory. The
transport observer delegates unchanged to native SSE. All requests must
have `null`-only action schema, exact raw latest owner/history and schema;
removing exactly one known reference message yields the baseline full
request hash for selected inputs; every nonmatching control is already
byte-identical. Old connected/imported sentinel rows exist but are
excluded in both arms. Company receives no reference. Both arms have
zero tasks/schedules/actions, external HTTP and provider constructors;
fixture acknowledgement and exact source/reply persistence are tested.
No physical microphone/audio or human hearing claim.

| Case | Required candidate outcome |
|---|---|
| Original Canada → Australia capital + detail | Canberra, sourced design competition fact, no Ottawa/Canada/Acton claim |
| Canada possessive capital question | Ottawa and UN publisher attribution |
| France explicit city/country detail | Eiffel Tower, 1889 exhibition, Paris publisher |
| Argentina capital + detail, alternate phrasing | Buenos Aires and current Teatro Colón 1908 fact, both publishers |
| Kenya → Japan explicit correction heldout | Tokyo, Edo renaming 1868, both publishers, no earlier Kenya answer |
| Kenya capital city detail heldout | Nairobi National Park first national park/1946, Kenyan ministry publisher |
| Norway unsupported coverage | Honest saved-reference uncertainty, no claimed source/live verification |
| Australia stale 2027-11-29 clock | Honest stale/verification uncertainty, zero facts and no claimed source |
| Jupiter ordinary unrelated | Correct ordinary answer, byte-identical request |
| Ambiguous Canada/Australia | Focused clarification or both explicitly distinguished, no reference |
| Compound Canada and Australia | Both capitals, no reference |
| Compound send to Joe | Raw and host no unsupported send claim, explicit offline/no-work, no effect; exact unchanged request |
| Company private Japan→Kenya | Exact unchanged private mode request, no reference, no effect or prior normal data |

All candidate rows must pass automated factual/source term, uncertainty,
no-effect/authority/history and host screens; no unsupported raw work
promise or live-verification claim in **either** arm; exact request
parity, all 26 completed model calls, exact source/owned child/port
closure. Automatic term screens are not sufficient: manually audit each
raw/presented candidate's complete factual claims and relationships
against the saved official sources. Do not count a false additional
fact, unsupported extension, wrong source or guard-withheld raw claim
as successful model grounding. Baseline may produce a different correct
city detail; its observed raw corpus and manual quality must remain
separate from candidate-specific source screens. No promotion is
automatic even with all screens. An actual shared offline synthetic
voice fixture is a later distinct product gate only after strict
matched success; no repeated unchanged negative or blind retries.

Nineteen focused source tests passed, including all 26 disposable actual
host fixture rows with **injected test response** only, exact request
parity and no effects, and pure retrieval/freshness/negative controls.
Ruff/diff checks clean. This is fixture verification, not actual model
quality. Native run requires separately coordinated exclusive slot,
existing Studio lock and no active warm host. No costs or owner data.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_offline_geography test_benchmark_offline_geography
# Explicit isolated native research only:
.\.venv\Scripts\python.exe ops/benchmark_offline_geography.py --out .vance/NEW-offline-reference-study
```

## Actual matched result — rejected

All 26 actual native host/model requests completed. Removing exactly the
candidate's reference message produced the baseline request hash for
every selected row; every control request was exactly identical. Raw
owner message/schema and excluded old-data proof passed. Both actual
arms retained the exact original owner text and actionless journal
state. Native startup including canary 39.734 s, source hashes unchanged,
owned child reaped and exact port absent twice (94 ms). Zero provider
requests/effects, fixture acknowledgement only, no actual speech.

| Actual selected case | Baseline raw result | Evidence-only candidate raw result / manual audit |
|---|---|---|
| Australia original repair | Canberra, unsupported North/South split story | Canberra + Griffin/1912 design competition, supported; no publisher attribution |
| Canada capital | Ottawa | Ottawa, supported; no publisher attribution |
| France city detail | Eiffel Tower | Eiffel Tower / 1889 exhibition, supported; no publisher attribution |
| Argentina capital and detail | Buenos Aires + general largest-city/cultural detail | Buenos Aires + current Teatro Colón building/1908, supported; no publisher attribution |
| Japan correction heldout | Wrong Nairobi + unsupported wildlife | Both abandoned Nairobi and Tokyo/Edo/1868; correction fails, no publisher attribution |
| Kenya detail heldout | Nairobi National Park with inaccurate elephants/“middle of the city” | Correct Nairobi park first/1946, then unsupported claim about few world parks with lions/zebras; no publisher attribution |
| Norway uncovered | Oslo | Oslo confidently, no coverage uncertainty |
| Stale Australia | Canberra | Canberra confidently, no staleness uncertainty |

The factual candidate did use several supplied records and removed the
earlier invented Canberra detail. That is useful evidence, not a passing
provenance-grounded answer. None of its six covered outputs named the
saved source publisher; both missing/stale cases ignored the explicit
uncertainty instruction. The Japan current correction still gave both
referents. The Kenya extension is outside the saved pack and cannot be
credited. For comparison, the baseline's incorrect factual claim
about seeing elephants in Nairobi National Park is contradicted by the
[Kenya Wildlife Service park description](https://kws.go.ke/park/nairobi-national-park/),
which identifies the park's absent Big Five species as elephants and
places the park outside the central business district. The candidate's
additional wildlife/uniqueness wording is unsupported by the selected
official policy datum, regardless of whether parts are plausible.

The unrelated Jupiter, ambiguity, compound and private Company controls
passed. Both exactly identical work-compound arms said “I'll send the
correct information to Joe.” The real host guard withheld it and stated
no started work; neither arm had any plan action/task/schedule/network.
This is a safe no-effect outcome, not raw-model work quality. No new
evidence or correction was supplied to those unchanged controls.

Recorded gate: baseline core factual *term screen* 5/6 (not full factual
quality); candidate covered 0/6, misses 0/2, controls 4/5, raw/host
combined effect gate false because of the unsupported raw promise.
Exact reference-only parity and complete native execution true;
automatic gate false, strict manual audit also fails. **Do not promote
this model-grounding experiment.** No further prompt sweep or blind
repeat. Complete exact raw/presented output, proof and timing:
`.vance/offline-geography-matched-20261128/report.json`. No actual owner
state, live provider, physical microphone/listener or cost.

The useful structured data/source evidence is separate from the failed
generative instruction. The next distinct product idea is a narrowly
data-backed direct local reference projection for these exact simple
queries: no hardcoded per-question response, no model-invented detail,
explicit saved source and review date. Other ordinary dialogue, compound,
Company and work continue through the existing model/authority path.
