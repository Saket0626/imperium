# VANCE full-system quality audit — 2026-12-04

## Scope and evidence boundary

Inspected the current checkout and the actual remote main
`4529467a2a644a3e9d0135e28662d38917731667`. This was a direct owner-requested
quality batch while the separate long-running goal remained paused. The
working tree already contained in-progress changes. The audit preserves those
changes and does not silently call them an immutable pushed release.

This pass inventories every packaged path and parses every Python module,
validates static routing, builds the exact current source snapshot, reviews
cross-cutting product contracts, and exercises high-value related behaviors.
It is **not** a claim of manual exhaustive review of every line, complete
coverage, live service readiness, a measured 20× improvement or acceptance
of the full VANCE goal.

## Recovered full regression and resolved defects

The previous exact committed package `49d172c89d371b40ce6d2878a152d712aa025c58`
full sweep completed: 4,345 cases, 1 failure instance, 1 error instance,
9 skips, elapsed 17,332.571 seconds. Original immutable report
`.vance/full-pilot-archive-49d172c8-20261202/report.json`
SHA-256 `21d25bf44e84008cd3363fcc60b1e95d3e70c627f6fc7510134dfe90ef85828c`.
The failing instances are preserved, not counted as a full pass.

| Finding | Corrective change | Acceptance |
|---|---|---|
| Last trial carrier turn had exhausted redirect budget; local worker's ordinary 200ms join could race slow journal work, including duplicate callbacks | Final admitted turn may wait read-only for up to 1.5 seconds outside write transaction. Original and duplicate signed webhooks observe the same turn. No ninth hop, no deadline/epoch/authorization expansion. On timeout, no late result published. | Reproduced pre-fix with 350ms delayed exact 2+2 and concurrent duplicate (different interruption messages). Post-fix both return verified same answer, 8 exact links, no model action. Separate held worker timeout proves interrupted/null reply, no extra hop or model/action. |
| Long-run ignored-watch fixture changed monotonic clock after session had already acquired a real-time expiry | Inject one synthetic monotonic clock at construction of that fixture, not a production lifetime relaxation. | Exact paced 12s watch, one watch-ended, no transcript or history/task. |
| Google consent setup used local name 'available', shadowing the imported model readiness function in a completely different Studio lane | Rename to purpose-specific google_setup_available; preserve actual readiness function and scope checks. | Full pilot lint clean; existing reference shelf/extract tests and six-stage actual authenticated Chrome proof pass. |
| Broad UI fixture duplicated a static file map and omitted the actual review deadline script, silently invalidating its approve click | Static route inspector derives fixture map from the exact production AST; only voice.js remains its intentional callback seam. Reject invalid paths/duplicates/unserved resource. | Initial full UI fixture failure preserved; same complete fixture passes after mapping repair, including actual deadline-bound review, profile controls, setup/audio cleanup, context retirement and mobile. |
| First-time Google chat consent was discoverable only when typing the right request | Current normal verified owner session with configured consent and known disconnected state now surfaces the existing first-turn composer shortcut. Shortcut only fills text, never begins OAuth or a read. | Actual Chromium desktop/390px; separate Send and consent click, denial and cancel preserve grant revision, successful callback publishes once and auto-restores fresh session. Exact reviewed Gmail read afterward performs one fixture GET, no send. Already-connected reconnect browser fixture does not advertise the first-time starter. |

## Cross-component verification

- Current-source sanitized 351-case delta suite passed in 143.347s across
  voice/transport, Google, reconnection, tip quick reply, Shifts, exact read
  providers, cadence, directory and registry, launcher, Essential reminder
  monitor, reply evidence, profiles, conversation exit and playbook.
  `.vance/whole-system-delta-20261204-020306/fixtures.log`, SHA-256
  `26bf993c84bb2896f0ab7a02728424227bd5b783014080c41b4b87131b9e0bdf`.
  It predates later targeted correction tests; it is not a current complete
  4,345-case sweep.
- 13 further Studio snapshot/reference extraction/shelf unit tests, two
  asset-contract tests and two final-carrier-link tests passed.
- Actual authenticated browser runs: reference extract (six stages),
  Microsoft Shifts (five stages, six exact selected GETs), literal reader
  (six stages, native system playback callback but not verified hearing),
  Google first value and same-identity reconnection, native Tk reminder
  monitor → Essentials (four stages), workspace overview (six stages,
  minimum 44px controls/no mobile overflow), repaired full UI fixture.
- Full active pilot `ruff check prototype/imperium/pilot` passes. Broad
  runtime undefined-name/unbound-local/syntax checks pass. Legacy non-pilot
  Python still has 558 lint findings (430 E701, 105 E702, 9 E402, 8 E731,
  4 F401, 2 E401); blanket style rewriting was deliberately avoided.
