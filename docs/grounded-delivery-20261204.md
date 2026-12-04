# Delivery checkpoint — first value, grounded dialogue, voice and scale (2026-12-04)

## User-facing changes

- **Connect → Check unread mail → select an email → read it.** In the
  authenticated normal owner Studio, a saved Gmail read scope exposes an
  explicit first-use shortcut. It prepares the exact bounded query
  `in:inbox is:unread`, up to five messages, headers only, zero model
  calls. The existing fresh review and provider dispatch remain separate.
  The verified header result exposes selectable subjects, not developer
  IDs. A selected message must belong to the current verified exact
  search, current owner/session, exact source digest and 900-second
  freshness window; the next review is for that exact message ID. It is
  a new read approval, never an automatic read or send. The visible chat
  labels the explicit selection naturally; the durable command remains
  exact. Stale grant, missing Gmail scope, fake digest, unlisted message
  and old result are refused. Scope is independently checked at actual
  read approval/dispatch by the established host.
- Actual authenticated Chromium with disposable mailbox and OAuth callback:
  desktop/mobile first-turn, consent denial, cancel, retry, only one
  published grant, automatic new private session, up to five header-only
  review, exact selected message review, two GETs for list+metadata and
  one GET for full selected message, zero model calls and sends. No
  provider read before either approval. Proof:
  `.vance/google-inbox-complete-20261204-023237`.
- The actual local Qwen dialogue probe misinterpreted slang "cooked" as
  polished/prepared. The existing exact fast path now admits only explicit
  standalone informal dictionary questions about eight curated terms
  from the supplied playbook (versioned reference provenance, not an
  ordinary-conversation reply lookup). Ambiguous/mixed requests remain
  generative. The exact failed example now returns the relevant definition
  through both SMS/voice fixture routes with zero model calls.