- Source snapshot audit parsed 489 Python modules, 7,521 functions and
  814 classes; includes 61 JS, 10 CSS, 3 HTML, five other bundled assets.
  All 74 static routes resolve, all 70 HTML-linked resources are served,
  duplicate aliases rejected. Exact privately built no-index wheel
  **568 runtime path byte matches**, actual import from wheel, source
  unchanged. Wheel SHA-256
  `619a8226650486f1e10dc4c7807b7c1dfe13b8cd68b49670c619b7c3ea14ac8e`.
  Inventory `.vance/product-snapshot-audit-20261204-020829/report.json`
  SHA-256 `59df7f1341f1010a73969288ebb00fca24ef9f2b7ceda1af2daf0a7515fbbcdc`.
  Current local tree **not** an exact committed archive.

## Product tracks: inspect across the whole system, not a single metric

| Track | Currently evidenced | Outstanding highest-value acceptance |
|---|---|---|
| Conversation, personalization and model | Versioned existing Qwen reasoning and three wording profiles, 720 synthetic examples, 74 additional stateful targets, 90 negative pairs, ten golden and 50 sealed prompts; shared exact factual fast paths | Matched model-owned conversational evaluation, then independent host-owned action/receipt evaluation. Prior larger prompt 6/12 vs 7/12 and slower, so do not promote. Improve grounding and real latency before training or swapping weights. |
| Trustworthy work | Independent review, exact payload/receipt, cancellation and privacy regression fixtures; first Google sign-in-to-read browser path | Live owner Google official consent/scoped read and one separately reviewed real action when expressly authorized. A fixture cannot establish provider uptime or actual completion. |
| Connector breadth | 48 independent read families, 74 registered read operations, Google action family (8 registered operations), 49 scoped directory surfaces. Shifts new exact read verified in disposable provider. | Better action-value depth and provider consent for high-use services, then additional distinct tested connectors toward 100+. Do **not** count a declared connector or a metadata operation as a live user account. |
| Messaging | Signed transport and cross-channel fixture continuity; final trial local latency race corrected | Dedicated handset: unresolved Bandwidth Build Messaging 403; original uncertain send remains un-retried and unchanged. Carrier explanation/fix or separately authorized eligible transport is required. Telegram remains app fallback; native iMessage/RCS require their own permitted infrastructure and real handset evidence. |
| Voice, speech and Hume | Native local digital playback and interruption fixtures, analysis adapters/opt-in and bounded cues, audited scope/expiry. Local cadence tests passed. | Actual owner mic/hearing and comparable clean/noisy speech timing/quality; independent Hume product access, current retention conditions, explicit real audio consent and verified $0 entitlement. No claimed subjective, live or clinical quality from digital playback. |
| UI/onboarding | Contextual setup starter, actual secure review boundary, denied/cancel/retry, verified-read browser fixture; workspace/mobile/panels test coverage | Optimize ordinary use from actual user sessions, not a succession of new panels. Setup remains one user request + official provider consent; first useful verified result should be immediately reachable. |
| Offline, companionship, habitat and dry-crew | Actual offline literal/native text playback controls, priority mute, reminders and Essential monitor; existing private/reconnect/no-replay fixtures | Real user comfort/agency evaluation, authorized human-contact and isolated crew analog tests. No flight, marine, medical or clinical authority. |
| Packaging and operations | Complete current snapshot inventory and byte parity; 351 targeted source cases; previous full archive two defects addressed | Exact coherent committed package full regression and representative repeat benchmarks. Leave unresolved tests and unrelated work recorded; never silently declare skipped cases passed. |

Local runtime metadata checked: VANCE scheduled task remains Disabled;
SMS per-24h cap 0; public origin absent; public bind disabled. No
new live provider credentials, consent, external effects, paid request,
or publicly exposed service. $0.

## Reproduction

Set PYTHONPATH to 'prototype;prototype/tests;ops' and use the existing
fixture interpreter. New reusable checks:

- `ops/audit_product_snapshot.py --output .vance/<new-audit-directory>`
- `python -B -m unittest test_studio_asset_contract`
- `test_pilot_voice_service.VoiceServiceTests.test_trial_call_shares_redirects_across_slow_turns_and_a_fast_followup`
- `test_pilot_voice_service.VoiceServiceTests.test_exhausted_trial_link_has_bounded_wait_and_cannot_publish_late_result`
- `test_pilot_voice_interruption.WatchTransportTests.test_ignored_watch_is_bounded_and_has_no_transcript`
- `ops/test_voice_studio_google_connect.py --chrome <existing Chrome> --output .vance/<new-proof-directory>`
  plus --reconnect to test saved same identity.
- `ops/test_voice_studio_ui.py --chrome <existing Chrome> --out .vance/<new-proof-directory>`

Browser evidence: `.vance/google-connect-ready-proof-20261204-021318`
includes first-turn desktop/mobile, consent, denial, authorized connection
and exact reviewed GET result. Other proof directories named
`audit-reference-extract-20261204-020644`, `audit-shifts-20261204-020644`,
`audit-literal-reader-20261204-020644`, `audit-google-reconnect-20261204-020644`,
`audit-reminder-monitor-20261204-020909`, `audit-workspace-20261204-020909`
and `audit-full-ui-reconciled-20261204-021104`.

The full objective is still incomplete. The next checkpoint is an exact
reviewed product release and its clean package regression, while
continuing independent voice/model quality and user-facing workflows.