- A second actual raw model defect fabricated attendance and past outcome
  in a requested neutral draft ("everything went well", "I really enjoyed
  the session", "what we covered"). Existing actionless prose guard
  previously let it through. A conservative bounded past-outcome rule
  now withholds these unsupported claims, preserves the exact supplied
  literal claims and neutral drafts. No model prompt promotion.

## Actual model-owned conversation experiment

Same pinned local Qwen3-4B, real ChatReasoner, eight distinct dialogue
development cases, both arms, alternating order, no fictional provider
receipt injection. Candidate v3 is a short grounded delivery addendum,
not a new production model or a weight change.

| Metric (raw predeclared gates) | Baseline | Candidate v3 |
|---|---:|---:|
| Cases passed | 6/8 | 7/8 |
| Median latency | 15.437 s | 15.703 s |
| Median words | 23 | 21.5 |

Actual readiness 100.953 s. Candidate improved specific empathy but had
one 59.703s frustration response and a **semantic fabricated-draft
regression that the initial regex did not catch**. Both arms missed slang.
Neither raw gate nor actual judgment establishes promotion quality.
Retain unchanged raw report
`.vance/grounded-dialogue-dev-20261204-022051/report.json`,
SHA-256 `442a01d803e70f8bf6cd09a68620b2a7b1afcb3a33d94a8e679206f640264861`.
The model process was reaped, port closed; production prompt unchanged.
The false draft is a new regression fixture, not an excuse to rerun
or tune the independent eight model-dialogue holdouts or original fifty
mixed-layer holdouts prematurely. No paid provider or actual owner data.

## Voice/cadence evidence and limitation

Actual pinned local Silero VAD with existing synthetic Pocket audio,
30 cases (three repeats). Six intended adaptations detected, zero misses;
three false adaptations on **unflagged synchronized overlap**, meaning
mono input cannot establish reliable source/speaker count. First expected
cue at median 2.4s audio; offer p95 max 0.070ms and worker readiness p95
max 5.972ms, measured synthetic code-path timing, not hearing. Do not
deploy this sidecar on an unverified owner microphone, infer emotion or
promote it to a default. Retain
`.vance/acoustic-cadence-audit-20261204-022118/report.json`,
SHA-256 `48059ecd6c10861da640f344791caada3570e572002bf6716a81766414dceff3`.
Hume actual independent protected keys, entitlement/$0, retention and
real audio consent remain gated; the existing independent local voice
and human rater are unaffected.

## Multi-owner scale evidence

Reusable queue experiment: actual local Store, 64 synthetic verified
owner accounts, 256 distinct new turns and 9,600 synthetic terminal
historical rows; actual duplicate/conflicting receive checks and four
concurrent workers, two original and two candidate-index runs. All
1,024 claims across the four matched runs had correct account and
single terminal fixture outcome; no duplicate or remaining waiting/running,
no network/model/real business action. Baseline 83.12 and 87.19 tasks/s;
candidate account/state/due index 84.45 and 73.63, account status lookup
median 0.019–0.022ms vs 0.052–0.054ms. Candidate index not promoted:
sub-millisecond lookup gain did not improve write/claim throughput
consistently. This is a local journal benchmark, **not production
concurrency, actual conversation throughput or 100,000-user scale**.
Report `.vance/pilot-queue-scale-20261204-022330/report.json`,
SHA-256 `488726d059070b3988ccf8c7041632364cdce659e965e7ef81df45d9cd9003db`.

## Verification and remaining actual gates

Prior 351 integrated delta tests and 568-runtime-path snapshot audit
remain separate evidence; later 166 related source tests passed in
66.086s before the final selected-header extension. Final selected
Gmail unit/browser tests pass, including timestamp rounding, source
freshness while session remains current, partial scope, wrong digest,
wrong ID and revoked grant. Source package and exact committed fixture
acceptance are separate gates. No live carrier request; original uncertain
SMS and Bandwidth 403 remain intact. Native iMessage/RCS, real handset,
real Google consent, real Hume access and human listening/comfort still
require their independent real-world acceptance. $0.

## Browser timing and immutable archive reconciliation

Actual source-pinned Chromium, authenticated local host, synthetic Google
OAuth and HTTP: denied/cancelled consent followed by one saved grant;
three exact fixture GETs, zero model calls during the inbox interaction,
zero sends and zero actual provider requests. Click to readable approval
card: unread search 222.9 ms, selected message 212.4 ms (one measured run;
not external OAuth/network latency). Same-identity reconnect was also
verified separately. Browser timing evidence:
`.vance/google-inbox-timed-proof-20261204-023709/report.json`, SHA-256
`6566ddc42152d9c82fed4c5e0097a89a8dcae3b433731dc5d36a36f13effe3e9`.

Original exact commit `5423211196f71ccf81f94377fd0f44a7eeed6345`:
570 runtime files matched wheel bytes, exact wheel import passed; 451
fixtures in 168.462s, one failure, no errors or skips. Windows Git archive
export converted generated LF artifacts to CRLF, breaking the exact data
reproducibility assertion. Retain original failing report
`.vance/grounded-release-archive-20261204-023551/report.json`, SHA-256
`a39de309a81ea9247b13e2a10877c53b1497673a21510939b2b5cf0e3edb1a6c`.
Corrected in `26acb30ae2a8d5bd17d741fe6360dc0d5c7761f0` with explicit LF
attributes for generated JSONL, manifest and generated few-shot Markdown.
Archived few-shot and training bytes independently matched local generated
artifacts; no change to the assertion or production runtime.

Corrected exact archive: **451/451 passing, no failures, errors or skips**
in 181.919s across 29 modules. Offline wheel built in 2.313s,
570 packaged runtime files matched source bytes; fixture execution
imported the exact wheel and Windows launcher interpreter proof passed.
Wheel SHA-256 `48a23498a31b0d2a32fe6251e41c8e781aef59dbd9ecdd8280fc8f8801b4bd29`.
Report `.vance/grounded-release-archive-fixed-20261204/report.json`,
SHA-256 `165522e75ec1fde8ee847b35b015ed2499519418bae5499236050c216ad15325`. This is a scoped
immutable release gate, not a repeat of the earlier 4,345-case full suite. $0 actual spend.
