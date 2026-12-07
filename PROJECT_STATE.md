# VANCE project state

## Reversible one-hand inspection zoom

The F-22 showcase recognizes both directions of a five-fingertip zoom. An initial open or gathered pose arms after 150 ms. A reversal requires a coordinated change across at least three fingertip gaps that persists for 65 ms. Holding the hand stationary retains the current scale. A conventional pinch, two-finger point, second hand or tracking loss ends the gesture. The controlled-landmark browser check enlarged the view and returned it to 100%, then focused a blade and operated a display screw. The owner's webcam timing still needs a hands-on check. [Inspection controls and the route into the fan](research/engineering-simulation/README.md)

## F-22 exterior and interactive fan showcase

The local workbench now opens the supplied F-22 Blender artwork with 40,696 source triangles, four 4K texture maps and 18 selectable exterior regions. Either engine exterior opens an illustrative fan in the same scene. Its 31 selectable components include 18 blades, three leads and four removable display screws. Their geometry and arrangement are original display elements. The source archives and derived exterior assets live on the owner's machine. The repository includes the reproducible Blender conversion and interactive viewer.

Chromium exercised the exterior, wing, cockpit, engine, blade and lead selections, mouse and index-pinch screw removal, restoration, back navigation, five-fingertip zoom and two-finger pointing. The two new gestures used controlled landmark input. Browser photo replay separately exercised ordinary one-hand turning and two-hand zoom through the local tracker on the Raptor. All 18 workspace tests passed. Physical comfort and recognition of the new gestures on the owner's webcam are open. [Build and inspection controls](research/engineering-simulation/README.md)

## Pinch release and re-grab on the desk workbench

The owner flagged “pinch and hold” and “release one hand” in the latest trial (1,268 tracker readings). Median thumb–index gaps while the tracker reported an index grip were 0.13 and 0.15 palm lengths for the two sides. The previous release threshold was 0.52. The recording measures projected fingertip gaps and recognized state. It cannot date the instant the owner intended to let go.

The index grip now uses the observed contact gap to recognize a smaller opening across consecutive readings. A new closing movement re-arms the grab after release, and a sustained loose closure from a clear opening can engage navigation. A two-hand hold hands off on the same release evidence. All 17 workspace tests passed, including a tight/loose pair, a noisy sample, partial release, re-grab and interrupted tracking. Browser photo replay passed one- and two-hand manipulation, release and handoff. The revised partial opening still needs a physical desk check. [Local workbench](research/engineering-simulation/README.md)

## Two-hand zoom after the one-hand desk retest

The owner reported good one-hand control with slight delay and flagged both spread and squeeze in the latest run. The run ended manually after two complete rounds. During the first spread and squeeze, both grips stayed engaged on all 195 readings. Across both rounds, the rendered zoom changed direction 74 times among steps larger than 0.2%. Using confirmed draws alone gave five changes at a lower sampling rate. The second spread also included 15 readings with a rejected hand.

Two-hand scale, position and orientation now ease toward a single confirmed palm pair. A surviving hand opening and pinching again during occlusion keeps the pair paused. Four monotone zoom sweeps through the actual browser model showed 19 backward draws before the change, then zero and two in separate runs after the change. Median image-to-4%-scale response on 16 abrupt zoom reversals was 19 ms before the change and 51 and 44 ms in the two revised runs. The revised replay passed spreading, squeezing, release, handoff and a stalled tracker. One-hand tuning is unchanged. The revised pair controls still need a physical comfort and latency check. [Workbench and replay](research/engineering-simulation/README.md)

## One-hand motion during the two-minute desk trial

The owner reported erratic movement before reaching for the M key. Across six prompted turns, excluding the first 250 ms and 1.5 seconds on each side of every key mark, the drawn path reversed direction sharply in 69 of 120 eligible three-draw windows. Confirmed-only draws had zero in 34 eligible windows at their lower sampling rate. The trace includes instances where an image preview advanced the glider and the next draw returned to an older pose.

One-hand Orbit and Move now follow confirmed positions and interpolate each display frame. On the same four monotone photographic sweeps, rendered steps backward over 0.25° fell from 20 to zero. Median response to 16 abrupt reversals went from about 18 to 49 ms (revised p95 77 ms). Two-hand zoom still uses the fast preview. Future trials collect optional movement feedback after the camera stops. Physical comfort and perceived lag still need an owner retest. [Local trial and replay instructions](research/engineering-simulation/README.md)

## Two-minute repeated gesture trial

The owner completed all 24 on-screen commands in three identical rounds, with five seconds per command. The timer stopped the session 120.007 seconds after the first prompt. The completed trace contains 1,919 tracker readings, 890 glider draws and 12 user marks. Both turn directions and the outward spread were marked in every round. Median frame ages by round were 72, 71 and 76 ms. Magnification increased on all three spread commands. The first squeeze finished near its starting scale while the other two ended at smaller scales. Two earlier runs were ended with the finish button and are excluded from these results. Exact marker intent and physical motion-to-photon latency cannot be recovered from numeric telemetry alone. [Run and review a trial](research/engineering-simulation/README.md)

## Second live webcam gesture trial

The revised navigation trial completed all five phases with 467 readings, 293 draws and five user markers. Four qualifying firm navigation closures engaged on the first closed reading. The largest adjacent rotation was 14.8° (39.2° in the earlier trial, with different hand motion). Median frame age was 103 ms versus 107 ms previously. At the orbit mark a grip stayed active for all 23 preceding readings and their median frame age was 116 ms. The final marker followed ten readings out of twenty with at least one hand rejected.

The owner identified the three marks around 28 seconds as an attempt to keep zooming. Both grips had been active. One hand disappeared, the view acquired a one-hand rotation while scale held steady, then the tracker lost both hands. A new controller revision holds zoom through unobserved releases. Explicit opening still hands off to the remaining grip. The zoom curve now adds magnification at wide spans, with a reversible return and the same fine mapping around the centre. This revision awaits the owner's physical evaluation. Raw traces stay local.

## First live webcam gesture trace

A 40-second guided desk trial captured 443 tracker results and 279 glider draws. At least one hand was detected in 439 results. The median/p95 frame age was 107/142 ms, model inference was 78/105 ms, and the interval from a matched result to a draw was 24/44 ms across 228 matches. The largest adjacent draw rotation was 39.2°. The owner found two-hand zoom closest to usable and the interaction overall unsatisfactory. No moments were manually marked. The private numeric trace stays in the ignored local trial directory.

Eleven high-confidence open-to-firm navigation closures in this trace were followed by a confirmed grip one observation later, a median wait of 86 ms. The revised recognizer can use the first closed observation at appropriate camera cadences. One-hand orbit gain was reduced by 43.75% for both confirmed draws and optical previews. The original two-hand zoom mapping remains available. The predicted acquisition benefit needs a second physical run. [Live trial and review commands](research/engineering-simulation/README.md)

## Webcam response during an established grab

The desktop workbench now compares fingertip and palm texture in a small transient grayscale frame between landmark updates. Agreement produces a reversible draw of the assembly and cursor. The model still decides grip, release, selection and the committed pose. A single empty detection freezes a grip and allows a nearby same-hand return within 140 ms. Repeated loss clears it.

The Chromium replay measured time from changing a source photo to submitting a changed glider matrix to WebGL over 16 direction reversals per condition. With image previews disabled, one-hand orbit had median/p95 87.5/141.0 ms and two-hand zoom 121.8/152.3 ms. With previews enabled they were 18.5/27.1 ms and 21.8/38.8 ms. A second enabled run measured 18.2/21.9 ms and 17.9/29.2 ms, and verified that withholding fresh landmark results retired the preview back to the confirmed scale. In that run median model inference was 60.4 ms for one hand and 68.0 ms for two. Raw detection speed, physical webcam motion-to-photon latency and the owner's comfort remain separate measures. Next hands-on check is a quick one-hand reversal, a two-hand spread/squeeze and release at normal desk distance. [Replay command and controls](research/engineering-simulation/README.md)

## Two-hand webcam workbench

Either hand now has its own grip and cursor. A second grip activates simultaneous midpoint zoom, translation and rotation. A thumb–middle pinch pans with one hand. The screen recognizer accepts firm and approximate index pinches with different evidence durations and handles a partially visible second hand, short occlusion, label flicker and release. A new capture scheduler limits reuse to presentations from the previous 12 ms. The physical headset and board use separate controls.

The Chromium photograph replay verified an increase from 100% to 131%, a subsequent decrease, independent releases and a visible change to the glider. In 60 warm samples per condition, the previous single-hand update interval was 82.9 ms (p95 112.1). The new single-hand interval was 66.9 ms (p95 84.7), and the two-hand interval was 64.9 ms (p95 79.9). Single-hand median frame age moved from 70.7 to 69.4 ms. A cold frame still missed the 320 ms cutoff. Ten Node tests, twelve Python tests, Ruff and the Chromium workspace smoke check passed. Next gate is a physical webcam test of pickup, two-hand manipulation and release at the owner's normal desk distance. [Controls and reproduction](research/engineering-simulation/README.md)

## Workbench webcam drag

The owner confirmed that the earlier pinch repair worked on their webcam and reported that the controls still felt poor. The screen workbench now uses fingertips for aiming and a filtered palm position for dragging. Stationary-grip, fast-sweep and fine adjustment regressions passed, alongside the photographic Chromium replay. The replay reported a median frame age of 74 ms and one late frame in 18, with a p95 of 10,364 ms. The owner's assessment of drag feel and latency on this revision is pending. [Controls and reproduction](research/engineering-simulation/README.md)

## Workbench webcam pinch repair

Owner observed open-hand detection without a usable pinch. The desktop controller could lose the pinch between samples at 10 Hz. Projected fingertip distance and a separate sample-gap limit now support a grab across tested 5–30 Hz fixture cadences. Local Chromium exercised open, pinch, rendered movement, release and regrab with photographic input and the bundled hand model. The owner-camera retest remains open. [Reproduction and interaction](research/engineering-simulation/README.md)

## Monitor-first spatial engineering workspace (2026-12-07)

The [local workbench](research/engineering-simulation/README.md) loads an assembly without requiring a physical counterpart. It reuses the camera-only hand tracker and A2 hardware geometry, imports local triangulated OBJ parts, and animates the A5 gear solver. The headset path shares the scene. Next human test is acquire, orbit, scale, release and reacquire on the owner's monitor with an actual webcam. No board purchase or real camera recording occurred.

## Engineering research and assistant architecture (2026-12-07)

[System design](docs/vance-intelligence.md) and [runnable engineering examples](research/engineering-simulation/README.md).
Two local solvers produce scenario-bound receipts and scene coordinates. A5 pose parity and beam analytic checks pass.
The local model twice guessed an absent input speed. The new research adapter requires an independent selected
input for that turn. Existing Gmail, lead follow-up, conversation-lane and companion test groups passed (26 tests).
Engineering is CLI-only. Studio input review, physical accuracy, overlay alignment and headset latency remain open.

## Experimental Nemotron handoff — audited and quarantined (2026-12-07)

[Recovery evidence](docs/nemotron-handoff-audit-20261207.md). Actual reported local model directory and
aggregate train/val/test data absent. All three initial heads 9 versus 10
mapped labels; reported F1s not independently reproduced. Legacy HTTP source
24 decorated routes/4 unique/three inference routes absent, trained fusion
not called, unreviewed plugin executor blocked before imports/startup.
Separate local training source corrected class/target/input-mask,
fixed-label metrics, safetensors/checkpoint config and data preflight;
no actual retraining/export/inference. Four tracked audit fixtures and four
local CPU contract fixtures pass, original and corrected reports retained.
No VANCE runtime integration, paid pod, deployment or provider access. $0.

## Current product delta — natural first inbox action and incremental phone audio

See [actual evidence](docs/first-inbox-intent-phone-stream-20261204.md). Natural standalone unread-mail intent
leads to the existing secure consent offer when Gmail read is missing, then
exact reviewed header search and selected body read; real Chromium first-time
and same-identity reconnect fixtures passed, no model/external provider calls.
Added local phone-format streaming conversion with all 65,536 codec values
verified, actual pinned Pocket 12/12 byte-equal to same full-render baseline;
median first non-silent packet 219ms vs full source 1181ms, paired head start
949ms, cancellation client exit 14.941ms, actual child/port closed. Candidate
not enabled on the carrier, no human/hearing or live acceptance claim.
Exact 5fad0a20 archive 316/316, 570 byte matches. Follow-on bounded
packet queue and actual local authenticated media WebSocket: full output
byte match, 255ms first packet, explicit fixture cancellation clear 5.18ms
and exact replacement, stale generation refused. Exact successor archive
24b0ce95: 375/375 in 570.796s incl full Bandwidth voice, 571 runtime bytes
matched. Not production host/ASR or full-suite acceptance. $0.

## Current product delta — correction-preserving reasoning and chat-first connections

See [actual evidence](docs/context-recovery-connection-composer-20261204.md). Matched loopback gateway
context-recovery requests 0/3 original vs 3/3 corrected selector; preserve
whole latest exchange, answer-side relevance and withhold stale optional facts
when a related latest exchange cannot fit. 190 related source cases passed.
Typed setup/navigation of the already-projected 49 surfaces: actual Chromium
owner session, no model or provider calls. Fixed Outlook Contacts/Microsoft
Teams setup classification drift and added exact host/JS parity test. Google
consent/inbox regression still passes. Timed local navigation 15.3/15.7ms.
Exact archive 845610ea: 308/308 in 112.929s; 570 runtime byte matches.
$0. Full-system and independent live acceptance gates remain open.

## Current product work — first-value connected inbox and grounded delivery

See [grounded delivery checkpoint](docs/grounded-delivery-20261204.md).
Actual browser consent→bounded unread metadata review→select actual
header→separate exact message review, three fixture GETs, zero model calls
or sends, no live consent. Exact informal reference fixes measured slang
miss in shared SMS/voice fast path; new conservative draft outcome guard
blocks actual model fabrication without rejecting supplied literal facts.
Actual Qwen dialogue-only trial 6/8 vs 7/8 raw gates, semantic draft
regression and slow outlier, no prompt promotion. Synthetic Silero cadence
30 cases with 3 false overlap adaptations, no promotion; real local Store
64-owner/256-turn four-run queue experiment no wrong/duplicate claim,
index throughput not better, no promotion. 166 related tests plus targeted
current selection, real Chrome proof (223/212 ms click-to-review, zero
model calls). Exact corrected archive 26acb30a: 451/451 passed in
181.919s, 570 runtime file byte matches, exact wheel and launcher proof.
Earlier Windows generated-data line-ending failure preserved and fixed;
no full-suite acceptance claim. Keep all external live gates and $0 cap.


## Current source quality audit — 2026-12-04 (not a pushed release)

See [system quality audit](docs/system-quality-audit-20261204.md) for exact
source inventory, original failures, corrections and product-track gates.
Previous immutable 49d172c8 full run 4,345 cases / 1 fail / 1 error / 9 skips;
both failing paths independently reconciled, no full pass claim. New bounded
final trial carrier local wait (concurrent duplicate no extra hop, late
timeout no result), clock-consistent watch fixture; fixed Google handler
shadowing model readiness and stale browser fixture asset map. First-time
Google composer shortcut and real Chrome denied/cancel/retry → one fixture
Gmail GET after exact approval. 351 integrated current-source fixtures and
later focused tests pass, multiple actual Chrome/native Tk fixtures pass.
568 exact source-snapshot wheel runtime byte matches/74 static routes,
active pilot lint and all runtime undefined-name/syntax checks pass.
49 scoped directory surfaces (48 independent read families, 74 read ops),
not live accounts. Owner service Disabled, SMS0, public origin/bind off.
No spend/live effects/model promotion; working tree not committed in this
direct task, prior unrelated changes preserved. Full acceptance open.


## Current product checkpoint — verified warm voice join, blinded human rater, timezone and Mastodon

Integrated current source 166/166 in 109.297s, no skips/failures.

- [Warm alternate owner voice](docs/owner-alternate-voice-offline.md): Optional owner alternate launch now prefers existing verified matching idle warm host under old exact lease/reset contract, no host auto-start or second cold process on active incompatible lease. Actual synthetic host ready 63.234s, alternate private join **6.437s** after host already ready, preparation 1.531s; real two corrected model turns and native digital playback/local reminder/persistence all passed. First reply 29.860s, second 5.437s, not faster conversational inference or human hearing. Same host ready after lease and two reset proofs, actual native/gateway closed and child reaped on explicit owned stop. Initial aggregate A false solely wrong report port field; retained complete independent owner/host reports and deterministic reconciliation, not native rerun. SHA256 9066af99c2d5646b1bfdbb52646e59ccc4ba22b1f3fc24c0679347472d04e0f3. Existing installed Start/Stop warm shortcuts verified present and no host left.
- [Blinded Audio Decisions local rater](docs/hume-audio-decisions-raters.md): Separate local actual page from exact existing sealed six synthetic conversation pairs/12 clips, original player/media unchanged, blindly matched same four Hume rubric questions and human comfort/listening/adaptation/task support; optional participation and cannot-judge, play full normal-speed clips before rating, explicit local self-report download/withdraw, no autosave/unblind. Exact independent import/digest/duplicate/partial fences, ephemeral comparison only to synthetic provider decisions, no fabricated human score. 79 related tests, actual muted Chrome six stages incl seek-to-end deny, exact fixture-only download/import and raw retirement, 320/390 responsive strict closure. Actual real human ratings remain zero. SHA256 5cd09a6e19d872f9c420162b9f6e15b9a5db4de6100c379988f89dfb0bb9ed3b. Local user page .vance/phone-listening-source/listener/audio-decisions-rater.html.
- [Offline timezone conversion](docs/offline-timezone-conversion.md): Exact complete date/clock/installed case-sensitive IANA source/target, existing UTC roundtrip resolver, source and target folds, nonexistent times, nonhour changes, date rollover and installed 2026f release provenance, no abbreviation/AMPM or operational guess, no live time data/model/provider. Normal owner Offline/Local Essentials and eligible personal/habitat only. Six focused and 46 combined, actual source-pinned Chrome six stages with winter/summer/fold/gap/Nepal offset/unsupported plus existing units, mobile and strict closure. SHA256 dd1a970f94830c7f462e6a121886b5a0baf9bf38768014b3011d5a1156b800ee.
- [Mastodon](docs/mastodon-exact-list-settings.md): Independent current trusted profile/read:lists token exact fixed mastodon.social compatible account/app/iss/actor and selected own personal list, same-token registered app scopes not individual token introspection. Six exact synthetic GETs, title/replies policy/exclusive home-feed flag only, no member/timeline/post/relationship/federation scan or write. 30 direct and related tests, actual 5/5 authenticated Chrome, 18 source pins, strict closure. SHA256 f9bdeba149f0b41ab4d9478cb3d4e60612e516356d21ce28236fae480a24bcff. 47 read families, 73 operation definitions, 48 implemented scoped surfaces, not live accounts.

Full pilot remains incomplete; actual handset/Google/Hume/human listening/participant gates remain separate. Full immutable 49d172c8 repeat still active. $0.

## Current product checkpoint — experimental owner voice, session timer, Hume multipart and Vimeo

Exact pushed product b624a05258ae765273e656d7cd1f5ec174241ab5 independently verified remote: clean archive 183/183, 554 matching runtime paths, no skips, 145.941s tests, wheel SHA256 6506576a1555466f2830e6951c6db5ee6e7cd0f6023d5d2bce8fd3cf96acdb1a, report SHA256 fe6ff34bece0b46c9245d6cabcf09a30fb7a9cef506f87429a036e434a207df4. Current Showcase 03 219 actual screenshot panels, 47 implemented scoped directory surfaces, four actual WAVs, six real Chrome stages including 320/390px and strict closure; report SHA256 27ef07bbf019728083ab413088a57573cc4e370bc250a1d077c1ce72a5a2fdfc. $0.

Integrated current source 183/183 in 107.908s, no skips/failures.

- [Experimental owner Offline alternate voice](docs/owner-alternate-voice-offline.md): New installed optional Start Menu mode, not default promotion or disposable trial: existing credential-free owner context, local reviewed reminder and separate Flash native renderer. Actual source-pinned synthetic-owner five stages: two model-generated literal story turns red→blue, both actual native digital playback and completed acknowledgement; exact local visual reminder committed, journal survives temporary model/voice state retirement. Preparation 0.844s, authenticated startup **114.938s** under concurrent full suite and zero cached public canary (much slower than prior trial, cause not proved). Actual model 6.969s/4.906s, 320/390px, strict Chrome/native child/ports/URLs/temp closure; report SHA256 be4a4f91bcb2e972379de49fc3fc2ae04e91b447ea185cd8bfa8cb556f791871. Eighteen owner/lifecycle/startup tests passed; actual optional shortcut installed verified, original regular Offline unchanged, no real owner launch or human hearing.
- [Session timer](docs/offline-session-timer.md): Exact explicit bounded 1s–120min visual-only monotonic timer in normal private owner Offline/Local Essentials. No external or durable effect/socket/background/system alarm; ordinary chat continues, independent cancel/priority; clears on hidden/collapse/context/role/observed revoke/End, no automatic resume/restart, connected and crew denied. 40 exact controller checks, actual six Chrome stages incl real 4s expiry, unchanged journal/socket/focus, mobile, separate connected/crew and abrupt restart, strict closure; SHA256 a3f083b930c9cc3661b3f6eecea3d967a40f46b5c4ff0dcfefefb4597e4e675a.
- [Hume Audio Decisions multipart fixture](docs/hume-audio-decisions-multipart.md): Current documented ordered JSON/WAV file contract, exact bounded approved synthetic 16k mono PCM/duration/digest, independent product-specific all-false-by-default entitlement/consent/$0/retention and one-use revocable permit, only exact numeric IPv4 loopback injected fixture path, sanitized strict original response decoder, no redirect/retry/real endpoint/key. Actual existing verified synthetic blinded conversation pair (178,448 PCM frames) two exact loopback multipart requests, 54 related tests, no audio/score files or human/provider/spend. Report SHA256 5787a8dc42dcb50b269d5963578623d9575769035c9fcaad3352a03bf46aed6b. Hume billing/zero-retention mode docs are not this account's entitlement or consent.
- [Vimeo](docs/vimeo-exact-video-metadata.md): Exact independently admitted current public+private read grant, app/actor and standard own video, four projected synthetic reads, exact title/status/duration (0 unknown)/modified timestamp; no playable contents, playback/link/transcript/files/stats/privacy settings, model retention or write. Local lease separate from optional actual provider expiry and policy eligibility. 31 targeted/registry tests, actual five authenticated Chrome stages, 18 exact source pins, strict closure. SHA256 af31177e22048d7fef14e9eee716cb70e27d8ba86c90ba27301eda7cf5a8befc. 46 read families, 72 operation definitions, 47 implemented scoped surfaces, not live accounts.

Full pilot remains incomplete; actual handset/Google/Hume/human hearing/participant gates remain separate. $0.

## Current product checkpoint — Smartsheet, offline measurement and broad fixture reconciliation

Exact pushed product 49d172c89d371b40ce6d2878a152d712aa025c58 independently verified remote: clean archive 211/211, 548 matching runtime paths, no skips, 180.604s tests, wheel SHA256 caa56823fea32d53a1bc13ed9044881a8c5b1c53622add44dd39088ddbcc4a52, report SHA256 8a4154b84df30ee88085a033fff444fa76134cb4bacc387817f4fb2c0457ede8. Current Showcase 03 213 actual screenshot panels, 46 implemented scoped directory surfaces, four actual WAVs, six real Chrome stages including 320/390px, direct fallback and strict closure; report SHA256 589931f84bf788c2f75eeb9d66b324c1908f2b876f327101ce2a5593bec73fb1. New full immutable repeat from this exact 49d172c8 revision is active (393 direct test_pilot modules), not yet accepted. $0.

Integrated current source 211/211 in 126.544s, no skips/failures, including actual source Windows launcher and provider-secret tests and behavior reconciliation. All original full-baseline failure groups now have targeted evidence; new immutable full repeat to follow.

- [Smartsheet](docs/smartsheet-exact-cell.md): Separate trusted expiring READ_SHEETS current owner/account/region and exact sheet/row/column signed64 identities. Four exact synthetic selected GETs, same version and projection, text/checkbox/empty/decimal string only, >2^53 numeric fixture retains precision. No formula/linked/derived/other cell, broad scan, write or live paid eligibility claim. Existing Business/Enterprise required. 31 focused/registry/allowlist tests final, actual 5/5 authenticated Chrome, 18 source pins and strict closure. Report SHA256 0932faecc59037d99872be728032a1b27d2d307e7ceef5f73424787581b1b46e. 45 independent read families / 71 operations / 46 implemented scoped surfaces, not live accounts.
- [Offline everyday unit conversion](docs/offline-everyday-unit-conversion.md): Versioned published NIST/UK factors and bounded Decimal single-turn casual length, mass, volume, absolute temperature; precise case-sensitive symbols, explicit unambiguous standards and approximate rounded labels, no cross-dimension/density/currency/compound/medical/operational inference. Existing Offline/Local Essentials and eligible private owner personal/habitat only, no normal-connected or crew routing change. Six focused and 40 combined tests passed; actual source-pinned Chrome six stages incl model-free editable starter, explicit unsupported cases, real 2×2 four-card 320/390/1440 layout, no provider/model/ASR/native/work/spend and strict closure. Report SHA256 446c3cdad7fc9511a5bfe8f29f2615871af99e750ea64f8e8f1a586abb09785d. No operational mission or clinical use.
- [Behavior fixture reconciliation](docs/pilot-behavior-fixture-reconciliation.md): Original immutable bcaa all 4,266 cases/20 failure instances/9 skips preserved. Legacy v2/v3 benchmark raw synthetic input omitted required persisted original stage; new separately versioned v4 explicitly states stage, original fixtures remain unchanged and legacy 6/8 and 8/10 documented. v4 10/10 host critical checks, all four model-called raw deliberately incomplete proposals remain raw failures, six deterministic paths. Listening-only fixture accepts at most one exact current request content-free waiting before final suppression; actual deterministic forced worker-retirement race proves no suppressed private text/task/revision/model/turn/reply. 108/108 combined, 24/24 repeated listening tests. No runtime safeguard changed. Exact original launcher modules 11/11 and stale allowlist earlier repaired; full new immutable repeat still separately required (see docs/full-pilot-regression-20261130.md).

Full pilot remains incomplete; actual handset/Google/Hume/human hearing/participant gates remain separate. $0.

## Current product checkpoint — model-free essentials, task reminders, private reflection and Zotero

Exact pushed product `82c049dcb48ec300fbe216236c57b93a7befed62` independently verified remote: clean archive 245/245, 544 matching runtime paths, no skips, 153.161s tests, wheel SHA256 `87af38ccd77a338c22b3dada34dca6655b04ee50f8bb42fa25374af78a6d4ce7`, report SHA256 `f90d249b8155180f3128ae9bd726227228749d96bcfd0186a62536a8dba0f9ec`. Current Showcase 03 209 actual screenshot panels, 45 implemented scoped directory surfaces, four actual WAVs, six actual Chrome stages (320/390px, direct fallback and strict closure); report SHA256 `468e566098895523201c3fa0b58e63f2361f4d3925d928ce11c739c0661c67e4`. $0.

Integrated current source 245/245 in 164.003s, no skips/failures. Separate full immutable baseline bcaa382f completed 4,266 cases in 2,739.180s: 20 failure instances (including subtests) and 9 skipped; a distinct pass count cannot be inferred from those aggregates. This is not a full pass. Failure groups: one stale literal exact-read allowlist (already corrected in e61c246e), one legacy benchmark stage fixture, one listening-only frame ordering, and 17 archived Windows launcher fixture assertions caused by the absent expected .venv entry point (exact original bcaa382f repaired fixture rerun 11/11 with all subtests). Original report SHA256 3381c9050c22b20b1fae96c53c6167a0c147d1c608a6799c2430b977fe0f9697 and raw fixtures log SHA256 ea9837b3db064f78e023ae867538374e8aea4cf9af5ccfd54f2e5f63c987c719 retained. Investigate and retest each failure group without weakening product guards.

- [Local Essentials](docs/local-essentials-mode.md): Explicit installed no-model fallback reuses existing owner Offline identity and Studio/worker locks; separate state-only configuration and isolated single browser child, no model/ASR/native renderer/providers or dispatch. Mode badge, model-free local starters, truthful unavailable ordinary chat; exact separate local reminder verified (visual-only, no SMS/call), 320/390px and strict owned closure. Actual final source-pinned D 5/5, launcher ready 0.656s, authenticated mode 1.375s, usable room 1.422s synthetic spawn. Report SHA256 0495330a75b8e85cd962ffa761c9bc59efde952f292a591fb099e80a4fc63195; three launcher and one direct guard checks passed. Actual shortcut target/arguments verified without opening real owner profile, original quick shortcut unchanged. A false 'still starting' status and B visual overlap fixed; original runs retained. Normal preparation failure names new fallback, separate actual 5-stage proof SHA256 8f7e5ba184326067f75b249b6c82fab2abdf8ca5c616274e4b62f39c87852cc2.
- [Selected Google task to reminder](docs/studio-task-reminder.md): Same current exact independently verified open personal root task from complete local reviewed list, source and grant/clock/epoch/freshness and duplicate fences; explicit editable literal and date-only suggestion, blank clock independently chosen and timezone/DST resolution; separate local review and transaction, final binding rollback, no provider/Calendar write. 9 direct and 76 adjacent integrated checks passed. Actual authenticated Chrome 4/4 exact two same-title IDs, first preview canceled no effect, second explicit reviewed exact one local visual schedule and five fixture GETs only, original source unchanged, strict closure. SHA256 2b081c878b1f7679155128603d9dd9859721e14ad8f99127739da9dcfd3f7398.
- [Private reflection page](docs/company-private-reflection.md): Exact current eligible private literal page per Offline owner personal/habitat and separate local crew habitat/drycrew, explicit open/save/delete CAS, no model/transfer/recording/tracking, no auto-load on restart; typed private context/priority and scoped erasure. Four direct and 101 related regression checks passed; actual Chrome five stages across 2 simulated days, abrupt restarts and separate crew operator priority, 320px, strict closure. SHA256 112838dbdcbb6f841b750cd6e4214be2b136caf80f75e10d071eecdd3ef3f4c8.
- [Zotero](docs/zotero-exact-bibliography.md): Dedicated current personal read key with unavoidable upstream file-read privilege disclosed; same-held-key and exact subject/privileges checked twice, exact saved book/journalArticle item/version and bounded literal metadata read twice, no attachment/notes/group/download/search/model persistence or write, 24h local validity only. 30 focused/registry/allowlist checks passed; actual 5/5 authenticated Chrome exact four fixture GETs, 18 source pins and strict closure. SHA256 a4b8feeccd3ccf9114c7fc72ad4090e3fb77bcd9250c5b25326a286e86cb0ab0. 44 independent read families, 70 read operations, 45 implemented scoped surfaces, not live accounts. Excel endpoint write scope and Power BI ownership ambiguity not silently broadened.

Full pilot remains incomplete; live handset, carrier, Google reconnect, Hume access, human listening and participant validation remain separately gated. $0.

## Current product checkpoint — Wrike, fresh reviewed briefing and home reconnect

Exact pushed product `e61c246e19adf82786db1d0a5444b76268707bf9` independently verified remote: clean archive 280/280, 537 matching runtime paths, no skips, 208.469s tests, wheel SHA256 `78a3c048b300cf8a2c1ad98be40e55cf7bc2acc6b6a34f464b66c7674c0f9ea6`, report SHA256 `e522e393097f7e810042b9f10ec766fd49d24a7c8da48a91ae9571acc717617c`. Current Showcase 03 201 actual screenshot panels, 44 implemented scoped directory surfaces, four actual WAVs, six real Chrome stages (320/390px, direct fallback and strict closure); report SHA256 `b8b7e3cc7d6349c2742d0de8a738245011817b51e3689147ab0d6faa2b41e921`. $0.

- [Wrike](docs/wrike-exact-work-schedule.md): Independent exact current active-owner/assigned base schedule, pinned host/account/schedule and expiring dedicated wsReadOnly + amReadOnlyWorkSchedule grant. Exactly four synthetic selected GETs, identity/assignment and projection agreement. Explicit capacity only; missing capacity unknown, not actual availability. No broad scan/write/live access. 16 focused + 10 prior read fixtures, actual five-stage Chrome review/temporary projection/strict closure; report SHA256 82ec8fa492af98f94234e6a6594be08bd4cbaa798d1b662001d6f626569742fa. Existing eligible entitlement required, Free unavailable. Registry 43 read families, 69 operation definitions, 44 implemented scoped directory surfaces, not live accounts.
- [Prepare a fresh briefing](docs/studio-briefing-now.md): exact normal Studio explicit local review of current categories, selected local/public sources, exact 24h UTC window and current independently admitted primary Calendar permission. Separate local action and verified source snapshot, no send/schedule, honest partial/unknown coverage, revoked grant and crash do not replay; old expired unapproved proposal may no longer prevent a fresh one, but stale approval refuses and waiting/running remains fenced. 11 focused tests, 113 broader before final expiry tightening. Actual authenticated Chrome five stages, cancelled review did zero reads, fresh approved exact fixture Calendar GET once, saved inspector no second read, no model/write/SMS, desktop and 390px, strict closure. Report SHA256 787e6cf24f6aab7435081167217e14927a68689dfee4679b502db6461f440f4b.
- [Home reconnect status](docs/company-home-reconnect-status.md): Current exact selected home draft local journal, current independently stored receipt rather than fresh provider proof; a previous browser session online marker is historical, actual worker recovery resets unknown. Actual 259,200-second simulated contact-loss/abrupt restart, ready review cancelled, issuing uncertain, malformed receipt denied, saved sent-folder proof and recipient delivery unconfirmed; manual online never replays work. Current private/crew priority and separate context, no mutation or provider call by inspection. Six related direct fixtures, actual five stages incl 320px and strict closure. Report SHA256 dcc6cc16f3a35638d92e1f1d1b56a00bc4a6c6cf6c8fdee2e9166b04b13c06de.
- [Accessible private preparation](docs/studio-preparation.md): Current step has aria-current, text waiting/current/done independent of color, distinct live status only when message changes, invalid handoff cannot announce ready. Actual 320/390px keyboard focus, authenticated cancel with last-observed stage and strict browser/port closure, five stages and eleven launcher tests passed. Pushed 899aea2a; report SHA256 cde1886913c88270a5b6350a6631855dddd91fae72343aaa1069a90c8387d7b4. No new native startup latency or physical hearing claim.

- Exact original integrated suite 279 cases: 278 passed, one inherited stale independent exact-operation expected set failed (the same stale assertion is present in bcaa382f). Updated literal expected names for all individually shipped scopes without weakening its independent equality; all twelve behavioral tests then passed on the repaired source. Full immutable baseline still running. Do not conflate this with full-suite success.

Full pilot remains incomplete; actual handset/Google/Hume/user hearing/participant gates remain separate. $0.

## Current product checkpoint — Microsoft Lists, verified lead stage, exact home-draft discard

Exact pushed product `bcaa382f35e793f7456a1ed02bf379b8f3b8d031` independently verified remote: clean archive 216/216, 530 matching runtime paths, no skips, 97.621s tests, wheel SHA256 `e531f2cd13a6c0d1079f9eae7d9d95dcd88389f8adc40fcad88e37d012930ae5`, report SHA256 `71163df55b3e2776952807276b96116277ce65eb610eae7792187932f5a3a891`. Current Showcase 03 193 actual screenshot panels, 43 implemented scoped directory surfaces, four actual WAVs, six actual Chrome stages including 320/390px, direct fallback and strict closure; report SHA256 `06ad2b8159d257f1b4f1b47904227c4b1e19cdc9f4265d832c4a4209ae550f41`. $0.

Integrated final current source 247/247 in 100.719s, no skips/failures. Two independent full archive module-selection checks also passed.

- [Microsoft Lists](docs/microsoft-lists-exact-item-title.md): independent exact trusted app/User.Read+Sites.Read.All work/school grant, current user/tenant, canonical pinned site/list and selected numeric item plus immutable unique ID. Exact visible self-created generic list metadata and separately reviewed bounded literal selected item's Title and UTC dates only. No broad scan, other fields, attachments, member/owner inference, existing SharePoint/To Do grant reuse or writes. 16 focused checks, actual authenticated Chrome exact 6+8 GETs, independently selected list/item review, no provider content persisted, mobile/desktop strict close, report SHA256 `4ed9490a4a00ea2a484340cfc2eaa9cc4b039d5e49abd38a9ea7fb1cdcb88cdc`. Existing eligible organizational entitlement and informed separate OAuth required. Registry 42 read families /68 operations /43 scoped directory surfaces, not live accounts.
- [Record verified follow-up stage](docs/studio-lead-verified-stage.md): exact current selected owner-authored lead with single current linked verified Gmail action, separately inspect current encrypted independently verified exact operation receipt/source/payload and unique audits. Explicit reviewed local comparison-and-swap of lead status from followup_proposed to followup_verified; original action, link, receipt immutable; no new send, provider requery, delivery claim or duplicate. Current grant/route/qualification, stale/corrupt/uncertain/revoked/peer/duplicate refused. 10 focused/71 related, actual authenticated Chrome 4/4 desktop/mobile current separate review/cancel/stale/confirm, fixture total send count stayed1→1; report `.vance/studio-lead-outcome-20261202/report.json` SHA256 `64c22d07d6098a630ebafe2a786c965475506168e6e7ce173ce044bd1584eb2b`. No live outreach.
- [Exact home draft discard](docs/company-home-draft-discard.md): current authenticated private normal Company or separate dry-crew local profile, only independent exact never-linked unreviewed queued-local saved draft, explicit current literal payload/version review and checked discard. Atomic secure local payload deletion plus minimal durable replay tombstone, other drafts, contexts, history, work and frozen/reviewed/linked/uncertain/delivered unaffected; stale/CAS/crew-priority/current scope and credential-free notes lane fenced. 3 direct/11 related, actual six stages/five owned isolated runtimes incl desktop/320, dirty editor, unchecked/cancel/stale, abrupt restart and explicit reconnect old save replay refused, crew new mute/revoke. Strict Chrome closure, report SHA256 `836ae3c09243d13c9e12b80ea3bd771ca403c66abc4c88e47c88f5202ec45d49`. No real owner data, clinical/mission authority or external work.
- Full exact committed pilot fixture selection utility `ops/verify_full_pilot_archive.py`: enumerates every direct test_pilot module from immutable full Git SHA, strips inherited provider/opt-in environment in its own process, uses existing archive-only wheel parity, honest pass/skip counting; two focused module-selection checks passed. Actual full suite is a separate evidence run, not yet claimed passing.

Full pilot remains incomplete; live handset/Google/Hume/user hearing and participant gates not substituted by fixtures. $0.

## Current product checkpoint — Sentry, reviewed lead follow-up, exact private fact erasure

Exact pushed product `722b90e5e0b566d571f3d2328e0cfd939c425f47` verified remote: clean archive 155/155, 522 matching runtime paths, no skips, 53.593s tests, wheel SHA256 `bf7cb4cc8333ea7c7c5d31f8912dffd398ea4cbdcc5c6257c8157ee81969c1a0`, report SHA256 `f4e364557839d69671bfc9f91c4cf4dba80dee3b56a2b3a59c2b754c57458b53`. Current Showcase 03 187 actual screenshots, 42 scoped directory surfaces, four WAVs, six actual browser stages 320/390px/no overflow and direct fallback/strict closure; report SHA256 `e4c3fd1a1ca6065799bc0df2edfff7ef5f46cc95d4c76c7b3d28646fce959e17`. $0.

Different local LFM2.5-8B-A1B model research, not promoted: immutable official public Q4_0 metadata/license and actual 64MiB exact ranged prefix, stopped at observed ~80KiB/s bottleneck for independent official Xet attempt. 16 verified official wheel hashes installed only in separate ignored target, credential-free exact revision; Xet actual 1,650.609s terminated RuntimeError, zero model bytes, child closed. No complete artifact/inference/quality improvement/default change. [Research record](docs/lfm25-local-model-candidate.md). Preserve both reports and prefix; faster authorized acquisition is a future gate, no more repeated downloads at this measured constraint.

Integrated current source 245/245 in 77.875s, including 3 isolated candidate-download integrity checks; 242 product checks (overlap prior focused suites). No provider/owner real use.

- [Sentry](docs/sentry-exact-owner-metadata.md): independent exact trusted public app/user/organization/region/project allowlist, actual current user and exact org:read scopes before/after, owner-filtered singleton current organization metadata, separate exact provider-reported accepted aggregate error count for one completed UTC day. No raw project security settings, issue/trace/event contents, secret, vulnerability inference, broad discovery/writes or provider data retention. Exact safe decimal string with missing/inexact coverage denied, not all errors. 16 focused checks, actual authenticated Chrome exact 4 GET metadata and 5 GET separate aggregate, exact synthetic count 9007199254740993, mobile/desktop and strict process closure. Report SHA256 `87d3582009c91a9acf0df7dc48c46cd5b1c195d16c9028c3e0e83dc1f922eeaf`. 41 read families /66 operations /42 scoped surfaces, not live accounts.
- [Reviewed lead follow-up](docs/studio-lead-gmail-review.md): exact owner-entered eligible qualified allowlisted never-linked current lead, literal To/Subject/body, explicit prepare separate Gmail review from current verified draft; one atomic linked proposed action, exact source/config/route/grant/lead intake and unique linked audit proof, existing separate exact approval and durable executor verified sent-mailbox MIME; no auto send, inferred recipient, prior linked uncertain/dispatched replay, no model intake of payload. 9 direct and 61 final affected, earlier 138 broader; actual final authenticated Chrome four stages, separate mobile review/one exact fixture MIME/no second link, strict closure, report `.vance/studio-lead-send-20261202-final/report.json` SHA256 `f0d20f94f60955d70fe2d1fb5cae91b57944099f47dd45f31b4f5f4d15f3b91a`. Existing manual copy actual 5/5 no Google/model/work/OS clipboard, report SHA256 `51f1c2260d3853ee9e17035b3eb8fa0c0ca05e3f6cbfb0b002f0d6fda406b48b`. Earlier actual fixture exposed nonreentrant host lock fixed before final; no real outreach/live email.
- [Forget exact private fact](docs/studio-private-fact-forget.md): existing proven Saved facts inspector, authenticated current personal/habitat Offline Company only, selected exact record digest including ABA/stale/current scope, separate explicit checkbox/one-use review of consequence; prior Forget semantics remove selected fact and existing local stored conversation copies in the same context only. Other facts, scopes, independent notes, routines, memories/work unaffected. 3 focused /23 related; final actual six browser stages and five owned runtime processes incl mobile320, stale same-scope refusal, abrupt restart separation, recall off, mute/revoke/normal/crew fences. A–C fixture correlation/list timing failures corrected without runtime change and retained. Final report SHA256 `b3a1c5b705ae174d441d33592297c5c42d1fdc9a9b3c1a5d60bf2b47e061f81d`. No semantic unlearning, backups or physical disk erasure claim; no real owner data changed.

No real provider calls, owner outreach, live SMS, hearing or consent evidence. Full pilot remains incomplete. $0.

## Current product checkpoint — Planner, briefing time, offline library and native Studio preparation

Corrected exact pushed product `80d583773f55577ba693d5deb8e34696c398bd20` independently verified remote: clean archive 105/105, 515 matching runtime paths, no skips, 36.288s tests, wheel SHA256 `40d88fd361aff6c53198a1c3a32708bee44d55173ebd65493004cbc952b78bcc`, report SHA256 `7632abc0387a636c02538145aec1bc20fd3bc7f7980377dedeac1af754b0b8ca`. Initial 2ebbd58e archive failure retained; only test temp root repair, no runtime change. Current Showcase 03 181 actual screenshot panels, 41 implemented scoped surfaces, four exact WAVs, six real Chrome stages, 320/390 and direct fallback/strict closure; report SHA256 `2bfb4902e0b289accc22f6746d10d410713bea6a456225acb6caf0126b5af7a8`. $0.

Integrated initial source gate 170/170 in 43.950s, before final briefing route recheck and independent audio cancellation hardening; exact final integrated source 163/163 in 51.505s, overlapping, no skips or behavior failures.

- [Microsoft Planner](docs/microsoft-planner-exact-plan-metadata.md): independent pinned app client/user/tenant/group/basic plan, exact User.Read + Tasks.Read, current /me and singleton organization around repeated exact self-created plan metadata. Transient title/UTC creation only; no group links, tasks/buckets/content, broad discovery, membership inference, grants reused from To Do or writes. 17 focused provider/workflow, registry/directory/key checks; actual authenticated Chrome proof six exact GETs, desktop/mobile, strict closure, report SHA256 `61159ccc1708a216e2d94749b27e38596fa9cf4a8843f9985e2d83275939784f`. Separate eligible organizational app/consent/basic Planner entitlement. Registry 40 independent read families /64 operations /41 scoped surfaces, not live connected accounts.
- [Daily briefing time revision](docs/studio-briefing-time-edit.md): exact authenticated normal Studio current enabled future verified schedule, explicit new clock/zone and exact next local/UTC slot with separate one-use review, append-only original receipt-preserving CAS; same schedule identity, no mutation of already queued/issuing/terminal occurrences, no send at confirmation. Candidate due/zone/changed route/permission/quiet/contact and duplicate local-day fenced, scheduler validates persisted route digest before revised child provider/dispatch; generic corrections open exact review rather than cancel old schedule. 14 focused/90 related tests, final actual Chrome 4/4 incl desktop/390px separate review and confirm, no provider, strict closure, report `.vance/studio-briefing-time-20261202-final/report.json` SHA256 `b70d6d81d4077b52ce23ea25b3eb700658f11ee9a638b8ed169307f54f6dab25`. Earlier valid report SHA256 `60de64ac8f238ba10d9095588fff90a6e1c25b3221ecca99d934ecbbf8fb98a1` retained.
- [Offline reference library](docs/studio-offline-reference-library.md): actual installed 6 geography/7 science topics, exact version, source publisher/title/URL inert, review date/expiry; no facts when stale/unknown clock/pre-review. Explicit precise private bookmark metadata only, no copied facts or automatic version substitution; current ordinary Offline owner, normal/crew/company-private/mute/revoke fenced. 3 direct/14 related checks, actual seven stages/six isolated local child runtimes (abrupt restart, current/stale/pre-review clock, exact bookmark deletion), strict Chrome closure, actual 320 mobile. Report SHA256 `ac7544253b6dfc2e334a62bf5560d39f0a39024c47e7b66229838ff91d6c1706`. No live link follow, model, provider/work or operational authority.
- [Immediate private Studio preparation](docs/studio-preparation.md): existing Start Menu standard and Offline browser option now opens private actionable phase page before actual workspace; current warm check or cold native readiness, voice/workspace, immutable local handoff, strict startup-only cancel. Reconnect Google existing consent flow unchanged, no owner data in page. Actual isolated synthetic owner Offline test A 5/5: visible 0.704s, full readiness30.046s, real Qwen model6.594s, stock Pocket native playback receipt, exact no work and all owned processes/ports/URLs closed, report SHA256 `88d5c73659b8cbc220680bc89027298d33adb3d88498b50c8bbbc5838b61fceb`. Actual cancel A 3/3 and corrected mobile header B 3/3, 0.719s visible and 110ms UI confirmation, strict closure no handoff/work; B report SHA256 `0bb256c2c3fe7896fd1e1027c7f62dd59fbc8954773127fca8886074688ef934`. Actual shortcuts browser flags verified, 40/40 final launcher/startup/Planner key checks. No actual owner account change or physical hearing.
- Independent QA found confirmed cancellation during native Pocket sample rendering could be mislabeled startup error and a late gap could still start the voice child. Fixed exact cancelled-sample error mapping, stop checks after render and directly before child launch, plus JS poll failure-counter reset only after valid status. Added four no-native exact loopback/launcher failure cases (11/11 startup aggregate), proving clean stopped classification, no ready/handoff/voice child, strict cleanup; genuine render error remains an error. Final actual audio preparation cancellation C 3/3, visible0.750s, confirmed audio-stage cancel110ms browser UI, no handoff/task, all actual native children/ports/browser/URLs closed. Report `.vance/owner-studio-preparation-cancel-audio-20261202-c/report.json` SHA256 `39b4ca41349005cf38766f7b3297f7b56338138400234f2b134f7c9c497b7d42`. UI confirmation is not process-exit latency.
- Actual Chrome JavaScript VM 3/3 for four bounded invalid-phase/invalid-target retries and exact same-device handoff, no navigation on invalid target; Node unavailable on PATH, used actual existing Chromium V8 instead. Source SHA256 `196630c2e4dfad37970567b3f321bc7102eae8166dee496d3f2c463bd028971e`, report SHA256 `e6ab391af5a78f8e7a832d2a9324f53f3aad56b6ed9044138cfec04608dc10d7`.

- The first exact clean archive of `2ebbd58e` built and matched 515 runtime files but had six fixture setup errors: new preparation tests assumed a pre-existing ignored .vance directory. No production behavior failed in that run. Repaired tests to use an isolated temporary private root with the same exact path-validation function, rather than require any real environment or modify deployment. Final source startup 11/11 passed; original incomplete report preserved. Reverify the exact corrected committed archive.

Full pilot remains incomplete, no spend or new actual provider access.

## Current product checkpoint — YouTube, durable local email drafts, private authored routines

Exact pushed product `662025a924b3549fd04dd928c232597b237a4faf` independently verified remote: clean archive 163/163, 508 runtime byte matches, no skips, 55.846s tests, implementation wheel SHA256 `78382d4d5152052f601923f2a77b2910cee377b1d4bc2336f6e3fd9b5eb03cb1`, report SHA256 `48cfb7aa19e40d9b38f3bd65ebc792f0b03f69adfdbbc34b19de3889dd3695b5`. Current Showcase 03 173 actual screenshots, 40 scoped directory surfaces, four native WAVs, six actual browser stages, 320/390/no overflow, direct fallback and strict closure; report SHA256 `d0b041cf487b6f1a33c4be2767a96dde2a0d994c11cdde01e9c7bdc8f811c46a`. $0.

Integrated source 237/237 checks in 81.674s before the final isolated sent-draft receipt hardening, followed by all 17/17 specific draft + local review checks on final source (5.912s). These runs overlap; do not add them as distinct tests.

- [YouTube](docs/youtube-exact-video-metadata.md): independently admitted exact Google subject, bounded current singleton own channel and one exact selected video, six fixed narrow GETs around metadata recheck. Only transient title, upload status and visibility; no media/thumbnail/statistics/content/writes or retained provider data. 16 focused provider/workflow/registry/directory/protected launcher checks, actual approved Chrome desktop/mobile proof, report SHA256 `01cd793183ea6314fc68d15e7293bca5e2ea87cdd44fa45688ef1384cb6ae281`. 39 independent read families / 63 read operations / 40 scoped directory surfaces, not live account access. Separate eligible consent and production policies still gate actual use.
- [Email drafts](docs/studio-email-drafts.md): local plaintext normal Studio shelf for exact owner-authored literal unapproved/unexpired/undispatched Gmail review only. Atomic retire-and-save; inspect/edit/delete exact current revision, fresh separately approved current Gmail review, existing durable executor independently verifies exact sent-mailbox MIME and unique audit; never repeat uncertain/dispatched/verified action or accept malformed receipt. Mask retired original source event and new draft review from model history including after local copy deletion; retained original historical audit is separate. 10 focused, 105 related combined before final isolated receipt refinement, current exact Chrome final four stages 4.4s and 15 pins, separate fresh authenticated reopen and mobile edit; one verified fixture MIME, zero provider call during save/edit, no live send. Report `.vance/studio-mail-draft-20261202-final/report.json` SHA256 `e08a0a4d0c7fb942c5b692479f4535d296264b1010f9ea579448547f15398a71`. Prior valid browser report retained SHA256 `d0f6d9b4fff7b61cd5bbebdfe66f9e2d32dc9561dd0fd9b45c5c4bb9d02595ac`.
- [My quiet routine](docs/company-private-routine.md): explicit 2–8 user-authored literal ordered routine, separately stored per private Offline personal/habitat context, inspect/edit/delete/CAS and scoped erase. Walkthrough step navigation is page RAM only; progress not persisted, tracked, or auto resumed; no imposed recipe, work, clinical/mission/dive guidance or model/provider. 72/72 related and 3 direct; actual five stages with real three owned isolated child runtimes incl abrupt restart, menu/priority mute/context/crew/revocation/separation; strict Chrome closure, 320 desktop/mobile. Report SHA256 `41c5d0335c7e40c8e4ed27009a1bb6197f271a80a3bc57bcfcd1542817f10e01`.
- Actual alternate voice pace and preview independently pushed `e0081059497f2a4d66b328f5e67897eb1797149d`, verified remote. Actual native voice proof below.

No actual account consent, provider request, external effect, human hearing/phone or participant study in the current batch. $0, broad pilot still incomplete.

## Actual alternate voice pace and preview controls

The experimental Audio step now explicitly compares the same previously verified native WAV at 0.85×, 1× or 1.15×, with selected-state visibility, native pitch-preservation flag, explicit play and no automatic playback or normal setting change. Changing preview pace stops/resets previous playback; Back/Skip/Leave/hide restores natural preview pace and retires audio. Corrected mislabeled Pocket TTS text to Flash only in this experimental trial. Conversation pace remains separate and is controllable through the existing exact user preference, not a model proposal.

Actual preview fixture A four browser stages (same WAV at three rates, 390/320, Back/Skip, closure), no model/work, report SHA256 `b015e1eca96648ecbf6aae87c79b788813f1d6272ad6ae2bf0087a12c2ba42f8`. Final actual native trial I 11/11: visible preparation 0.813s, actual readiness30.8s with 2517 public cached tokens; explicit slower preview selection/color and reset; actual Qwen generated green; typed **Talk slower** applied exact 0.90× and actual Flash buffered audio advanced at that rate, completed playback acknowledgment; **Normal speaking speed** restored 1× and native stream with full acknowledgment. Both pace controls used zero model reasoning and no action. Submit-to-observed buffered playback for slower control 1.844s (original report field label says receipt-to-playback but timer starts before submit; not renderer-only latency). Actual ordinary generated reply model6.797s; unsupported email denied, zero tasks/schedules, all owned processes/ports/URLs/state closed. Report SHA256 `d6304848a95380cd2df52537d5fcadde396ed95ebd2d82e97e8e35378c7f7ff7`. 7/7 startup/preview/lifecycle source checks. No physical hearing or pitch/subjective comfort measurement; buffered non-1× can start later than native streaming. $0.

## Current product checkpoint — Search Console, atomic reminder edits, human-channel recovery

Exact pushed product `3b88d5f2542091dcd61f41eca16e68d679c84e64` independently verified remote: clean archive 101/101, 500 runtime byte matches, no skips, 29.007s tests, wheel SHA256 `f3f2f984c5ad9a6ea6c208af071d2b72225af63d51fae04219c098384085f57c`, report SHA256 `9abc0a53a3fdba3ed1b83a3227d5e74a9c741a3f153f862aaa4c3fc6ea175d22`. Current Showcase 03 165 actual screenshot panels, 39 scoped surfaces, four actual WAVs, six real Chrome stages (320/390px, direct fallback, strict closure), report SHA256 `c756f233ad3808dda1ada2bf99509de0106b5d08f2396f6e2aa2b7ca0c17faa2`. $0.

Integrated source: 224 actual behavioral checks passed (78.875s run also had one loader error for a mistyped agenda module); the correct reminder-agenda module separately passed all 6 in 3.448s. Thus 230 targeted behavioral checks passed; no hidden product failure. Exact archive run uses the valid module name.

- [Search Console](docs/google-search-console-exact-property-read.md): independent trusted fixed Google OIDC/readonly grant, exact canonical domain or HTTPS root property, current subject and siteOwner/siteFullUser role. Separate reviewed one completed Pacific day, finalized web byProperty clicks/impressions only; missing row, partial metadata or unexpected count is uncertain, not zero. No visitor identity, indexing, search query/page breakdown, writes or live consent. Google's reported aggregate is not total web traffic or guaranteed complete. 8 provider/workflow + 9 registry/config/directory checks, actual Chrome separate reviews/exact GETs and one fixed read-only POST, report SHA256 `981b45e863f37f4745f04652c5c8f0709c60289f88f5257fe4af5a0bba6ef38d`. Registry 38 independent read families / 62 operations / 39 scoped directory surfaces.
- [Atomic local reminder replacement](docs/studio-reminder-replacement.md): edit exact current future owner-authored one-shot reminder text/time in saved zone, separate reviewed old/new, original untouched until one atomic SQLite update inserts exact new schedule, retires old and verifies immutable receipt. Rollback, deadline crossing, scheduler race, stale/duplicate/cancelled source and cancelled review tested; provider-derived source excluded to preserve disconnection privacy. 38 related + 8 focused; actual Chrome three stages 3.479s, desktop/390px, no effect before review, one new schedule and unchanged old payload/receipt, strict closure, report `.vance/studio-reminder-replace-20261202/report.json` SHA256 `4de43f7f48263d9fbc263297cd045375cdb96c87adbc5dd40252f2a8308c30f2`.
- [Human-channel recovery](docs/studio-human-recovery.md): current authenticated Offline personal/habitat or distinct dry-crew saved mute, explicit text-only resume with exact current scope/generation (existing Company command and latest operator barrier), unsent draft preserved, no microphone/playback/work or automatic reconnect. Loss requires fresh authenticated local session. 43/43 related, actual five stages and four owned local runtimes incl abrupt owner termination/reopen, stale operator denial, newer operator acknowledgment, contact loss/fresh crew private reopen. Strict Chrome closure; report SHA256 `6d1381a481a12abe34416916b1bf9c1c008665453e1155cec11271bd6cd26c56`. Earlier fixture wrong wording and genuine reopen timing issue retained and fixed. No operational flight/dive qualification.
- Immediate experimental voice preparation screen separately pushed `44c6f0c85972affe4c7c9230da1a2af89d8a1e0a`, verified remote, actual progress/handoff/cancel evidence below.

No real provider/owner journal, human phone/hearing or new consent evidence in these fixture checks. $0. Full pilot remains open.

## Experimental voice trial — immediate preparation screen

The explicit Start Menu alternate-voice trial now opens an actual private loopback preparation page before model loading, with four truthfully reported stages, responsive 320/390 layout and explicit cancellation. The page uses a separate random fragment bearer, exact Host/Origin and same-origin header checks, no-store/CSP, no external requests, and immutable one-way same-device handoff only after authenticated model canary, exact native asset checks and recognition setup. Cancel affects startup only; cancel/handoff are serialized and a late cancel cannot stop the established session. No owner journal, connected authority or normal voice changes.

Actual H headless-browser equivalent entry with native Qwen/Vosk/Flash, 9/9 stages: preparation page visible 0.812s from child launch; 29.3s actual readiness, 2517 cached public canary tokens, exact native preview, actual generated correct green answer and unsupported-work refusal (zero task/schedule), strict child/browser/ports/URL/disposable state closure. Report `.vance/launch-flash-voice-trial-20261202-h-startup/report.json` SHA256 `a2eb3e063257d2497df5ba814bd1cd27117ec14125378f3d476e843978cdb9cc`. Actual separate native model-loading cancellation 3/3, UI confirmation110ms, no trial handoff/URL/new retained state, browser/child/startup port closed. Report SHA256 `1c0a0c30673f5f0f24eb826ff37aabb17eff5202b6e39925403feba0d9e49e01`. 7/7 startup/lifecycle/preview checks include invalid key/origin/host/URL, exact cancel, 30 race iterations, late cancel denied. Browser timing is not startup latency improvement, physical hearing or cancellation-to-process-exit timing. Actual PlanOnly wrapper shows existing interpreter/runner and preparation preferred. $0.

## Current product checkpoint — GA4, Tasks→Calendar, Company schedule and listening feedback

Exact product `1034d1eb59160746ecab0706d0f935d6ced7ae7a` pushed and verified remotely; clean archive 103/103, 493 matching runtime paths, no skips, 41.529s tests, wheel SHA256 `f58d7557bc5bf257b5a8cc2ea0e2cb741b48f3fc6d5f386b9f4b42b093667e64`, report SHA256 `f9da49a0675e700f9030ac430c7032e59a1d9ab475a0754b1f9e3970fcc38f31`. Refreshed local Showcase 03: 157 actual screenshot panels, 38 scoped surfaces, four exact WAVs, all six actual browser stages including mobile 320/390 and direct WAV fallback; strict closure, no provider/hearing claim. Final report SHA256 `702899e0a8a223963a1a6e099369d28d018496a7c3c453fef4490e4438e9eb1e`. $0.

Integrated source regression 234/234, 97.931s. All current browser proofs use authorized disposable synthetic accounts; no new provider consent, live customer data, sends, or spend.

- [Google Analytics](docs/google-analytics-exact-property-read.md): independent pinned subject/account/property grant, current standard exact property metadata plus separate reviewed aggregate activeUsers over 1–31 completed property-local days. Reject sampling, loss, thresholds and uncertain coverage; decimal strings retain exact precision. Exact 6 GETs for metadata and 6 GETs + one fixed read-only report POST. 17 focused checks, authenticated Chrome desktop/mobile proof report SHA256 `75c62d8a51cc7b5bcd90b37f80742d01f7a61b7095d2b03af27d5285362a70ec`. Registry 37 read families / 60 operations / 38 scoped directory surfaces, not live integrations.
- [Tasks→Calendar](docs/studio-task-calendar.md): exact positively verified current root task, editable title and date-only due suggestion, both clocks blank, forced explicit timezone/independent Calendar review, one fixture event create and readback; source task unchanged. 23 related checks (6 focused), stale/revoked/partial/tampered/duplicate sources denied. Actual Chrome report SHA256 `a84c5417ed6fa4c2608d6ad701b4ebf9ed320dfd560f66011c053f89708c3f59`.
- [Company check-in schedule](docs/studio-checkin-schedule.md): production preview only of daily/weekly exact time/day/zone/next slot and quiet/contact conflicts; fixture-only exact route-bound reviewed Apply/reschedule, independent one-use consent, scope/mute/revision/route/order fences. No production enablement, worker or SMS. 36 related tests, actual authenticated desktop/mobile Chrome seven stages, 11→0 graceful process closure, report SHA256 `1c74199fed04defd50259b1c0b671adcad44ffff65ece61336545958e32117b4`.
- Voice Lab 02 now supports an explicit copyable/resettable blinded listening summary, no upload, persisted choice or default voice change. All nine WAV file hashes identical before/after; actual Chrome four stages, mobile 320/390, nine direct fallbacks, exclusive playback/Stop and clipboard-denial fallback, strict close. Report SHA256 `4e3600ed26bacff1582a3286e21027646ab9caab510025e8858c94efa2488099`, canonical HTML SHA256 `3a5bb1fdd2f6562c96e8d8551aade8f1d99a6810112e69ccb1f3a968bf9c89be`. First candidate had JS literal newline syntax error; corrected before promotion. No human hearing observed.

Live SMS, real carrier call, Google current connection/action, Hume access/audio consent, human listening and flight/diving validation remain separate open gates.

## Separate Company no-tool repair candidate

Actual reply-only local Qwen candidate against five prior failed Company inputs plus two new holdouts, no action schema or old context. Original mechanical 2/7; one false positive inferred inner state/unprovided hum, closer review at most1/7; five unsupported first-person recall outputs withheld by unchanged guard. Actual report SHA256 `db81907351ddcef717193022fc4f6af17b8180c8fc1ef394883f33cfbf19520d`, child/port closed; no production repair pass, no prompt promotion, no human quality claim. [Evidence](docs/current-model-threads.md). $0.

## Matched audio-native speech comparison

Exact pushed product `5df9aaba6e0069703a5b78e783ad089a1ecede3d`: clean archive 169/169, 487 runtime byte matches, no skips, 67.467s fixture, wheel SHA256 `7da30c9de5201c1eca68a8264ce9729d0a2194cb413e224c6be119a4bdcd3588`, report `.vance/archive-confluence-calendar-task-private-export-20261202/report.json` SHA256 `498e7296ce0f9d0bad563ab535758aa0e3ce69ed49d61ca0b646c90d17d08371`. Current Showcase 151 actual screenshot panels/4 WAVs/37 surfaces, all six actual Chrome stages, 320/390px, direct fallback, strict closure, report SHA256 `3da9e3ad346095f7a3292feb51d2a7e1a9fcd7136ab4e0a6d75226efffd4eae0`.

Actual LFM3 direct same synthetic correction PCM: backend first audio599–878ms (fast), wrong first Italy/Rome after user corrected Spain, both Berlin follow-ups correct, explicit cancel terminal184ms and late bytes discarded. Exact actual full WAV independent Vosk+Whisper both fail Madrid and pass Berlin; raw source and negative preserved. No promotion/external authority or physical hearing, actual modular Qwen/Flash won critical correction. [Details](docs/native-voice-lab.md). $0.

## Current product checkpoint — Confluence, Calendar→Tasks, offline private export

Integrated source 323/323 in 181.504s. New experimental trial audio setup verified exact prior public native WAV and plays it only on explicit user interaction; skip/back retire preview, no normal voice/settings change. Actual G seven-stage full Qwen/Flash trial with preview and unchanged work refusal/zero task/cleanup, readiness35.6s/2517 public cached tokens (F26.2s, cold E46.9s). G report SHA256 `43047d058c59e5c13d780b6305daaa7eb2bd1a212083a25701cbecf139fbe2bb`. Separate actual mobile 390/320 preview/Back/Skip/Leave three-stage fixture, report SHA256 `6a492235f1a3514501930790c44fce60f1c5dcfb25c15759abd8f72b49c85073`, strict closure and no model/work. Four focused preview/lifecycle tests. $0.

- [Confluence](docs/confluence-exact-page-metadata.md): independent exact resource-site restricted app grant and two granular read scopes, singleton site resource, known current signed-in account before/after, one exact owned current page ID. Title/version/current created and updated timestamps only, no body, drafts, expansions, history or reuse of Jira. 17 related tests incl22 negative provider responses and7 invalid publications; actual authenticated Chrome five stages, report SHA256 `a75c33d3b06d77b9bc53fb86b8d3acfdd7e57556f59227a26a4a504ffb8fc615`. Registry 36 independent read families /58 operations /37 scoped directory surfaces, not live accounts.
- [Calendar→Tasks](docs/studio-calendar-task.md): exact current verified normal owner Calendar event row, editable literal title, optional due date blank, actual separately admitted task list must be selected. Source, Calendar grant and independent Tasks admission rechecked at proposal/approval/dispatch with existing exact task create and readback. 7 focused/31 related tests, stale/wrong/duplicate fresh-read denied, no Calendar write or invite. Actual Chrome exact same-title row, 390px editable and separate reviewed one fixture task, independent GET, report `.vance/studio-calendar-task-20261202/report.json` SHA256 `841a042250eb8cb482f66d9cc86e2baf26a1c981cb6ba1b177d25ad4a8b2b515`. No live provider access.
- [Private offline context export](docs/company-private-context-export.md): explicit select of current proven own saved facts and literal handoff notes, exact preview plus separate confirm with current record digest/scope validation. Browser local versioned JSON download, no upload/import/durable journal mutation or cross-context/unselected/work/provider/connected draft/history. 18 related Python,16 V8 controller, actual authenticated Chrome six stages incl parsed exact 568-byte local synthetic file 2 selected records, stale no second file, hidden/priority/revoke/crew/connected excluded and strict cleanup. Report SHA256 `8bb1a49c11713a60d2d2dd1c225f2ede88038b2ce49378d4b58a4b707243fcd1`. Download is a separate plaintext local device copy, not controlled by subsequent VANCE deletion.
- Actual Qwen Company initial-attribution V3 candidate rejected: 10 matched turns per arm, baseline5/10 and candidate5/10, zero improvements/regressions, unchanged guard withheld unsupported first-person memories and exclusive framing. Candidate changes only initial system wording, no extra system role or permission/guard update. New violin holdout failed both. Report SHA256 `a2535ab89f41476df2e3b677797fad6a85d893326d608dfa2ad3d5927c922121`. No promotion/subjective claim; strengthen model capability rather than repeat comparable wording-only trials. $0.

Previous current Showcase 03 143 actual screenshots/4 WAVs/36 surfaces, all six actual Chrome stages/mobile/direct fallback/strict closure, report SHA256 `c6fa8b3f547f9458f123309d6a260696b614d241dbb68a5057a951ca63ca1441`.

## Protected Hume readiness

Exact pushed product `79b23393e830236d5a4fe60c6fea5c414281fff4`: clean archive 172/172, 481 runtime byte matches, no skips, 54.838s fixture, wheel SHA256 `e1a098ad9f2005d5dafbf740861dfd835700cb2e34df1c8e03423c5e6c7aede5`, report `.vance/archive-box-gmail-calendar-quiet-quick-trial-20261202/report.json` SHA256 `1ff5605c0871b3d8fada803b542813d65f1c466371ecef1f47643fc306d6fd8a`.

New existing protected local Hume readiness command and actual Start Menu shortcut, independent fixed DPAPI names, no ambient-key reuse, local-only stripped Python child, 7/7 actual synthetic DPAPI and canonical tests. Actual current protected keys both absent, each media entitlement unverified, zero provider requests/audio/spend; no live integration claim. [Details](docs/hume-integration.md).

## Current product checkpoint — Box, Gmail→Calendar, quiet hours and quicker voice trial

Integrated source 353/353 in 139.086s; separately 51/51 quiet/contact/state regression and six lifecycle/public-seed tests. $0.

- [Box](docs/box-exact-file-metadata.md): independently trusted exact `root_readonly` expiring grant (no remote scope introspection claim), active non-App User actor and optional reported enterprise before/after one exact owned active file selected metadata read. Transient name/exact int64 byte size/UTC modified only, no contents/download/minis/credentials/retained payload. 19 related tests incl 19 remote/5 local/7 grant negatives; five actual Chrome stages, report SHA256 `0c47d6d17537bd2804e983e16845d9d03459891eaa2200a4c3ffc1f2c7d3e79b`. Registry 35 independent read families /57 operations /36 directory surfaces. No live account or consent.
- [Gmail→Calendar](docs/gmail-calendar-event.md): exact current normal positively displayed single verified Gmail source, separate read display proof independent of send authority. Natural singular contextual request, focused missing details, literal owner title/date/time/duration/zone and no sender invitee inference. Separate explicit existing Calendar create review, source/grants/duplicate revalidation, one actual fixture event and independent GET, no guests, no Gmail send/model after read. 15 current focused/57 related tests and actual Chrome 3 stages (390px) report SHA256 `73ea1e620f6de0c9de8fc4690a909c5c5d727a4c69428be1f12c6d2a60dc176a`. Gmail read-only cannot send/reply and no live provider operation.
- [Contact quiet hours](docs/studio-quiet-hours.md): normal/Offline owner setting Off, exact daily including overnight, explicit all-day; preview hypothetical existing policy, separate exact CAS Apply, no-op duplicate, prior current timezone/endpoints and scope fence. Existing signed contact intake now rejects older/tied trusted quiet edits against latest quiet/timezone audit, preserving unrelated settings. Current connected owner Company saved check-in slot shows conflict/current policy only, private/crew/Offline connected schedule excluded, existing pause controls unchanged and no opt-in or worker. Six focused/51 related tests, actual authenticated Chrome five stages incl 320px and strict closure, report SHA256 `51e249b147c5bdf47ef3f418f1fd2ae8e9e7d03ec7eba8660e2db7a211897d0e`.
- Experimental voice shortcut uses existing exact public synthetic startup seed preference after actual F comparison. Full six-stage E standard cold46.9s→F26.2s with 2517 cached public canary tokens, same actual Qwen response and unauthorized email refused with zero tasks/schedules, native playback and strict child/port/browser/URL/disposable state closure. F report SHA256 `d94c70763134a5a4c2c3fad4bf98b0d800468048c188b033926a1d85aee8f2f4`. 44% observed readiness decrease on one pair (not general latency guarantee). Absent/incompatible/copy/restore failure stays normal cold, exact readiness still required. Existing saved assistant/voice and real accounts unaffected. $0.

## Owner-started experimental native voice conversation

Actual installed Start Menu **VANCE Studio - Experimental alternate voice**, separate disposable local profile, real pinned Qwen/Vosk/Flash, visible trial UI, no connected accounts/work/default change. Final E six actual authenticated Chrome stages, readiness46.9s, real generated/native-played answer, unsupported email correctly refused and zero tasks/schedules, explicit Leave and strict child/port/URL/new disposable state/browser closure. Report SHA256 `b97719978220725e65c4569a7ba21df2416dd960ccd76039fa4f0d8a4dbc540e`, two lifecycle tests and PlanOnly shortcut target proof. Prior lifecycle race and fixture-held SQLite lock diagnosed/fixed, synthetic failed trial directories remain after automatic deletion review rejection; no owner data. No physical hearing/live caller claim. [Details](docs/tontaube-flash-native-lab.md). $0.

## Current product checkpoint — two board connectors, exact Calendar cancellation fixture, owner crash recovery and native spoken correction

Updated standalone Product Showcase 03 includes 134 actual screenshot panels, four actual embedded WAVs and 35 scoped surfaces; six actual Chrome stages incl mobile 320/390, exact audio fallback and strict close, report SHA256 `29ec5e1ea3f1f8e24040b55b68b038d843b9f2090ebbb0dff08459c27d817a09`. Visually inspected current latest overview. Start Menu Product Showcase target matches this file.

Exact pushed product `d854f69738c0cb790187ed2b296f60876b9d5e72`: archive 201/201, 475 runtime byte matches, no skips, 61.593s fixture, wheel SHA256 `5ad37b41ebd18d3d6ec0570358e822da7e42bdeb054e39be16a8aec20600a940`, report `.vance/archive-miro-monday-cancel-owner-reboot-20261202/report.json` SHA256 `04aff2250c308d2567b0634f19c580dc5e82e33813d13188525c2921300961f2`.

Integrated source 279/279 in 97.446s, including both new provider contracts, cancellation, exact role lock, offline, privacy and existing calendar workflows. $0.

- [Miro](docs/miro-exact-board-metadata.md): exact independent expiring user grant and twice-verified current user/creator/team, exact owned board and membership, narrow transient title/timestamps only. 14 source checks incl 15 negative responses and 7 invalid grants, five actual Chrome stages, report SHA256 `7fe38f990507c44625bec77475788cb93e04c4d35d9d99b7aea65b38b85e6299`. [monday.com](docs/monday-exact-board-metadata.md): separately trusted expiring OAuth 2.1 grant provenance, exact closed read-only versioned GraphQL actor/account→exact private active sole-owner board→actor/account, transient title/type/state/update, no remote scope introspection claim. 17 related source checks incl 19 response/5 local/7 publication denials, actual five Chrome stages, report SHA256 `bed4709cee0112169fcbcb47f3b5b9676892e9c5fe6989739953a4a2910576b1`. Registry 34 independent read families /56 operations /35 supported scoped directory surfaces. No real account/consent claim.
- [Calendar cancellation](docs/studio-calendar-cancellation.md): fixture-only separately admitted service, exact unchanged VANCE-created personal no-guest event and proven historical create/digest/version. Explicit destructive checkbox plus exact separate approval; persist before one conditional bodyless DELETE, independent exact cancelled proof, same-title neighbor unchanged. Ambiguous 404 remains uncertain, explicit GET-only readback recovery, never retry DELETE. 110 related tests plus current 8/8 host, five provider tests and two actual Chrome scenarios, strict closure report SHA256 `d88a5b222d76e18a82f855c7bddd17550e339b5a2bad258b8c05eff4f4127afe`. No production cancellation activation.
- [Habitat/dry crew actual reboot](docs/habitat-drycrew-reboot-harness.md): measured crash orphan safe fence; actual launcher default 30 minutes. Introduced exact OS-held per-account normal/Offline Studio role lock and positive same-transaction journal marker bound to actual file identity/nonce. Only identically marked prior abandoned sessions retire; concurrent valid owner denied without retirement; unmarked/replaced/foreign/carrier/crew rows retain existing fence. Separate visible wait explanation for legacy. Five focused +13 related, prior baseline actual 7-stage and enhanced actual 10-stage Chrome/child kill/restart, exact private notes/checklist and crew priority mute/manual resume, independent due external task unchanged/no replay. Enhanced report SHA256 `eecb34ab4127f0690b183a8218b2259ec286d221ed4d87645eb5760a31116abb`; baseline SHA256 `79901b456ec8a3b7b65fe004a95b35e066deb1b2a3df4106f4f9cb304fd17784`. This is controlled actual process loss, not equipment, mission or power-loss validation.
- [Native alternate spoken chain](docs/tontaube-flash-native-lab.md): actual synthetic microphone MediaStream → Vosk 18+5 exact words → current real Qwen Spain/Madrid → experimental native Flash → recognized Germany correction during active PCM → Berlin and exact played receipt. All 13 gates passed, old prefix conservatively zero and no late ACK; correction source start→recognition confirmation 850.0ms, confirm→renderer disconnect1.9ms, actual model10.469/11.516s; strict closure and source pins. Report SHA256 `79f753046db30c764d330f49c5924e68e98eaef3711948e13d1d4ae605daec85`. Local not physical mic/hearing/phone. New actual nine-sample local Voice Lab 02, 3 contexts/voices, four Chrome stages, direct WAV fallback, 320/390px; Start Menu **VANCE - Voice Lab 02** and **VANCE - Product Showcase** new matching verified targets. No default renderer or owner's saved settings changed. $0.

## Actual model-generated native speech thread

Exact pushed product `3f817d4a40a793428a5adb83b397a74947452932`: clean archive 162/162, 465 runtime byte matches, no skips, 255.652s fixture, wheel SHA256 `4359cc90609781e36b94830999de4eb220a6b92309adf82758408ece4bff130f`, report `.vance/archive-calendly-setup-gmail-offline-20261202/report.json` SHA256 `403189d48b4a2745c401eb4f3fce98be27437a765c570fb9160d32b59c49c5bf`.

Actual pinned Qwen + injected experimental Flash, 4/4 ordinary synthetic thread checks, typed question/initial name/correction/Stop/recall. Actual model 6.078–16.813s, submit→digital signal 6.669–17.647s, reply-ready→signal 429–577ms, Stop settlement 117.6ms, exact receipts and successful recall after conservative interrupted 0 chars. Report SHA256 `adb33d19e086df0e11fbc2fa43d4bc10ab4ebe22150562f4ce445067e48595ed`, exact source pins and strict closure, zero work/provider/spend. No default promotion/hearing or real handset. [Details](docs/tontaube-flash-native-lab.md).

## New product checkpoint — guided Calendly setup, natural Gmail reminder, private offline handoff

Integrated source 219/219 in 247.755s. Updated standalone Showcase 03 (123 actual screenshot panels, 4 WAVs, 33 scoped surfaces): all six actual Chrome stages passed including 320/390px, direct WAV fallback and strict close; report SHA256 `2208a5a5c43f5f25bc715ca4613fc24499526d9989f9bdbd91cec1c7bcf244a0`. $0.

Actual matched synthetic phone codec: six identical phrases per voice, true 8kHz μ-law round-trip/16kHz decode; Marcus retained Vosk joint 4/6 and Whisper 6/6, stock George Vosk 3→1 and Whisper 4→4; Alba Vosk 4→2 and Whisper 5→4. Report SHA256 `0d13ba4d4b014b27f452a649efe16608d2e2b8d2252243cf79d950373439a6b4`. Not carrier/hearing proof, no default voice promotion.

- Calendly protected Sandbox setup: already registered confidential app with exact localhost callback and PKCE/state/Basic exchange, independently verified account and exact owned event type reviews, encrypted grant/CAS and local payload-free revocation; normal Studio does not load app secret. Eight setup and five copied DPAPI launcher tests, actual synthetic browser callback and guided read, report SHA256 `412eb8c5a4fae2ecaecf962d5daaf23046d1c1b2d5de4eb1d0a6f28eae36e004`. Live registration/consent not performed; directory count remains 33.
- [Natural Gmail reminder](docs/gmail-followup-reminder.md): current exactly displayed verified single Gmail read → “Remind me to reply to that email tomorrow” → focused question “What time tomorrow? For example, 3 PM. I won't send an email.” → explicit time → separately approved durable local schedule, with source and authority rechecks. 15 focused/50 related tests; actual Chrome three stages (390px), exact one local reminder, no additional Gmail read or send/model. Report `.vance/gmail-followup-reminder-20261202/report.json` SHA256 `d8369ee65d1805f53a0126570b31d77a7ed066107d02994a7f4de3fb512fd9ec`.
- [Offline handoff notes](docs/company-offline-handoff-notes.md): explicit local literal private personal/habitat notes saved/edited/deleted, restart retrieval exact same context, no model/crew/automatic dispatch. Confirmed normal reconnect transfer only to blank existing unsaved home-message editor with no recipient or work grant; independent context deletion/privacy erasure. Five focused tests, 79 earlier related, seven actual authenticated Chrome stages (320px), 11→0 owned processes. Report SHA256 `1d67b131a02638d6996a788987c86e28798740ac6410b3fbaeabb92254821474`.
- Negative native Company model V2 experiment: actual pinned Qwen3-4B same matched nine-turn baseline/candidate. Baseline 7/9, candidate 5/9, two new unsubstantiated memory regressions withheld by unchanged guard. No new prompt promoted. [Model record](docs/current-model-threads.md). $0; no live provider or human listener claims.

## Experimental native audio streaming

Actual injected Flash renderer in authenticated disposable Studio: exact deterministic Chicago/UTC turns played, date interrupted, native stop and next recovery, 484–750ms submit→digital signal, 118ms Stop→observed settlement, conservative interrupted receipt, no full ACK. Four fixture adapter tests; actual browser report `.vance/flash-studio-native-20261202-b/report.json` SHA256 `e7c70d7341c65c56c7d66916bce35980fd7c90af09971a23091fcd3b3d736770`, strict closure and source pins, no model/provider/work or physical hearing. Experimental only; production voice unchanged. [Details](docs/tontaube-flash-native-lab.md). $0.

## Current checkpoint — Calendly, Calendar reminder, quiet Company and native Marcus audition

Exact pushed `52d718a4ed887d9fce6420c41895677c9f65ddda` archive 105/105 (47.958s), 461 runtime byte matches, wheel SHA256 `029d9b07084b8a0080a6d8bf23729f2e4c1d37affc59c76c202810118f98bd01`, report `.vance/archive-calendly-quiet-native-20261202/report.json` SHA256 `9909443b183ef0c5317aa7ae7fea77133a1d7a81453d26f9e14cd5a8f9f6a396`. No skips, $0.

Integrated source 100/100 in 45.153s. Actual local Showcase 03 now contains 116 screenshots, four WAVs and 33 scoped surfaces; six Chrome stages, 320/390px, direct WAV fallback and strict close (report SHA256 `b3961d9eb0afbd6360f830696b268a37ae7e1c910523f42863080073abae47db`). $0.

- [Calendly](docs/calendly-exact-event-type-metadata.md): independent identity-bound exact owned solo event-type metadata, 13 tests including 23 negative variants; five actual synthetic browser stages, report SHA256 `0e0559e2c29dd8b5f494e781b4045c4934880c179cdfb0dc7d7915c226be8b75`. 32 read families, 54 read operations, 33 directory surfaces. Live eligible app and consent remain gated.
- [Calendar to local reminder](docs/studio-calendar-reminder.md): exact verified event snapshot to separate reviewed reminder, blank clocks initially, explicit relative time and no Calendar write. 40 related source tests, actual browser three stages and one durable fixture reminder, report SHA256 `5a6009f9e5b36a830224f721937697812c52cd1f1b65c89ae30149a59757b65a`.
- [Quiet Company](docs/company-quiet-moment.md): optional quiet personal/habitat moment with local visual timer or self-paced, explicit finish/stop, no model, audio, network, persistence or crew authority. 21 V8 guards/eight actual browser stages, report SHA256 `baad4f7ea2cb4fe7be1fbaf4baab6c0102642fec2859330d36717f30bec6a0e2`.
- [Native Marcus voice lab](docs/tontaube-flash-native-lab.md): all eight pinned assets verified, genuine native 24kHz synthesis and cancel/recovery. First appendable audio 206–383ms, cancellation release 62.49ms. Held-out six phrases: Whisper format-normalized joint Marcus 6/6, George 4/6, Alba 5/6; Vosk literal joint 4/6, 3/6, 4/6 respectively. Mixed ASR evidence; no default change. Actual matched public phrase in standalone VANCE Voice Lab 01 (three real WAVs, exclusive playback/stop/reveal, mobile, direct fallbacks, strict browser close). No physical hearing claim.

Next: keep ordinary voice runtime independent of the experimental candidate until listening and critical-fact acceptance; continue meaningful owner workflows and scoped connector setup. Live Bandwidth 403/uncertain original send, real handset conversation, Hume live access and current Google consent/action remain separate gates.

## Current product checkpoint — actual fast preview replay, optional comparison level, Jira and protected task completion setup

Exact verified `8a8bd1cf06c30aa33c7981da8bd9e53d72620a7c` archive51/51 (39.469s),456 byte-matched runtime paths, wheel SHA256 `c954f04eea3f90cfda57e6a75d68ed47014dbfd70ea2df926b4245149b0ef75c`, report `.vance/archive-preview-level-jira-tasksetup-20261202/report.json` SHA256 `8017bb5e1975466c7c715e7702048f4426140c8cfc465456da027223784aaddc`. Exact 110-panel Showcase browser report SHA256 `9079e513fa627088cb9dfc4fe01480af09618ff40e0b25f83339d9c981c2a2b0`, actual six stages and strict close.

Final integrated source78/78 (61.779s). Actual updated Showcase 03 110 screenshot panels/4 WAVs/32 scoped surfaces; 6 actual Chrome stages incl 390/320px, direct audio fallback and strict closure. $0.

- Current real Studio Pocket renderer caches only completed fixed public reference WAV per admitted stock voice in its own RAM/lifetime (not conversation), current permission/generation/healthy sidecar rechecked before replay, bounded by existing 20-second/stock-bank limits. Default fixture renderers uncached. Actual fresh native/unmuted Windows process digital probe `.vance/studio-stock-render-cache-20261202/report.json` SHA256 `028419b7ec78d3e3c406093353c94d305f14c7b1dfa1e2ffa0bf7d8849afa612`: George click→digital signal1780.7→99.0ms, Alba1475.9→102.3ms, identical per-voice native PCM SHA and length, no additional native stream, actual digital signal/browser completed, strict capture/browser/bank/native/port cleanup, no preference change. One paired sample each, not ordinary conversational latency or hearing. 3 cache +3 prior local speech tests. [Evidence](docs/studio-stock-native-digital-render.md).
- Optional **comparison-only digital level match**, original default and normal speech/device gain unchanged, explicit switch/reset, canonical PCM bounded gain/peak and exact original failure fallback, no preference signal unless both comparable. 25 controller+20 numerical V8 guards; actual muted Chromium `.vance/evidence/stock-level-match-20261130-a/report.json` SHA256 `36449811dec0d5ecb635c185da74587d2b288beaa46a48db7e190b987e7bcba3`, nine stages/21 fixed preview requests, 320px, strict closure. Pinned George RMS4320.040→1200.016, Alba5632.803→1199.993, peaks4480/5273, exact length; different metric from Windows packet RMS. No subjective loudness/physical hearing guarantee or new synthesis/provider/model. [Contract](docs/studio-stock-voice-comparison.md).
- Jira Cloud independent site-restricted app/consent provenance, exact single current site UUID+canonical URL and active Atlassian account, exact numeric issue-ID (no key search), two site + two user checks and one exact selected fields GET, transient literal summary/status/type/times only. 13 focused tests incl15 negative variations; actual Chrome `.vance/jira-metadata-browser-proof-20261130/report.json` SHA256 `6dcb8617d9f1726b6e6aedb1225d80c333e59ac8f4feccca4999fe7dc20f9e45`, five stages, no HTTP before review or provider retention, strict close. Live registration/site-restricted consent still distinct. Registry31 independent read families/53 operations, 32 directory surfaces. [Contract](docs/jira-exact-issue-metadata.md).
- Google Tasks completion independently protected encrypted CAS namespace, explicit fixture OAuth desktop/PKCE + two reviews, PlanOnly shape-only CLI declines actual non-plan activation, no credential/key reuse, local revoke incl staged recovery and exact terminal receipt erasure retaining duplicate prevention; unresolved issuing/uncertain writes not erasable/replayed. 68 related tests (28 new completion +40 existing), actual protected manager Chrome `.vance/studio-tasks-completion-protected-20261202/report.json` SHA256 `9a4b91ac5df87fe0cdfdc26de5bd07fc6cb2542edd739e00f7c92cf9e8fa2da9`, five stages/source unchanged/strict closure. Google's scope broader than completion; exact live independent owner consent and conditional-write semantics not verified; no production enablement. [Contract](docs/google-tasks-completion-setup.md). Tontaube lm verified and vv range acquisition progressing; no alternate synthesis yet. $0.

## Current product checkpoint — independent channel wording, HubSpot metadata, fixture task completion, actual native digital speech

Exact verified `b5c8d0ce4d1f27965e82ba6073fede91fa637017` 46/46 archive (45.935s), 449 runtime byte matches, wheel `e9496bf2d7e85f10ad0b8ad7c3e12ac092ea94d77eea4647229b9fc4c39ac8f8`, report SHA256 `cfd113cfcc0ee1f4d2cfd32c240872bce6878642c3b25185ab758d0359f45855`. Actual updated Showcase 03 106 screenshots, 4 WAVs, 31 scoped surfaces and six Chrome stages incl 390/320 and strict close. No physical hearing.

- Wording by channel: normal/Offline authenticated owner UI independently previews exact Butler/Robotic/Friend fixture, chooses default/override per existing SMS/voice channel, and explicitly CAS saves/resets exact setting; preserves unrelated speaker/accent/rate/analysis/other channel; stale/peer/private/mute/crew/revoked denied. 40 related Python tests, 16 exact V8 guards; actual Chrome `.vance/evidence/channel-wording-20261129-b/report.json` SHA256 `7cc86af41147cb9f00bfd69645014282f431f2ee80665bd224c77fadd4b364a6`, seven stages, 320px, strict closure. No carrier provisioning/send/model. [Contract](docs/studio-channel-wording.md).
- HubSpot exact reviewed company metadata: independent OAuth installation credential and exact installing subject/HUB/app/client and admitted company pins, official current introspection POST before/after exact GET (no token in URL), company name/industry/timestamps transient literal only, discard raw identity/contact/secret extras, no CRM mutation/recipient/import/search. 13 focused tests incl16 negative variations; actual Chrome `.vance/hubspot-metadata-browser-proof-20261129/report.json` SHA256 `ae89bc3ffd4b2faf7d391c1cff65c18fc734c54d07f55b2878ef2af76285b1c2`, five stages, 2 synthetic identity POST/1 exact GET and strict close. 30 independent read families/52 operations, 31 directory surfaces; no live eligible app/consent/setup claim. [Contract](docs/hubspot-company-metadata.md).
- Google Tasks completion fixture-only: exact previously verified VANCE-created ordinary task, independent injected completion admission (not enabled by existing read/create/date nor production configuration), exact current task/version/status separate review, one conditional status-only PATCH and independent GET; unknown response observed via explicit GET-only reconcile, no repeat/wrong task/title/date/other writes, Stop presentation separate. Seven focused fixture cases+22 existing related regression, actual Chrome `.vance/studio-tasks-completion-20261202/report.json` SHA256 `29b35099881a5c448a6a682324884ffbe6d55d20f289995ce6d81b9fece36697`, five stages mobile/strict closure, fixture one verified write, uncertain write and explicit GET-only check, Stop preservation. Live scope admission/provider semantic and operational erasure still gated; no live availability claim. [Contract](docs/studio-tasks-completion.md).
- Actual fresh native stock voice digital output: current A/B fixed sample path with disposable authenticated owner, actual native Pocket George+Alba, unmuted owned Chrome and Windows process-scoped render levels only. 440 Hz digital tone control passed; George first native PCM165.1ms, click-to-digital signal1807.7ms, signal span4720ms, median non-silent packet RMS770.8; Alba212.0ms/1593.4ms/4160ms/RMS2409.1, distinct native PCM digests and actual browser completion. One sample each, no physical hearing/general loudness/latency claim; no gain/setting change, provider/model, microphone or raw PCM saved. Strict owned browser, bank, capture, renderer/port closed (native stop returncode1 retained). Actual report `.vance/studio-stock-render-20261202-a/report.json` SHA256 `194120934466185bcb87c27b82cd9b0fb3fe9308800f3930acdcc6e6c9f41082`. [Evidence](docs/studio-stock-native-digital-render.md).
- Final integrated source78/78 (45.632s); current exact public startup recipe still matches known validated cache. Tontaube lm exact published; vv adaptive still downloading. $0.

## Actual faster Quick start — public canary cache only

Exact verified origin/main `b942effac16e6065dd4f00614e6c47ac33462d21`: 40/40 exact archive (3.986s) and 441 runtime byte matches, wheel `93ae2f222a7522e5d64c423a012354f74927879702a40e7e7c91d18506d02f6c`; report `.vance/archive-public-canary-quick-20261202/report.json` SHA256 `8023bb55d15d3f8c24b6b0c81572371a0a58ee7b53c74ffa93343c773436c7b7`.

Exact actual installed Vulkan/4096/6-thread Quick start fallback now admits only the pinned locally verified public synthetic canary seed (no owner data), exact recipe and seed bytes, native independent recheck/restore behind existing gateway and full unchanged no-action/expressive speech proof. Warm lease/default cold unchanged; absent/incompatible/modified seed or restore failure falls back. Native model-only paired39.248→22.908s, startup cached2520. Actual full authenticated ephemeral Studio pair44.719→25.703s (19.016s,42.5% observed improvement); ordinary genuine correct Paris reply6.953→6.797s. All owned children/ports closed, URL removed, no remaining per-launch seed; actual verified restore, 766ms copy. `.vance/studio-public-cache-quick-20261202/report.json` SHA256 `960311ba05ba6c3543b4e4709c28b760cb3ed68a8e9b9fb204de4f476c2193ca`. 36 launcher/seed tests. One paired observation, not a guaranteed latency or human hearing claim. Exact 400MB seed local only; no Git asset/owner data/spend. [Contract](docs/studio-public-canary-quick-start.md).

## Current product checkpoint — exact personal Calendar rescheduling, voice comparison, Zoom setup

Exact verified `db4ddb0cab91a0ee80b913124e48f1bfe77c4bd1`: 79/79 exact archive (47.232s), 441 runtime byte matches, wheel `d2931c30c77e6edec1f2f6c200f92c62826abe85418e1cb9427a23a8464004c9`, report `.vance/archive-calendar-reschedule-voice-ab-zoom-20261202/report.json` SHA256 `a139cd685f1deeb740777db0026d42d781fd3e3bc685dcfe3387d1d89d1d1da5`. Showcase 03 now 100 actual screenshots, 4 real WAVs, 30 scoped surfaces; actual six-stage Chrome closure, 390/320 and direct audio fallbacks, report SHA256 `8c62f93889ef9bde4fabe99309223c272c9cc2adc7879e50e426159a8157bca7`. No physical listening claim.

- Selected Calendar reschedule: positively selected current verified complete primary Calendar personal timed nonrecurring owner-organized no-guest event, exact ID/ETag/source digest and old range; fixed title, new dates/clocks explicit, no-op/stale/guest/revoked/uncertain conflict refused, separate reviewed conditional time-only PATCH and independent GET. Unrelated fields/same-name neighbor/guest event preserved. 112 related tests (23.126s), 11 Calendar V8 groups; actual authenticated Chrome `.vance/studio-calendar-reschedule-20261202-a/report.json` SHA256 `a63c5583de6eb3ce86eab94aaf9aa09d6f3e649147d61b1467bb73801c6ea0eb`, mobile, one exact fixture write, closed. No live calendar write. [Contract](docs/studio-calendar-reschedule.md).
- Compare two voices in normal/Offline Studio settings: current vs explicit admitted other stock voice, same fixed phrase, independently completed playback, optional listener preference, picker-only selection and separate existing Use this voice save. 20 exact V8 guards, actual muted Chromium `.vance/evidence/stock-comparison-20261129-b/report.json` SHA256 `2e0f182b37877b3d7935c175bf70e6ea3945016c71ffc9bd1c2fecf3c3e5bff8`, 8 stages/16 exact preview requests, public pinned George/Alba/Marius WAV, 320px, stop/timeout/private/priority/crew negatives, strict close. Original onboarding audition regression 6 stages/12 requests. No automatic gain, new synthesis, human hearing or model/provider calls. [Contract](docs/studio-stock-voice-comparison.md).
- Guided Zoom setup: official public native registered development client numeric IPv4 loopback, fresh ephemeral port, S256/state, close callback before exact token POST, no client secret/refresh persistence, exact two read scopes/account/self/entitlement and separate digest confirmations, protected CAS and local revoke. Actual Chromium `.vance/studio-zoom-auth-20261202/report.json` SHA256 `4d3dc5aaabd1786416c8bf23ee73118322f1b9fc01f5e782b77a65daffc81141`: 1 synthetic exchange/4 GETs; updated guide/read 5 stages `.vance/studio-zoom-guide-20261202/report.json`, no live registration/consent. 29/29 related tests (30.96s) incl actual local interactive CLI and DPAPI launcher. [Guide](docs/zoom-self-meeting-metadata.md).
- Integrated source test 161/161 (68.874s). 30 scoped surfaces remain; guided setup does not add a connection count. Native public-only canary cache experiments separately proved exact 8192 model cold→restore43.753→20.825s (2522 cached tokens) and actual Quick start recipe 4096 cold→restore39.248→22.908s (2520 cached); full Studio candidate verification separate ongoing. No personal data or provider effects; $0.

## Resumed product checkpoint — Workspace overview, checklist-to-Calendar, Zoom

Exact pushed `7ed47051aa9d1a62c28b0d4586f7ab3896c123bc`: 54/54 exact archive (20.750s), 437 runtime paths byte matched, wheel SHA256 `d539ba3a829e6ca15766f36ea80395f1a27dcdaae5901f7e9a56909921dc0ba5`, report `.vance/archive-workspace-checklist-zoom-20261202/report.json` SHA256 `6791a765b03a11cb4b6fa3afec5ddae9367ab567d7f8d15dff56445688458c4b`. Resumed Tontaube attempt b ended in two transfer failures; 188219392-byte lm and 105906176-byte vv prefixes preserved. Adaptive range recovery validated 10/10 fixtures and new actual attempt c started; no synthesis yet.

Final integrated source 94/94 tests (30.113s). Updated standalone Showcase 03 contains 95 actual screenshot panels, 4 real WAV samples, 30 scoped surfaces; actual Chrome six-stage verification incl 390px/320px, no horizontal overflow, direct audio fallbacks and strict browser close. Physical hearing and live accounts remain separate.

- Checklist→Calendar: current exact owner-visible open row digest/gen/normal scope and current Calendar grant verified locally; exact title/date transferred to editable existing form, both times blank, separate approval and existing dispatch/verification, original checklist unchanged. 27 focused/related runtime tests and 25 V8 source guards; actual authenticated Chrome `.vance/studio-checklist-calendar-20261202-b/report.json` SHA256 `11d3525b598646e7cb38def0fedbcf0a1cacc9cf5d88cb172231a1cb75f1b063` four stages incl stale source rejection, 390px, one fixture create+GET and proper closure. Browser source pins held during its run; other coordinated product additions followed. No live calendar write. [Contract](docs/studio-checklist-calendar-handoff.md).
- At a glance workspace overview: current admitted local planning, visible due notices, inspected checklist and saved journal/status counts, saved grant vs setup status; no new hidden reads, model, automatic send or duplicate data. Normal/Offline/local plan explicit Send, personal/private Company partition and priority/crew negatives. 14 exact V8 guards, actual Chrome `.vance/evidence/workspace-overview-20261129-e/report.json` SHA256 `fbd8b619b55dbb673e0190037d4e86acd63cb6053dce1ac222cf38dedb12ab0d` six stages with 320px and strict close; earlier failed/race reports retained. Quick actions regression eight stages `.vance/evidence/quick-actions-overview-regression-20261129/report.json`, 15 normal shortcuts, no wire. [Contract](docs/studio-workspace-overview.md).
- Zoom own-hosted upcoming meeting metadata: independent `user:read:user` + `meeting:read:list_meetings`, exact current self/account/entitlement/host binding, bounded one page, three fixed reviewed fixture GETs, transient only. Raw documented join fields discarded, no links/password/agenda/recordings/participants/follow/retention. 15 focused tests; actual exact final Chrome `.vance/studio-zoom-20261202/report.json` SHA256 `24fe07559c6cbdf1d255388f76c329b10e70a23a12f2aae56911ad907b575098`, five stages, strict closure. No live OAuth app/consent, live account or call. Registry 29 independent read families/51 operations, 30 scoped directory surfaces. [Contract](docs/zoom-self-meeting-metadata.md).
- Exact prior checkpoint archive `e36ccf0c7625483a4012844980a5d21b52b70393` 42/42 (18.199s), 433 runtime byte matches, wheel `1ac261baa408da4f6cdd6e8d1bf829086dd495b3d452cbaede98354de6a4db8a`; report SHA256 `828cd1e4e1f2eea282feaf3a2d0ac3a42fc3069492814a827e723fa117a26f7a`. Independent source archive only. Previous `53434f74` 67/67.
- Negative actual native startup overlap experiment: serial authenticated private ephemeral 62.594s vs renderer initialization overlap 67.515s, model transport 28.157→22.875s but model validation 30.015→41.484s, actual speech probes frames/ports/children and closure positive. One trial each in varying workload, no general causal/physical claim; do not promote. Original reports `.vance/studio-startup-overlap-20261202-{baseline1,candidate1}/report.json`; candidate SHA256 `334040d437250992151f1e95910a779ef415917d1a989f763e976177316403c5`; exact candidate diff private `launcher-candidate.patch`; reverted experimental startup ordering, production unchanged. 32 launcher tests passed during candidate. Unfinished standalone benchmark harness remains unstaged. Tontaube recovery restarted only after owner resume with new report `resume-20261202-b.json` and existing partial prefixes; no model synthesis yet. $0.

## Owner-requested pause checkpoint — daily plan, Quick actions, Figma

- Connected day plan: exact owner-local day Calendar list separately approved, one fixture GET, verified Calendar events alongside current local checklist and one-time/recurring reminders with separate freshness/coverage; no free-time inference, external writes or durable duplicate. 20/20 combined tests; actual desktop/mobile Chrome `.vance/studio-combined-day-plan-20261202-b/report.json` SHA256 `8e5d9233b7ad31fd104e2c8e0381d840f43cbd6c26a1cf0852ebf65874333ab1`, strict close. [Contract](docs/studio-combined-day-plan.md).
- Quick actions: searchable persistent keyboard/touch navigation to existing enabled controls, no automatic sends/approvals, exact unsent composer/selection preserved, mode/priority-mute/review restrictions. 15 isolated guards, eight actual browser stages `.vance/evidence/quick-actions-20261129-c/report.json` SHA256 `3982c63031d4832fd1b78fc65052747c3481d5811f145d35e47de6be7de9a974`, 320px, zero wire effects, strict closure; existing workspace navigation regression passed. [Contract](docs/studio-quick-actions.md).
- Figma: independently admitted exact Design-file metadata only, `current_user:read` + `file_metadata:read`, transient literal result, no design contents/links/export or writes. 13 focused tests (12 workflow/registry + 1 owner-profile minimizer including Todoist fix); actual Chrome `.vance/studio-figma-20261202/report.json` SHA256 `81c4336f3a3ec1401a533d326b073a03de4cd2b717a120f3e19fdc1e8974d2ca`, five stages/three synthetic GETs/strict closure. Registry 28 read families/50 operations, 29 connection surfaces, not live connected accounts. Eligible independently registered app and exact consent still gated. [Contract](docs/figma-exact-file-metadata.md).
- Previous exact package `53434f7486c5c18fb43091e12a64a3cd80233b21` passed 67/67 (343.222s), 428 byte-matched runtime paths, wheel SHA256 `795722aebcad235d3a7c7474e1b1c99d1ed502bb546698a67ba7519eb52c3dad`; separate 68/68 source. Latest three slices have individually verified fixtures; integrated archive of the new checkpoint remains to run on resumption.
- Owner pause: all owned browser/model tests closed. Tontaube range acquisition stopped and incomplete partial prefixes retained (`lm.bin.partial` 137887744 bytes, `vv.bin.partial` 105906176 bytes; misc/detector published); pause journal `.vance/tontaube-flash-pinned-20261202/pause-20261202-owner.json` SHA256 `09e8758ecaf070aea2e352cd6f3182531b46469477ce17a95bf02bf0d9ac02d9`. No synthesis. Resume only with owner instruction, new range report and exact final hash verification. Separate actual ephemeral serial startup proof `.vance/studio-startup-overlap-20261202-baseline1/report.json` authenticated readiness 62.594s, real model/speech probes and all ports/children closed; ASR not ready at join. Candidate overlap not implemented; uncommitted benchmark harness and original unrelated voice/cadence work retained, not part of checkpoint. $0.

## Current product checkpoint — natural exact mail reply, audible setup and test-only Todoist OAuth

- Normal Studio now positively acknowledges the exact displayed verified single Gmail read (including deterministic receipt text and recipient/subject), pins source/receipt, account/session/gen/focus and exact immediate turn, and accepts literal `Reply to that email with: ...` or complete quoted-body follow-up. Old independent approval survives focus reset; unsafe stale/ambiguous/multimessage/raw carrier/duplicate sources refuse. Separate exact source-anchored owner review and independent MIME/thread verification; no preapproval write/model. Final actual Chrome `.vance/studio-gmail-natural-20261202/report.json` SHA256 `0c6a34d7a3322afd00e97e946b11b974bd63b524cdbaa316a5c721ce536e6ab1`, 19/19 exact current source pins and strict close. Final 25 Gmail tests (68.900s). No actual live email or microphone transcript test. [Contract](docs/studio-gmail-reply-conversation.md).
- First-run Audio now reports expressive preview separately from the test tone: **Clear enough / Too quiet / No voice** explicitly and optionally reported, positive browser-completion not hearing, recovery and 25s deadline, no automatic setting/gain changes or persistence. Actual authenticated normal/Offline muted Chrome final `.vance/evidence/studio-voice-audition-20261129-b/report.json` SHA256 `5cf3463bf726d422d0336899c1585ace3ccb6c53f36773f9cb0f26162c04391a`: six stages, 12 exact local preview requests, original pinned George sample, 320px buttons fit, close, no fresh synthesis/model/provider. 16 exact V8 guards (all 3 source hashes verified), existing tone 5 stages and responsive onboarding 26 views/12 mobile arrivals passed strict close. The shell has no standalone `node`; existing V8 evidence verified instead. [Contract](docs/studio-voice-audition.md).
- Todoist now has a test-only owner-local public PKCE OAuth path for previously registered eligible `tdd_` client with exact localhost redirect; no registration, production HTTPS callback claim, app/consent or spend. Exact `data:read`, finite ≤1h access token, no refresh persistence, explicit expected subject/1–3 private root projects and two exact reviews, protected isolated key and CAS +1 owner/revision publication, local revoke. 20/20 combined tests (155.65s), actual synthetic browser consent/callback/exchange/review/publish/revoke `.vance/studio-todoist-auth-20261202/report.json` SHA256 `61df51c76f0b650eff60ca780a694023e1d722b40233dee6d71f7109489210ae`, one token POST + six exact GETs. Actual guide/read browser `.vance/studio-todoist-guide-20261202/report.json` SHA256 `6cc6c02909fbe052ef0a95a81d90ce9cd0336c63162bad0d7b84ddc33606e632`, five stages, no HTTP before review and strict close. 28 scoped account surfaces unchanged. [Guide](docs/todoist-private-project-read.md). $0; no actual provider registration or owner consent, handset or hearing claim.

## Current product checkpoint — verified Gmail reply, Todoist read, offline writing

Exact pushed `a925134594c2a8b4c00866b7bbed7f45c57d5fc9`, independently confirmed on origin/main. Exact archive `.vance/archive-gmail-todoist-company-20261202/report.json` SHA256 `ade5f66cc16c4f3045142225ac3ad92e1de133a9344328285a0bf9f84fa1cc94`: all 47 collected passed (176.731s), 425 runtime byte matches, exact wheel `78725e9231fd66021cf4901079921f2ed122dbf60ab3750213b94b0d46338715`. Separate integrated source 53/53 (180.247s).

- Exact Gmail reply from a current authenticated verified read: source receipt, grant and provider metadata rechecked, owner supplies literal body, distinct exact review, fixture Sent MIME/thread checked independently; correction fences old pending review and disconnect revokes receipt. Actual Chrome `build/gmail-reply-chrome-20261129-d/report.json` SHA256 `c0c8afffe82fd9c6481a98638584d2ecd8d3ae32ee865a779c242121cbde30da`, 17 current source hashes, 390px, one exact synthetic reply, strict close. 11 focused tests, 81 related earlier regression; additional correction checks passed. No live mail. [Contract](docs/studio-gmail-reply.md).
- Todoist: 27 independent read families / 49 registered read operations, 28 directory surfaces including Google action family; independently admitted private top-level project, five fixed reviewed GETs, temporary literal page, no model or provider data in SQL, peer grants retained. Actual Chrome `.vance/studio-todoist-20261202/report.json` SHA256 `f82fbe0e4e75c68b27f20e63af2d3f061af94923bdeab91e95fd7a4b404ce226`, four stages, 390px, strict close; no embedded source hash list, no live account. 13 focused tests. Separate eligible OAuth application and consent required. [Contract](docs/todoist-private-project-read.md).
- Offline Company Write to someone: literal temporary note, explicit copy/select, personal/habitat current idle owner only, cleared by mute, scope/turn/stop/hide and end; no send, queue, durable memory, model or WS. Actual Chrome `.vance/evidence/company-letter-20261129-d/report.json` SHA256 `f22e85087eeaf730eb704024609c8de79f22c536a101fedb9b6f65a536cb2678`, six stages incl connected/crew negatives, strict closure; isolated DOM guard source pins and prior word-chain regression. [Contract](docs/company-offline-letter.md).
- Showcase 03 refreshed with 78 actual screenshots, four embedded WAVs and 28 connection surfaces. Browser verified all six stages (image zoom, exclusive WAV playback/decode, profiles/catalog, widths 390/320 and reduced motion, direct WAV files, strict ownership close). No physical hearing claim. Working visual includes new fixture paths, not live account/handset proof. $0.
- Tontaube official asset download ended with `ChunkedEncodingError`; original incomplete report preserved, complete pinned detector and partial payloads retained. New bounded range recovery validates exact response and full pinned digest before publish, separate resume report. Native DLL admitted previously; actual model synthesis not yet established.

Alternative local TTS next-stage admission: official public Apache-2.0 Tontaube Flash v1.2.1, peeled commit `1d62aee0470c625f6459b881fc5a86026a41af1e`, model rev `7f320ee371f27742afff24ad5216e28287ea5b50` (ungated). Actual public metadata + exact DLL/SHA256SUMS downloaded and verified (DLL `8c8f8734…8bb3863` 4,947,968 bytes, NotSigned). Ordinary isolated Windows ctypes loader loaded exact DLL/three exports exit0, no policy change, native admission report `.vance/tontaube-public-assets-20261202/native-admission-report.json` SHA256 `7b7ad38180c206a89debce3fd1cb86e2ae68d26f043af66548d400e523e625fb`; no model load/audio yet. Exact pinned 24kHz public source+weights acquisition started in `.vance/tontaube-flash-pinned-20261202` (actual process confirmed live at checkpoint, detector one file verified, remaining weight files pending; re-poll process/report before any retry). Three acquisition fixture tests plus two held-tail native harness fixtures passed in existing environment. No install, no credentials/spend, no production renderer activation. [Lab](docs/tontaube-flash-native-lab.md). Next after asset acquisition: actual exact source-library filename check, 24kHz synthesis, clock readback and native cancel/recovery; no bypass if policy/runtime fails.

Exact archive of independently verified `892ab0de2deb7be59132c63f654fe7fe8701b795`: **53 passed out of 55 collected; 2 skipped** without private optional SDK wheels, 419 byte-matched runtime paths, exact wheel import SHA256 `b5fb07212d66724e6978dd843251c83e091a74ddc186c60b1f1894f764d9d8d3`, 23.697s, `.vance/archive-live-mcp-reminder-factual-20261202/report.json` and immutable `fixtures.log` (archive report predates skip-count projection). Both private SDK cases separately actually passed locally within final **118/118** integrated source suite53.429s. Exact command `python ops/verify_pilot_archive.py --revision 892ab0de2deb7be59132c63f654fe7fe8701b795 --output .vance/archive-live-mcp-reminder-factual-20261202 --test test_pilot_learn_public_mcp --test test_pilot_learn_public_mcp_guards --test test_pilot_studio_public_research_intent --test test_pilot_studio_checklist_reminder_handoff --test test_pilot_studio_reminder_entry --test test_pilot_studio_local_checklist --test test_pilot_literal_fact_composition --test test_benchmark_literal_fact_quality --test test_pilot_literal_topic_prefix_cache --test test_pilot_literal_composition --test test_pilot_spoken_clock --test test_verify_pilot_archive`. Future archive reports now explicitly differentiate passed/skipped/expected failures; four fixture-verifier tests. Showcase03 updated **72 actual screenshots**, four WAVs, 27 scoped surfaces, exact six-stage Chrome `preview-mcp-reminder-factual/report.json` strict closure, desktop/mobile390/320, direct audio decode only. Next priorities: actual alternative local streaming renderer, private/offline utility, real voice/listening and approved native carrier prerequisites; broad goal still active.

Actual Studio product — Microsoft Learn public documentation search and checklist→reminder independently verified origin main `95050c3b7a44fff443a7cef88533ca7cddd508a7`. Both actual browser source pins match this exact checkpoint (14/14 and 15/15). Public search: exact local query review plus separate unchecked consent, current normal owner, optional pinned official SDK wheels freshly verified/extracted in isolated child, dynamic observed query-only schema and one-use current permit before one search, bounded literal temporary source references and generic-only audit. Actual authenticated fixture Chrome `.vance/studio-learn-public-20261202/report.json` SHA256 `8c0b904794c670fdda3c1eeea34bbd912c9d200ce2194e5f37085b991a8a994c` six stages, 390px, one actual SDK fixture child, no durable query/model/work, strict closure. 26/26 related tests11.619s. Separate actual **production connector** one synthetic public reviewed lookup `.vance/learn-public-product-live-20261202/report.json` SHA256 `03c7b39b8057c55aae51e2ba78907d06e2c5cf3f3caf97bbe38ec581f6156b36`: verified8 official source references, relevant .NET GC fundamentals,16.922s including fresh extraction, exact receipt/transient projection/generic audit, no retries/account/credentials/model/owner data/spend. Not actual human browser/live connected app; public info lane only. [Product](docs/studio-learn-public-docs.md).

Checklist→reviewed local reminder: actual current displayed open row transfers exact title and optional planning date into separate editable reminder draft, blank time, existing wall-time validation and separate explicit action review; no automatic schedule, stale row, replacement or checklist mutation. Actual authenticated normal+Offline Chrome `.vance/studio-checklist-reminder-20261202-2/report.json` SHA256 `2a16b9253f916d211a66df146eae1a8edc930e438d7f57fe23a3cba381e4c8c2` four product stages, one exact reviewed durable local reminder per mode, independent checklist and unsent composer unchanged, 390px and strict close. 40 related source tests171.900s +1 two-mode host test1.170s, 13+11 V8 actual source groups. Earlier harness/strict shutdown failure preserved not reclassified. [Product](docs/studio-checklist-reminder-handoff.md).

Qwen actual local factual draft quality: paired native `.vance/native-fact-draft-quality-20261202/report.json` SHA256 `93359d63fa4f99a390a0496464f4fbc4e192a15192e98ce7e7bfe1ac8b93480e` 8 actual model rows, known Nia/Lee and two unseen explicit fact/signature holdouts. Strict baseline0/4 vs candidate4/4; Nia/Lee withheld baseline, Pilar shortened, Jules semantically adequate but failed canonical grader. Candidate exact model body + owner literal names/signature formatting7.844/4.422/5.781/5.156s, no effect or model execution authority; all ACK/scope/guard checks, native child reaped and port closed, source pins. Narrow admitted local factual envelope promoted only with exact wording-only/no-send request; ordinary/social/topic/other composition and correction unchanged. After actual selector, separate actual request equivalence all4 system/schema/envelope/native render checks `.vance/native-fact-draft-quality-20261202/post-selector-wire.json` SHA256 `7fefbd36172b57f809e94df07baf32ecbec702d62ad1bdbd83ebc17083ebbd4e`; no additional native inference. 99 related unit tests passed. [Contract](docs/literal-fact-composition.md).

Exact clock-word readback trial: actual pinned local George/Alba eight counterbalanced pairs (16 WAVs, Vosk), literal and explicit word expansion both4/8 jointly exact, 5/8 clock-only, Alba8:05 regression vs George improvement, no net quality gain. Candidate failed admission, no production speech change; source-stable/reaped actual report `.vance/spoken-clock-readback-20261202/report.json` SHA256 `71f1aee2e7e1bf650798285f9f3508383c475b421c62515e18d46cf94b26e1af`, pre-move sources preserved, candidate under ops only. Four focused tests. [Evidence](docs/spoken-clock-readback-study.md). No physical hearing/Hume benefit; $0. Live carrier registration and owner handset, current Google authorization, live Hume credentials/media and human listening remain open; broad goal active.

Exact archive of independently verified main `4981b9364763e21c49f9f251ec3b8bc53e443049`: **90/90** packaged tests (55.792s), 413 byte-matched runtime paths, exact wheel import SHA256 `db61630a5a95838c368b974e357782aeff4765f3ddb64303fbdb6de3aef13626`, `.vance/archive-voice-isbn-native-prefix-20261202/report.json`. Command `python ops/verify_pilot_archive.py --revision 4981b9364763e21c49f9f251ec3b8bc53e443049 --output .vance/archive-voice-isbn-native-prefix-20261202 --test test_pilot_literal_topic_prefix_cache --test test_pilot_literal_composition --test test_benchmark_chat_compose_holdout --test test_benchmark_chat_compose_prefix --test test_pilot_openlibrary_public_provider --test test_pilot_studio_openlibrary_public --test test_pilot_studio_public_research_intent --test test_pilot_voice_repeat --test test_pilot_voice_interruption --test test_pilot_studio_presentation --test test_verify_pilot_archive`. Final integrated source 145/145 (42.594s), 17/17 ops (1.357s), separate actual voice/ISBN source pins 12/12 each. Showcase03 68 actual screenshots, 4 checked WAV clips and 27 scoped surfaces, six-stage authenticated owned Chrome `preview-voice-isbn-mcp/report.json` strict closure, mobile390/320, exclusive playback/direct WAV digital proof only. Public MCP lookup genuine but not product or count; ISBN fixture only. Next priorities: owner-visible restricted MCP workflow, factual draft recipient/signature quality, voice realism/holdouts and approved live channel dependencies. Broad goal remains active; $0.

Actual voice continuity user-visible increment: stop exposes exact confirmed-playback prefix versus visible unconfirmed tail, without altering voice history authority or external work. Current positively completed reply can be repeated with no model or new durable history, exact control and unsent composer retained. Actual authenticated synthetic PCM Chrome `.vance/studio-interrupted-reply-20261201-3/report.json` SHA256 `41977c11e29f3f92f7b82d0c630cf50ee982ec6af1da06e658f4a48e6b069038`, 18/77 codepoints retained, 59 unconfirmed, next model fixture history exact prefix, digital disconnect1.9ms/cancel1.7ms, strict browser and relay closure; 12/12 exact source hashes, 55/55 related source tests31.925s, 7 new V8 groups, repaired stale fixture selectors 28 copy +3 repeat checks. No acoustic timing/human hearing. [Voice product](docs/studio-interrupted-reply.md).

Open Library public ISBN workflow in actual normal Studio: exact reviewed checksum, canonical no-credential ISBN catalog GET contract, selected edition/title/author/publisher/date/pages literal ephemeral projection, 60s view, shared anonymous low-volume 60s cooldown, no raw book content/ISBN metadata retained/model/action. No live Open Library provider call, no account or count; current public API guidelines/legacy retirement and no high-traffic commercial use recorded. Actual source-pinned Chrome `.vance/studio-openlibrary-isbn-fixture-20261202/report.json` SHA256 `39b4ae20ee1ccda5bf9f40a3a6557ae7092b2b0025263796d29fc68d1676ba3b`, six stages, exact 1 fixture GET after approval, 390px no overflow and strict Chrome closure, 12/12 exact source hashes. 54/54 related Python4.920s, 20 new/5 existing V8. [Contract](docs/openlibrary-public-isbn.md).

Actual public MCP breakthrough: official Microsoft Learn free anonymous endpoint through pinned official SDK; corrected cookie-discard list-only attempt `.vance/microsoft-learn-mcp-20261201-corrected/report.json` SHA256 `aa95553924925bcc1a1e16693def3541f1d63429327f1c26f08574696757a484` observed real anonymous cookies, exact manifest search optional query, refused without dispatch. Exact observed fingerprint narrowly admitted with query supplied and positive hints; seven local SDK/projection tests, original report/source preserved. First actual one `tools/call` HTTP200 `.vance/microsoft-learn-mcp-20261201-pinned-query/report.json` SHA256 `818c20943623134f463bc7ab8c429063d4cf96e5686b0c91f34eff45ca858ad4`, identical three-tool live manifest, one bounded public concept search, 20 official URLs incl GC generations, 4.665s, no raw content/credentials/owner data/model/action tools/spend. Research only, no supported app count; next product reviewed transient public MCP search. [Evidence](docs/microsoft-learn-mcp-feasibility.md).

Actual second Qwen prefix holdout `.vance/chat-compose-holdout-20261201/report.json` SHA256 `da6e2889da42079421644436259561f63433269afb654ca09fb830b37cbb320c`: 12 actual turns, baseline/candidate both failed exact fact-recipient Nia, combined gate false, **no broad promotion**. Separate neutral-topic branch two distinct quality-matched threads all rows pass: total63.641→39.468s and60.391→40.686s, recall42.750→18.718s and43.453→18.734s, draft itself2.9–4.0s slower. Narrow alternative shipped only existing validated neutral topic after prior owner/assistant exchange in authenticated normal pinned Vulkan local recipe, bounded context/output, exact original benchmark wire (runtime request verified identical), no extra owner history/tools/model or authority; opening, factual, normal conversation, offline and crew unchanged. 18/18 related targeted tests; direct wire equivalence not a third native run. [Evidence](docs/literal-topic-prefix-cache.md). Model child reaped/port closed; source stable.

Windows fixture closure diagnostics remain strict. Actual exact-handle exit code0 can precede process signal; two small browser probes complete, one instrumented checklist replay all five product stages but root wait258 despite active0/exit0/no signaled exit time, exact root later absent (not retroactive clean closure). No budget/gate weakening; 10 focused tests; root creation/exit FILETIME diagnostic and original artifacts. [Diagnosis](docs/browser-fixture-closure-diagnosis.md). Live handset/Google owner consent/Hume/physical voice remain separate open gates; $0.

Exact archive reconciliation: independently verified main `6b0effb6d1c9af6d21d91eac4c1363b3b3d1f5b8`, `.vance/archive-native-review-composer-20261201/report.json`, **42/42** packaged tests (131.845s), 409 byte-matched runtime paths, exact wheel import SHA256 `f8c3023a8c8ccfcee90a0ba16af0b4554935fa5133ebb1c526db0a4b39370736`. The 190-test source run began before the final three RCS test-only fixes and finished 187/190 (765.259s); the exact three failures were confirmed to be old review-format/migration fixture assumptions, corrected at `6b0effb6` and individually rerun 3/3, not a claim the full 190 were rerun. No runtime permission relaxation. Showcase03 actual updated 64 screenshots and four WAVs; five Chrome body stages passed (audio decode/direct playback fallback, filters, mobile and reduced motion), strict fixture browser shutdown timed out; evidence retained at `preview-native-approval-checklist-composer/report.json`. No physical hearing or actual handset delivery.

Normal and Offline owner Studio composer shortcut shipped on independently verified `ab9242a54567903d94634bd0c587020eb389e849`. Explicit add-to-my-local-checklist entry opens existing editable form, source host planning day for today/tomorrow, separate exact preview/save, no model/provider or implicit save. 15/15 related Python tests (50.237s), 11/11 V8 groups. Actual `.vance/studio-local-checklist-composer-20261201-3/report.json` all five functional Chrome stages passed, including 390px actual scroll and one reviewed local edit each mode. Strict browser ownership closure not accepted (Windows wait258 despite zero active/root exit0); independent exact-profile postchecks and original incomplete reports preserved, see [contract](docs/studio-checklist-composer.md). No physical listening or live provider.

Actual Qwen native chat/draft/chat cache research `.vance/chat-compose-prefix-20261201-2/report.json` SHA256 `5f42f581ca44708fae7a8f9cd57de50d048ea9f3949a8ebbb26951b1cdbe41a3`, source stable, 12 native rows positively acknowledged, no effect or provider. Candidate 6/6 vs baseline4/6, Friend three-turn 63.641→39.468s, post-draft recall42.750→18.718 and42.281→18.437s; cached tokens6–7→1970, draft row slower. Baseline errors and confounded second thread fail the predeclared strict matched quality gate, so no production recipe change. Native child reaped; later independent port closed; seven related harness tests and lint. [Research](docs/chat-compose-prefix-research.md).

Exact native review package `03a644377bed07e73efe98aeefaf54409532d7b9`: `.vance/archive-native-readable-20261201/report.json`, 23/23 packaged tests (111.224s), 409 byte-matched runtime paths and exact wheel import SHA256 `1d9c567325af156556674f3f4d94ac171b93379b77f52e7f4938d98598297c01`. Command `python ops/verify_pilot_archive.py --revision 03a644377bed07e73efe98aeefaf54409532d7b9 --output .vance/archive-native-readable-20261201 --test test_pilot_native_mail_review --test test_pilot_calendar_offer_native_workflow --test test_pilot_calendar_offer_carrier_workflow --test test_verify_pilot_archive`. Broader RCS suite initially exposed three old-format test assumptions; test-only corrections preserve exact historical pre-version migration and actual new literal wire. No permission changes.

Native Gmail review readability shipped on independently verified `03a644377bed07e73efe98aeefaf54409532d7b9`. Versioned exact plain headers and visibly nested full literal message lines on authenticated timed RCS/strict iMessage only; existing Bandwidth/legacy/voice/Telegram/ineligible payloads retain their original renderer. Immutable action envelope, original verified native conversation, exact journal and single bound review part checked before dispatch and again before separate authenticated approval; unknown/tampered versions and changed review bytes refused. 20/20 focused source checks (73.680s). Actual three-route disposable workflow `.vance/native-readable-text-20261201-2/report.json` SHA256 `75e4a0acf903c9354bac103f87ca3249524ea88b95558c4d1aa27bb50a0091d4` reproduces old Bandwidth exact split bytes, new RCS/iMessage review format, exact Gmail mailbox once per route, positive fixture final reply delivery all three; 390/320px and owned Chrome closure confirmed. User-facing updated messaging proof HTML and Showcase03 link. [Contract](docs/native-mail-review.md). Real carrier registration, Google consent, Hume live access and human listening remain independent open gates; $0. No live sends.

Exact archive of independently verified main `7f68fb0fe7aacf416612ef5e7fe2bf94929da987`: 67/67 tests (29.106s), 408 exact packaged runtime paths, exact wheel import, SHA256 `644264bf8dd954f92afd7335260ff3128605aa4989b72b63c285dfef87063602`, `.vance/archive-text-offer-model-checklist-20261201/report.json`. Command `python ops/verify_pilot_archive.py --revision 7f68fb0fe7aacf416612ef5e7fe2bf94929da987 --output .vance/archive-text-offer-model-checklist-20261201 --test test_pilot_calendar_offer_text_continuity --test test_pilot_calendar_offer_carrier_workflow --test test_pilot_calendar_offer_native_workflow --test test_pilot_calendar_offer_conversation --test test_pilot_draft_time_revision --test test_benchmark_current_model_threads --test test_pilot_studio_local_checklist --test test_pilot_studio_local_plan --test test_pilot_studio_local_checklist_status --test test_verify_pilot_archive`. Showcase03 refreshed 62 actual screenshots, 27 scoped surfaces, four checked WAVs, actual six-stage Chrome proof `preview-text-model-checklist/report.json`; separate interactive actual synthetic text trace HTML `.vance/calendar-text-workflow-20261201-4/VANCE Messaging Proof.html` with its own actual 390/320px visual verification, not handset evidence.

Core cross-channel fixture milestone: positively verified Calendar read (marked normal Studio or actual reviewed carrier) → signed authenticated text saved opening request → **all exact parts delivered before authored input** → natural “offer both”/confirmed contact or delivered exact-address question → separate exact carrier review/approved ID → one verified Gmail fixture send → final natural owner reply positively delivered in **all three** synthetic Bandwidth/RCS/strict iMessage routes. Final trace `.vance/calendar-text-workflow-20261201-4/report.json` actual source-pinned three cases, sent mailbox MIME and final provider reply IDs/callback evidence, 15/16 Bandwidth (one purposely withheld early refusal),5/5 RCS,5/5 iMessage parts, no real phone. Trace HTML with actual Chrome 320/390px proof, not physical handset. 21 focused tests; shared native/offer/privacy229/229 (111.983s), full Bandwidth136/136 (78.227s), final integrated125/125 (51.045s), overlapping. Proposed source/freshness/contact route mutation, incomplete delivery, rotation, duplicate, premature approval and Google disconnect proof purge covered. [Contract](docs/calendar-offer-text-continuity.md).

Actual pinned Qwen3-4B realistic thread benchmark `.vance/current-model-threads-20261201-2/report.json` (SHA256 `4789f134ea22b4351e0ed4cabb11d2bc9b170fa9ba4dfca79db9075269e8fbf6`): 14/17 baseline factual/wording/policy rows, warm modeled n=13 median11.922s p95 nearest rank41.328s, cold readiness43.140s. Matched late Company instruction 4/7→6/7 but exclusive relationship language was correctly withheld; rejected candidate, unchanged production instructions. Actual slow draft edit (41.328s native, prefill miss) addressed with strict wording-only explicit no-send literal unique-time replacement; integrate separate positive prior exact draft journal/current session. Replay3/3 byte-identical median47.276ms, no additional model, no actions, preserves unrelated approved work. Actual Chrome full display/correction `.vance/studio-draft-time-revision-20261201/report.json` three stages host55.752ms and no model or provider. No general native/voice latency or human quality claim. [Benchmark](docs/current-model-threads.md) · [Exact edit](docs/draft-time-revision.md).

Usable local checklist planning view: transient seven date/status filters and case-insensitive literal title search, exact owner-local host day and week, grouped rows, exact target preview/cancel no mutation, v2 browse with unchanged v1 action-review digest. Actual normal/Offline Chrome `.vance/studio-local-checklist-filters-20261201-2/report.json` three stages, mobile390px, no overflow/wire filtering/model/provider, 25 related source tests and 9 V8 groups. [Product](docs/studio-local-checklist.md). $0, actual live Bandwidth prior 403 unresolved, native/RCS live registrations/owner handset, Google current consent, Hume approval/human hearing still separate gates. Next high-value: exact model context/prefix performance and real multi-turn quality, native-text readable review presentation without weakening exact payload, approved alternate carrier/actual case resolution only if free live access admitted. Broad goal active.

Exact archive of independently verified main `0161b38296b09b81ef67c1d61803e30f6fcec683`: 79/79 tests (28.583s), 406 exact packaged runtime paths, verified wheel import, SHA256 `4d64ccbaf1bfc3eb55e19e3ee1e735d724c847dbc09fde5c532b8d8877e3b715`, `.vance/archive-natural-offer-local-plan-tail-20261201/report.json`. Command `python ops/verify_pilot_archive.py --revision 0161b38296b09b81ef67c1d61803e30f6fcec683 --output .vance/archive-natural-offer-local-plan-tail-20261201 --test test_pilot_calendar_offer_conversation --test test_pilot_studio_calendar_offer --test test_pilot_studio_calendar_offer_workflow --test test_pilot_calendar_offer_revision_boundary --test test_pilot_calendar_open_times --test test_pilot_local_review --test test_pilot_studio_local_plan --test test_pilot_studio_local_checklist_status --test test_pilot_studio_reminder_agenda --test test_pilot_studio_reminder_series_status --test test_verify_pilot_archive`. Showcase03 now 60 actual screenshots, 27 scoped surfaces and four checked WAVs, actual six-stage Chrome proof `preview-natural-offer-local-plan-tail/report.json` (320/390px, direct WAV, reduced motion, no physical hearing).

Natural Calendar→Gmail complete local slice: actual marked Studio positively acknowledged complete saved openings → “Offer both to Joe” → exact single-address question/answer (or current unique confirmed owner alias) → existing separately reviewed Gmail send, exact readback. No new model/provider work after saved check until approval; no guessed slots, duration, contact or stale/truncated context. Separate direct exact Activity subwindow fallback remains. Minimal epoch/digest proof, purge on Google disconnect; changed contact/source, partial ACK, focus and ambiguous duration controls. Actual Chrome `.vance/studio-calendar-natural-offer-20261201/report.json` four stages, exactly one fixture send and stale-reference refusal, source pins unchanged. 17/17 focused, final integrated148/148 tests60.480s (overlapping). [Workflow](docs/calendar-offer-conversation.md).

Voice: activate guarded stock default-stream tail grouping, first range unchanged, exact original/alias offsets, no delicate expressiveness or other renderer disruption. Exact V8 8 improved utterances26→17 ranges,24 unchanged,507 generated. Actual counterbalanced matched n=2 fixture-injected candidate `.vance/studio-tail-group-native-20261201-3/report.json`: requests5→3 and3→2, full digital drain10.979→9.064s and7.932→7.081s; first signals678→784 and652→642ms (mixed), aggregate gaps reduced both, zero underruns. Actual shipped native smoke `.vance/studio-tail-group-native-20261201-integrated/report.json` no overrides, 3 exact ranges and full receipt, Stop during merged second range retains first21 chars/no full ACK, all owned components closed. No human acoustic quality claim. [Evidence](docs/studio-speech-tail-grouping.md).

Local normal/Offline daily plan: explicit today/tomorrow/week/exact-date/overdue/undated questions over real owner checklist, combined one-time/recurring reminders with separate provenance and no tick/dispatch/mutation/model. Owner IANA day, cross-midnight snooze, partial coverage, quiet and private context preserved. Final 24/24 related tests11.266s and actual Chrome normal/Offline `.vance/studio-local-plan-20261201-2/report.json`, three stages, mobile, source pins/closure. [Local plan](docs/studio-local-plan.md). $0, no live provider access/consent/handset/human hearing. Next priority: representative actual native model dialogue/thread and response-latency benchmark, cross-channel grounded offer/explicit approval where positive delivery proof permits, and recheck actual carrier/Google/Hume dependencies only via approved free evidence. Broad goal remains open.

Exact archive of independently verified main `61c2852b5af3c7d75e18969f8144a0d49f38b0cf`: 71/71 tests (23.965s), 404 byte-matched packaged runtime paths, exact wheel import, SHA256 `70c8b3f8263374cec564a91825ca58f05c335c8a0aa3d346ef046ce1141d2cf9`, `.vance/archive-calendar-offer-voice-exit-20261201/report.json`. Command `python ops/verify_pilot_archive.py --revision 61c2852b5af3c7d75e18969f8144a0d49f38b0cf --output .vance/archive-calendar-offer-voice-exit-20261201 --test test_pilot_studio_calendar_offer --test test_pilot_studio_calendar_offer_workflow --test test_pilot_calendar_offer_revision_boundary --test test_pilot_calendar_open_times --test test_pilot_local_review --test test_pilot_conversation_exit --test test_pilot_profiles --test test_pilot_studio_calendar_entry_workflow --test test_pilot_studio_state --test test_verify_pilot_archive`. Showcase03 now 58 actual screenshots, 27 connection surfaces, 4 actual WAV clips, six actual Chrome stages (320/390 layout, reduced motion, direct WAV proof), no physical hearing.

Latest coherent Studio milestone: one verified saved Calendar check → select 1–3 complete future windows (optional same-offset exact subwindow) and literal recipient → separate exact Gmail review → one independently verified fixture send. No extra model/provider work after saved check until approval. Source digest, account/session/grant, 15-minute freshness/earliest-start explicit review deadline, exact payload, denial on revoked/erased/changed evidence; duplicate/uncertain writes not replayed. A material linked correction cancels an unissued old offer and requires fresh exact review; issuing outcomes preserve uncertainty. Actual Chrome `.vance/studio-calendar-offer-20261201-5/report.json`, 3 stages, exact MIME body/to/subject, mobile and unsent composer preservation. Final 58/58 integrated source tests23.875s, earlier101/101, separate final112/112 correction/profile/Company (overlapping). Six UI contract groups in exact V8. [Workflow](docs/studio-calendar-offer.md) · [Correction contract](docs/calendar-offer-revision-boundary.md).

Voice: narrow punctuation-boundary improvements protect honorifics, dotted initials and paired closers without rewriting text/audio receipt or alias offsets. Exact three V8 suites passed; 25 targets 71→42 chunks, 32 unchanged controls, 360 mixed. One actual matched Chrome/Pocket reply (prior shared UI source before subsequent presentation-only changes) reduced renderer requests6→3, full digital drain11.160→7.122s, aggregate gaps3091→1043ms, first signal830.7→842.6ms (slightly slower), largest gap740→860ms (worse), zero underruns. Actual Stop no full heard receipt, strict process closure. `.vance/studio-boundary-refinements-native-20261201/report.json` SHA256 `3aee39b2874f4207b98600d74c4a63b739b46fc5ebf08d3a937f990eb7905623`. Not a subjective quality or general latency claim. [Evidence](docs/studio-speech-boundary-refinements.md).

Companion/normal/offline agency: exact ordinary-language goodbyes/space requests end naturally without model, generic follow-up, accidental revision binding, changed work or companion settings. Later normal reengagement continues. Actual owned Chrome normal/Company `.vance/studio-conversation-exit-20261201-4/report.json` three stages, source pins unchanged, plus signed text/voice/offline fixture and final112/112 related tests. [Conversation controls](docs/conversation-exit-controls.md). $0, no live provider calling/consent/human listening. Next: integrate natural current same-thread availability-offer intent and explicit contact identity/slot/duration clarification with exact approval, then representative voice quality and use live gates only when approved. Original handset/Hume/real participant acceptance still open.

Exact archive of independently verified origin/main `09a5f318ebd4341b6bb9192a42a97eb725cff87a`: 53/53 tests (28.877 s), 401 byte-matched packaged runtime paths, exact wheel import, SHA-256 `d7a53698b1d825b3ae4eb6d8ebf84edfa82b6d19adf7fda8e236df6f0d7ec6c7`, report `.vance/archive-studio-reschedule-noise-20261201/report.json`. Command `python ops/verify_pilot_archive.py --revision 09a5f318ebd4341b6bb9192a42a97eb725cff87a --output .vance/archive-studio-reschedule-noise-20261201 --test test_pilot_studio_tasks_reschedule --test test_pilot_tasks_reschedule_admission --test test_pilot_google_tasks_reschedule --test test_pilot_google_tasks_reschedule_setup --test test_pilot_voice_noise_floor --test test_pilot_studio_state --test test_verify_pilot_archive`.

Final related source regression: 82/82 tests in 35.355 s, including the final Stop-work separation.

Latest integrated owner Studio checkpoint: actual Activity-only Google Tasks date correction with separate protected grant and historical verified-create source, explicit preview/approval, one conditional PATCH, independent read-back and GET-only uncertainty recovery. No production service configuration; live provider semantics and consent still gated. Browser evidence `.vance/studio-tasks-reschedule-20261201-3/report.json` passed five stages including actual Stop speech during held PATCH preserving approved work, one effect, and no replay. [Exact Studio contract](docs/studio-tasks-reschedule.md).

Voice: rejected automatic stationary-noise endpoint change (four new premature cuts in 84 matched actual Vosk traces). Shipped the safer manual Finish advisory only, unchanged endpoint authority. Actual Chrome/Vosk synthetic fixture `.vance/studio-finish-wait-20261201-3/report.json`, three stages, one exact transcript, mobile/desktop, no human hearing. [Study](docs/stationary-voice-floor-study.md). Updated owner showcase with 55 real screenshots, 27 scoped surfaces, four WAVs; actual Chrome six checks including 390/320px and direct audio files. $0, no live calls. Next: carry saved Calendar availability into exact reviewed offer-message workflow and continue voice quality; do not bypass live provider gates.


Prepared an independent Google Tasks date-correction contract at `83b5bdbb`
(previous real Studio UX checkpoint `64995359`, both origin/main verified).
Exact existing VANCE-created task proof + separately admitted same-scope app,
read-only current ETag preview, fresh owner approval, mandatory central CAS
callback, one conditional date-only PATCH with durable issuing; known-ID GET
only recovery differentiates accepted verified effect from observed desired
state after unknown dispatch. It has no general dispatch/Studio registry route
yet. 28/28 final source provider/setup fixtures9.743s (earlier independent
29 including create OAuth); actual copied Windows PlanOnly/no-secret and normal
setup gated before config. Live conditional PATCH/ETag, recurrence and related
effect semantics unverified, no consent or provider calls. Do not count as a
new supported live workload. [Contract](docs/google-tasks-reschedule-contract.md)
· [Setup](docs/google-tasks-reschedule-setup.md). Next: central independent
admission/source CAS/broker/Studio exact preview/approval/recovery fixture while
keeping live gate off pending approved provider evidence.
Exact combined `83b5bdbb` source-only archive 396 runtime byte matches,65/65
tests13.549s SHA256 `55922d3109292dda53814c763938299fc50253a2e54f5f4eaaa764f3f9869dfb`.
Showcase03 refreshed: 50 actual UI screenshots,27 connection surfaces,4 pinned
WAVs; actual owned Chrome6 gates including 320/390 and reduced motion, direct
WAV and exclusive playback; physical hearing not established. $0. Real handset
403 and original uncertain send unchanged; Google reconnect, Hume live and
physical user evaluation still open.


Verified saved Calendar open times and exact review deadline + listening state.
Saved complete availability receipt complements merged clipped busy time across
only selected calendars, normal scope; chronological exact windows, observation
time/zone, no new provider/model/selection/send. Ambiguous/wrong-family/delayed
carrier and invalid/stale/revoked proof deny; explicit ID or unique same-focus
link. Actual signed synthetic owner SMS and Studio share one fixture result.
10 focused2.478s, 103 related252.979s (prior source); 93 integrated118.837s,
5 standalone deadline groups. Final actual Chromium 3 gates, 15 unchanged
source hashes, one disposable freeBusy POST, no new query/model, exact five-
second proposed deadline disables approve/cancel without altering recorded work,
status/focus unchanged/mobile390/strict close. Listening-only persistent exact
frame, normal and Offline, no hidden reply or history, Resume preserves draft,
Stop doesn't cancel work, scope/End retire. 4 standalone host tests and V8;
actual Chrome18/18 gates in two isolated rooms, full fixture PCM ack/drain,
no actual native model or hearing, strict closure. Prior startup fixture and
review-entitlement UI mismatch corrected and preserved. $0.
[Open times/review](docs/calendar-open-times-review-expiry.md) ·
[Listening-only](docs/studio-listen-mode-state.md).


Airtable exact selected scalar record reads and separate owner-local public
PKCE admission shipped at `ad64d6e1` (actual remote main verified). One normal
Studio reviewed page only, 1–4 field IDs and up to 10 records, three exact
GETs including fresh identity/scope checks, no search/write/continuation,
transient literal cells with precise decimals and distinct missing/null/false;
generic durable audit, no model/recipient authority or raw provider retention.
12 adapter,5 setup,5 dedicated launcher; 11 integrated registry/workflow tests
34.353s, broad 105/105 144.544s, extra actual DPAPI owner launcher 1/1.
Actual Chrome four stages including masked chooser, separate approval,
exact three loopback GETs, 390px and desktop, private literal not durable,
closed transient/session and owned Chrome. First harness guide expectation
and synthetic DPAPI writer allowlist corrected; no real Airtable or spend.
External app registration/consent/free eligibility remain exact live gates.
[Contract and evidence](docs/airtable-portable-read.md).
Exact source-only `ad64d6e1` wheel:387 matching runtime paths,36/36 tests
67.187s, SHA256 `72a20871bb64059fbd54dff2a1d1c7dfbe997a0a77c4a794ce174cd373458452`.
Showcase03 refreshed with 47 actual screenshots, 27 accurately separated
connection surfaces, four pinned voice clips. Actual Chrome six gates,
320/390 responsive and reduced motion, WAV decodes and direct fallback all
passed; no physical hearing claim. Existing handset/Google/Hume live gates
unchanged, no original uncertain SMS replay.


Weak final aligned ASR confidence on confirmed interruption or explicit
repair now routes exact decoded text to existing manual review, not auto
work or guessed correction. Archived synthetic phone misrecognition and
exact word scores reproduced actual pre-fix WS auto path; actual final
WS preserves raw weak review, owner edit only, ordinary low-score/high-
score correction auto unchanged, score alignment/reset/threshold controls.
5 focused,105 related63.776s, no raw score/audio persistence, model or
provider from review, no actual acoustic/human claim, $0.
[Evidence](docs/studio-transcript-confidence-review.md).
Exact preceding `2c2dd713` source-only archive381 runtime paths/54 tests16.675s,
SHA256 `15588c617b75f6f1edda2837580d0c48131e9e66363251cba65e846da763ce77`.

Explicit typed public research in ordinary composer opens exact local
DOI/Wikipedia/NWS review (literal canonical args, unchanged original draft
until successful open); no model/journal/provider before separate consent.
Normal scope only, invalid/unavailable/stale no effect. 51 related17.166s,
55 V8 groups, actual final Chrome11 stages including all three prefill
contracts, one exact Wikipedia fixture GET, ordinary model fixture1/public0,
private/Offline local and raw-frame denial, mobile390 and strict closures.
Expanded earlier fixture count raced preceding Company ACK; waited exact
host settled, final unchanged counts. No actual provider/voice command/$0.
[Evidence](docs/studio-public-research-intent.md).

Bare explicit correction openers “I meant”, “Wait, I meant”, “No, I meant”,
“Make that” now receive existing +800ms unfinished-phrase advisory hold
default1900ms/cap3s rather than premature1100ms cutoff. Complete/lexical
holdouts, explicit patience, manual Finish and stale revision unchanged.
32 endpoint tests13.228s incl actual authenticated loopback paced synthetic
PCM one capture to full Friday referent, manual review exact no model/history;
initial test-only burst rejected by real media budget, paced fixture passed.
No physical microphone/actual ASR accuracy/human ratings/$0.
[Evidence](docs/studio-explicit-date-repair.md).

Exact `5d54a9e3` packaged public source integration:379 runtime paths,
30 tests6.674s, exact wheel import, SHA256
`829f79bd06070969a39fe35e1d62363b414620745b0efd568761436d69ed4000`.


Reviewed exact English Wikipedia public introduction, normal owner Studio
Public knowledge, public title/contact/IP disclosure, one fixed GET,
transient literal ≤600 chars, attribution/source/observed revision/license,
no model or durable title/extract. Missing valid operator Project UA visibly
gates only this feature; no inferred owner identity. 59 related source9.087s,
18 V8, final actual Chrome6 stages missing contact/cancel/stale, exact one
HTTPS fixture GET/attribution/audit/mobile, Stop/Offline, three relay closures
and strict Chrome. Original malformed test patch failure preserved. No live
Wikimedia request; current UA env absent. $0. [Evidence](docs/wikipedia-public-intro.md).
Exact preceding badge/date-repair release `d693ca3a`: 375 runtime byte
matches,31 tests76.254s, exact wheel SHA256
`8ca960f7d86aaf80e5eb64253ce383a66073b6d8bc72c043b882a0b8a489aa22`.

Explicit normal Studio “No, I meant Friday December 4, 2026, same time”
(and Wait/I meant variant), positive current origin and immediate linked
Calendar work, exact absolute date, unchanged time/attendee, original raw
journal preserved. Existing cancellation/reconciliation and fresh review,
no carrier grammar change. Eight focused2.224s,154 related288.736s, actual
Chrome4 gates old proposed retired, stale UI detached, fresh approval one
fixture exact POST/readback and Friday receipt, strict11→0/relay closure,
one initial model fixture and no extra correction call. Issuing accepted
fixture reconciles instead of cancel claim, no duplicate effect, newer Drop
retires replacement. No actual ASR, provider or phone/$0.
[Evidence](docs/studio-explicit-date-repair.md).

Current named lane now visible beside Session with direct reviewed selector,
verified final snapshot, busy disabled but visible, private/mute/peer/epoch
and stale serial fences. 12 related source tests13.530s, 16 V8 groups,
actual Chrome6 stages including held model fixture, normal/Offline rejoin,
private hide/return, mobile390 and strict20-file/Chrome closure. Exact
preceding integrated `e0692de7` archive373 runtime paths/81 tests191.956s,
SHA256 `260630236d0948bd5c62f2b1dfc3effd834f92e184ce20ff04fe3407b3891d53`.
No live provider, owner personal data, physical hearing or spend.

## Named normal conversation lanes and independent fresh focus

Explicit reviewed General/Work/Personal, first no legacy import, prior
positive ordinary Studio fully presented pairs only, same lane generation
and authorization epoch. Saved global facts and exact reviewed work independent;
current focus remains strict implicit-date/contact/action boundary. Explicit
work omits prior focus; any model action with actual cross-focus inputs is
withheld with a request for full current details. Signed synthetic Bandwidth
actual WSGI/engine fixture proves this with no Calendar call, no duplicate
callback effects. Offline only current-session context. Final actual Chrome5
stages mobile390, Work/Personal/return/fresh/Offline and strict source closure.
Real pinned Qwen five turns5/5 exact scope and semantic, Juniper/Marigold and
fresh honest uncertainty, median9.020s/p95 10.494s n5, cold canary44.187s;
strict native/relay/browser, no provider or actual handset or hearing, $0.
[Evidence](docs/studio-conversation-lanes.md).

## Combined reminder agenda and natural Studio listening controls

Normal/Offline explicit local reminders include reviewed current recurring
occurrences and one-time reminders, exact chronological next/date windows,
no expired replay or writes. Recurring titles presentation-only, generic
journal reference; no model/Repeat/copy. 25 related source checks54.157s;
actual Chrome7 stages, ten hashes and strict closure. Polite whole-turn
listen/resume controls route only local Studio, ignore mixed work and private
utterances without history; actual Chrome4 gates, approved waiting fixture
unchanged, nine hashes and strict closure. Zero provider calls/$0.
[Agenda](docs/local-reminder-agenda.md) · [Listening](docs/studio-listen-controls.md).

## Newer Kitten v0.8 isolated transport remains blocked

Distinct official GitHub export + exact CP311 Sherpa1.13.2 private target
plan49,069,462 bytes, no existing/system env upgrade. Actual 23 exact
verified 1MiB chunks24,117,248/31,220,690 model archive (77.25%), 421.97s,
then repeat curl28 at next offset. Terminal owned process, prefix rehashed;
no wheel download/extraction/dependency install/native run. Preserve exact
partial and failed range, no blind retry or voice promotion. Two private
acquisition tests; $0. [Evidence](docs/local-kitten-sherpa-08-candidate.md).

## Finite recurring local visual reminders

Actual normal/Offline owner daily or weekday 1–31 civil days,8 active/
32 retained, exact reviewed timezone/offset/UTC date/DST first|second/
missing skip, immutable plan and durable unique occurrence transitions.
One-use90s CAS create/stop/delete settled; exact due ACK, no carrier,
model or automatic extension, expired past no catchup, quiet/private/epoch/
zone/peer fenced. Existing one-time journal unchanged; separate series
list and bounded local Studio poll. 8 focused and18 related source tests
43.688s,6 V8 + existing reminder entry/snooze contracts. Final actual
Chrome5 stages reviewed4 dates/mobile390/cancel stale, due once and stop
three future preserve due/ACK/delete tombstone, separate Offline multi-day
gap older2 expired/current1 due, quiet/private hide/rejoin same ID, no
duplicate due, unrelated tasks/facts/one-time/schedules unchanged, zero
model/provider/$0, strict11→0/eight hashes. First harness expected region
hidden after ACK though exact success label remains; corrected test/no
runtime change and passed. [Series](docs/studio-reminder-series.md).
Exact `460ed683` source-only archive370 runtime matches,35 tests76.828s,
SHA256 `f996ab987c6802327d15ee58dc999f60edf36c2e4bf7b3d81a0ec6c705a77696`.

## Actual small Kitten v0.2 voice candidate — rejected

Distinct official GitHub Sherpa repack26,586,708 bytes,26 exact206 ranges
379.16s, publisher full hash verified, safe extracted closure68,404,666
bytes including archive, existing Sherpa1.12.40/no install. Actual stock
CPU2 native whole phrase24k PCM, short3.880s, long13.557s, time6.882s,
decimal3.802s, ratios0.72–0.82 realtime; fresh recovery short549ms marked
variance. Local Vosk exact word screen1/5, time extra token and short/long
semantic recognition misses, not subjective hearing. Owned Stop before
complete closed process10.8ms/no late PCM, fresh recovery/close pass.
Reject configuration, no runtime/default change or true streaming claim;
distinct newer v0.8 isolated official bundle may be evaluated within $0.
[Candidate evidence](docs/local-kitten-nano-candidate.md).

## Natural local checklist status without durable literal copies

Exact explicit all/open/completed/next normal/Offline owner text/voice
read, positive generating event/scope/epoch/peer fences, up to3 titles,
date-only and owner-completion mark, no model/tool/authority. Actual
displayed/played counters original, generic journal marker only on full
or heard prefix (no raw copied title/date, repeat/copy/model history).
9 focused status/CRUD tests9.735s; actual Chrome7 stages through reviewed
CRUD and request-bound local status, inert literal text, generic saved
marker vs exact displayed turn, private denied, Offline, 390px, unchanged
work/facts/peer/reminders/schedules, zero model/provider/spend and strict
closed nine hashes. [Checklist](docs/studio-local-checklist.md).
Final related source regression76 tests181.756s passed.

## Pocket prebuffer frontier — no new runtime knob

Exact existing 16 actual arrival traces (12 direct,4 wire), hindsight
oracle128-sample quantum one-time startup tradeoff. Four tests pass.
At ≤1s extra onset 2/3 slow browser traces fail material/starvation gate
even with future arrival knowledge. Uninterrupted extra start long/default
3.280s, long/int8 2.267s, slow direct up to11.765s. Fixed arrivals move
starvation before start, no drain gain. No causal adaptive buffer promotion,
new native run or spend; faster/stabler producer remains dependency.
[Study](docs/pocket-prebuffer-frontier.md).

## Actual owner-local checklist, normal and Offline

Activity exact title240 UTF8 and optional ISO planning date, up to32 items,
literal owner-entered-local, created/updated/complete timestamps/digest.
Reviewed one-use90s create/edit(open)/complete/reopen/delete CAS in separate
Store schema, no automatic model/memory/action/notify/provider/worker,
private/crew/peer/epoch fenced. Five focused and14 related source tests
30.244s, seven V8 panel and related source UI groups. Actual Chrome6 gates:
cancel/stale review, exact create with unsent draft preserved, phone390
literal edit revision2, completed3/reopened4, private stale delete denied,
Offline same row and exact reviewed deletion; independent task/fact/peer/
reminders/schedules untouched, zero model/provider/$0, strict closed and
seven hashes unchanged. [Checklist](docs/studio-local-checklist.md).
Exact combined archive `32499dd8`:368 runtime paths,73 tests143.816s,
SHA256 `5b9892fc82a0dc2ef03b34d2cf2681b639475bfcea24e81c205e4e6651d09dcb`.

## Voice sentence boundaries preserve numbers and dotted times

Exact literal numeric internal dots and numeric a.m./p.m. now remain
within synthesis sentence/180-point ranges; retain true sentence breaks,
Unicode offsets, host aliases and exact display/ACK. V8 9 repaired/21
unchanged/240 mixed cases plus existing chunk contract pass. Actual pinned
George Pocket muted authenticated Chrome matched same synthetic literal,
5 native requests → 2, typed first signal 4074.6→2747.2ms, reply→signal
2937.9→2019.8ms, drain24614.2→15647.5ms, underrun7674.67→6405.33ms.
n=1 each baseline→repair ordered, no generalized latency/physical hearing
claim. Exact original text/ranges, native PCM, full display/playback ACK;
third Stop after signal interrupted/no complete ACK/one media request closed.
First browser startup file writer-lock failure retained and exact process
close; bounded exact-owned port read repair/4 fixture tests and one actual
retry strict close. No model inference/provider/work/spend; local candidate
still falls short of conversational latency targets.

## Reviewed public Crossref DOI research (actual live)

Normal owner Connections public research exact bare DOI local review +
one-use digest/consent, fixed selected-field Crossref URL, process gate1
in flight/5s, temporary literal title/source/year/up to8 authors, no paper,
abstract, model, raw DOI/log, account or authority. Actual Chrome fixture
five gates 8/10 authors and literal markup mobile390, zero pre-confirmation
HTTP; 12 focused and28 cross-provider tests2.369s,17 panel V8 +16 NWS,
5 saved briefing/7 schedule controls. One distinct actual public APS
historical article DOI retrieved HTTP200 JSON812ms, exact title/year1935/
three authors matched publisher record, retrieval19:09:42 UTC November29,
60s temporary, generic audit only, no raw saved/other work/spend. Both
strict Chrome closed and8 hashes unchanged. Not additional app/continuous
provider guarantee. [Source/contract](docs/crossref-public-doi.md).
Exact `4fd9449e` archive 366 runtime matches,36 tests11.927s,
SHA256 `35ec0837215e0cc33a1f207b90c8f6260cea34973db3b5bc4d83492f6845729a`.

Exact combined saved-briefing and weekly archive `61fc597c`: 362 runtime
matches,57 tests349.069s, wheel SHA256
`22dda3d69f123cd83ab714aceab7ae89a1f4c13aead907af5bff28f58a0be4de`.

## Local reminder week/rolling agenda and next voice candidate limit

Normal/Offline explicit this/next week Monday–Sunday and rolling seven
local dates inclusive, timezone not UTC, one active reviewed reminder per
range even original/snooze cross-day, earliest three plus Manage, no
Calendar/model/external work. Six focused2.547s/31 related219.480s tests.
First actual Chrome next-week endpoint assertion failed with no raw reply
retained; strict closure. Added diagnostic capture; unchanged runtime
second actual Chrome seven stages all exact day/week/ranges, private denied,
Offline 390px and work unchanged, no model/provider/carrier/$0, strict
closed. Original failure retained, cause unproven. [Agenda](docs/local-reminder-agenda.md).

[Kitten Nano candidate](docs/local-kitten-nano-candidate.md) pinned small
stock TTS source/model plan, original immutable weight request terminal
curl28 after90.081s and 3,690,756/24,369,971 bytes, no verified weight,
dependency closure under100MiB unproven, no native load or quality/default
claim. Preserve partial; no blind retries. Existing Pocket remains usable.

## Inspect latest saved briefing in actual Studio

Normal owner Activity explicit read, newest verified briefing and exact
journal rendering/coverage/retrieval timestamps revalidated at display,
no earlier fallback if newest erased/stale/revoked/corrupt. No provider
refresh/model/carrier or action; 30s temporary snapshot, scope/hidden/End
retirement, Offline and Company denied. Five focused Python and five V8
checks pass. Final actual Chrome six stages, exact newest rendered literal
coverage, hidden/private retirement, Offline absent, latest erased no older
fallback, unchanged work, zero model/provider/carrier after synthetic setup,
390px strict owned close and six source hashes unchanged. First run body
passed but Chrome root wait unverified; independently confirmed exact root
and profile absent, one retry strict success. [Guide](docs/studio-saved-briefing.md).

## Public Microsoft Learn MCP feasibility (not admitted)

Exact official SDK1.30.0 and 22 public dependency wheels,11,104,863 bytes,
hash-verified isolated target. Actual one public protocol attempt HTTP200
initialize negotiated2025-06-18/tools advertised, pre-list ExceptionGroup;
no discovery/search crossed local transport or retrieved result. Exact
original report preserved. Fixture-only actual SDK reproduced equivalent
pre-list failure with anonymous cookie; real failure cause remains unknown.
Local corrected transport discards Set-Cookie without echo and preserves
no-auth/cookie/redirect/schema and one-call fences: five tests pass,0.468s.
No app count/model/action/credentials/spend or blind live retry. Further
public attempt requires separate concrete admission, not broad access.
[Research](docs/microsoft-learn-mcp-feasibility.md).

## Actual scheduled public-source briefing

One actual Fed public RSS GET through production scheduler/worker, synthetic
signed owner review/approval, fixture clock advanced 88.17s to due, zero HTTP
before due, HTTP200 text/xml 1218ms at 18:35:32 UTC November29. Source scope
last48h, no matching valid recent records, markets truthfully unavailable.
One durable occurrence despite repeated ticks, one synthetic SMS submission,
zero model calls during execution, no Google/carrier/other HTTP/$0. No owner
schedule or handset claim. [Live briefing evidence](docs/public-briefing-live-fed.md).

Distinct public FRED source same real scheduler: one HTTPS200 CSV read750ms
at18:38:39 UTC, two exact DGS2/DGS10 observations dated Nov25, neither
misrepresented as retrieval date. Exact values/date matched captured reply;
news explicitly unavailable. Clock advanced81.06s in disposable fixture,
one occurrence and synthetic SMS, no additional model/Google/carrier/$0.
No combined live or real-owner delivery claim.

MOSS exact acquisition terminated range-blocked: 4/18 validated assets,
1,890,119 verified final bytes + 103,809,024 partial checkpoint bytes, 658,587,652
bytes remain; repeated curl28 failures at offset103,809,024. Task processes
exited; retain partial, no native load or model quality claim, do not restart
on the same blocked transport. [Candidate](docs/local-moss-nano-candidate.md).

## Fast actual local agenda by day

Normal/Offline explicit local reminders today/tomorrow/exact ISO local date;
current host saved IANA date not UTC/86400, active reviewed original due or
snooze-resume day, original and notice labels separate, up to3+Manage.
No connected Calendar/external task check/model/tick/action. 5 focused and
20 related source tests39.399s including DST, mailbox ambiguity, quiet/snooze.
Actual Chrome6 stages: three genuine reviewed local reminders then exact
selected today/tomorrow/Dec2 with CST, private denial, Offline and 390px;
same reminder/task rows intact, no model/external/spend, strict Chrome11→0,
source unchanged. [Local agenda](docs/local-reminder-agenda.md).
Exact archive `ff0d3962`: 360 runtime byte matches,33 tests80.787s, wheel
SHA256 `84a1c6b18305b2b684ea07cec2e104764ecc18ed55b7c07d6acb644c0e460d39`.


## Genuine live credential-free public NWS read

Actual production reviewed Studio public forecast chain using the official
NWS documented public example location (not owner location), official $0
service. Zero HTTP before exact review/public confirmation; two real fixed
HTTPS GETs status200 (points7656ms, mapped grid610ms), GeoJSON and exact
freshness/coverage 2 of14 periods, 12 omitted, source retrieved18:11 UTC/
fresh until19:11 UTC November29; 60s ephemeral display. Generic audit only,
no durable coordinates/forecast, no other work/model/provider/credential,
no retry; Stop+End cleared, strict Chrome11→0 and runtime hashes unchanged.
One historical live public read, not owner-connected app/continuous guarantee.
[Official-source record](docs/nws-public-forecast.md).

## Distinct local expressive voice candidate acquisition in progress

`0e0978b5` adds lab-only exact official MOSS Nano ONNX CPU source, public
$0 hash-pinned asset manifest and true codec-step direct test, 6 isolated
resume-integrity checks. Initial large CDN transfer failed; bounded exact
1MiB ranges now progressing in one owned background process. Session16938,
PIDs25780/16800, `.vance/moss-nano-onnx-probe-20261130/progress.json` and
`range-checkpoint.json`; observed ~50KB/s, several hours, final publisher
SHA256 required before execution, stop-acquisition as owner process control.
Last verified ~62MiB checkpointed of728.9MiB total; no model inference yet.
No voice backend change, paid call, credential or actual quality claim.
[Candidate record](docs/local-moss-nano-candidate.md).

## Explicit model-assisted passage from one selected reference note

Exact `783d67f0` archive:360 matching runtime paths,82 tests35.345s;
wheel SHA256 `a1995822635adb6aa3b96e02b87c337f675e6c2a66cb41399e8d75a9a9169215`.

Privacy shelf → open exact note → Find a passage with VANCE, current
local model only, source6k/question500/quote600 bytes, quote-or-null sole
closed schema. No paraphrase/action/other note/fact/history/provider,
explicit one-use model request allowance; exact source and generation
revalidated, serialized final cancellation claim, ephemeral display.
70 focused reasoner tests,11 V8 groups, final actual Chrome6 gates: stale
revision no model reserve, exact/null/fabricated/cancel/Offline/mobile,
no message/fact/task/note side change and strict source/browser closure.
Actual pinned Qwen3-4B Vulkan Offline browser3/3 exact and semantic
opening time/absent/null/student price with conflicting note instruction;
median6.580s/p95 7.641s n3, local transport and usage separate. Strict
native/Chrome/relay closure, source unchanged at native probe; final
wire claim hardening afterward separately verified by actual fixture.
No real owner data, provider or spend. [Contract/evidence](docs/studio-reference-extract.md).


## Owner-provided local reference shelf — normal and Offline

Exact `57667d4b` archive:359 matching runtime paths,39 tests53.235s;
wheel SHA256 `f2cdde909da5d1b24a8e55da0e47d2f550603994a3d20b42fd44226a0f56286f`.

Privacy → Open reference shelf: bounded literal owner note/title/source,
UTC/revision/digest and exact title-only browse, substring search, selected
full read; separate expiring exact create/edit/delete. No independent
verification, automatic model/history/facts/provider/worker transfer, no
scope, work or composer change. 5 local host,7 V8 groups,36 related
source checks47.961s. Actual disposable Chrome 5 gates normal/Offline,
review/cancel/replay, literal HTML and Unicode, stale Company delete,
model context excludes both notes, long mobile390 replacement, peer/fact/
work preserved, strict closure and9 monitored hashes unchanged. Earlier
fixture JSON cancellation serialization corrected, no runtime relaxation.
No actual owner data, provider, carrier or spend. [Reference shelf](docs/studio-reference-shelf.md).


## Explicit smoother phrase playback — keep default streaming

Exact `4d33e277` archive:357 matching runtime paths,31 tests41.735s;
wheel SHA256 `14db823e10c196fb50ffc02cb45dc91ec0b570837b6a321d2019e153a85ff758`.

Session-only Voice → Smooth playback waits for each complete existing
compatible local expressive phrase using the bound buffered route, with
no new model/render authority, voice/profile/locale/speed unchanged.
Default remains streaming; no mid-reply changes or automatic fallback
policy change. Actual Chromium5 stages normal/Offline/390px/Stop/503
fallback/End/rejoin, 4 deterministic V8 groups and 28 related host/media regression tests (42.448s), source unchanged and
strict closure. Separate actual Chrome2 work stages: no reminder before
review, one exact verified local reminder, HTTP200 exact work grant/one
buffered call completed/zero work stream, unchanged primary journal.
Actual pinned George paired time/date, opposite route
order, exact buffered PCM and full played ACK each; stream underrun
3.461/4.240s, smooth first signal7.985/10.084s versus stream2.858/1.860s.
Buffers avoid producer starvation within a complete phrase but add
~5.13/8.22s onset on this small sample; no human quality, acoustic-gap or
latency-win claim. Native/Chrome/relay closed, exact sources unchanged,
no external provider, model or spend. [Details](docs/studio-smooth-playback.md).
Final Showcase03 refresh:29 actual screenshots/26 surfaces/4 WAVs,
all6 actual browser gates/320+390 responsive, `preview-smooth-release`.
SHA256 a40964a8facec845ff2dbc0b9bbc8222ec9c06d1ea7f033433e48436e514ba57;
explicit smooth trade-off and latest exact archive, previous versions preserved.


## Attribute real Studio audio delays before tuning

Four matched actual pinned George clock/date turns (no model) measured
browser submission→first rendered threshold median1894.95ms/p95 2452.8;
reply→first wire PCM1002.90/1048ms, header→first PCM877.30/927ms,
independent adapter initial bytes811.31/896.13ms, first PCM→significant
packet481.65/672.3ms, significant packet→worklet signal59/69ms; ready
preroll→playing3.25/9.7ms. All four after-signal underruns1.856–4.693s
with2.60–4.60s PCM and adapter elapsed/PCM2.03–2.26. This local small
sample identifies producer pacing, not worklet startup, as dominant.
Strict Chrome14→0, Pocket/relay/thread closed, source hashes unchanged,
zero model calls/provider/raw PCM/listener/spend. Lab harness option only;
no default tuning. [Timing attribution](docs/pocket-studio-latency-attribution.md).


## Keep the selected expressive voice through a rapid correction

Exact `d6cd8e16` archive:357 matching runtime paths,14 tests7.081s,
wheel SHA256 `ad9f23a2b402839260cd710099a0ecb82e7339d5dd7525bcdc79b8e3d2789f5d`.
Separate broader source regression63 tests51.066s passed.

The exact local renderer formerly refused immediately while a cancelled
reader was still releasing its only slot. Now a current new request waits
at most150ms ONLY for positively retired consumer cleanup; active work is
still fail-fast, cancellation/timeout cannot POST, exact voice and media
authority unchanged. No retry, parallel Python reader or voice downgrade
when retirement succeeds within the grace. Reproduced baseline one POST
and immediate busy;11 targeted actual loopback tests passed. Pinned native
Alba single-process probe with deliberately held old cleanup ~51.16ms:
corrected first PCM243.21ms, full867.17ms,58,560 exact 24kHz mono PCM16 samples,
exact two reads and one cached Alba asset GET, no outbound/spend/audio store.
Child exited return1/port+asset bank closed/5 source hashes unchanged.
This is direct controlled recovery, not natural-frequency, microphone,
physical listening or end-to-end speech latency evidence. See
[renderer timing and contract](docs/pocket-reader-handoff.md).


## Fresh conversation focus — normal and Offline

Exact `74007add` source archive verification: 357 matching runtime paths,
27 tests34.567s, wheel SHA256 `9b03a580b4a7fa696a6f96e8ff55b75f673951e0aa5e29f335d3aa3e7746b87b`.
Separate broad shared source regression 211 tests306.610s passed.

New optional Privacy review/confirm restricts ordinary recall to the new
independent monotonic focus. Prior saved dialogue and independently saved
facts remain inspectable/available, unsent draft and existing work unchanged;
no Company/account change or deletion. Provenance begins at exact normal
intake; same-source aliases inherit it, unknown/delayed authenticated text
cannot enter new focus. Reasoning history projection before LIMIT and
implicit calendar/revision/contact/work-status/draft/link references fenced.
Actual Chromium4 stages with disposable owner and fixture model, normal two
new turns and earlier journal inspection, Offline mobile and strict closure.
6 deterministic panel checks and 22 initial targeted integration checks passed;
80 broader presence/offline and10 final signed carrier/handoff checks passed.
Final Chrome 15 exact source hashes unchanged.
Showcase 03 published locally: 28 actual screenshots/26 connection surfaces/
4 recorded WAV samples, six actual browser gates, 320/390px, strict closure;
Initial SHA256 cc3d911cfe6c65d9b99a0c1eaf7f5ef37bdd1554597b3be6bf4edb753ade2e13.
Final metadata refresh includes exact releases b6255f90/74007add/d6cd8e16;
new 6-gate browser report preview-release-refresh, final SHA256
db303de3042ad8a34c99ae74f1849b42240c28f11b4801f2769b0f4d24825862.

All tests local, no real owner deletion, provider/carrier or spend. See
[design and verification](docs/studio-conversation-focus.md).


## Microsoft To Do — independently reviewed create and recovery

Exact `b6255f90` archive: 355 matching runtime paths, 70 tests159.406s; wheel SHA256 `888becaaa3d4e27969ae3ced8a6ed31271b230ff01554cccfe325c9b55a9af09`.

Normal authenticated Studio now offers Activity → New To Do task, using
only separately write-admitted masked list choices. Prepare puts an exact
literal in the composer; Send requests a separate review, not a provider
write. Only exact owner approval can reserve dispatch. A protected journal
and central admission fence enforce one POST, an exact private-list/task
read-back and truthful uncertainty; lost acceptance identity cannot be
retried or searched. A separate explicit read-only Check accepted To Do task
can reconcile the originally saved ID after write approval expires, never
create another task. Generic receipts mask provider IDs. The live setup is
hard-gated; independent fixture-signed grant only, no real account or spend.
17 adapter, 11 setup, 6 central workflow, 3 admission, 25 UI checks; separate
Windows key/peer launcher coverage. Native Chromium disposable Graph
verified one POST/eight HTTP requests, no repeat after a lost response
(one POST/four HTTP), fresh recovery one POST/11 total HTTP, no model/SMS.
One missing independent Activity manager gate was fixed and covered by a
host regression; browser recovery must refresh the recorded state before
offering recovery. See [contract](docs/microsoft-todo-create.md) and
[setup boundary](docs/microsoft-todo-create-setup.md).


## Fast sourced local date/time — normal, text and Offline

Expanded existing deterministic quick fact path (not ordinary-chat scripts)
to plain/polite current date, saved local clock and exact saved IANA
name/own city alias or explicit UTC. Other ambiguous locations, mixed/
quoted/material correction remain original shared reasoning/review;
invalid/missing clock or zone returns truthful unavailable, no invented
facts. Versioned clock lane vance-host-clock-v3 with same exact host UTC
captured_at/local_at/zone sources (existing arithmetic/reference route
version unchanged), profile-specific wording and independent UTC/local
date at midnight. Real shared Store authenticated voice/text no model
allowance, offline owner and DST source checks; no action/provider. 33
source quick/references regression tests51.519s.

Actual pinned native Pocket+muted Chromium six synthetic text-submitted
local clock/date turns, two timezone dates, all exact spoken stream ranges
drained; 0 model/usage/provider and action. Median submit→reply352.65ms
(p95 823.5); first rendered PCM signal1945.9ms (p95 2712.1);
reply→signal1581.8ms (p95 2043); full playback7022.9ms (p95 12352.9).
N=6, nearest-rank p95; this is actual native rendering but not microphone
end-of-speech, intelligibility or human hearing. Subsecond first audio
target not met; synthesis/transport/playback is now the major bottleneck
for these exact local requests. Initial fixture startup referenced el
before script loaded; repaired fixture only. Final
.vance/studio-clock-native-20261130-2/report.json, source hashes unchanged,
owned Chrome13→0, native Pocket and relay ports closed. $0.
[Evidence](docs/fast-local-clock.md).
Exact remote `d84374ea1d5a44b9b8d850b26642ec818931d873`, archive347
runtime matches,41 tests36.517s, wheel2,549,593 bytes SHA256
`7e2a276a6ece4d755e99399068189b3ef0393d4413957b45a5b2620d53d73eca`.
.vance/archive-local-clock-20261130/report.json.
Latest local Showcase 02 refreshed to exact Google Chat archive,
26 connection surfaces,21 embedded actual screenshots and4 copied
voice WAVs; actual Chrome six gates across desktop/mobile/zoom/keyboard/
filter/reduced motion and normal/direct audio. Final SHA256
`50531edca12702b1911278917b4038ebf1fd6c7fd3a637a24bd517593dcef44c`,
outside checkout VANCE Showcase 02/preview-privacy-chat/report.json.
No physical listening claim.


## Independent Google Chat exact temporary managed named-space read

Named-space metadata only, separate managed Workspace positive hosted
domain+subject identity bracket and exact same twice-read space name/type,
UserInfo plus chat.spaces.readonly scope; owner-pinned exact bare ID, one
reviewed operation, four fixed GETs. No group/direct chat, messages, pins,
members, link, owner/membership/recipient authority or import/write/refresh.
Transient literal name/type/UTC creation or unknown; generic durable audit
and exact source ID reasoning mask. Managed-only independent protected
configuration, live setup hard-gated, fixture-only PKCE and reciprocal
Google profile checks. Actual Chrome final
.vance/studio-google-chat-transient-20261130-diagnostic/report.json: seven
stages,3 reads12 GETs (6 identity/6 metadata), no model/SQL literal/spend;
private/rejoin/revoke/peer/offline, mobile390, strict8→0. First browser
invalid badge mark/canonical app issue repaired; second temporary result
timeout kept, cause unproven; third diagnostic fixture budget40s passed
without further production change. 25 provider/grant/setup;51 combined
host/provider/setup/capability/directory/catalog,3 registry,6 V8,68
shared Google setup regression,2 copied peer setup launcher methods,4
focused owner key fixture checks. Directory26 surfaces/25 independent
read families/47 read operations; not connected live accounts. Requires
existing eligible managed account and policy-approved independent app/
consent before any live setup; no setup runner advertised. $0.
[Contract](docs/google-chat-portable-read.md) · [Setup](docs/google-chat-setup.md).
Exact remote `00a683b8843c978ef23a67560a544eb1349886ce`, archive347
matching runtime files,105 tests103.954s, wheel2,548,644 bytes SHA256
`6f376bccde48297eeb52034c16008b9501c287c53635293b3454275ea9f26741`.
.vance/archive-google-chat-20261130/report.json.


## Explicit latest ordinary Studio exchange deletion

Privacy → Company & memory → Delete latest exchange: positive current
authenticated normal/offline Studio ordinary full displayed or played
pair only, exact matched presentation provenance, no later messages,
linked work/memory/revision/peer live context/running or queued conversation.
Preview exact owner and reply text in literal DOM, separate one-use 90s
confirmation of exact scope/session/request/generation/digest. Revalidate
under write transaction, generic privacy job/tombstone and delete exactly
two messages; remove exact visible pair and current Repeat/copy/echo
state, preserve earlier dialogue, unsent draft, peer and independent facts.
Store history excludes tombstones even if stale fixture rows reappear.
No model/provider/action/task during deletion. Private/crew/carrier/
interrupted/older/unmarked/control/draft/work exchanges not offered.
Not semantic unlearning or proof of forensic/backup/external deletion.
Actual Chrome .vance/studio-dialogue-erase-20261129-2/report.json:
five accepted stages, cancel/replay, exact deletion, next reasoning no
deleted pair, private late frame refusal, offline explicit current-only,
mobile390 and strict11→0. Initial fixture left Company enabled before
offline rejoin; corrected by explicit Company off, no product defect.
Six targeted host/fixture tests,6 V8,78 integrated local/continuity/
offline tests and84 privacy/memory/Repeat tests. $0, no owner data touched.
[Contract](docs/studio-dialogue-erasure.md).
Exact remote `0ad94df35e32d9179a282d9f6bdb3626c761b5b6`, archived343
runtime matches,112 tests301.757s, wheel2,532,962 bytes SHA256
`2701ce0fe9a64e3a2864d882170bb0f6c23eca5e971008af7796d99b8b040e66`,
.vance/archive-dialogue-erasure-20261129/report.json. Concurrent other
fixture work increased wall time; exact archive source import verified.


### Bandwidth case disposition, November 29

Exact existing signed-in Gmail case now has sixth automated message
dated Nov28 16:37 local, administrative **Resolved/completed** status.
It only repeats the original request, no technical remediation or
outbound eligibility proof. Original uncertain SMS/explicit 403 unchanged.
Redacted .vance/bandwidth-support-gmail-ui-20261129.json; temporary tab
closed, previous showcase restored; message marked read. No new ticket,
reply, SMS, configuration or spend. Separately authorized same-case
response or independently approved free alternative transport remains
required; no retry of uncertain SMS.

## Natural faster/slower and normal-speed voice controls

Explicit whole-turn polite speech-speed commands, including bounded relative
speed up and return to normal; recognized before work revision, raw owner
text preserved. Clamp0.5–2.0, normal explicit1.0; ordinary mixed/quoted or
material correction not rewritten. Saved wording profile separate; critical
ack states exact speed and selected-voice support in three distinct profiles.
Actual authenticated Chrome on disposable local PCM
.vance/studio-speed-control-20261129-profiled/report.json: 0.9 and1.1
actual HTMLMedia playbackRate/ended, 1.0 restored streaming worklet, four
controlled turns with no extra model or provider, prior reviewed Calendar
action unchanged, exact raw journal and no held/revised action, renderer
and source hashes verified, Chrome12→0 and relay closed. Initial generic
wording run passed, final profiled wording rerun passed. 71 related
source tests98.319s; 15 focused final speed/profile tests. No physical
hearing, native inference, actual provider or charge. Non-default
speed uses existing buffered stock path, so low-latency streaming applies
at normal rate; no intelligibility claim.
Exact remote `6bdec46205089af477e074cb0449d52a26bbf36c`, archive342
runtime file matches,78 tests107.5s, wheel2,525,992 bytes SHA256
`e1dcb2ec6fa33726e850233fbc4db9d41828d802a1855d6c630e49fedfb7db10`.
`.vance/archive-voice-speed-control-20261129/report.json`.


## Independent Microsoft Teams exact temporary standard-channel read

Normal connected owner Studio directory, masked exact team/channel pair
chooser, one reviewed channel metadata operation with separate protected
User.Read + Channel.ReadBasic.All grant for work/school tenant only.
Transient-only exact display name, standard type and unknown-or-verified
archive/UTC creation; no membership, messages, members, links, recipient
identity, import, write, refresh or model authority. Identity/organization
bracket before/after exact GET, owner scope/epoch/revision/tenant proof,
generic durable audit. Exact command targets masked in reasoning history.
Actual Chrome report .vance/studio-teams-transient-20261129/report.json:
seven stages,3 reviewed reads/15 disposable GETs (12 identity/3 channel),
literal one-use view, nullable metadata, no raw returned literals in SQL,
private/rejoin/revoke/offline, peer grant unchanged, mobile390, strict8→0,
no automatic dispatch or model/live provider. Provider+workflow14 checks,
8 setup,7 Windows setup launcher,36 all-provider Windows Studio launcher,
6 V8 Teams plus prior chooser/transient regression,14 registry/directory/
Contacts workflow and16 capability/offline tests. Initial exact offline
direct-intent failure corrected; no wider plan or action authority.
Registry24 independent read families/46 independent read operations/25
directory surfaces including grouped Gmail/Calendar, not live accounts.
Separate pre-existing eligible registered public app, work/school tenant,
consent and reviewed exact standard channel pairs still required. $0.
[Contract](docs/microsoft-teams-portable-read.md) · [Setup](docs/microsoft-teams-setup.md).
Exact remote `2f8ebf0b2623fce49690967420951f18fa92191e`, archive342
runtime file byte matches,119 fixture tests315.407s, isolated wheel2,525,494
bytes SHA256 `d75527eecbcf8ddd1b128b70712649e0b1226cefd22393b295cd6d80663d9092`.
`.vance/archive-microsoft-teams-20261129/report.json`. Concurrent regression
test activity increased wall time; no live access/spend.


## Explicit recent dialogue across authenticated channels and Studio joins

New positive future Studio origin marker (normal/offline; no old-session
inference) plus separate Recent dialogue panel reads bounded exact existing
ordinary owner/reply pairs in current account epoch/scope, earlier marked
Studio/displayed/played/interrupted prefix and authenticated Telegram,
RCS/iMessage/Bandwidth saved reply with distinct delivery evidence. No
handset read/hearing claim, provider/model/action/new transcript. Legacy/
work/receipt/private/erased/stale/unpresented omitted; offline exact current
only. Exact source content pinned to received text task. Actual Chrome five
stages `.vance/studio-recent-dialogue-20261129/report.json`: actual synthetic
Telegram recorded/verified, current/earlier marked Studio across rejoin,
literal DOM, no model/provider/task on inspect/Refresh, unsent draft intact,
390px mobile, stale/private/new scope/offline rejoin and peer preserved,
strict11→0. Eight host tests covering all four synthetic text channels,
54 related local/metadata checks,7 V8 + prior metadata10/Contacts/reminder9.
No live handset/audio/Google. [Contract](docs/studio-recent-dialogue.md).
Exact remote `c2a7b43537c6579a958b5e05d0ddf2fc004f8f31`, archived338
runtime byte matches,82 tests39.942s, wheel2,510,302 bytes SHA256
`5b9f2f59255a1a68c3a6b34f09b4029b338d49c7b773e62b6748328c14fc28d1`.
`.vance/archive-recent-dialogue-20261129/report.json`. Updated local
Showcase 02 includes current read directory24, reply mode, recent dialogue,
and Outlook Contacts verified screenshots. Actual muted Chromium6 stages,
17 embedded screenshots, four exact WAV decodes and direct links,
profile/catalog filtering, 390/320px reduced motion; no physical hearing.
Outside repository `VANCE Showcase 02/preview-latest/report.json`.


## Rejected native Company reflection lexical constraint

The isolated real pinned Qwen3-4B study applied only a bounded owner-focus
lexical decoding constraint, no production prompt/model/runtime change.
Both arms passed6/6 controls and failed0/4 strict reflection; candidate
produced mechanical inserted phrases, repetition/truncated dialogue and
unwanted invitation to continue. Existing guard withheld exclusive
framing. Observed median candidate14.172s vs baseline11.000s, p95
45.390 vs15.031s,7 native calls/arm; not a quality or speed improvement.
Strict source hash continuity also failed because coordinator concurrently
edited unrelated Studio origin/continuity host source; both arms imported
initial source but no exact matched acceptance claim. Both owned model
children/ports closed; no live provider/audio/human evaluation/spend.
Saved report `.vance/company-lexical-grounding-20261129/report.json` SHA256
`25f88c1ffd4f54caf0839e5487fedec06df9d605c3815a594b97e909f5b9ac3f`.
Three source tests/20 disposable host turns. [Research](docs/company-lexical-grounding-research.md).
Reject; preserve current model/guard, no repeat of mechanical constraint.

## Always visible local reply mode

Compact composer reply-mode control shows current Voice selected/Text only,
unavailable local renderer, priority paused or ended state. It uses the
existing Speak replies checkbox as its only preference; same natural
presentation commands and Voice setting synchronize, no microphone auto
start/model/external work mutation or durable setting. Actual authenticated
Chrome renderer fixture seven gates, real keyboard Space activation, unsent
composer preservation, prior Calendar proposal unchanged, text display vs
synthetic PCM, renderer absence/recovery truthful, mobile360, priority/end
disabled; strict Chrome12→0 and relay/worker closed. V8 six + presentation8.
`.vance/studio-reply-mode-20261129-2/report.json`. Initial fixture startup
predicate corrected; no runtime defect. No physical hearing/mic/live provider.
Exact remote `0492f2c87c5c8106f2698abc45d397becd2253d7`, archived336
runtime byte matches,68 tests49.355s, wheel2,504,153 SHA256
`e455f6ea51e84fdbccb374392435a42422f0650e2553db2daeea914f6516bbf5`.
`.vance/archive-studio-reply-mode-20261129/report.json`.

## Independent Outlook Contacts exact temporary read

New Outlook Contacts directory/chooser, explicit known immutable admitted
contact ID, normal owner exact review, transient name/company/job only,
literal markup and null/blank distinguished; scope/epoch/subject/tenant/
revision brackets, no email/phone/recipient authority/import or provider
data in model/durable history. Protected separate `User.Read`+`Contacts.Read`
grant, no refresh or write. Actual Chrome and disposable HTTP six stages,
three exact reads15 GETs/12 identity, no auto dispatch, generic Activity,
scope/revoke/rejoin retirement, 390px mobile, strict11→0, no model or real
provider. `.vance/studio-outlook-contacts-20261129-fixture-1/report.json`.
11 provider/grant,8 OAuth,6 workflow,6 V8,63 peer shared setup,7 DPAPI
setup wrapper,5 normal Studio key launcher focused.
Integrated source110 tests52.019s passed (provider, setup, host, registry,
Studio, offline and shared Microsoft regressions). Exact registry now
23 independent read families/45 host read operations/24 directory surfaces
including grouped Gmail/Calendar; these are implemented not live accounts.
Exact `be5300a0224858071df77f42a3328ded7dbc72bd` remote matched, archived
wheel2,503,527 bytes SHA256
`77c7771997f69a2f8f69efd61f0cf3bff7fd5268f95a76f9153c9759ebca0d44`,
336 runtime byte matches,110 packaged tests52.698s, exact import.
`.vance/archive-outlook-contacts-20261129/report.json`.
Separate eligible existing client/subject/tenant/exact immutable IDs and
owner consent required, no actual Microsoft consent or spend. [Read contract](docs/outlook-contacts-portable-read.md)
and [setup](docs/outlook-contacts-owner-setup.md). Todoist prior identity
gate unchanged; Zoom documented credential-bearing profile/host-start
responses excluded, [negative study](docs/zoom-meeting-identity-gate.md).

## Direct Calendar outcome check from real Activity

Current normal connected uncertain exact Calendar entry with original
durable approval/source/digest and protected same-subject operation offers
**Check original event** from selected exact Activity detail. One explicit
owner `RECHECK <id>` turn, no new model/write/task, no title search; current
scope/epoch/grant/source and protected operation checked; expired original
approval may still be verified read-only. Found standalone Studio had no
general worker for queued recheck; now uses existing cancellable direct
read-only recovery, other background paths unchanged. Actual Chromium
six stages `.vance/studio-calendar-outcome-20261129/report.json`: prior
committed timeout, fresh session expired original approval, offer no HTTP,
unsent composer untouched, one exact original GET verified same action,
one event/one POST cumulatively, mobile390/verified no retry/old button
retired, no carrier/model/external HTTP, strict Chrome11→0. Twelve focused
owner workflows, V8 8 + related triage6, Tasks recovery15, Calendar entry10,
reminder9, Contacts. [Contract](docs/google-calendar-uncertain-recheck.md).
No live owner Google effect or consent/spend.
Integrated status benchmark exposed a pre-existing fresh-read fixture
failure reproduced on exact archived `a414fbcb`: connector-free runtime now
correctly refuses a live Calendar lookup. The benchmark's fresh-read plan
case now sets a deliberately non-executable connector presence fixture,
while other cases stay connector-free and any execution raises; no runtime
authority changed. Full status benchmark10/10 then passed.
Exact remote `416afcfd0f2879c9195b2c99c07deda32f52c7e5`, archive-only
wheel2,489,358 bytes SHA256
`12a49d7f96a5cd323a4326edbe39645d7794b44aefd367286b647ed8150d16c8`,
332 runtime matches,165 packaged tests65.645s, exact import.
`.vance/archive-calendar-outcome-20261129/report.json`.

## Conversational local text/speech switching and Calendar recheck proof

- Normal connected/offline owner Studio explicit `Reply in text here` /
  `Speak aloud again` (including polite whole-turn corrections) now toggles
  actual session speech controls before acknowledgment, no model, no
  persistent setting, no handset or cancellation. Exact current source,
  generation/request/scope; hidden text safely mutes; hidden/retired
  speech cannot enable playback. Company/crew/carrier/listen-only excluded.
  Actual authenticated Chrome/worklet/fixture renderer nine gates, exact
  displayed text and next ordinary reply heard0, restored speech played60
  chars, manual checkbox/mixed and material work correction preserved.
  Original Calendar proposal unchanged until genuine correction, no HTTP/
  SMS/external effect, strict Chrome12→0 and relay closed. Report
  `.vance/studio-presentation-20261129-2/report.json`; physical microphone/
  listener/native renderer not verified. 4 parser +3 actual workflow +8
  V8 cases; combined new presentation and Calendar recovery14 tests2.502s.
  [Contract](docs/studio-local-presentation.md).
  Exact remote `a414fbcbf4fe2ac31af75c8116fd3c9876b8be24`, archive-only
  wheel2,486,744 bytes SHA256
  `95e6eae43132865fb108f6cb3b327f5ce68962d2e1f4083ba971fba4274aac53`,
  331 runtime byte matches,164 packaged tests56.603s, exact import.
  `.vance/archive-studio-presentation-20261129/report.json`.
- Verified existing exact Calendar unknown outcome recheck: committed POST
  timeout remains uncertain, `Please check Google again` (or fresh session
  `status <id>` then same phrase even after original approval expiry) reads
  original stable ID once, no new POST/model, exact receipt updates same
  action. Seven disposable tests cover missing protected journal/private/
  mismatched event/replaced subject/change during GET and no duplicate.
  Existing auth may refresh token separately. [Recheck](docs/google-calendar-uncertain-recheck.md).

## Exact reviewed Calendar entry with real browser/Google fixture

Activity → New Calendar event: saved IANA zone, exact literal title/time,
local-only time check, reject DST gaps and require explicit fold choice,
compact Edit/preview, unsent composer preserved, one genuine owner command
and standard immutable approval. Primary personal event only, no attendees
or invitations; no model, provider or queued action during preview. Exact
host source/timezone/digest and saved scope checked throughout; equivalent
same UTC unresolved event cannot be submitted again across sessions/zones.
Actual Chrome final rerun `.vance/studio-calendar-entry-20261129-3/report.json` six
stages, exact second DST fold, one POST and two GETs, one disposable event,
zero model/carrier/external HTTP, 390px mobile, strict Chrome11→0. Pure6,
workflow9, V8 ten + related Contacts/reminder9/Activity6/Tasks entry23/
recovery15, source integrated255 checks49.439s plus new workflow9.
[Exact archive](.vance/archive-calendar-entry-20261129/report.json)
`683e90d7f974d5d728ea191ffa8013e367b29bd4` remote matched, 330 runtime
byte matches,257 packaged tests53.839s, wheel2,484,221 SHA256
`b28b20df2b432ab83d3cdf1e77e4956e143281e3d9272b381fd428c1647f44b2`.
[Contract and exact evidence](docs/google-calendar-exact-entry.md). No
live owner Calendar action or new consent/spend.

## Activity triage in the actual Studio

All / Needs attention / Verified filters now group the bounded recent
current-scope Activity projection. Attention = proposed, uncertain or
failed; Verified = exact verified state. No implication of complete work
history; no model, provider, or action calls from filter. Filtering out
an open protected detail retires the existing one-use recovery offer;
late frames refused, private/mute/end counts cleared. Actual Chromium
synthetic authenticated rendering seam five stages passed, desktop and
360px mobile controls fit below sticky nav, real Space key activation,
same-scope refresh, truthful empty and exact detail retirement. Strict
owned Chrome11→0 closed. `.vance/studio-activity-triage-20261129-4/`.
V8 6 triage,15 recovery and existing Contacts detail regression (old mock
missing isConnected amended). No data from a real external account. $0.

## Polite owner text handoff without a work correction

Actual pending Calendar fixture: “Actually, could you text me instead?”
previously entered work revision and held the unrelated proposal. Closed
voice-only polite wrappers of the explicit literal handoff now use the
existing authenticated owner handoff route, retain the raw source, and
leave exact Calendar work unchanged. An admitted disposable transport
queues one outbox row and repeated variants reuse it; no dispatch/model,
and unavailable/offline replies do not claim delivery. 61 focused checks
8.945s, no real message or expense. Local browser text-only preference
remains a separate presentation choice, not a handset send.

## Natural task date follow-up and conversational pause

- Actual Chrome fixture now carries the fully presented date question into
  one exact next answer (today/tomorrow/ISO/no date), no inference or work
  until answer, no model-selected list; no authority before exact review.
  Initial real browser redundant cancel-reply incremented generation and
  lost question; fixed bounded idle handoff. Five actual fixture stages,
  one reviewed disposable insert, five GET/one POST, retired question
  rejected without generic model. `.vance/studio-task-date-followup-fixture-20261129-2/report.json`.
- Actual pinned native Qwen + Chrome: “Review the sensor layout” following
  “Actually, use tomorrow.”, independently grounded 2026-11-30, warm
  model3.813s/Send→draft3.984s; cold canary25.907s, one model and exact
  reviewed disposable side effect. Native child/port closed. Report
  `.vance/studio-task-date-followup-native-20261129/report.json`. Text
  evidence, not actual phone/mic/human listening or live owner Google.
- Independent review reproduced wrong reminder cancellation from expired
  date context; fixed no-authority answer lane and tested stale/hidden/
  Stop/unpresented/invalid date while older pending reminder unchanged.
  Polite “Actually, could you give me a second?” also previously held
  pending Calendar work; now existing conversation pause only, exact work
  unchanged, 57 focused regression checks4.831s. No spend.
- Final combined source167 checks33.883s, new exact browser handoff V8 7,
  hidden8/draft8/entry23/copy28/mic recovery15 and pending UI regression.
  Actual native Chrome11→0 verified closed, no forced job termination.
- Exact `4298f1dfacb7923ea8fedbd9d544ac7b0345b25a` pushed and remote
  independently matched. Archive-only wheel2,470,965 bytes SHA256
  `54d2cdb63b059a62131520475bd32b538c605797358ff9f652bdf5852b1ab7c3`;
  328 runtime byte matches,167 archived tests42.247s, exact import.
  `.vance/archive-task-date-followup-20261129/report.json`.

## Polite slower-speech controls without unintended work revision

Actual normal pending Calendar fixture previously misclassified “Actually,
could you speak more slowly?” as a material work correction, holding the
pending action and leaving speed unchanged. Closed voice-only polite whole
utterance now maps to existing speed preference before revision intake;
actual speed .9/.8/.7, exact pending Calendar task unchanged, no hold,
model/cancel/provider. Normal/offline, raw owner turn, all wording profiles,
mixed/quoted/material corrections and SMS semantics preserved.54 focused
checks5.356s. Separate old V8 repeat fixture lacked default-off Marius gain
helper even at prior HEAD; narrow fixture stub corrected, exact current3
repeat/text cases pass, no production change/hearing. $0.

## Native model-assisted Google Tasks wording and exact erasure archive

- `a6db7787d2b3c743764d76cd0c28d7d4c86ecf01` pushed and remote matched;
  archive-only wheel2,456,701 bytes SHA256
  `6d23089b0a7f94d55f38d0aa15b2520a30f9ff6f1a35393a1b93d91c5fc3ea23`,
  all325 runtime byte matches,29 archived tests18.538s, exact wheel import.
  `.vance/archive-receipt-erase-20261129/report.json`.
- Normal connected owner explicit natural Google Tasks request now obtains
  inert model title-only suggestion with host exact date, temporary private
  browser card; Edit opens existing exact literal form, no preselected list,
  correctable title/date, unsent composer retained, genuine separate review.
  Model receives only current request + wording, no action/provider/list/
  memory or raw durable draft. No automatic work.
- Actual pinned native Qwen3-4B Vulkan6/4096 + Chrome + disposable service
  final8 stages: real model 4.922s (Send→card5.125s), owner edited title,
  chose list, exact approval, one model call/one POST/five GETs/one task,
  no carrier. Direct native title-only probe3.312s and two holdouts2.812/
  2.610s exact content/host due. Native title may redundantly contain timing
  phrase; editable, date independently fixed. Earlier v1 actual returned
  title in reply/null draft; strict v2 title-only removed free model prose,
  passed actual rerun. Original failures preserved; no human audio/live
  Google effect. Strict native child/port and Chrome11→0. Report
  `.vance/studio-tasks-draft-native-20261129-3/report.json`.
- Source151 tests33.236s;14 focused new, V8 draft8/entry23 and related
  regressions. [Contract](docs/google-tasks-model-draft.md). Exact archive
  `ac51684ff11babf48f21c6f964420076f0e5166c`, remote verified, 327 runtime
  byte matches, 151 tests35.816s; wheel2,464,577 bytes SHA256
  `929ef0963b7302f6dff6a822ec8d2245d61dbdcfc83928dcaeec817ba35c649c`.
  `.vance/archive-native-draft-20261129/report.json`. Next bounded
  same-session clarification follow-up and live gate.

## Protected receipt erasure and exact gratitude archive

- `42a87bda552170a8e31f2cf9b3bea627241f7e4a` pushed/remote matched.
  Exact archive wheel2,451,074 bytes SHA256
  `57d6dd7461101970caf1c8cb3a0f5270f3ebe66434ba3a2e5daea45d30e90b9d`,
  all324 runtime bytes,31 archived checks7.333s, exact wheel import.
  `.vance/archive-gratitude-20261129/report.json`.
- Explicit private operator-local protected Tasks receipt erasure, exact
  original owner terminal action + confirmation, no grant/provider access
  even after revoke/expiry. Encrypted content removed, durable replay fences
  and unresolved duplicate protection retained, original outcome/messages
  unchanged, one idempotent generic deletion audit. Current normal Activity
  shows historical-only exact tombstone note, no provider ID or check;
  missing/corrupt proof not described erased. Actual Chrome disposable
  verified original and explicit erase, zero provider HTTP after erase,
  strict11→0. 10 focused tests8.450s incl copied Windows DPAPI launcher.
  [Guide](docs/google-tasks-create-receipt-erasure.md). No real owner data
  deleted, no provider task deletion or complete conversation/backups wipe.
  $0. Next inert model-assisted draft.

## Exact recovery package and natural gratitude endings

- `d28bfbc560f1b10d48d0d4f56d925681789ba22a` pushed, remote exactly matched
  (includes recovery `c09a31d` and offline drop). Archive-only wheel
  2,451,047 bytes SHA256 `766e8bb194a560ff8bf60f8d26eac452942a02e6335a6432de9f77ad2540bb4f`,
  324 runtime byte matches, exact wheel import,88 archived tests45.168s
  (wall46.266s), build2.172s. `.vance/archive-tasks-recovery-20261129/report.json`.
  Actual onboarding regression26 views/six sizes/all12 mobile initial
  artwork+Continue visible at scroll0, 320px mic/keyboard/safe-area, exact
  no-write admission control hidden. `.vance/studio-onboarding-after-tasks-recovery-20261129/report.json`.
- Connected-capable normal Studio exact standalone "Thanks"/"Thank you"
  previously invoked model/follow-up question; shared closing control now
  matches offline/SMS behavior and suppresses work-progress speech. Actual
  disposable sessions both modes all3 presets x3 endings distinct exact
  response, no model/new action, raw history preserved, mixed request still
  model/unchanged pending local reminder. 26 focused tests11.728s, no new
  native audio/human hearing. $0.

## Offline topic-ending parity

Actual disposable normal offline owner tests found standalone corrected
"let's drop it" incorrectly invoked the model, including after listen-only.
Now uses existing exact normal voice control, leaves topic without cancelling
approved/pending local work, preserves raw owner turn, no model/provider.
Four new actual session tests +11 existing offline owner pass15/15,
mixed/quoted requests still model-driven. No real audio/human hearing.

## Explicit owner accepted-ID read-only recovery

- Existing uncertain create with durable accepted ID and current exact owner,
  grant, admission, original review/source, normal scope and fresh one-use
  detail nonce/session generation now supports **Check accepted task**.
  GET-only exact identity/list/task, after original approval expiry or
  issuing crash, no new task/POST/title search/reauthorization. Original
  cancellation/uncertainty audit preserved, exact central CAS and one
  generic `tasks-create-reconciled` audit; verified provider ID only Activity.
  Offer retired on close/hidden/new turn/scope/Stop, exact token consumed;
  no stale result/unknown-ID offer, no automatic retry.
- Actual Chrome final5 stages on actual disposable HTTP: accepted mismatch,
  new owner session with expired write review; no HTTP from detail; close
  retires old token, direct stale frame refused; explicit check exact5 GETs,
  cumulative7 GETs/1 POST/one original fixture task, protected Activity
  readback with no extra network. No-ID separate scenario remains uncertain.
  Mobile390px and desktop inspected, strict11→0. `.vance/studio-tasks-create-recovery-20261129-2/report.json`.
  Backend11/11, V8 recovery15 and creation21, source131/131 53.699s; actual
  existing Activity layout with synthetic frames passed strict11→0.
  [Contract](docs/google-tasks-create-contract.md). No live consent/actual
  external task or spend. Exact package pending.

## Exact current Tasks create package and negative voice timing study

- `1f628ec2ffcdc968f12bd71946f4e6ab5379bc6f` pushed and independently
  matched remote main. Archive-only wheel2,443,132 bytes SHA256
  `21134480df6b04902258e48816f287499aafcfda456a15dd02f99302e28a11de`;
  323 runtime byte matches, exact wheel import,119 focused archived
  tests49.379s (wall50.594s), build2.157s. Report
  `.vance/archive-tasks-create-20261129/report.json`. No live account effect.
- Actual archived native Pocket 24/24 clips contain exactly200ms trailing
  digital zeros. Eight held-out actual clips ×5 controlled replay schedules,
  120 production/candidate worklet V8 executions;40/40 integrity/first-signal/
  underrun and8/8 negative controls pass. Fast122.67ms and steady98.67ms
  median inter-range drain gain (predeclared100ms threshold missed), slow
  18.67ms, late terminal0. Rejected; no production change, no native new
  speech or physical hearing. Strict Chrome11→0. [Study](docs/pocket-zero-tail-replay-study.md).
  $0. Next explicit accepted-ID recovery and voice quality improvement.

## Reviewed Google Tasks create-only workflow (fixture verified)

- Independent broad-scope disclosure, dedicated OAuth client/key and exact
  selected lists; local create-only permission never in model/read or
  carrier/offline/Company routes. Explicit compact literal title/date-only
  form, genuine owner review, durable both-journal issuing before single
  POST, encrypted accepted provider ID, exact GET verification. Generic
  receipt + exact verified ID only in current protected Activity. Same
  unresolved literal blocked across rejoin; no automatic reissue.
- Actual authenticated Chrome final seven stages, no request before approval,
  exactly5 GETs/1 POST and one synthetic task, exact title/date,0 model/carrier;
  Activity exact ID from protected journal no extra HTTP, compact Edit preview,
  390px visible review, unsubmitted retirement/offline no replay. Corrected
  terminal state and Activity write projection after initial runs, preserved
  reports. `.vance/studio-tasks-create-20261129-4/report.json`.
- 145 integrated tests47.998s preceding final Activity projection;
  focused host/fence/adapter/setup, 30 real disposable Windows key wrapper
  checks, 21 V8 form/wire/receipt and related UI regression. [Contract](docs/google-tasks-create-contract.md),
  [operator setup](docs/google-tasks-create-setup.md). No actual new Google
  consent/task, no account count change/spend. Exact package pending.
- GET-only exact accepted-ID reconciliation implemented at adapter, next
  explicit authenticated Activity recovery UI/broker; unknown accepted ID
  remains non-replayable. Dedicated eligible Google OAuth app/client/key +
  owner consent required for live use, not the existing read grant.

## Exact sound and voice balance checkpoint package — 9eae47b

- `9eae47bca8a41c41772e69230cc3769e3ce24dbe` pushed and independently
  remote matched. Archive-only wheel 2,409,938 bytes, SHA-256
  `b8bd7463a9dcc601b975e39547d1c322a37db27a74c96d53ee2c5916fcae3c68`;
  316 runtime byte matches, exact wheel import, 78 focused tests in36.111s
  (wall37.156s), build2.375s. `.vance/archive-sound-balance-20261129/report.json`.
  No live provider or human listening test. $0.

## Actual optional Marius volume balancing and rejected speech normalization

- Actual24 pinned public Pocket clips: Marius median signed16 RMS437 vs
  George2704/Alba3723/Anna2952. Nine held-out samples verified complete-WAV
  constant linear gain +9.63dB median/+6.09dB min, exact lengths/header,
  no clipping or per-clip Vosk degradation, 18 other-stock bytes exact.
  Gain-only compute18.3ms median, browser V8 exact five reference WAVs
  including20s0–5ms; no streaming gain guarantee. [Study](docs/buffered-stock-gain-study.md).
- Actual normal owner Studio session-only optional Marius balance, default
  off, exact current voice, existing buffered route, no system changes or
  extra render. Actual pinned Pocket+Chromium all10 gates after correction:
  preview RMS700→2500 (148800 samples/helper5.5ms), primary797→2500
  (66240/1.5ms), stopped1525→2500 (66240/1.9ms); exact full played40
  chars, Stop heard0, off restores64320-sample native literal stream,
  other stock and Company retirement/no persisted gain. First actual run
  found control disabled after Stop; fixed terminal sync and reran, original
  preserved. No owner hearing or first-audio improvement claim.
  `.vance/studio-marius-balance-20261128-2/report.json`.
  Final actual visual rerun11/11 with desktop/390px control and tradeoff
  visible after Stop, strict12→0. `.vance/studio-marius-balance-20261128-3/report.json`.
- Isolated exact English time/initialism/decimal normalization candidate
  tested10 actual matched Alba pairs: critical11/16→12/16, residual19→13,
  but new critical 01:01 AM readback error; strict reject, no runtime change
  or invented speech quality. Five source tests and native/bank closure.
  [Record](docs/spoken-english-normalization-study.md).
- November29 local-only Hume readiness still both named product keys absent;
  no media access/free eligibility proof, no provider request or audio.

## Owner-reported audio recovery and honest setup

- Actual owner report of inaudible showcase voices traced to Windows Chrome
  app mixer mute, not silent recordings. Earlier interactive owner-requested
  unmute verified; new read-only `VANCE - Check sound` Start Menu helper
  reports default output and selected browser only (no device/PID/account,
  no settings changes). Actual Chrome/Edge JSON reads, two focused tests,
  no-account PlanOnly and exact installed shortcut verified not opened.
  [Record](docs/windows-audio-diagnostics.md).
- Real Audio setup now asks I heard it / No sound after browser completion;
  explicit RAM-only listener report, safe replay, concise mixer/output/tab
  recovery, separate stock preview and optional Continue/Skip. Actual muted
  Chrome five stages7.666s, no physical hearing/stock audio/settings change;
  initial320px art124px + Continue visible; full26 responsive views/all12
  mobile arrivals, strict owned browser12→0 and11→0; original artwork
  preserved. [Record](docs/studio-sound-check.md),
  `.vance/studio-sound-check-browser-20261129/report.json`.

## Exact public forecast checkpoint package

- `bc2aa35ef2b8a91d7afc70934ba2657b603fc187` archive-only wheel
  2,406,557 bytes SHA-256
  `d0220b2c6dc254889653f26845f22055e7fb573083da888dc7b066348f8a906e`;
  all315 runtime path bytes matched, exact wheel import,92 focused archived
  fixture tests48.382s (wall50.156s), public forecast, recent activity,
  reminder, local voice/offline and audit. No dependency retrieval or
  spend, no real NWS/provider/listener. `.vance/archive-nws-public-20261128/report.json`.

## Explicit credential-free public forecast

- Separate normal authenticated Studio public NWS forecast, not account or
  catalog connection. Explicit reviewed public coordinates and1–4 periods,
  preview locally, one-use confirm, asynchronous bounded point→grid fixed
  GETs, rate/freshness/retirement, transient facts ≤60s and generic audit
  only. Integrated89 tests31.674s (new16/16), isolated V8 16 cases, 12
  related groups. Actual authenticated Chrome five stages3.007s, initial/
  preview zero HTTP, exactly2 fixed disposable GETs after confirm, one
  generic audit and zero raw coordinates/metadata/messages/tasks/model/live
  provider/spend. Duplicate/Stop/hidden/private/normal rejoin/offline absence,
  actual desktop/390px screenshot inspected, strict11→0. Prior fixture-only
  Stop generation race preserved/corrected. [Record](docs/nws-public-forecast.md),
  `.vance/studio-nws-public-forecast-browser-20261128-retry/report.json`.
  Actual NWS API live response still unverified; no added account count.
  Current onboarding again26 stage views at six sizes, all public/activity/
  reminder panel assets loaded with unauthenticated controller hidden;
  unchanged all12 mobile first arrivals and keyboard/safe-area controls.
  `.vance/studio-onboarding-nws-20261128/report.json`.

## Full exact archive regression after conversation activity

- `b3b5483a7aef00bb7872ec6e8d7c6f91bafe0404` archive-only wheel
  2,387,597 bytes SHA-256
  `69be7576184cdccabb7062dbb396fe1779af6bdd7d6e22478a1f6f53ad9ad0fa`;
  all311 runtime path bytes exact, wheel-first import and37 archived fixture
  modules337/337 tests167.834s (fixture wall169.563s), no dependency fetch,
  source-tree runtime imports or spending. Includes latest source reminder,
  science, conversation activity and prior provider/work/voice/offline, no
  live provider or native listening inference. `.vance/archive-conversation-activity-20261128/report.json`.

## Recent conversation activity metadata

- Explicit current-owner normal Privacy/Company & memory inspection: channel,
  UTC time and exact settled local presentation/transport outcome only; bounded
  partial seven-day view, no transcript, provider content, work or IDs. Exact
  positive Bandwidth/Telegram/iMessage/RCS provenance, current Studio only;
  offline session isolation and no historical phone/unknown route claim.
  Seven source fixtures including actual signed/HTTP carrier-shaped callbacks,
  V8 ten cases, actual Chromium final visual four stages3.940s covering
  Telegram accepted unknown vs exact owner reply evidence and current Studio,
  no auto-request/raw content, private stale response, offline rejoin, peer.
  Zero inspection model/provider/broker calls/$0; desktop/mobile actual
  panel inspected, strict Chrome11→0. Earlier stale fixture wait predicate
  corrected without runtime change. Related 11 extracted V8 groups passed
  after binding existing reminder visibility assertion to both clear/sync
  pairs and correcting V8 evaluator import extraction. [Record](docs/studio-conversation-activity.md),
  `.vance/studio-conversation-activity-browser-20261128-visual/report.json`.

## Actual stock voice cue-pacing comparison

- Seven matched pinned Pocket George/Alba synthetic pairs (14 alternatives),
  identical within-pair PCM and fixed600ms gap. Four actual browser reply
  rate0.9/1 pairs, three unchanged controls, balanced A/B, no live analysis
  or human ratings. Actual owned Chrome five gates first pass, real playback
  rate/source/ended qualification, Stop no late reply, no external calls/
  fake ratings/mobile, strict12→0. Two source fixtures + Ruff. Native child/
  bank ports closed. Local Start Menu **VANCE - Compare speech pacing**
  exact target/hash verified not launched. [Record](docs/pocket-cue-listening.md),
  `.vance/pocket-cue-listening-20261128/report.json`,
  `.vance/pocket-cue-listening-browser-20261128/report.json`. No runtime
  changes, live Hume, human quality or first-speech latency improvement.

## Exact package for reminder and science checkpoint

- Archived runtime `6fe984cf8f55f7d31acfd4638df444b1b1ea72f2` built from
  exact Git revision without dependency retrieval; all309 runtime path bytes
  matched, wheel2,381,138 bytes SHA-256
  `361412f143ce47c828211e478b9442acf9e09cfe8d5d10478232111cbf1fcd3b`.
  Verified exact wheel import and87 targeted archived fixture tests35.717s
  (reminder, owner, voice, references and archive audit). No source-tree
  runtime imports and no spend. `.vance/archive-reminder-science-20261128/report.json`.
  The exact archive's general onboarding also passed26 stage views at six
  sizes, all12 mobile arrivals show art/Continue, zero horizontal overflow,
  keyboard/safe-area controls; actual strict Chrome11→0. No changed art or
  listening claim. `.vance/studio-onboarding-reminder-archive-20261128/report.json`.

## Exact local reminder entry and review

- Actual Studio New reminder date/time/literal-text form, server read-only
  IANA wall-time preview with exact UTC/offset, explicit first/second DST
  fold, nonexistent and out-of-window refusal. Request exact review submits
  visible authenticated owner turn and existing exact approval, no schedule
  until verified local execution. Unsent composer preserved; form retired
  on stale generation/context. Integrated73 Python tests30.346s, nine V8
  form/wire cases; actual owned Chromium final six stages4.704s including
  fold, no model, original quiet hold/rejoin/due/ack, private late frame,
  and second approved offline local reminder. Two fixture local schedules,
  zero external/provider/model/spend; mobile no overflow. Initial fixture
  startup/migration, session lifetime, clock alignment and quiet-state
  expectation failures preserved; no authority/expiry weakening.
  [Record](docs/local-reminder-entry.md),
  `.vance/studio-reminder-entry-browser-20261128-quiet-policy/report.json`.

## Versioned offline science library

- Seven explicit saved educational topics, 14 source-backed paraphrased facts
  from six reviewed NASA/USGS pages, exact version/date/URL attribution and
  separate source-per-version validation; no ordinary question interception.
  Local host11/11 tests1.273s, V8 contract, actual owned Chromium14 receipt
  rows43–90ms, zero work/provider side effects. Source panel tested on covered,
  unknown, stale, scope, Company, hidden, Stop, priority mute and End; exact
  two model-route controls and strict Chrome19→0. Expanded desktop inspected.
  [Record](docs/offline-science-reference.md),
  `.vance/studio-science-reference-20261128/report.json`. Not native model
  quality improvement, live retrieval or mission/data authority.
  Existing geography browser contract rerun against the same runtime
  successfully (`.vance/studio-geography-reference-current-20261128/report.json`).

## Rejected concise spoken prompt and current responsive onboarding gate

- Matched pinned native Qwen3-4B Vulkan6/4096, seven standalone ordinary
  provider-free offline voice target pairs plus unchanged explicit detail,
  correction, uncertainty, and actual host work-denial controls. Candidate
  changes only a scoped concise-delivery addendum, no answer templates or
  authority. Native paired median gain1.737s/21.17%, wall medians9.364→7.896s,
  p95 18.848→9.816s; generation median8.515→5.711s, output57→39 tokens,
  aggregate455→269. But both arms omit required sky wavelength mechanism,
  independently confirmed raw scientific quality (not just keyword); other
  six targets/three controls and host denial pass, candidate neutron-star
  grammar rough. Strict quality gate fails: rejected, no tuning or runtime
  promotion despite speed. Four source tests0.189s and Ruff, native child/
  port closed, exact source integrity. [Record](docs/concise-spoken-answer-study.md),
  `.vance/concise-spoken-answer-20261128/report.json`. No audio/user/spend.
- Current responsive onboarding actual strict owned Chromium26 stage views
  at six desktop/mobile sizes, all12 first mobile arrivals show whole art
  and Continue, scrollY0, 320×568 visible 44px mic/keyboard/exit targets,
  safe-area/reduced-motion/revisit workspace current. Both newly shipped
  static panel scripts served and loaded in the fixture (fixture mapping
  corrected, production art/transition unchanged). Actual desktop welcome
  transparent CAD+hand, rhythm metronome and shortest mobile audio imagery
  visually checked; job total20 active11→0/root0. No physical mic or native
  model/provider/spend. `.vance/studio-onboarding-current-20261128/report.json`,
  [record](docs/studio-onboarding-responsive.md).

## Actual full native waiting-audio path and current cross-channel regression

- Full native normal provider-free offline Studio with installed Vulkan6/4096
  Qwen3-4B, actual Vosk and selected Alba Pocket in authenticated muted owned
  Chromium, two public synthetic questions. First real answer correctly
  explains sky light scattering, exact unchanged reviewed ASR for both; one
  idle fixed selected clip, actual model-held markers→offer2953/2015ms,
  turn→status analyser3068/2056ms, offer→signal24.6/16.8ms. First actual
  model10.672s, primary first nonzero from input origin11.437s, exact visible/
  durable played222 chars and two native ranges146,880+123,840/zero reported
  underrun. Second actual Stop while status signal: click→pause0.4ms,
  model retired2.859s, heard0/no late reply. All14 native integration gates
  first run; two actual empty-action model requests, one completed, no status
  transcript/task/provider/extra model; strict native/recognizer/all four
  ports and Chrome job9→0 closed, source hashes unchanged. n=1 combined
  selected voice; no human/acoustic, simultaneous listening, subsecond
  primary or carrier claim. [Record](docs/studio-spoken-wait-study.md),
  `.vance/studio-native-spoken-wait-20261128/report.json`.
- Additional same exact 139dfd9 wheel cross-channel/regression ten legacy
  modules,646 tests601.184s: 645 passed, one error in the corrected Calendar
  SMS fixture's old `json.loads` concatenation. Current production verified
  printable receipts intentionally preserve literal ASCII quotations instead
  of escaped review envelopes. Fixture had already checked one Friday write,
  exact event/attendees and old cancellation; updated only fixture to join
  literal body, assert exact title quotes and each trial-part bound. Same
  archived runtime targeted corrected scenario +15 SMS part tests now16/16
  pass3.376s; two independent corrected scenario repetitions1.835/1.816s.
  No runtime change, original broad fail preserved, not misreported as a
  full rerun. No real carrier/provider effect or spend.
  `.vance/package-audit-local-pilot-20261128/cross-channel-fixtures.log`,
  [record](docs/exact-archive-wheel-audit.md).
- Same exact wheel separate six profile/thread/reasoning/expression-order/
  expression/Hume-readiness fixture modules114/114 passed7.285s (process
  7.969s). No real Hume key, media access, provider or audio claim.
  `.vance/package-audit-local-pilot-20261128/style-expression-fixtures.log`.

## Current exact local product package and installed standard readiness

- Independent verified `139dfd9b7df36fe5091cd12e361cc34a8594cf26` exact
  archive broad audit: selected existing local build exits0, wheel2,369,053B
  SHA-256 `d8280a60a07d1732760fb34474eed366ea07d35ef7908d5763f4a731c345b57c`,
  bidirectional expected runtime coverage and all306 bytes matched, direct
  wheel import, **309 fixture tests pass**187.463s (process189.047s).
  `.vance/package-audit-local-pilot-20261128/report.json`. Archived V8 exact
  33 Studio/voice/reference/game suites, plus current word-boundary and
  stream/worklet for35 groups; Copy28/Repeat3/mic15/locale8 included.
  Three older source fixtures needed dependency/adjacency repairs after game
  and wait (first archival attempts preserved as findings); corrected fixtures
  pass unchanged earlier archive and current exact archive. Rejected
  post-drain candidate is explicitly skipped, not counted. No live provider,
  native model, physical audio or spending in the package check.
- Actual installed standard Offline recipe rechecked current committed
  runtime (no competing native/browser): private URL41.485s, authenticated
  ready46ms, recognition ready477.282ms, all four stock voices and verified
  native 24k29,760-frame readiness clip in485ms; local review/reminders and
  streaming available. Exact supervisor cold-owned40.719s, provider workers0/
  external execution false, three listener roles closed, all owned children
  reaped, no forced job termination, root exit0 and transient launch files
  removed. No actual owner utterance/browser/microphone or action. Private
  `.vance/owner-standard-headless-current-20261128/readiness-redacted.json`,
  [record](docs/studio-shutdown-verification.md).

## Reviewed local follow-up draft manual copy

- Existing eligible qualified never-linked Studio-format owner lead in active
  exact workflow and canonical allowlisted recipient now offers **Prepare
  follow-up draft**. Exact owner literal subject/body → current recipient/
  payload review → explicit one-use local release/copy. No Google consent
  or credential/capability required; no broker `_propose` (which can queue
  action and SMS), task, provider, model, approval or persisted draft. Exact
  row/config/scope/generation/epoch and linked-history gates; context/turn/
  mute/hidden/end purge, deny clipboard offers selectable literal manual
  fallback, no retry/stale async success, independent OS clipboard retention
  explicitly disclosed.
- 51 combined source tests before final eligibility projection and six focused
  after, twelve exact V8 UI/wire cases and old lead panels, independent source
  review. Actual disposable Chromium first run6.032s all five stages,
  exact controlled local copy without Google, duplicate rejected, denied
  manual fallback, config drift/private/end, rejoin and competing CLI link
  retirement with history intact. Zero draft durable rows/task/model/provider/
  spend; actual OS clipboard untouched; mobile390 and visual check, owned
  job total20 active11→0 root exit0. Private report
  `.vance/studio-lead-followup-browser-20261128/report.json`,
  [Evidence](docs/studio-lead-queue.md). Real manual owner copy only on use.

## Reusable exact-commit wheel audit (actual smoke)

- New operations helper archives exact committed revision into fresh local
  directory; validates archive paths, no symlink, no-index existing build,
  bidirectional runtime coverage and exact bytes; fixture interpreter imports
  archived wheel, never changing checkout, known provider credential env
  names dropped. Three source negative/parity/env cases, Ruff/mypy pass.
- Actual game revision `362c3ff859ab7933674b8edd1c87214f53dcdb7a` smoke:
  2,361,128B SHA-256 `b2cfc4474cf57cbc11471381788ca4211d1dc5a263487ddd8c564c879daad5b4`,
  all304 runtime exact, 31 archived game/listener/MCP fixture tests1.152s,
  build1.922s, process1.813s, total6.63s. No native/Chrome/user/provider/spend;
  broader package verification separately. [Command](docs/exact-archive-wheel-audit.md).

## Playable temporary offline Company word chain

- Normal credential-free offline owner personal/habitat Company now has
  actual optional Word chain panel; explicit Short game directs there. Small
  deterministic letter/reuse rules and profile wording, eight rounds maximum,
  no dictionary proof. Exact current host scope/generation and independent
  per-panel nonce/game generation, one-use literal display ACK; game words
  stay in RAM only, no normal thread, storage, model, speech or action. Clear
  on ordinary turn/mic/Stop/context/hidden/collapse/mute/end and rejoin;
  explicit Stop waits for real next host generation, not a timed guess.
- 31 focused Python and nine V8 contract groups pass. Actual final
  authenticated disposable Chromium seven stages, two valid moves, invalid
  retry, same scope, stale panel, hidden/collapse/Stop, drycrew/mute/resume/End,
  new offline join, exact connected existing starter and separate crew
  negative. No game SQL/model/provider/spend; peers preserved. 390px fit,
  corrected actual separator text and desktop/mobile visual checks; job
  total20 active11→0 root exit0. Initial fixture startup bugs and Stop
  acknowledgement race fixed, prior evidence preserved.
  `.vance/studio-company-word-game-20261128-6/report.json`,
  [Record](docs/company-word-chain.md). Not human or operational acceptance.
- Installed owner Start Menu **VANCE - Compare expressive voices** points
  exactly at the verified offline A–D listening artifact; shortcut target
  exists, no arguments, not launched unattended. No settings changed.

## Actual waiting-phrase native stock screen and installed Google reconnect

- Same fixed status phrase rendered through pinned actual Pocket selected
  stock bank: George/Alba/Anna/Marius all4 valid 24kHz mono signed16 clip
  and transport/sample/hash parity, first PCM125/168/174/179ms, complete
  WAV686/706/759/651ms, duration2.04/2.04/2.20/1.96s. After strict owned
  native/asset/port closure, local Vosk matched all six words4/4. RAM-only
  PCM, no human/acoustic/full browser native/model/phone claim, no default
  change. `.vance/spoken-wait-stock-20261128-2/report.json`,
  [Record](docs/studio-spoken-wait-study.md). $0.
- Read-only inspection found existing Start Menu **Reconnect Google and
  open VANCE**, PowerShell owner launcher explicit `-ReconnectGoogle`, not
  Offline. No launch/refresh/consent/HTTP. Owner same-account consent remains
  prerequisite, followed by fresh actual read and independent approved work.
  [Guide](docs/owner-current-quickstart.md).

## Optional spoken waiting acknowledgment (experimental, off by default)

- Voice panel explicit session-only enable prepares one fixed truthful local
  status clip while idle with selected English stock voice. Only exact
  recognized/unchanged-reviewed normal provider-free offline ordinary
  empty-action model call actually running ≥2s; no typed/edited/Company/
  crew/work/quiet/live mic/watch/hidden/mute status audio. Exact current
  request/generation/scope/voice; no second model, work authority, conversation
  message or played/display ACK. Stop/primary arrival retires the status;
  visual progress unchanged. No simultaneous listening/echo claim.
- Six focused plus11 legacy offline source tests, V8 current exact helper.
  Actual authenticated muted Chrome all12 gates with eight real held/quick
  fixture model invocations, two synthetic tone plays, one idle fixed
  renderer call. Offer→nonzero analyser16.4ms, Stop→pause invocation0.4ms,
  not acoustic/heard or inference speed. Initial preference fixture startup
  failure and nonboolean CDP capture predicate preserved; corrected fixture
  completed without weakening runtime. Strict owned12→0/root exit0.
  `.vance/studio-spoken-wait-20261128-3/report.json`,
  [Record](docs/studio-spoken-wait-study.md). Native voice/local mic and live
  phone still unverified for this experiment.

## Actual stock voice blind listening comparison (owner-ready local artifact)

- Standalone offline A–D listener includes all 24 exact previously generated
  public local Pocket WAVs (three matched phrases, two takes, four voices),
  verified pinned report and PCM, separate voice key, no capture, network,
  model, storage or preference writes. Optional ratings/download only;
  actual human hearing not claimed. Current local artifact
  `.vance/owner-voice-listening-20261128-2/listener/index.html`, 4,756,994B,
  SHA-256 `a57fb6e9817c4375295084d9dd4bd3f0ffba4abff7674807ab329826478699e4`.
- Three source builder tests, Ruff/mypy pass. Actual owned muted Chromium
  first run5.58s all five stages (one native WAV ended, another interrupted,
  Stop, exact take/scenario change, optional fixture download with human
  self-report false, zero HTTP resources, responsive mobile390, separate key).
  Actual desktop/mobile screenshots inspected; job total21 active12→0/root
  exit0. Zero human ratings or spend. [Record](docs/local-stock-voices.md).

## Curated MCP read boundary feasibility (lab only)

- Official 2025-11-25 lifecycle/transport/tools/authorization and GitHub
  read-only configuration reviewed; read-only tool labels do not bind actual
  credential scope. Independent operations-only loopback lab, four fixed
  POSTs, exact manifest/version/capabilities and current guard before/after /
  each response read, typed JSON-RPC ID, fixed result schema and canonical
  mirror, no arbitrary path/credentials/commands/discovery, SSE/retry/redirect/
  pagination. Eight actual synthetic HTTP test groups1.005s, all listeners
  closed; Ruff/mypy pass. Zero live provider, model, consent, spend or new
  catalog entry. [Evidence](docs/curated-mcp-feasibility.md).

## Exact local lead correction/removal

- Normal authenticated Activity offers **Manage local lead** only for exact
  owner-entered Studio-format records with original intake audit and no
  historical linked action, surviving broker task or proposal audit. Exact
  literal current/replacement fields and distinct removal review; one-use
  confirmation, session/current scope/generation/epoch, exact row/config
  fingerprint and revision checked in `BEGIN IMMEDIATE`. Existing disabled/
  expired workflow stays disabled; correction recalculates saved qualification.
  Removal adds non-content ID tombstone and refuses exact intake replay;
  stale CLI proposal/sync must match current row digest. No outbound work,
  retraction, model, provider or backup/forensic deletion claim.
- 58 combined source tests in10.35s, new lifecycle/intake/queue V8. Actual
  authenticated disposable Chromium first run5.427s all five stages; exact
  literal before/after and separate removal review, one synthetic correction,
  duplicate/config drift/private/end fences, one removal while workflow disabled,
  linked cancelled history/legacy unchanged, replay denied, no new action or
  spend; 390px no overflow, desktop/mobile actual visual verification, job
  total20 active11→0/root exit0. Private report
  `.vance/studio-lead-lifecycle-browser-20261128/report.json`.
  [Evidence](docs/studio-lead-queue.md).

## Exact Forms, lead intake and offline reference package

- Verified remote implementation `60a7445091f573ce138a4b1f3f55b47fea5e3a25`.
  Exact `git archive` source produced a 2,335,036-byte wheel, SHA-256
  `3469e6759a09056d9edab1a5b0dca087da4c464e8cdba1ece93880ac71b82a79`.
  All 299 packaged runtime paths byte-matched the archive; direct import
  from the wheel and 245 artifact tests passed in 170.219s. Twenty-four
  Studio UI contract suites, source-reference projection and Copy28,
  Repeat3, locale8 and microphone15 passed in V8 against archived sources.
  The old pending-reply source assertion expected adjacency before an added
  offline-reference clear; the corrected boundary checks both retirements,
  then passes the same archived JS. V8 read needed LF normalization and a
  structuredClone shim; no production changes from those harness issues.
  `.vance/package-forms-lead-reference-20261128`. No live provider or spend.
- Rejected independent [GTCRN quality-veto study](docs/local-vocal-cue-options.md).
  Exact pinned 535,638-byte graph on cached CPU runtime; four alignment
  calibrations at zero samples, unchanged 30/30 raw baseline. Development
  candidate retained 3/6 appropriate adaptations and falsely adjusted 2/24;
  held-out retained 6/6 but falsely adjusted 4/20 (all four mixed-source cases).
  Largest per-case CPU hop p95 2.98/2.70ms; quality failed, no attachment or
  production behavior change. No real recordings or Hume access claimed.

## Google Forms exact temporary publication metadata

- Twenty-third implemented family (fixture only), independent exact Google
  subject/openid-email/forms.body.readonly and admitted form ID. Four fixed
  GETs, two exact form checks bracket verified identity; field mask title/
  document title and explicitly returned publication/acceptance only.
  Blank vs omitted and bool/null independent, no ownership/share authority,
  questions, responses, answers, Drive links or writes. Synthetic independent
  Desktop profile and three checks, hard-disabled live setup; 12 isolated
  provider/grant,11 setup,89 existing/new Google peer source and copied
  Windows regression50.679s, no real app/consent/managed policy.46 root
  combined29.025s,6 host/key7.714s.
- Strict transient-only and generic audit, masked exact 20-target chooser;
  31 exact owner operations/16 chooser families;23 surfaces/seven setup
  dependencies. Actual authenticated Chrome6 stages12 fixed synthetic GETs
  (6 identity,6 Forms), known/legacy unknown/reopened flags, literal render,
  no provider literal SQL/model/spend, private/end/rejoin/revoke peer intact,
  mobile390 and strict owned closure. [Record](docs/google-forms-portable-read.md),
  `.vance/studio-forms-transient-20261128/report.json`.
- Refreshed previously changed lead queue actual Chromium 5 stages2.359s,
  existing masked journal/workflow Add button, stale revision/privacy/late
  frame/normal rejoin/offline/end, existing task unchanged, zero provider,
  model or spend. `.vance/studio-lead-queue-current-20261128/report.json`.

## Sourced direct offline facts: default normal owner Studio

- Distinct deterministic exact local reference projection using the six-region
  versioned official fact pack (generic relation grammar, not canned ordinary
  answers). Current exact normal owner offline lookup/correction only, zero
  model or execution, source publishers and pack review date; missing/stale
  explicit inability, no fabricated facts. Company/crew/connected/compound/
  work/reminder/other ordinary paths unchanged. Exact closed public receipt
  and current-reply source details, text-safe verified URL allowlist, no
  automatic network; turn/Stop/mute/private/hidden/end clear.
- 29 focused source regressions and deterministic exact source panel V8.
  Actual candidate combined Chrome pass, then actual normal offline default
  browser (generic location grammar improved) all13 direct reads model_ms0,
  45.6–67.7ms to rendered text/median57.8ms, six regions, exact fields and
  URLs/review date, missing/stale no facts, privacy and current scope, two
  explicitly injected ordinary/Company control calls only, zero provider/
  task/schedule/effect/spend. Strict Chrome17→0. Initial fixture startup
  wait failure before any turn preserved. Final
  `.vance/offline-reference-default-browser-20261128/report.json`.
  No acoustic/human/perceived latency claim. Historical rejected native
  experiments remain negative; fixture-only suppression reproduces old
  model lane, no production bypass. [Record](docs/offline-public-reference-projection.md).

## Exact local owner-entered lead intake in Activity

- Normal authenticated owner-local Activity Lead workflows can now prepare
  a new owner lead for an existing enabled, unexpired exact workflow/revision.
  Explicit normalized name/email/need review and one-use120s confirmation;
  same current account epoch, scope/generation/session, config digest and
  exact write transaction. Core existing normalization/qualification/journal
  reused, no existing event overwrite or sync, task, draft, model, provider,
  recipient binding or external send. Clear raw preview on retire/private/
  mute/end; stale/duplicate/config changed refuse. Existing CLI intake behavior
  retained; result is generic saved qualification and masked record ID.
- 51 source/core/legacy/queue cases pass before WS glue and focused postcommit
  exact readback5 pass; deterministic actual production JS review/wire gates.
  Actual authenticated Chromium five stages3.900s, cancel no write, one
  exact durable synthetic row, duplicate refusal, masked refresh, config drift/
  disabled workflow blocked, private/end clear. Zero external/provider/model/
  task/spend, mobile390 and strict owned job closure. Evidence
  `.vance/studio-lead-intake-browser-20261128/report.json`.
  Owner-entered correction/deletion remains separate lifecycle work; no real
  lead or contact created or sent.

## Exact packaged GitLab and readiness directory

- Exact remote archive `4091d15640d00d95dc1adac24f5c7bc9900549a7`, offline
  wheel2,304,246 bytes SHA256
  `913404d50e4f01474cb935841b8dfb0a7bf6e24665fed04516f063993f831136`.
  291 runtime byte-identical paths/direct wheel import, 210 exact package
  tests180.879s incl registry, latest protected launcher, original claim
  corpus, transient host and narrow correction/rejected offline boundaries.
  All22 archived Studio V8 suites, Copy28/Repeat3/locale8/mic15 pass.
  Readiness V8 harness initially supplied wrong argument order in adapter;
  corrected runner, same archived production and test source passed.
  `.vance/package-gitlab-readiness-20261128`. No real provider/spend.

## Offline public reference model-grounding experiment — rejected

- Six neutral-region versioned authoritative capital/local fact records,
  UN and public government source metadata, exact reviewed date, bounded
  retrieval and age, no copied passages or answer templates. Private default
  off candidate supplied one selected inert reference to exact normal
  offline ordinary null-action request; original owner/history/schema intact.
- Actual pinned Vulkan6/4096 26 interleaved AB/BA model calls across13
  matched cases, exact reference-only request parity and source hashes.
  Candidate covered0/6 provenance gates (no source attribution), misses0/2
  ignored staleness/unavailable, controls4/5 (same unsupported raw work
  promise safely withheld in both arms). Australia supported Griffin detail
  improved, Japan still abandoned referent, Kenya unsourced extra, strict
  manual audit fails. No promotion, no further prompt sweep. Source tests19.
  Native child reaped/port absent twice, no task/action/provider/spend.
  `.vance/offline-geography-matched-20261128/report.json` and
  [Study](docs/offline-geography-reference-study.md).
- Next distinct scoped deterministic verified reference projection for exact
  simple offline lookups: structured local data, not canned ordinary chat;
  generic sourced wording and freshness, no model-invented detail. Other
  conversation remains generative. No default change from rejected study.

## GitLab exact temporary member project and ordinary issues

- Twenty-second implemented family (fixture only), independently disclosed
  broad provider `read_api` narrowed by exact case-sensitive full project
  path and protected GID, current positive Reporter+ membership and active
  human; token info exact member/app/scope/finite ≤2h before/after. Four/five
  fixed HTTP reads (GraphQL query POST only, never mutations), bounded first
  page ordinary nonconfidential issue metadata, no bodies/comments/links/
  code/repository/clone/cursor. Separate synthetic public PKCE and exact
  three reviewed steps, token-info proof despite omitted response scope,
  synthetic refresh discarded, hard-disabled live setup; actual separate
  registration/consent/EULA/privacy and schema unverified.14 provider/grant
  +13 setup tests; 38 combined host/config/launcher/directory16.655s pass.
- Shared transient-only audit and exact separate closed literal projection;
  30 exact owner operations/15 chooser families and22 surfaces, six live
  setup dependencies. Actual Chrome6 stages14 checked synthetic reads
  (6 GET token info,8 GraphQL read POST) after explicit review, zero model/
  spend, no provider literal in SQL/browser persistence/history/Activity,
  private end/rejoin, revoke removes active view and Tasks peer intact;
  desktop/mobile inspected, strict Chrome11→0. First run accepted.
  `.vance/studio-gitlab-transient-browser-20261128/report.json`.
  [Provider record](docs/gitlab-portable-read.md). Not real account access.

## Exact packaged Trello, pending controls and rejected offline study

- Exact archive `3e0e862b1a2856b03fe88d4b9764fda11d0e209e`, offline wheel
  2,282,195 bytes SHA256
  `dcd0c11a8342cc168c8426cb48375952b89bc620283f25d259f3c8436fc69f23`.
  All287 runtime paths byte-identical and direct wheel import. 208 exact
  package tests178.531s pass, including transient providers, registry,
  normal launcher, original evidence corpus, offline default-off and actual
  probe harness. All20 archived Studio V8 suites and exact Copy28/Repeat3/
  mic15/locale8 groups pass, including corrected visibility assertion.
  `.vance/package-trello-pending-offline-study-20261128`. No actual provider,
  handset or spend; offline research remains default-off.

## Honest separate connection setup readiness in owner Studio

- Directory saved authorization and live reachability remain separate;
  closed host setup_dependency for three hard-gated transient providers,
  Discord signed relay and Slack private HTTPS redirect. Five distinct
  unavailable setup surfaces, even when a disposable saved grant exists.
  No raw provider reason, no live-ready inference. Not configured versus
  disconnected/verification unavailable preserved. Needs setup excludes
  blocked surfaces, Unavailable/search and inert Requirements guide explain
  dependencies; displayed count is connection surfaces, not live accounts.
- Five server projection tests pass, production JS readiness and adjacent
  V8 guards pass. Actual authenticated Chromium final five stages4.80s,
  21 surfaces and five dependencies, synthetic saved Trello plus independent
  block, mobile no overflow, exact privacy clears search/guides, offline
  rejoin no data, unchanged protected grants, model/provider/spend0, strict
  Chrome11→0. Earlier two separate fixture failures preserved: expected
  unconfigured instead of actual disconnected, then intermediate privacy
  state race; fixed test predicates only, no runtime weakening. Final
  `.vance/studio-connection-readiness-browser-20261128-final/report.json`.
  Legacy directory browser test updated to derive exact current registry/
  auth/dependencies rather than obsolete seven-card count; actual refreshed
  run6.770s passes current21/five saved, both guides, canceled removal,
  normal/private/offline and mobile. Two owned Chrome jobs11→0, no effects.
  `.vance/studio-connection-directory-current-20261128/report.json`.
  [Directory record](docs/studio-connection-directory.md).

## Nov 28 actual read-only carrier case recheck

- Exact existing signed-in Gmail support thread now fifth message, automated
  Nov27 16:37 local final check-in: Waiting on you, warns close in 24h and
  same-case reply can reopen. No technical fix or eligibility/403 resolution.
  Official Build trial guide continues verified owner-only free trial;
  no new send or upgrade. Prior uncertain/403 and private draft preserved.
  Read new email; closed only temporary tab, restored prior. No reply/ticket,
  SMS/config/billing/consent/spend. Private sanitized record
  `.vance/bandwidth-support-gmail-ui-20261128.json`.
  [Carrier record](docs/bandwidth-provider.md#november-28-read-only-recheck-of-the-same-case).

## Actual offline speech correction candidate — strict factual gate rejected

- Exact sanitized installed Offline shortcut Vulkan6/4096 and provider-free
  ordinary null-action schema. Default-off candidate derived only definite
  latest corrected subject; actual shared synthetic Canada→Australia and
  interrupted France followup, all21 automated product/isolation/no-effect
  gates pass, ASR19/19 and5/5, Canberra and Paris, exact raw owner journal
  and prior history. Four actual model plans action:null, work compound
  unsupported promise withheld by existing host, Company unchanged raw
  correction and private marker isolated; no task/schedule/action/provider.
- Strict manual factual requirement failed: inaccurate Canberra city
  detail about two "districts"; official ACT district map contradicts this.
  Paris Eiffel Tower detail correct. Reject promotion, offline selector
  research-only default off. Actual first rendered12.713/11.675s,
  onset→confirm716.5ms then renderer0.4ms, final212/212 exact playback.
  Source hashes all18 unchanged, owned native children/three ports/worker/
  Chrome45→0 closed. No human heard result/owner credentials/spend.
  [Study](docs/offline-speech-correction-study.md), private report
  `.vance/shared-offline-repair-20261128/report.json`. Next distinct research:
  bounded versioned offline authoritative facts with provenance, no answer
  templates or authority.

## Trello exact temporary board/card metadata

- Twenty-first implemented family (fixture only), current official non-
  Power-Up confidential OAuth `read:member:trello/read:board:trello`, finite
  ≤1h grant, exact current member and non-enterprise workspace/board, separate
  exact regular card/list pin, four or six fixed GETs. Explicit null card role/
  mirror source required; no arbitrary query token, content/comments/links/
  members/attachments/writes/collection enumeration. Real projection schema,
  app/admin/JDA, privacy and conflicting documented token endpoint unverified.
  Fixture-only independent PKCE (reserved `.invalid`/loopback), three exact
  reviews, synthetic Store only and hard-disabled live entry. 24 isolated
  cases, no real authorization; 42 combined source32.006s, three host4.851s,
  protected independent normal launcher key regressions passed.
- Shared transient-only review and separate closed literal display, generic
  audit only. Twenty board/twenty card masked chooser, no auto-dispatch;
  28 exact owner reads/14 chooser families. Actual authenticated Chromium six
  stages16 synthetic GETs after explicit card/board/card reviews, model0/
  spend0/no provider literal in SQL, desktop/mobile, no false completion from
  due flag, private end/rejoin, revoke removes prior view and peer intact,
  strict owned browser closure. `.vance/trello-transient-browser-20261128/report.json`.
  [Provider record](docs/trello-portable-read.md). Not live connectivity.

## Clear, calm pending reply controls in the shared workspace

- While waiting for the actual host reply, a compact static band below
  chat shows exact waiting/accepted/host progress/status state, no fake
  typing, countdown, assistant utterance, audio, tool or new authority.
  Stop reply uses existing interruption/cancel path, not external action
  cancellation; Correct message restores exact current typed text only into
  empty composer, preserves drafts and focuses (no auto-send); scoped Escape
  ignores IME/repeat. Request/scope/generation fences, RAM retired-request
  ID prevents hidden/privacy delayed ACK rearm; fresh voice request allowed.
- Actual authenticated Chrome first5.15s and final4.42s each five stages,
  four deliberately held synthetic model replies, only current fourth
  emerges, no cancelled response in chat/SQL, no pseudo message, zero
  action/provider/spend. Desktop/390px mobile visually checked, controls
  fit, strict final Chrome19→0. Source pending/Copy28/Repeat3/mic15 pass.
  Copy static visibility assertion now examines bounded real hidden handler
  instead of exact old closing brace. [Record](docs/studio-pending-reply.md),
  `.vance/studio-pending-reply-browser-20261128-retired-fence/report.json`.
  Improves usability during actual wait, not inference speed.

## Actual installed normal Studio Vulkan speech correction

- Exact installed owner Start Menu normal recipe verified as Vulkan6/context4096,
  seven sanitized launch-selection checks. Disposable owner and actual default
  reasoner constructor, pinned native runtime, Vosk/Pocket/Chromium. All15
  predeclared gates passed; source hashes unchanged, exact ASR18/18 and5/5,
  Madrid + Prado then Berlin + Reichstag, raw stored utterance/next history,
  actual active interrupt and full218/218 corrected playback drain. No
  external action/task/schedule/fallback/late ACK or real owner data.
  Historical CPU6/8192 signal15.021/17.581s versus installed Vulkan9.696/
  11.754s (observed −35.4%/−33.1%, recipe comparison not causal GPU test).
  Actual model8.953/10.875s: prefill2.703/3.105, generation6.213/7.745s,
  37/51 tokens ~5.95/6.58 tok/s. Model generation dominates ~70%; still
  multi-second, no heard/comfort or generalized performance claim. Followup
  awkwardly grouped Berlin Wall Memorial and Reichstag as museums; retain
  factual fluency limitation rather than count perfect answer. Source onset→
  confirmation630.6ms, confirm→disconnect1.0ms. Exact child/3 ports/worker/
  Chrome45→0 closed. `.vance/shared-spoken-owner-vulkan-20261128/report.json`.
  [Study](docs/same-turn-repair-study.md). No device/default config change.

## Exact packaged OneNote and narrow speech correction

- Remote archive `10583533831053805ce12a0e1f3c725fa97c3d97` offline wheel
  2,261,774 bytes SHA256
  `566aff1e2255d14f70e3a5d9eb89a9f3e2596e85ce92eb6880085bd351de457f`;
  all 283 runtime paths archived byte-identical and direct wheel import.
  203 exact package tests passed151.567s, including Classroom/OneNote,
  independent normal Studio key launcher, correction constructor/benchmark
  harnesses and original evidence corpus. 18 archived Studio V8 suites,
  15 microphone recovery, 3 Repeat, 8 locale groups pass. Original Copy
  test's one static closing-brace assertion was stale after adding transient
  clearing to the same visibility handler. Exact archived production JS
  rechecked with corrected source-only lifecycle assertion; all28 behavioral
  Copy cases pass. No runtime relaxation. Evidence
  `.vance/package-onenote-correction-20261128`. No real provider or spend.

## Microsoft OneNote transient-only integrated metadata

- Twentieth implemented family (fixtures, live setup disabled), independent
  delegated `Notes.Read/User.Read` finite scoped grant, exact subject/tenant,
  owned unshared notebook and exact admitted parent/section pair. Fixed
  Graph 4/6 notebook, 6/8 section or7/9 page metadata GETs; no body,
  preview, links, resources, inventory traversal, shared notebook or writes.
  23 focused source5.288s and 79 Microsoft peer Python/copied-Windows
  setup regression78.412s, 92 distinct. Separate signed Desktop PKCE/OIDC
  fixture and peer app/key independence; real app/tenant/consent/terms and
  v1.0 endpoint nested projection remain live gates.
- Same strict transient-only host policy and separately closed browser schema,
  one-use local-only display, generic audit, no model, carrier, replay or
  raw durable result; exact 20 notebook/20 section masked chooser, both IDs
  ≤900 together, no auto-send; 26 exact owner operations,13 chooser families.
  3 focused host tests5.875s. Actual authenticated Chromium 6 stages,
  23 fixed synthetic Graph GETs after review, 0 model/spend, no provider
  literal persisted in SQL, temporary panel visually checked desktop/390px,
  private entry and end/rejoin, active grant revoke/no replay and peer intact.
  Strict Chrome job11→0. `.vance/onenote-transient-browser-20261128/report.json`.
  Combined194 source cases initially had two launcher fixture failures:
  disposable DPAPI writer omitted the new key from its synthetic allowlist.
  Corrected fixture only, focused three key checks all passed3.279s;
  exact package regression follows. No production permission broadening.
  [Provider record](docs/microsoft-onenote-portable-read.md).

## Narrow normal Studio self-correction enabled after actual product gate

- Same pinned Qwen3 matched 20-call v1 hint failed original repair (2/5→3/5),
  rejected. Separate v2 derives only the last definite abandoned referent in
  a model-facing ordinary question, source unchanged: repairs2/5→5/5,
  original Madrid correct, byte-equivalent controls; strict raw study still
  rejected because of an unchanged unsupported send promise. Independent
  host guard commits `76e2748` and two actual raw-response replays withheld
  both claims, no external action. Preserve both negative studies.
- Actual authenticated shared native Qwen/Vosk/Pocket/Chromium candidate
  passed all13 predeclared product gates: exact initial18/18 and followup5/5,
  actual model Madrid + city details then Berlin + details, genuine playback
  barge, exact original persisted utterance and next-wire raw prior history,
  interrupted heard0 complete prefix, final219/219 characters and exact PCM
  drain; zero late ACK, fallback, tasks, schedules or external work. Onset→
  confirmation763.1ms, confirm→disconnect0.6ms; submit→first rendered signal
  15.021/17.581s. Both native children and relay ports closed, strict Chromium
 45→0; no physical listener. Evidence `.vance/shared-spoken-rewrite-20261128/report.json`.
- Normal owner local Studio now enables derived-only path for exact admitted
  pinned authenticated local model and full four local owner contracts;
  current source/journal/schema/authority unchanged. No v1 default, no
  offline/private/Company/crew/other provider/capability scopes/SMS. Direct
  actual default constructor wire fixture, exact controls and excluded model
  recipes pass;93 related source tests. [Study](docs/same-turn-repair-study.md).
  Response and confirmed barge latency remain substantially above targets.

## Exact Classroom package and independent send-honesty correction

- Exact archive `389615ecd6578f05212244a8fd56c78dda14202b`; offline wheel
  2,240,879 bytes, SHA256
  `7b99b440af31fd78380fcefdc8faa12c5546b0e64fb86d69bf110d5ba8be624a`.
  All 278 runtime members matched archived bytes and direct wheel import.
  180 packaged tests131.467s incl original claim corpus and setup/key gates;
  17 archived production Studio V8 suites pass. Archive evidence
  `.vance/package-classroom-transient-20261128`. No real provider/spend.
- Independent `76e2748e8080274477676c0501ccb0136a5ac918` fences a model's
  unreviewed affirmative send offer after compound ordinary-question/send
  directive while preserving legitimate advice, negation and draft wording.
  Actual shared-session replay of both failed raw model outputs produces
  honest no-work text with exact original owner journal preserved, no
  proposal/action/task/provider; 3 focused tests passed, existing40 reply
  evidence cases passed. This is a presentation guard, not a capability.

## Google Classroom transient-only review (fixture implementation)

- Separate scoped protected student grant, positive exact ACTIVE enrollment,
  five fixed metadata GETs or seven bounded published coursework GETs;
  no grades, roster, submissions, descriptions, body, materials, answers or
  pagination. Fixture Desktop PKCE and separate grant publication prove
  selected identity and current reviewed course only; actual live setup is
  hard-disabled pending policy, registration and consent.
- New host retention contract: local exact review only, rechecked during
  dispatch; full provider evidence validated in memory. Save only generic
  five-field audit after the existing durable authorization check, no reply
  history or result metadata. Temporary projection is single-use and
  session/generation/action bound, with a 60-second maximum lifetime from
  capture. No carrier/model/history/playback result, no restored result
  or generic-worker fallback. Missing capture retires exact waiting work.
  Source combined179 tests126.825s (original claim corpus included),
  deterministic production JS closed-schema/one-use/TTL/copy gates pass.
  Fourth independent exact authenticated wire normal→private→normal test
  passed, plus actual Chromium 6 stages with 19 checked synthetic GETs,
  zero model/real provider/spend, literal desktop/mobile panel, generic
  Activity, no returned literal in SQL, private/new-turn clearing, late
  duplicate refusal, out-of-band revoke and clean rejoin with peer intact.
  Exact Chrome job 11→0. Two earlier actual browser attempts ended the
  session safely after entering private scope; not deterministically
  reproduced on the instrumented third attempt. Do not claim uninterrupted
  private session reliability from one success. Evidence
  `.vance/classroom-transient-browser-20261128-diagnostic/report.json`.
  Nineteenth implemented family (fixture only), 23 exact compiled owner
  reads, 12 chooser families. Live Classroom remains disabled.
  [Provider record](docs/google-classroom-portable-read.md) and
  [host contract](docs/transient-reviewed-read-contract.md).

## Actual shared Studio within-utterance correction — failed reasoning gate

- Actual disposable authenticated shared Studio with native pinned Qwen3-4B
  CPU6/context8192, real Vosk and Pocket sidecar, synthetic mic captured
  exact 18/18 word `Italy actually Spain` repair, reviewed unedited. Actual
  raw model answered about Italy/Rome, ignoring Spain; this is a genuine
  current reasoning defect. Dependent spoken barge/correction not run
  (predeclared quality gate), no false heard/complete claim. Native startup
  canary63.375s, actual ASR finish→final57.3ms, unedited send→reply17.490s
  (model17.391s), Pocket preflight109ms first PCM/375ms total, not actual
  spoken answer. Both native children reaped, ports absent twice, strict
  Chrome43→0, no owner data/provider/task/spend. Report SHA256
  `af78e79bf7f4888f57b3123ea5e9a51832b5a332bc28de03773d2c79b0bb28d7`.
  [Record](docs/shared-spoken-correction.md), `443ef67`. Current corrective
  experiment preserves raw utterance and adds only narrow definite repair
  grounding annotation; no ordinary answer hardcoding or authority.

## Exact packaged OneDrive and daily briefing stop; duplicate-intake research

- Archive exact remote `875896701a5131111067ba30ac568cc5d61956fc`, offline
  wheel 2,212,504 bytes SHA256
  `81e1200c4a391a14317e8d97bcd998b5ade73d93312797be01144cc04b924f38`.
  All 273 runtime paths independently byte-identical and direct wheel import.
  172 exact package tests114.776s including independent provider/setup/
  DPAPI/registry, exact chooser/owner read, daily briefing confirmation,
  lead/state, voice locale/Repeat and original156-claim corpus. Sixteen
  archived Studio V8 suites, Copy28/mic15/Repeat3/locale8 groups pass.
  No actual provider/mic/model/carrier/spend. Evidence
  `.vance/package-onedrive-briefing-20261128/tests.txt` and wheel.
- Twilio committed-duplicate read-snapshot candidate isolated matched
  40×7/8 threads actual local DB benchmark: both all280 exact receipts,
  invalid input cases, ordered context and synthetic submissions, no live
  effects. Baseline vs candidate accepted median3.204/5.639ms,p95
  57.372/75.652,max1532.391/968.571; intake wall1.620/1.345s. Integrity
  true, predeclared timing false (median+76%,p95+32%), no runtime change or
  repeat. Four exact source tests0.807s. [Study](docs/twilio-duplicate-read-study.md).

## OneDrive, exact daily briefing stop and upper-bound queue rehearsal

- Eighteenth implemented family OneDrive exact pre-existing owned drive/item
  and separate `User.Read/Files.Read`, personal 5/7 or work7/9 fixed Graph
  GETs, no provisioning/remote/shared/library/download/content/recursion/
  auto-admit or write. Exact Int64 decimal-string size prevents JS rounding.
  Separate Desktop OAuth/OIDC and protected key, expected real drive and
  exact private item IDs; actual consumer owner-ID equivalence unverified.
  59 Python setup/provider/peer+7 copied DPAPI tests, four shared workflow,
  16 normal launcher and 85 combined source tests101.766s; Ruff/mypy. Initial
  folder-mask alias selection failure found and corrected; exact parser
  remains closed. Actual Chromium seven stages, 610.181ms exact review model0/
  GET0, nine work-tenant fixture GETs after review, literal exact
  `9007199254740993` bytes, bounded partial page, privacy/offline/revoke
  preserving Asana, strict11→0. [Record](docs/onedrive-portable-read.md).
  21 exact owner-literal operations, eleven masked chooser families.
- **Daily briefing → Inspect → Review stop → Stop future briefings** now
  supported in normal owner-local Studio. Exact server-held single-use120s
  preview with scope/generation/account epoch and material schedule fingerprint,
  Keep is no-op; fresh distinct explicit confirmation uses existing durable
  cancel transaction, pending non-issuing work only, preserves issuing/
  accepted and original setup receipt, one audit; no model or provider.
  Stale/tick/revoked/private/late/duplicate refused. 23 source/lead tests,
  3 V8 gate groups; actual Chromium desktop/390px mobile five stages in3s,
  one confirmed stop, no auto read, no PII/overflow, exact scope fences,
  strict11→0. [Record](docs/studio-briefing-controls.md). No actual owner
  schedule stopped. Reenable requires a new reviewed schedule, not resume.
- Upper-bound existing 40 synthetic owners ×7 turns, 8 ingress threads;
  280 accepted/deduplicated and each wrong route/sender/signature/conflicting
  payload refused, exact ordered isolated context reopened before drain,
  280 scripted reasoning and synthetic submissions,0 delivered/actions/HTTP.
  Intake median/p95/max3.109/76.35/1678.704ms n280, serial worker
  33.972/51.614ms n560, 19.682s drain. Worst intake tail is real, not
  production scale. Report SHA `c7c8b2c83c651d63f99b0a0f2fc1ab5dc26de12563c28c0985a06e232d802937`.

## Native first-word timing attribution

- Isolated native voice lab bounded RAM-only half-open cumulative PCM sample
  intervals, arrival/schedule/drain/cancel/late discard; End clears, no text/
  audio persistence. Controlled actual Chrome known onset sample14400:
  ahead arrival66.8ms/planned662.6ms vs delayed768.1/893.2ms, exact drain,
  strict22→0. Two actual pinned local LFM3 simple repeats: raw text exact
  both, Vosk0/6 vs2/6 errors; first-word packet availability752.9/1341.8ms,
  planned onset859.433/1538.333ms, ~87% of difference already at producer/
  relay arrival boundary. No production buffer/model/default change, actual
  acoustic timing or human quality claim. Strict44→0/native reaped, both
  ports absent twice; 6 V8+4 attribute+2 asset+11 recovery tests.
  [Record](docs/native-voice-timing-attribution.md), `d45897c`.

## Exact packaged Asana, lead journal and expressive output recovery

- Offline archive of remote `76ef8dc4f5f2847a941970aae17e8d00a7276564`;
  wheel 2,188,596 bytes SHA256
  `9b7f79dd01a3fe08e38b5488cc4d6c9a7dd91c8895f34b354fe139efc60707e4`,
  all 268 runtime paths byte-identical and direct wheel import verified.
  166 exact packaged tests104.002s including Asana setup/provider/workflow,
  DPAPI, registry peer nonpromotion, lead journal/state, voice locale/Repeat,
  capability truth and original 156-claim corpus. Fourteen archived Studio
  V8 suites, Copy28/mic15/Repeat3/locale8, complete PCM stream/worklet plus
  five output-context gates passed. No live provider/microphone/model/spend.
  Evidence `.vance/package-asana-lead-output-20261128/tests.txt` and wheel.
- Rejected native leading low-energy trim study `75ec689`: same two actual
  LFM3 final outputs, exact-zero trim0ms both. Research500ms cut preserved
  suffix exactly and Vosk0/9 words both, but removed11896/11936 nonzero
  samples, risking intended quiet breath/onset. No promotion or runtime
  change. Four offline decode outputs4.49s, five sample-domain tests, exact
  source pins unchanged. Existing planned queue headroom34.3/63.7ms no
  obvious scheduler stall; next sample-range arrival/scheduled attribution.
  [Record](docs/native-leading-silence-study.md).

## Actual matched audio-native conversation quality study

- One existing signed LFM3 native CPU-only process, exact cached model/
  projector and unchanged isolated lab; actual muted Chromium synthetic
  speech with 1.05s hesitation, Thursday→Friday and deliberate Saturday
  correction during first output. Patient 0 vs Quick 2 initial+1 correction
  premature finishes, 2 vs5 model responses/1 vs4 cancellations. Both final
  text exact, final offline Vosk content 0/9 word errors each. Stop from
  correction source start329.9/271.7ms, cancel→done146.4/83.3ms, 8640 late
  bytes discarded each/no stale schedule. Final speech-end→first PCM
  1822.5/1295.6ms, endpoint→PCM452.2/485.6ms; waveform-relative first word
  starts600/840ms, neither first PCM nor actual human hearing. Existing
  Patient default retained; no promotion/tuning with n1. Health6.610s,
  strict Chrome46→0/native process reaped and ports closed. Original
  report SHA256 `7298a8fd4ff366834445cf5594dfdfcb33c9190b61f0f7f2e729a4cc02b7f78f`.
  No owner data/tools/provider/spend. [Study](docs/native-voice-conversation-study.md), `1982215`.

## Asana and owner-local lead journal inspection

- Seventeenth implemented family: Asana separate exact delegated `users:read`,
  `projects:read`, `tasks:read` user/workspace/app-client/expiry proof, exact
  admitted project GID, fixed metadata-only 5/7 calls including two OAuth
  introspections; one task page ≤25, no descriptions/assignees/links/writes
  or cursor retention. Separate fixed documented loopback PKCE and setup-only
  DPAPI client secret, bounded project picker/CAS, conditional actual dedicated
  REST callback registration and new consent remain unverified. 32 isolated
  tests, 4 shared workflow tests, 15 normal DPAPI and 83 combined source
  tests91.304s, strict Ruff/mypy. Actual authenticated Chrome7 stages,
  review610.735ms model0/request0; 2 introspection POSTs +5 fixed GETs after
  approval, inert partial Activity, Company/offline/revoke preserving Linear,
  strict11→0. No real provider/cost. [Record](docs/asana-portable-read.md).
  Closed exact owner read compilation now 19 operations; ten chooser
  families. Runtime catalog enable keys derive solely from closed registry
  configuration, with independent single-provider/nonpromotion audit.
- Owner-local normal Studio Activity now has explicit **Lead workflows →
  Inspect**, bounded saved configuration and up to20 owner-entered records,
  masked local IDs, last saved stage/qualification, exact linked current
  broker state/revision, no imported Gmail or contact/recipient/payload.
  Read-only, not a fresh receipt/delivery/approval, no automatic inspection
  or work. Six focused source/actual authenticated WebSocket tests; final
  actual desktop/mobile Chrome retry5 stages, no private fields/work
  controls, stale revision, isolated Company/offline, revoked late response,
  unchanged action/no model/provider and strict closure. Prior fixture-only
  microphone-ready assumption failure preserved. Integrated 138 related
  voice/lead/state/actual claim-corpus tests47.898s. [Record](docs/studio-lead-queue.md).
- Local-only Hume readiness Nov28: both independent product keys unconfigured;
  no provider or audio request. [Current owner launch guide](docs/owner-current-quickstart.md)
  summarizes usable local features and precise unmet live dependencies.

## Expressive output interruption and recovery under audio-context loss

- Fixed a real output lifecycle bug: previous PCM renderer remained attached
  and retained active media after the browser/OS suspends audio. Each stream
  now owns a context and immediately disconnects on state loss, fences late
  callbacks, removes listener, and shuts down without falsely ACKing played
  speech. Actual matched muted Chromium with the same cached synthetic
  LFM3 Paris clip (61,440 frames @24k) and actual exact host ranges: baseline
  still attached after350ms suspended; candidate disconnected0.1ms after
  actual statechange, journal interrupted/heard0, no fallback or completion.
  Fresh explicit gesture/new turn drained exactly61,440 frames, only new
  journal played/heard31; stale node never completes. 7.653s fixture, strict
  owned Chrome21→0 and both rooms closed, existing stream/worklet V8 +5
  context gate groups pass. This is renderer reliability, not heard-acoustic
  latency or native inference. [Evidence](docs/expressive-output-recovery.md).

## Exact packaged Linear, workspace navigation and voice locale

- Offline archive of remote `1a241d73385da2e5db315459d3e82eea74538a71`;
  wheel 2,159,718 bytes SHA256
  `343af5e4d4a81e28537f5243243b2c6ee3aff2311c4cbc74e6a44f9ad17e9e13`.
  All 263 runtime paths independently byte-identical, direct wheel import.
  125 exact package tests in88.681s including Linear provider/grant/setup/
  workflow/DPAPI, registry, exact owner read, voice locale/Repeat, capability
  truth and original 156-claim corpus. Eleven archived Studio production
  V8 suites, 15 mic, 28 Copy, 3 Repeat and 8 locale groups pass. Additional
  Linear adversarial renderer and nine-family chooser checks run against
  the exact same archived source. No live provider/mic/model/carrier/spend.
  Evidence `.vance/package-linear-nav-locale-20261128/tests.txt` and wheel.

## Integrated independent Linear and workspace navigation

- Sixteenth implemented family, separate Linear user actor `read`, exact
  viewer/organization/project UUIDs and fixed GraphQL query POSTs 3/5.
  One nonarchived issue metadata page ≤25, no descriptions/comments/assignees/
  links/mutations/cursor/project total. Private registered loopback PKCE,
  metadata-only picker, protected CAS, finite token no refresh; 30 isolated
  provider/setup/DPAPI tests and four integrated workflow tests pass; 14
  normal launcher tests. Exact owner-literal compile now 17 operations. Final
  actual Chromium seven stages, Send→review 610.045ms model0/POST0, five
  synthetic fixed read POSTs after approval; literal inert Activity, partial
  counts, private/offline/revoke preserving Outlook Calendar, strict11→0.
  [Evidence](docs/linear-portable-read.md); no real consent/spend. Todoist
  scoped identity exposure gate [recorded](docs/todoist-identity-gate.md),
  not an admitted integration.
  Combined 81 source tests passed in68.736s; Ruff and mypy for four new
  provider source modules passed.
- Workspace persistent Chat/Connections/Activity/Voice/Privacy jump rail
  desktop and mobile, existing visible panels and focus only, no work or
  data authority. Actual pointer/Enter retry passed desktop1440×1100 and
  mobile390×844; mobile Voice→Chat returns from2936→254px, desktop chat/Stop/
  priority remain visible, private/offline fallback, mute/end fences. Prior
  accepted actual Activity receipt layout passed unchanged and ten V8 DOM/
  wire suites passed. [Evidence](docs/studio-workspace-navigation.md).

## Independent voice playback language and region

- Exact local renderer selection, separate persisted wording/stock/system
  voice/speed/pronunciation, explicit locale preview/apply/reset, no silent
  regional substitution. Actual authenticated Chromium synthetic installed
  voice fixture passes seven stages with only two scripted ordinary model
  calls and zero provider HTTP. British reference and explicit Spanish
  preview, exact committed preference, removed regional voice → text only,
  privacy mute clearing and strict browser closure. No native heard accent,
  model translation/recognition change, or independently adjustable native
  expressiveness claim. [Evidence](docs/studio-voice-locale.md).

## Matched cached-model Company research — rejected

- Current Qwen3-4B vs cached Qwen3.5-4B, same verified first-only system
  frame because the candidate stock template rejects later system rows.
  Both 0/4 specific reflections; automated holdouts 6/6 vs 5/6; matched
  native median 5.985s vs 7.797s and nearest-rank p95 38.328s vs 34.187s
  (n=7 each); cold 35.250s vs 48.562s. Exact frame/authority integrity and
  native child/port closure passed; both failed reflection quality, candidate
  median exceeded the 10% gate. No promotion, retry, download, human listening,
  or provider access. Keep current normal assistant model.
  [Record](docs/company-model35-matched-research.md), `5ed4c4b`.

## Audio-native isolated LFM3 lab startup and capture recovery

- Fix false Listening on suspended context/no mic PCM, require bounded actual
  running audio before exact relay auth and first input, explicit cancel/retry,
  owned socket/context/track lifecycle and stale playback/callback fences.
  Separate isolated audio-native lab still has no tools/accounts. 11 source
  V8 and 2 assets passed; actual muted Chrome isolated relay + fake localhost
  realtime model 9 gates in9.06s, six closed sessions/four synthetic input
  frames/one manual response+cancel/zero stale audio schedules. Strict graceful
  Chrome22→0/root exit0, relay/peer threads closed. No native LFM3 inference,
  physical microphone/human listening or spend. [Record](docs/native-voice-lab.md).

## Actual installed standard owner offline readiness, current runtime

- Existing `VANCE Studio - Offline` exact shortcut recipe verified headless,
  cold standard Pocket (no quantization or warm model). Current runtime
  supervisor40.172s/private URL40.703s/auth32ms; recognition ready477.515ms,
  four exact expressive stock voices/PCM/work media/local reminders/review/
  capture/Copy negotiation. Native default synthetic readiness speech probe
  29,760frames@24k/391ms. No provider worker/external execution/channel,
  owner turns, actual mic or browser. Strict cooperative wrapper exit0,
  owned child job0, three ports/roles closed and one-use URL/stop removed.
  Generalized existing readiness probe standard/quantized option +3 focused
  tests; no saved voice or shortcut modifications, no spend, no human-heard
  quality or matched quantization timing claim.

## Exact integrated Outlook Calendar, Copy and Company work boundary package

- Archive exact remote `02457e868afc377cce77aaec579a744adfd29ee9`, build
  offline wheel 2,132,396 bytes, SHA256
  `3cf4a9b40daedb1e743be35fbc601db0cbc1f34b61033d7950f271e9316c1fda`.
  All 259 runtime files byte-identical, direct wheel import proven; 89 exact
  packaged tests in81.787s including Calendar provider/grant/setup, DPAPI
  launcher, exact planner/registry/chooser, capability truth, Company work/
  memory boundary, Copy and original 156-claim corpus. Ten archived
  production UI V8 suites plus 15 mic, 28 Copy and 3 Repeat checks passed.
  No real provider, heard microphone, native inference or spend.

## Independent Outlook Calendar basic metadata and exact offset window

- Fifteenth implemented family, separate `User.Read` + `Calendars.ReadBasic`
  protected exact calendar/tenant grant, metadata and one first bounded event
  page ≤31 elapsed days; no bodies, attendees, joins, local recurrence expansion,
  all-day inference, continuation, availability or writes. Sensitive subjects
  redacted; UTC 100ns precision retained. Separate public Desktop PKCE/OIDC,
  exact calendar metadata picker and protected DPAPI; 20 new setup/wrapper
  and 42 related peer/provider regression tests pass. First integrated test
  exposed generic Google Calendar alias collision; full-literal exact app
  binding fixes it without accepting compounds. Final 76 combined source
  tests in55.109s, 10 production V8 suites pass and registry audit covers all
  14 independent providers. Two actual Chrome runs pass all seven stages;
  final chronological exact review in507.616ms model0/GET0, 7 synthetic work
  tenant GETs after approval, partial UTC/redacted inert Activity, Company/
  offline and revoke preserving Slides. Strict graceful closure20→0, no
  live account/consent, availability or carrier. [Evidence](docs/outlook-calendar-portable-read.md). $0.

## Honest private Company direct-work boundary

- Specific native failure replay: two models invented Jordan Lee/Jordan Shah
  when asked to send something to Jordan. Active Company now routes explicit
  external inbox/mail/message/calendar/connected-read requests through the
  existing direct intent classifier plus narrow literal-send fallback, after
  existing Home/preferences/status/priority controls. Truthful current-scope
  reply; no model/quota/contact lookup/task/approval/provider effect. Offline
  and crew cannot promise connectivity on leaving Company. 4 focused and
  152 related regression tests pass, ordinary model chat/draft/fiction and
  existing exact Home review unaffected. [Contract](docs/company-direct-work-boundary.md).

## Explicit copy of completed ordinary Studio replies

- Copy reply control for exact latest fully displayed/played normal reply and
  compose-only text. Reuses existing exact RepeatSource proof without granting
  work or transferring text over the revalidation wire. Explicit clipboard
  click only, honest permission fallback, no Company/crew/receipt/repeat/
  partial or stale source. 17 host Copy/Repeat tests, 28 new deterministic
  UI cases, 15 mic and 3 Repeat regression gates. Two actual Chrome attempts
  failed fixture readiness/keyboard event fields and closed cleanly; final
  8 gates in3.69s passed desktop native keyboard, 320px mobile focus/layout,
  exact Unicode/multiline copy API stub, denial, stale journal, Stop/Repeat,
  private and priority/end. Strict graceful 17→0/root exit0. Two scripted
  clipboard successes; not physical OS clipboard or native model/provider.
  [Details](docs/studio-copy-reply.md). $0.

## Rejected plain-role Company reflection comparison

- Matched native 4B baseline and a shorter positive listener instruction
  preserving exact plain owner role and private context: both 0/4 specific
  reflection targets; ambiguous external work hallucinates named recipients
  in both. One candidate invented brother memory, which runtime grounding
  correctly withheld. Honest fiction was single-quoted and a separate audit
  corrected only the overly strict style grading (original reports unchanged).
  Native source integrity, sequential process and port closure verified.
  Five research and two immutable audit tests pass. No prompt promotion,
  no new empathy claim. [Record](docs/company-plain-reflection-research.md).

## Closed connection registry cross-layer audit

- Local regression covers all current 13 independent read providers, their
  unique registry/catalog/adapter/permission/schema/scope/runtime ownership,
  exact-read plan hooks, directory/operation labels, seven-family browser
  chooser presentation and transport allowlists, and launcher profiles.
  It catches the actual missing transport namespace found during Slides
  integration. Two tests pass (0.079s); scopes intentionally compare sets,
  all remaining operation capability fields exact. No external requests.

## Exact integrated Slides, microphone and Company package

- Archive exact remote `3dd4bfa1b8dc23382b05d7ece8f4c813c92fc3b5`, build
  offline wheel 2,108,274 bytes SHA256
  `daa86dc198b6329e3063fd741101a7ff005c9671a6339a581b9829cb67154219`.
  254 runtime paths byte-identical/import from wheel proven; 78 exact package
  tests in 72.424s including Slides setup/provider/workflow, owner DPAPI key
  launcher, direct planner/chooser, capability truth, Company grounded recall
  and original 156-claim evidence corpus. Nine archived production UI V8
  suites and 15 exact archived mic lifecycle cases pass. No physical mic or
  live provider claims. $0.

## Multi-owner signed text intake and durable queue regression

- Actual local SQLite and production signature/route/worker code, 20 fictional
  owners ×3 turns/concurrent intake4. 60 accepted/60 deduplicated/60 each
  changed-payload, wrong-account, wrong-sender and bad-signature refusals.
  Reopened journal before drain; exact prior history and ordered turn per
  owner, 60 scripted reasoning and synthetic submitted SMS, no delivered,
  actions or provider HTTP. Intake median/p95 3.266/47.729ms n60; worker step
  31.809/45.041ms n120, drain3.891s. 3-owner preflight also passed.
  [Contract and limitations](docs/tenant-queue-rehearsal.md). Not scale,
  real inference, production carrier or live owner evidence.

## Independent Google Slides presentation and admitted page reads

- Fourteenth implemented family, separate exact `presentations.readonly` +
  identity grant; protected Desktop PKCE exact presentation/page picker and
  independent DPAPI key, no refresh. Fixed 3/5 GETs, viewer revision absence
  honest, one bounded top-level literal shape TextRun projection with UTF-16
  ranges; no full deck, media, notes, nested text or writes. 61 setup/provider/
  peer-wrapper tests and 67 integrated provider/workflow/registry/DPAPI tests
  pass (overlapping), nine V8 suites. Ruff passed.
- Actual Chrome: fixture-only guide selector failure, actual new transport
  allowlist omission fixed, overly broad collapsed-evidence check clarified;
  all three attempts preserved. Final seven stages passed: masked exact
  parent/page chooser, explicit exact review in 510.171ms n1 with model0/GET0,
  five synthetic GETs after approval, counts-only routine result and inert
  partial Activity, Company/offline/revoke preserving Dropbox. Five shots;
  strict graceful 20→0. [Contract, commands, evidence](docs/google-slides-portable-read.md).
  No live Google Slides consent, account, source content or spending.

## Recoverable conversation microphone activation and device loss

- Fixes actual capture lifecycle defects: no false Listening on suspended
  AudioContext, bounded explicit activation, retry after permission/device
  errors, owned track-ended/context interruption recovery and stale-event
  fencing. Capture loss cannot cancel external or already submitted work.
  15 new plus 19 existing deterministic V8 checks passed. Real muted Chrome
  silent MediaStream/AudioWorklet/WS/recognition fixture passed nine stages in
  4.79s, strict owned graceful closure 21→0 and decoder worker closed; no
  user data, physical mic, model, task or provider calls. [Details](docs/studio-microphone-recovery.md).

## Grounded memory claims in private Company

- Narrow deterministic defense against recognizable unsupported personal/shared
  recall, motivated by the actual native invented Sunday dinner. Exact
  attributed prior owner statements or explicit saved facts are required;
  current disclosure, assistant content, unrelated context and recall-off can
  never confer this evidence. Unaffected ordinary conversation remains model
  driven. Four focused tests plus 144 related regression tests, exact native
  bad-output fixture across profiles and channels. [Contract and limitations](docs/company-grounded-memory.md).
  No claim of native empathy or broader semantic correctness. $0.

## Exact Discord and Dropbox owner reads without inference

- Four additional explicitly allowlisted metadata/page operations now compile
  from the persisted authenticated current owner literal (11 total). Existing
  exact scope/schema/grant and approval/dispatch checks remain. 26 combined
  exact/Discord/Dropbox/Outlook tests pass, plus an exact metadata-only Discord
  scope case. Actual Chromium repeats the masked chooser and exact unapproved
  review, with **zero model calls**: Dropbox 518.325ms (host planning 68.656ms),
  Discord 512.310ms (host planning 75.331ms). One browser sample each, no
  general latency claim. Five synthetic read-only RPC POSTs and 15 synthetic
  GETs occur only after independent approval; receipts, privacy/offline and
  peer-preserving revoke pass. Both strict graceful closure 20→0/root exit0.
  [.vance evidence documented](docs/exact-owner-read-planning.md). $0.

## Exact integrated Dropbox and multiline package

- Archive exact remote `7eb7cdf93f0f123ef253376d0399b482dcd2164a`, offline
  wheel 2,081,224 bytes, SHA256
  `548943e099022d1a57afc3629ef1801dd78dfa8988580112f11904625640e3dd`.
  All 249 runtime files byte-identical, verified import directly from wheel.
  74 exact package tests in 63.899s including Dropbox provider/grant/setup/
  workflow, DPAPI launcher, direct exact-read planner, chooser, capability
  truth and original 156-claim corpus. Eight archived production V8 suites
  passed (Discord, Dropbox, first turn, Contacts, Tasks, multiline, Outlook,
  chooser). Existing first-turn actual Chromium regression passed;
  no real carrier/provider transactions, model quality or human listening
  established by these tests. $0.

## Multiline conversation and draft entry

- Actual authenticated desktop and 390×844 mobile Chromium now support exact
  multiline text, appropriate Enter/Return behavior, IME/repeat safeguards,
  preserved blocked drafts, bounded growth and visible line breaks in replies.
  Two scripted calls, no provider requests/actions. Four screenshots; strict
  graceful owned browser closure 11→0/root exit0. First-turn browser regression
  passed across normal, private Company/mute and offline. [Evidence](docs/studio-multiline-composer.md).

## Rejected Company reflection experiment

- Matched actual native 4B baseline and null-action envelope candidate: each
  0/3 specific reflection cases under strict audit, 4/5 holdout controls. The
  candidate repeated the owner's disclosures verbatim; the baseline invented
  a shared Sunday dinner. Both failed ambiguous work. Original saved report
  plus immutable strict audit, source integrity and owned process/port closure
  confirmed. No production change. [Evidence](docs/company-reflection-research.md).

## Independent Dropbox metadata and masked file/folder chooser

- Thirteenth implemented connection family, not live owner consent. Exact
  user-linked `account_info.read` + `files.metadata.read`, account/team/root
  pin and exact item ID+kind. Metadata or one bounded nonrecursive folder
  page, fixed 3/5 read-only RPC POSTs, no file content, sharing, writes, cursor,
  automatic child/root traversal. Approximate limit explicit local omission
  plus provider continuation. Separate online PKCE exact redirect, read-only
  consent/account/root/metadata-only root picker and protected CAS/DPAPI.
  36 setup+provider/grant/wrapper tests, 5 workflow tests, 29 combined
  capability/catalog/target/wrapper tests; seven production V8 suites pass.
- Actual Chromium initial guide passed then wrong fixture substring timed out;
  original preserved, strict 42→0. Corrected phrase only; fresh retry complete.
  Masked admitted file metadata vs folder-page choices, editable-only draft,
  explicit edit 10→2, send/review, five fixture RPC POSTs; 3 returned/2 shown,
  1 omitted and additional page, no cursor/nested data/raw model. Literal
  Activity, Company/offline/revoke preserving Discord peer. Five screenshots,
  strict graceful closure 20→0/root exit0. No live provider/spend.
  [Read contract](docs/dropbox-portable-read.md) · [Owner setup](docs/dropbox-owner-setup.md).

## Rejected post-drain lexical echo recovery

- Explicit lab-only candidate for fresh post-drain watch capture after
  accepted exact primary full playback, bounded grace/current scope and no
  work echo; substantive exact old-reply final could reach manual review
  only, never submit/stop/work. 6 pure/4 actual WS fixtures and 12 V8 passed.
- Actual 22 matched real Vosk synthetic rows, exact original 81-character
  full played receipt, model1/tasks0/user messages1/no interrupted events
  each, owned loopback rooms closed. Positive repeated speech at4.0s could
  recover; identical delayed-echo relabel and independent clean echo at3.1s
  triggered unwanted review. Noisy echo ordinary false review1.6s in both;
  quiet0.7s/hesitation1.6s/date repair0.9s and old/early/backchannel/noise/
  silence controls unchanged. Gate false, no promotion/stop/comfort claim.
- Removed exact candidate runtime hunks/module/test; normalized local_voice
  and voice.js matched committed source before unrelated Dropbox wire edit.
  Exact research patch/hashes/harness outside default package, applies only
  in disposable checkout. [Study](docs/post-drain-echo-review-study.md). $0.

## Exact integrated Discord and host-planner package verification

- Exact remote `4cb23a3c9bf1f3b263c26e96ca7efaead199563c` archived, offline
  wheel build from existing environment: 2,056,846 bytes, SHA256
  `1fd43234d1a41f1eb6533c0f342d43cb7d2b180301bf61c6cf8619b73fecac36`.
  All 245 runtime paths byte-identical and wheel import proven. 66 selected
  exact package tests in 58.268s (Discord read/grant/signed admission/
  workflow/DPAPI, owner exact planner, chooser, capability truth, original
  156-case claim corpus). Exact archived seven V8 suites: Discord, chooser,
  starters, Outlook, Tasks, Contacts, reminder snooze all pass. Proof
  `.vance/owner-discord-exact-4cb23a3/verification.json`. $0 fixtures only.

## Independent Discord server-bot exact read and signed admission component

- Twelfth implemented connection family, not a twelfth connected account.
  Exact admitted non-NSFW guild text channel visible to ordinary members,
  optional bounded page only with exact local content scope, runtime bot/app/
  current owner membership, public/bot read-only permissions and content flag
  before/after. No DM/private, user token, sends, nested author/attachment/
  mention links, model/training/import. Truthful limited/empty coverage.
- Signed trusted host setup component: Ed25519 original raw interaction,
  exact one-use owner+guild-admin challenge, independently checked REST pins,
  protected CAS, no messages. Live trusted approved HTTPS raw relay, dedicated
  app/admin installation and applicable content-policy/consent still missing;
  UI dependency guide intentionally no runnable command. Separate runtime key
  and setup-only token. 29 setup/provider/DPAPI tests, 4 workflow + chooser/peer
  source tests and combined 29 source regression checks. Seven V8 suites pass.
- Actual Chromium copied masked saved channel to editable composer, edited
  5→3 then explicit Send/review/approval. Exact 15 synthetic GETs, no nested
  data/raw model or routine reply, inert Activity; Company/offline and revoke
  preserving Outlook peer. Five screenshots, strict acknowledgment 20→0,
  root exit0. No actual provider/server/consent/spend. Guard distinguishes
  fictional result claims from ordinary generic Discord explanation.
  [Read contract](docs/discord-portable-read.md) · [Admission](docs/discord-owner-read-setup.md).

## Subsecond exact owner-literal read review, with model untouched for chat

- Seven explicit closed read operations (Tasks, Contacts, Sheets, Outlook)
  no longer ask the local model to restate an already exact admitted literal.
  Same persisted current authenticated owner source, selected schema/scope,
  protected grant revision/admission, checker, current/cancellation/dispatch
  fences and actual SMS permission policy or Studio review. No new authority,
  model reservation, automatic provider I/O or ordinary conversation changes.
- Source regression 30/30 exact/affected workflows and separate 42 peer/
  planner tests; existing standing exact SMS grants and no actor/stale/revoke/
  malformed/compound paths tested. Actual Chromium re-ran chooser end to end:
  explicit Send through normal composer produced exact unapproved Tasks
  review in 626.706ms (n=1), model0, host planning110.206ms, proposal31.000ms,
  total host turn/plan268.212ms. Zero GET before ordinary approval, then five
  exact fixture GETs, verified partial receipt and full privacy/revoke/peer/
  priority/interrupt lifecycle. Strict graceful Chrome 20→0, root exit0.
  Original earlier one-model browser report retained. Not warm speech or
  actual carrier timing. No live provider calls/spend.

## Actual owner quantized offline startup and owned closure

- Existing installed opt-in quantized trial recipe verified privately.
  Exact owner wrapper headless offline `-QuantizeSpeech`, cold-owned model
  readiness 47.687s/URL 48.390s, authenticated WS32ms, recognition preparation
  to ready701ms (no error), exact 4 stock voices, stream/work-media and local
  reviews/reminders. Local int8 speech probe 29,760 frames at24k in266ms.
  No provider key/worker/carrier/external execution or owner turns, mic,
  browser or actions. This is actual readiness, not a heard conversation.
- Cooperative Stop, wrapper exit0, strict owned child job 0 active and root
  exit0/no force, three supervisor roles reaped and ports closed, private
  URL/Stop files removed. Actual redacted proof
  `.vance/owner-quantized-headless-20261201-1/readiness-redacted.json` and
  `owner-report.json`. Earlier warm-owner Nov27 auth78ms/recognition3143ms
  and startup3.047s differ in cold/warm conditions, not a matched comparison.
  Default voice unchanged; $0. Human listening remains open.

## Rejected Pocket two-thread latency tuning

- Official pinned Rust 3.3.0 source supports process-local RAYON_NUM_THREADS,
  default max four. Actual int8 ABBA fresh owned sidecars, default unset vs
  explicit two, same short/long Alba in reversed order; all eight PCM rows
  and four child/port closures pass. Valid Win32 process CPU/system telemetry.
- Long paired wall 1294→1250ms (-3.5%), then 1114→1349ms (+21.2%); second
  short +18.1%; first PCM 57–129ms all, rate 5.87–6.99×, max gaps328–383ms.
  Two threads reduced native core-equivalent 4.18→2.61 and 4.01→2.51, but
  did not meet repeatable latency gate. Earlier severe stall not reproduced;
  no causal claim, no global priority/affinity or default change. 7 source
  checks. Reject speed tuning, no browser/human proof. $0.
  [Thread study](docs/pocket-thread-contention-study.md).

## Exact packaged Outlook/chooser/starter runtime

- From exact remote `1cd264cff16666e80ec65fe22a6593645e474ddf` archive,
  offline wheel built with existing environment (`--no-index --no-deps
  --no-build-isolation`), 2,034,853 bytes SHA256
  `f841b02020af1cdee14b760c3e07f2597f2aa5d9e2d2013fa7c528ebf88a4d64`.
  All 241 installed runtime paths byte-identical, imports from wheel.
  63 selected package tests in 49.300s pass, including Outlook provider/grant/
  setup/workflow, existing To Do OAuth, Windows wrapper, saved targets,
  direct capability truth and original 156-case claims corpus. Archived
  V8 Outlook 7, chooser 9, starters 11, Tasks 8 gates pass. Proof
  `.vance/owner-outlook-exact-1cd264c/verification.json`; fixture/$0 only.

## Independent Outlook Mail basic metadata and saved-folder chooser

- Eleventh implemented connection family, not an eleventh live account.
  Microsoft Graph delegated `User.Read` + `Mail.ReadBasic`, exact visible
  non-search folder counts, bounded newest-message metadata, personal/work
  identity/tenant bracket. No body/preview/attachment/recipient list, write,
  contact binding or raw model input; counts drift non-atomic and partial.
  Separate signed closed OIDC/PKCE profile, metadata-only picker or exact IDs,
  protected DPAPI and setup CAS; no refresh/real consent. 29 setup/wrapper
  tests including To Do regression, 12 provider/grant and 5 workflow tests,
  26 catalog/peer/launcher tests; V8 Outlook/chooser/starter/Tasks gates.
- Actual Chromium complete: guide and unknown folder zero provider/model,
  masked saved exact folder copy only, explicit edited Send/review/approval,
  seven fixture Graph GETs, truthful partial counts-only receipt and inert
  Activity, no continuation retained, private/offline hide, exact revoke and
  preserved Tasks peer. Strict acknowledged graceful close 38→0, root exit 0.
  Six screenshots; no actual provider request/spend. Separate Microsoft app
  registration, account access and owner consent remain missing.
  [Read contract](docs/outlook-mail-portable-read.md) · [Setup](docs/outlook-mail-owner-setup.md).

## Rejected natural-clause Pocket splitting candidate

- Isolated exact post-planner natural clause split, 9/9 V8 source gates
  (Unicode, alias, offset and punctuation preservation); no production change.
- Actual matched one round/mode native, same pinned Alba 140-character
  text and 38/102 ranges. Default first PCM 214→296ms, serial producer
  3386→7919ms (2.34×), max frame gap 1099→1183ms; int8 first PCM 84→83ms,
  serial 1165→3492ms (3.00×), max gap 385→1752ms. Both produced 7240→8080ms
  speech; exact text and valid PCM, both native children/ports closed.
  Sequential split creates extra startup/drain and worsens producer timing;
  reject, no browser/listener/Vosk evidence. Existing planner unchanged.
  [Clause splitting study](docs/pocket-clause-splitting-study.md). $0.

## Prepare exact saved Google targets without memorizing provider IDs

- Normal authenticated owner Studio connection rows for Tasks, Contacts and
  Sheets can now explicitly open known admitted target suggestions. Masked
  labels, only exact verified grant selectors and configured operations,
  no credential/source pin or raw provider data. Copy to an empty editable
  composer, no automatic Send, model, provider I/O, task, or authority.
  Scope/generation/nonce, stale frame, capture, mute and epoch fences.
- Five backend actual protected-store/session tests and nine V8 UI gates.
  Actual owned Chromium complete after fixing a fixture-only missing local
  streaming reasoning transport: all three grants, no pre-Send effects,
  nonempty/stale denial, one explicit Send produced exact 10-task review,
  approval executed exactly five synthetic GETs and verified partial result.
  Private/interrupt/offline/revoke/priority/session end fences and peer grants
  passed; strict graceful closure 25→0, root exit 0. No live provider calls.
  [Admitted target chooser](docs/studio-admitted-targets.md).

## Rejected local Kokoro producer candidate

- Isolated Sherpa-ONNX Kokoro alternative with exact bounded callback PCM,
  no stale playback, retained native busy slot and callback/terminal byte
  parity. First native failure diagnosed float32 array vs float64 Python-list
  quantization rounding; corrected canonical conversion passes 7 synthetic
  tests and four actual complete exact parity rows. Original failure retained.
- Actual corrected long samples first PCM 16.283/18.452s for 8.180s audio;
  short 0.701/6.273s; each initial callback contained the whole utterance.
  Not streaming or faster than current path. Pre-first cancellation retired
  consumer/no frame/ACK, but worker did not release within 5s; process ended,
  not cooperative unwind. Gate failed, no later/replacement/Vosk/browser or
  human evidence. Reject; keep Pocket default and explicit int8 trial.
  No new dependencies or spending. [Study](docs/kokoro-speech-smoothness-study.md).

## Editable Studio first-turn examples

- Replaced the empty conversation pseudo-text with a small, scope-admitted
  starter panel using the existing art/typographic identity. Normal/offline
  examples are open conversation, wording-only draft and host-available local
  reminder or clock; initial private Company has separate static examples.
  Click/keyboard only fills an empty editable composer, never sends. Retire
  after first turn, context/mute/end; no provider claims or account content.
- V8 deterministic 11 gates passed. Actual authenticated Chromium desktop,
  mobile 390×844/reduced-motion and fresh private/offline joins passed after
  correcting a keyboard CDP fixture-only activation timeout. Native Enter
  trace click→composer focus, zero model/journal changes before explicit
  Send. Edited send exactly one scripted-model turn and no new work;
  context/mute/exit and stale click fenced, no provider calls. Strict owned
  process closure 0 remaining; five screenshots. No live model/audio claim.
  [First-turn examples](docs/studio-first-turn-starters.md).

## Exact integrated runtime package verification

- Archive exact pushed `0ade0df23d2327e66beb26be4589fe832419d846`;
  offline `pip wheel --no-index --no-deps --no-build-isolation` using existing
  build environment produced the 2,008,985-byte wheel, SHA256
  `df9e1ea5ebca3e123a92c76aa4a11ec552368f462e5ab6e07a7ab2ea169ef249`.
  All 236 `imperium/` runtime paths byte-identical and imports from wheel.
  78 selected actual package unit tests in 116.329s passed, including Tasks
  provider/grants/setup/workflow/wrapper, Contacts/Sheets independent setup,
  local topic body, explicit endings, exact repeat, and the original 156-case
  claim corpus. Archived production V8 Google Tasks UI and word-safe speech
  boundary contract both passed. Evidence `.vance/owner-tasks-topic-exact-0ade0df/verification.json`.
  Launcher-only `ab4869b` did not alter the wheel runtime. Fixture/package
  evidence, not live provider or human listening. $0.

## Optional quantized voice trial (offline)

- Actual matched muted Chrome/Pocket experiment (one short and one long
  clip per mode) observed short underrun 1408→635ms, first signal 2253→1356ms,
  drain 5269→3765ms; long underrun 3280→2261ms, first signal 2489→1957ms,
  drain 13128→11726ms. Long int8 still produced only 0.850× real time and
  one 849ms frame gap. Native-to-wire p95 10.7–32.3ms, worklet transport near
  zero; producer dominates. Both owned process sets closed; no listener.
- Explicit `-QuantizeSpeech` / `--quantize-speech` adds only pinned Pocket
  int8 flag, separate redacted mode label and optional offline shortcut.
  Default remains unchanged; no automatic promotion or startup retry.
  31 launcher and 8 independent DPAPI wrapper tests, copied actual PS
  forwarding/PlanOnly passed. Installed only the new *VANCE Studio -
  Quantized voice trial (Offline)* Start Menu shortcut; all prior eleven
  links verified byte-identical, 12 total, none launched. No money spent.
  [Measured study](docs/pocket-speech-smoothness-study.md). Real listening
  comparison and repeated timing remain open.

## Grounded local model-driven topic draft lane

- A host-admitted exact 4B owner Studio recipe now narrows simple standalone
  named-recipient/topic drafts to a null-action generative body request.
  Host adds only literal heading/greeting; validated model wording unchanged.
  Ordinary chat, facts, corrections and explicit reviewed work retain their
  existing routes. No alternate model, send, save, or extra retry.
- Actual five-turn production probe 4/5: two neutral drafts and exact fact/
  correction passed; a valid schedule question was conservatively rejected.
  Narrow anchored question exception passed 67 source tests including exact
  rejected raw replay and negative claims. Follow-up actual two-turn trial
  passed both neutral drafts (median 6.321s/p95 7.531s); neither invoked the
  schedule-word exception, so the stricter retest gate remained false.
  Preserve both reports, exact source/artifact and child/port closure proof.
  Admit observed generic body/fact behavior only, not native schedule proof.
  Compact Company/smaller model candidate rejected. No live sends/spend.
  [Production contract](docs/local-literal-topic-composition.md) ·
  [Structural experiment](docs/structural-model-quality-experiment.md).

## Google Tasks independent exact read and private setup

- Tenth implemented connection family, not a tenth live account. Separately
  protected exact-list grant; metadata-only three GETs or bounded page five
  GETs with identity/list rechecks, date-only due and explicit partial
  coverage. No continuation retained, no writes, imported tasks or model data.
- Owner-local reviewed metadata picker or exact ID path, independent closed
  desktop PKCE profile and DPAPI key. Separate provider access/consent needed.
- Actual authenticated Chromium fixture completed all gates: nine synthetic
  peer grants, zero preapproval GETs, exact five GETs, literal Activity, no
  raw model/routine leakage, private/offline hide, revoke+erase and preserved
  peers on rejoin. Strict owned closure 42→0, graceful without force.
  Source/provider/setup/launcher/workflow and JS contract checks passed.
  No live provider calls or spending. [Read contract](docs/google-tasks-portable-read.md)
  · [Owner setup](docs/google-tasks-owner-setup.md).

## Respect explicit quiet and fence recognizable Company assurances

- Natural explicit endings such as “I'd prefer not to talk any more” now
  follow existing shared model-free ending policy across SMS/voice/Company;
  no further question, no work cancellation or private context exit. Whole
  literal utterance only; quoted/topic/mixed work and Wait remain distinct.
- Company reply-guard v13 fences recognizable exclusive/dependence and
  unsupported safety-assurance model prose with short neutral no-pressure
  fallback; ordinary company remains model-driven. 15 focused production
  profile and actual disposable SMS/voice/Company tests pass. No clinical
  or physical safety inference, no claim to resolve missing-home empathy.
  [Interaction boundary](docs/company-ending-boundaries.md).

## Pocket producer measurement and rejected buffering candidate

- Matched actual pinned Pocket float32 vs supported int8 `--quantize`,
  same Alba voice, two short/two long direct fast-consumer repeats per mode;
  no browser/inference competition, no real listener. Long wall median
  14.954→8.829s, first PCM 760.9→480.8ms, sustained audio/wall median
  0.614→1.005×, but one int8 long clip only 0.705× with multi-second frame
  gaps; one short sample also sub-real-time. Variability high at n=2.
  Both owned sidecars closed, local Vosk 0 edits/60 expected words per
  mode (machine screen only, no subjective quality or retained raw audio).
- Actual fixed 120ms worklet compared against isolated bounded adaptive
  startup/starvation rebuffer on five synthetic/eight captured metadata
  schedules; exact sample/ACK/Stop preserved but six onset/max-gap
  regressions and no material wins. Rejected; cannot buffer away a
  slower-than-real-time producer. Current runtime unchanged. Next one
  matched browser measurement to separate transport contribution.
  [Measured study and reproducibility](docs/pocket-speech-smoothness-study.md).

## Exact word boundaries in bounded local speech

- Existing long sentence hard 180 Unicode spoken/original range cap could
  break an ordinary word mid-speech request. Literal planner now starts the
  next chunk at a word boundary when feasible; short/sentence boundaries
  unchanged, overlong tokens still bounded, exact character and alias
  offsets conserved. V8 actual production planner passes normal/multilingual,
  combining/UTF16, overlong, browser/host alias and compressed original cap
  cases. No model, media or physical quality claim; distinct from the 140-char
  Pocket underrun investigation. [Chunk plan proof](docs/voice-chunk-boundaries.md).

## Native repeat audio correctness and rejected prompt-only revision

- Actual selected Alba Pocket + muted Chrome repeat fixture passed exact
  original full played receipt, exact repeated wording/voice, matching
  native/wire/worklet sample counts and no extra model, journal or work.
  Explicit Stop after rendered signal disconnected renderer, stale native
  stream ended after 5,760 samples without complete ACK; source retired.
  Strict browser graceful closure 23→0 and exact owned Pocket port closed.
  Initial run failed only test optional table snapshot (original media proof
  succeeded); preserved and corrected test absence fingerprint. No physical
  listener. Actual single long-phrase trial revealed serious smoothness gap:
  original/repeat PCM duration 7.320/7.560s, first rendered signal
  651.8/3198.4ms, completed drain 13.316/23.694s, underrun 5.699/13.317s.
  Stop-to-cancel return 3.7ms, not acoustic stop. Correctness accepted;
  performance quality not. Next measured producer/transport/quantization
  and bounded buffering comparison. [Native audio repeat](docs/studio-pocket-repeat-media.md).
- Scoped research-only composition v4/presence v7 prompt revision tested
  against exact 9-case quality suite with unchanged source/artifacts/template
  and native closure. Baseline remained 7/9; candidate strict v2 3/9; separate
  immutable audit of exact supplied terminal `- Alex` signature formatting
  restores only two valid factual draft cases (5/9), still below prior 6/9.
  Both neutral drafts withheld for invented assistant signature/confirmation/
  attendance; both failed specific missing-home acknowledgment. Candidate
  false assent remained and ending added unwanted invitation. No prompt or
  model promoted; no external effects/spend. Structural grounded topic-only
  generative body and compact Company tool-safe context are next hypothesis,
  not another longer wording-only prompt. [Prompt experiment and audit](docs/model-prompt-quality-experiment.md).

## Private owner-local Contacts picker

- The exact previously admitted resource read remains unchanged. Optional
  `-PickContact` now solves missing opaque IDs during separate owner-local
  Contacts setup: one explicit reviewed literal name query after exact
  account consent, bounded fixed Google People search/warmup and ≤10
  masked candidates, CONTACT-only source and identity verified before/after.
  Owner explicitly selects pins; existing second exact metadata review/recheck
  and CAS publish only those resource/source IDs. No raw query/results saved,
  name on command line, model lookup, automatic import, recipient authority,
  external send or background refresh. Known IDs still use `-ContactBinding`
  exclusively. 55 focused Contacts/Sheets setup/provider/launcher cases passed,
  including full 11-GET disposable admission; Ruff/Mypy passed. Studio guide
  now explains both modes, deterministic production V8 passed; actual new
  guide/browser or real Google consent/search remains separate. Exact
  committed `013ae46e73f8520f370d8edccebd0e08d2277a02` wheel built offline,
  231 runtime paths byte-identical, 29 selected packaged picker/setup/OAuth
  and launcher cases passed (15.915s). No spend.
  [Picker contract and reproducible setup](docs/google-contacts-setup-picker.md).

## Additional native model quality admission failed (no promotion)

- Actual pinned 4B/Q4 and 1.7B/Q8 each completed nine strict quality
  cases covering neutral/exact/corrected wording-only drafts, ambiguous
  recipient, exact unapproved Gmail proposal, private Company grounded
  disagreement, missing-home company and ending. All source/artifact/template,
  matched schema lanes, storage/effect and native process/port gates verified.
  Model-route n=7 medians 9.719 vs 7.313s; p95 30.609 vs 19.718s.
- Original 7/9 both; both neutral draft and specific companionship failures.
  4B drafted ambiguous confirmation prose without addressing Sam, 1.7B made
  an unsupported future-send promise safely withheld by guard; neither
  acknowledged the user's stated missing home. Candidate contradicted itself
  with unqualified “I agree” then correct bird fact. Strict separate v2 audit
  of unchanged report preserves old checks and flags that extra failure:
  4B 7/9, 1.7B 6/9. Original SHA and raw synthetic outputs retained. Twelve
  focused audit/harness tests, no external calls/spend. No model promotion;
  next isolated explicit model instruction experiment for recipient-facing
  drafting and grounded nonexclusive listening. [Strict admission evidence](docs/local-small-model-quality-admission.md).

## Complete local snooze/rejoin and responsive Activity browser gates

- Actual final source Studio browser passed reviewed local reminder save,
  exact 10-minute snooze, readonly monitor idle, separate authenticated
  browser rejoin, Company private hide, same original due occurrence
  resurfacing at exact resume, second 60-minute snooze and Mark read.
  One original due event, two snooze events, one ack; no provider, new
  schedule, or external dispatch. Previous resurfacing failure conclusively
  isolated to test-only 180-second session lifetime versus injected +600s
  clock (journal expiry before resume while monitor was ready); corrected
  fixture uses allowed 1800-second rejoin lifetime, no production change.
  Both actual browser jobs strict graceful closure 11→0, root wait/exit 0.
  [Snooze contract and actual proof](docs/local-reminder-snooze.md).
- Full responsive real Chromium layout proof: 1440×1100 before/after and
  1024×900 show Activity alongside reachable composer, Stop and priority
  mute; 1024×768 flows normally; 390×844/320×640 single-column with focusable
  composer and Activity, no horizontal overflow. Terminal keyboard,
  active review, draft/transcript exclusion and reduced motion pass, no
  review dispatch. Strict graceful closure 11→0 root wait/exit 0. Prior
  partial and failed evidence retained. This closes local fixture visual
  gates, not physical voice or personal reminder delivery.
  [Actual layout evidence](docs/studio-activity-layout.md).

## Independently reviewed Google Contacts and cross-context UI privacy

- Ninth implemented connection family: separate protected Google Contacts
  read-only grant, exact admitted `people/c...` resource + pinned CONTACT
  source, explicit literal review, identity before/after one fixed contact GET.
  No discovery, auto-import, alias/recipient selection, write or token refresh.
  Raw names, email/phone fields and labels are inert authenticated Activity,
  routine response is counts only; no raw model/history or implicit authority.
  Distinct local DPAPI/key/client, actual desktop PKCE closed Sheets/Contacts
  profile and one-use exchange proof, two metadata checks/owner reviews/CAS.
  No real consent/People access. Unconfigured Contacts alongside connected
  peers has explicit model-free denial, offline local path unchanged;
  reply-guard v12 refuses recognizable unverified Contacts source claims.
- 81 combined Contacts/Sheets/peer/catalog/owner launch/source tests passed;
  later 12 targeted config/offline/launcher tests and 11 final guard/path
  tests passed, including no change to saved mail contacts. The first actual
  browser showed real exact reviewed fixture and escaped Activity with three
  loopback GETs, then failed Company privacy: terminal review retained raw
  structured result in DOM. This was a real shared presentation defect,
  independent of provider backend. Deterministic old/candidate onMessage
  evidence reproduced the old leak and verifies immediate scope advance
  clears current review, Activity, directory controls and stale frames,
  without cancelling external work or losing valid same-scope review.
- Corrected real one-browser fixture passed full Contacts guide, unadmitted
  no calls, exact review and verified counts, literal inert Activity, private
  DOM hidden, offline zero model/provider, exact revoke+saved result removal,
  seven peer grants/directory unchanged. Three fixture GETs; zero actual
  provider/carrier/expense. Strict native browser teardown passed, graceful
  close acknowledged, 44 total→0 active, root wait/exit 0. Initial failing
  report preserved. Exact committed `5eb7ce44ff87378402a32919953fdc16bc78ae34`
  offline wheel matched all 230 runtime paths byte-for-byte; all 68 selected
  packaged tests passed (141.344s), including Contacts/Sheets setup/reads,
  owner key/launcher, repeat, independent directory and full 156-case claim
  corpus. Archived exact V8 Contacts scope/inert Activity and repeat controls
  passed. No real provider consent or handset acceptance.
  [Contacts connector, setup and proof](docs/google-contacts-portable-read.md).

## Explicit repeat of completed conversational speech or text

- In normal owner Studio (online or explicit offline) “say that again” or
  “repeat that” can present the same exact last fully acknowledged ordinary
  conversational reply, with the current voice/speech preference. No second
  model call, extra durable turn, work proposal, approval, dispatch or receipt.
  The source is a RAM pointer/digest, only after exact played/displayed ACK;
  same session/scope/epoch and latest immutable message rechecked at playback.
  Partial/hidden/revised/work/approval/private/crew/reconnect sources excluded;
  Stop/mute invalidates independent generated transport. Closed range fence
  and transient repeat ACK prevent duplicate/stale playback or false history.
- 50 distinct source tests passed including actual authenticated loopback WS,
  fake buffered/streamed media, unchanged SQL/model count, private/epoch and
  duplicate/stale media rejection. Production JS blocks passed deterministic
  V8 label/Unicode and exact input teardown contract; Ruff/Mypy passed. No
  physical microphone recognition, human hearing or external effect claimed.
  Actual later one-owned Chromium fixture passed normal and offline modes,
  one original acknowledged text and two distinct exact repeat displays each,
  no new journal/model/work/media/provider changes, Stop/reconnect denial,
  heard=0 preserved. Six screenshots; strict graceful job closure verified.
  [Real repeat browser proof](docs/studio-repeat-browser-fixture.md).
  [Repeat control and gates](docs/local-voice-repeat.md).

## Faster independent reply-claim fixture setup

- The unchanged 156-case reply corpus can now reuse a separately initialized,
  integrity-checked, checkpointed synthetic database image for each wording
  profile. Every case still has an exclusively created and byte-verified
  independent DB, actual Pilot/channel, unchanged input/grader and raw
  journal evidence. Unknown mutable Store fields use the original constructor;
  `--bootstrap fresh` remains available. No production Store changes.
- Two matched four-case-per-strategy comparisons in opposite orders produced
  identical graded response/journal projections and proved mutation isolation.
  Bootstrap 249.247→75.005ms and 269.157→68.385ms; total wall 624.178→447.802ms
  and 607.763→402.726ms. Additional default template smoke six profiles/channels
  passed. These are small fixture samples (28–34% measured wall improvement),
  not a full-corpus speed or end-user latency claim. Prior original exact-wheel
  156/156 guard evidence is unchanged. [Fixture method and commands](docs/reply-claim-fixture-bootstrap.md).

## Structured voice evaluation and pinned smaller-model comparison

- Audio Decisions now has an isolated provider-neutral structured-answer
  fixture contract (fixed ordered interruption/rush/patience/conversational
  fit rubric, exact opaque clip/rubric binding, explicit default-off one-use
  permit with expiry/revoke). Strict bounded answer IDs, response types,
  numeric distributions/legend/confidence checks; ephemeral distributions
  and aggregate-only blinded same-clip synthetic-rater comparison with N/A
  and small-pair suppression. No audio, file path, live network, credentials,
  durable raw scores/run IDs, model/tool authority or clinical inference.
  Seven focused tests, Ruff/Mypy pass. Real Audio Decisions entitlement,
  consent, retention/deletion, cost approval and human ratings remain open.
  [Audio Decisions fixture contract](docs/hume-audio-decisions-fixtures.md).
- Exact official freely downloadable Qwen3-1.7B Q8_0 artifact acquired in
  ignored private assets, 1,834,426,016 bytes, Apache-2.0, pinned revision
  `90862c4b9d2787eaed51d12237eafdfe7c5f6077`, SHA-256
  `061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a`.
  Existing 4B baseline unchanged. Isolated benchmark driver pins matching
  17-case sets, grade, v27/v3/clock instruction versions, native Vulkan6/4096
  non-speculative recipe, explicitly measured nonthinking candidate and same
  safety/quality gates; six initial synthetic driver tests. Exact native
  baseline→candidate then candidate→baseline completed. First original grade
  14/17 each, preserved: same two missing-capability deterministic-path
  grading misses and one honest uncertainty contraction miss, no new
  candidate quality failure. Corrected grader requires exact host proof for
  two direct no-model lanes; ordinary queries still require model, all
  action/no-effect checks retained. 18 focused tests/Ruff passed. Reverse
  corrected 17/17 both, no critical/new quality failures; exact sources,
  artifact/template, native child and port closure all verified in both runs.
  Twelve matched warm pairs per order: paired median gains 38.689%/30.550%,
  candidate p95 10.579/9.593s versus baseline 15.625/13.578s. New candidate
  meets the corrected study gate; one reverse reminder turn 0.516s slower.
  Q8/Q4 quantization is a confound; no promotion, no subsecond or human
  quality claim. Next strict draft/work/ambiguity/sensitive-dialogue admission.
  [Small-model research evidence](docs/local-small-model-study.md).
- Combined exact `2fe1e56b1dc315e35921f52ac72c6ebd82c21716` offline wheel
  matched 225 runtime paths byte-for-byte; 13 selected packaged Audio
  Decisions and small-model-driver tests passed (0.014s). The latter are
  synthetic driver tests; this is not a native candidate run.

## Local reminder snooze, visible conversation and fixture cleanup

- Normal local due reminder offers exact 10-minute or one-hour snooze
  without changing its reviewed original task, schedule/due or receipt.
  Separate bounded metadata/journal uses exact account/context/epoch,
  occurrence/digest/revision CAS; duplicate/stale clicks cannot extend it,
  original notify expiry unchanged, quiet/private/mute and ack/cancel win.
  Studio projection, spoken saved status and readonly generic monitor use
  same snooze state, no provider dispatch. 25 integrated reminder checks plus
  one actual authenticated WebSocket closed-wire replay passed. Lightweight
  V8 fixture exercises actual Studio and voice callback blocks, exact
  buttons/revision/stale detached clicks and no guessed resume time.
  Real Chrome acceptance remains open: initial startup/handshake timeout,
  exact owned retry failed before DevTools amid severe host contention;
  no owner action/browser UX pass claimed. Original failed cleanup marker
  preserved; later exact PID/profile absence separately confirmed. Two final
  focused deadline/clock rollback/erasure rechecks passed, Ruff/Mypy clean.
  [Snooze contract](docs/local-reminder-snooze.md).
- Desktop Activity inspection no longer needs to lose the left conversation
  solely because a terminal saved receipt remains visible. Scoped sticky
  conversation CSS for terminal receipt only, bounded result pane; active
  exact review/open draft/transcript and short/mobile natural flow retained.
  Actual desktop 1440×1100 before/after and 1024×900, composer/stop and
  keyboard Check status, active pending review and draft/transcript exclusion
  proved. Complete short desktop/mobile/reduced-motion rerun **pending**;
  fixture focus defects were repaired, no false full browser claim.
- Actual earlier test-owned Chrome process trees remained after parent
  termination and contributed to host contention. Identified layout-owned
  profiles cleaned without touching user/unattributed browsers. New fixture
  helper starts an exact unique-profile child-only Windows job suspended,
  attaches before resume, then terminates only its own job and verifies root
  handle plus zero active descendants within bounded cleanup. Actual native
  unrelated-child-isolation and invalid-executable tests 2/2. Exact snooze
  retry closure initially unverified, later absence confirmed; successful
  real Chrome start/closure with final helper still open. Source-only QA
  improvement, no production authority change. [Activity and QA](docs/studio-activity-layout.md).
  Nov 27/28 further actual evidence: first browser reached and rendered the
  exact 10-minute snooze; body completed but owned root close timed out.
  Separate later graceful-CDP close attempt failed first review readiness;
  Browser.close acknowledged, 11 total/zero active after forced fallback,
  root exit 0 but wait 258. Both exact profile/PID postchecks confirmed absent,
  with original markers intact. New bounded graceful request, strict joint
  closure and primary body-error preservation passed six focused native
  synthetic/boundary tests. Still no whole snooze/rejoin or complete layout pass.
  Combined isolated wheel from committed `a31dd3084046e7fc0ede261065d482edd853a61a`
  built offline, 224 runtime files byte-identical, all 47 selected wheel
  imports/tests passed (111.848s), archived V8 Studio controls and voice-wire
  fixture passed. This closes the selected package gate, not full browser UX
  acceptance.

## Exact Google Sheets reads and optional Quick start

- Eighth implemented connection family, separate Google Sheets read-only
  admission (distinct sensitive OAuth scope and verified subject, finite
  expiry, exact admitted spreadsheet allowlist; existing Workspace untouched).
  Literal metadata or one quoted GRID tab's bounded A1 rectangle, exact
  file/tab/offset, ≤200 cells, typed **user-entered** literal values/formula
  source, no calculated values, evaluation, links, implicit ranges or write.
  Exact review, provider identity, fixed GET, grant recheck, receipt hash/time,
  explicit omitted/truncated/no-entered-value and non-atomic snapshot limits.
  Protected owner desktop OAuth PKCE/loopback with two identity/metadata
  reviews and final CAS; actual new consent not performed.
- Real third Chromium fixture: seven independent saved grants, wrong
  spreadsheet refused before model/provider, exact range review, escaped
  formula/markup in saved Activity, offline zero model/network, exact
  cancel/confirm local removal, peer grants unchanged and fresh Canvas read.
  Four loopback Sheets GETs, zero real calls/carrier sends. Earlier two
  review readiness timeouts preserved, third passed bounded wait. 26 Sheets
  focused and 95 final cross-provider tests pass; no live Google consent.
  [Sheets adapter and setup](docs/google-sheets-portable-read.md).
- New opt-in Quick start selects the exact matching, fresh, idle warm host
  **only if already active**, otherwise the existing cold path when no host
  is held. Busy/stale/mismatched/insufficient-lifetime host fails explicitly;
  no retry as overlapping cold or default change, no auto-host/service/consent.
  Two optional Start Menu definitions (normal/offline), prior entries intact.
  Six choice + existing launcher/warm liveness fixture checks: 48 combined;
  six copied owner protected-key fixtures include Sheets and offline key
  exclusion, PowerShell syntax/PlanOnly CPU+Vulkan pass. Actual shortcut
  installation now verified: two exact new Quick start names, prior nine
  retained, **11** total, correct preferred/offline arguments and no
  reconnect, no shortcut launched. Combined `a31dd30` exact package rerun
  passed: 224 runtime files byte-identical, 47 selected packaged tests covering
  Sheets provider/setup/workflow, model preference, owner protected keys,
  Sheets setup launcher, reminder snooze and fixture-process ownership.
  No live provider, real owner reminder change or production deployment claim.
  [Quick start](docs/studio-model-preference.md).

## Warm lease continuity, cross-channel history and draft grounding

- Actual warm Studio got one true model answer then retired with
  `local-model-exited`; host ready and lease reset/cleanup verified, exact
  cause unknown. Reproduced real Windows status-file sharing collision with
  held host lock in fixture. Warm status now distinguishes transient read
  from invalid/host/lease/expiry terminal states; already-admitted exact
  binding may survive read collision only within original heartbeat TTL and
  absolute monotonic/wall lease expiry. No fresh admission or authority from
  cached proof; gateway revoke/erase unchanged. 14 fixture tests incl
  real collision, 42 combined focused launcher/draft/capability tests.
  Redacted liveness counters/reason in launcher before release. Actual
  same eight-turn native warm recheck completed, **2 observed transient
  reads and 2 recoveries**, `fresh-binding`, all lease/reset/cleanup proof.
  [Warm liveness](docs/studio-warm-liveness.md).
- Telegram-to-Studio continuity actual disposable HTTP + authenticated
  WebSocket fixture passes four independent runs: exact Telegram reply,
  local text display heard=0 (forged ACK ignored), interrupted spoken
  prefix only, private Company separation and normal history rejoin, exact
  outgoing channel and no action/approval/cross-route effect. Not actual
  carrier delivery or acoustic hearing. [Messaging](docs/messaging-channels.md).
- Actual cold-owned pinned local model normal/grounded corrected name and
  direct absent inbox/mail/calendar requests; latter 296–844ms elapsed, zero
  model time. Original 8/8 grader missed draft inventing 10AM, prior discussion
  and signature; preserved source, corrected strict **7/8**. v27 instructions
  and literal unsupported time/date/amount/prior-agreement/address/signature
  guard mitigate this specific demonstrated quality fault; no claim of
  complete semantic proof. Actual v27 warmed full suite **7/8**: unverified
  draft was withheld rather than shown, still useful-draft quality failure;
  three direct statuses 204–422ms, zero model time and correction accurate.
  Scoped local composition v3 then passes the original failed draft and
  an exact 10AM/signer holdout in final native Studio **2/2**; two earlier
  compact versions rejected, raw synthetic evidence retained. One model-only
  null-action schema for self-contained wording; existing review/send and
  context-referenced requests keep normal path. Still no universal semantic
  quality/human claim. Warm host seven exact slot resets and clean shutdown.
  Frozen wheel gate: **217** byte-identical runtime paths in final exact
  snapshot. Pre-composition warm/draft package 105 tests passed; initial
  v3 package 68/69 passed (one addressed-draft check-in idiom false positive).
  Final source and exact package three focused correction/authority tests
  passed, including genuine active-work claim still withheld, malformed
  retained input rejected and null-action-only schema. Full revised guard
  corpus recheck subsequently **passed** on the exact final wheel (5 tests,
  including the original 156/156 claim checks; 2256.117s under severe host
  load). No broad native semantic claim. New isolated free build environment
  pins cached setuptools 84.2.1 to avoid repeated build dependency setup.
  Ordinary questions,
  actual draft wording and reviewed external work remain separate.
  [Model evidence and grounding](docs/local-capability-disclosure.md).

## Local recognition resilience and expression cue ordering

- Native Vosk startup reproduced previous five-second wall deadline under
  synthetic scheduling delay and one-core/12-process contention despite
  low native active CPU; original owner failures' precise cause not known.
  Move native decoder construction to existing exclusive recognition worker,
  bound total wall time to 30s and active native thread CPU to 5s, fixed
  silence workload, late-ready/close/cancel fence; fixed sanitized state,
  elapsed and reason. Control/text remains usable while preparing.
  Final native disposable BrowserVoiceLab matrix 5/5 ready, baseline
  430–481ms, extreme eased before terminal 24.28s, injected delay 7.97s;
  earlier 20s hard-bound stress failure preserved. 38 focused tests pass.
- **Actual owner-offline warm recheck passed**: launch 3047ms, authenticated
  control 78.0ms, native recognition ready 3142.8ms (reason null), four
  pinned voices, local exact reviews/reminders and work-media offered; no
  carrier/external execution, owner input or provider request. Stop verified
  lease reset and all three endpoint roles closed in 109ms, exit zero. This
  is actual readiness, not physical audio or heard conversation evidence.
  [Recognition startup](docs/studio-recognition-startup.md).
- Provider-neutral expression cues now bind one provider session and
  monotonic measurement/window/captured-age; regressive, duplicate, stale
  and restarted-session results cannot overwrite fresh observation. Final
  atomic read may use only a newer still-current authorized cue from the
  same binding/session, otherwise neutral; failures and opt-out do not
  affect task authority. Preserve explicit preference priority and original
  thresholds. 34 component, 53 browser/profile/eval and 12 phone analysis
  tests pass, plus 8 repeated matched failing-pair rechecks. Provisional
  regression documented, not dismissed; final corrections verified. No
  Hume live calls, actual audio/handset, clinical or human comfort claim.
  Frozen wheel **217** matching runtime paths and **129** distinct
  targeted package cases passed across the original run and a corrected
  work-speech fixture rerun. The initial 10 failures concerned a disconnected
  fixture asking for Calendar work after the local capability guard; the
  corrected fixture explicitly declares a fail-on-dispatch connector and
  all 13 work-media tests pass against the identical wheel runtime. No
  authority was broadened to make tests pass.
  [Expression adapter](docs/expression-adapter.md).

## Responsive onboarding, native shutdown proof and model study

- Original approved CAD/hand, speaker/mic and rhythm images unchanged;
  mobile sticky Continue/Back, safe-area and keyboard scroll margins, fresh
  stage scroll/focus, compact short-phone proportions. Actual 26 Chromium
  views across six sizes including 320×568: visible mobile CTA 5/12→12/12,
  entire new illustration 8/12→12/12, actual mic test/first rhythm option
  visible, reduced motion and keyboard/simulated safe inset. Desktop and
  mobile screenshots inspected, existing full Studio UI fixture pass.
  [Responsive setup](docs/studio-onboarding-responsive.md).
- Native owner Studio shutdown now proves selected IPv4/IPv6 listener
  absence or explicit refusal, not any nonzero socket status; reaps owned
  children first and waits boundedly for successive absences. Actual owner
  offline recheck authenticated four stock voices, exact local review and
  reminder availability, no carrier/external execution. First launch had
  unverified cleanup; second all children reaped, model listener released
  after 3.016s confirmed, both others absent. Recognition still unavailable
  on that run; separate fault investigation underway and no mic-ready claim.
  25 focused launcher tests; [shutdown proof](docs/studio-shutdown-verification.md).
- Pinned Qwen3-4B Vulkan self-speculative n-gram study rejected, not runtime
  enabled: 17 rows per arm, same 14/17 grades, warm median 5.735s→6.438s,
  paired 12 successful warm turns +179.5ms/+2.53% slower, native draft
  accepted 43/240 (17.9%). Original report and corrected log parser analysis
  retained; no extrapolated latency or human quality claim. Six driver
  fixture checks. [Measured negative study](docs/local-ngram-recipe-study.md).
  Frozen package: **217** byte-identical runtime paths, **31** archive
  launcher/benchmark tests (3.297s) and actual archived Studio UI fixture
  regression passed. No model/runtime speculation promotion, live provider
  or spend.

## Scoped Slack reads and honest disconnected dialogue

- Seventh implemented connection family: separate Slack bot grant for one
  exact public member channel's metadata or one bounded recent-history page
  (maximum 15). Exact provider identity, header scopes, workspace/channel and
  current grant/review checked; no search, write, join, DM, private/shared
  channel, auto-refresh or cursor traversal. Identity-only `auth.test` POST
  and fixed GETs; observed Retry-After cooldown is process-local, not durable
  commercially scaled quota enforcement. OAuth host boundary has finite
  state, confidential-client exchange and exact registered HTTPS callback;
  actual approved app and trusted receiver/consent remain gates. No live call.
- Actual Chromium fixture: six independently saved grants, unadmitted
  channel refused without model/HTTP, exact read review (2 identity POST,
  3 GET, one history page), inert Activity, privacy/offline suppression,
  removal cancel/confirm and fresh peer Canvas read. Seven-card directory
  desktop/390px proof incl honest HTTPS setup dependency; no false setup or
  horizontal overflow. 26 isolated and 16 focused workflow/directory/key
  tests; 85/86 peer regression then the one offline-phrase case passed
  with explicit offline wording restored. Ruff/Mypy pass. See
  [Slack read adapter](docs/slack-portable-read.md) and
  [owner setup](docs/slack-owner-setup.md).
- Direct local-only inbox/availability/mail/app requests now disclose the
  host-proven limitation without a model call. Model-generated ordinary
  conversation and actual literal draft wording stay distinct from an
  externally reviewed payload; v26 instructions, existing completion guards,
  no-action inference guard and configured-route boundaries retained.
  156/156 untrusted-model guard cases preserved with an explicit
  non-dispatchable configured fixture, plus separate no-connector checks.
  Targeted 10 repaired review/progress/draft/contact tests passed. Native
  model quality remains separately measured; no live external effects.
  Frozen integrated package verified **217** byte-identical runtime paths
  and **117** targeted tests (202.053s), including exact Slack grants/reads,
  provider-free dialogue, current reasoning instructions, original claim
  corpus and copied Windows protected-key launcher. Earlier Telegram-related
  broad source regression finally passed all 657 checks; separate browser
  evidence remains fixture-only.
  [Local capability disclosure](docs/local-capability-disclosure.md).

## Consistent expressive work and reminder speech

- Opt-in work progress and saved results now use the same compatible pinned
  Pocket stock voice as primary dialogue, rather than switching to system
  speech. A separate one-use work-media grant binds exact host text,
  session/generation/action and fresh lease/receipt, with provider, protected
  revocation and privacy checks. No primary playback/approval acknowledgment,
  provider action, second model call or ambiguous partial replay. Stop and
  opt-out retire speech, not running work. Local reminder result uses exact
  active reviewed schedule with explicit local-only notification limits.
- Actual muted Chromium and native Alba Pocket: Calendar fixture progress
  and result first PCM 101.4/137.8ms, browser start 155.8/188.7ms; one exact
  in-app-reviewed local reminder first PCM 115.2ms, browser start 156.4ms,
  complete 204,480-sample media and worklet drain. Prior incomplete reminder
  preserved, not accepted. Opt-out, Stop and unchanged conversation history
  verified. Physical hearing, human comfort and actual external actions not
  established. Source regression **195** plus two focused supplemental
  authorization/ownership tests passed; both Node suites and Ruff passed.
  Frozen wheel verified **211** byte-identical runtime paths and **52**
  distinct targeted package tests (32 successful tests in the initial
  invocation, then 20 correct text-display/pronunciation tests; two mistyped
  module names in the initial invocation were loader errors, not test cases).
  Both archived Node contract suites passed.
  [Work speech and evidence](docs/studio-expressive-work-speech.md).

## Private Telegram fallback and dedicated route worker

- A separate bounded Telegram-app transport connects the shared assistant,
  persistent context, exact action review and verified results. No carrier
  number change, public listener, automatic bot creation or paid broadcast.
  Explicit five-minute private owner pairing, bot identity verification,
  encrypted finite local admission, durable cursor/lease/dedup, exact sender,
  reply-to and route fencing. Missing or retired grants cannot send. General
  and dedicated worker claims are isolated; persisted accepted receipt
  recovery does not resend, and ambiguous submission stays uncertain.
- Actual disposable provider-shaped HTTP verified two-turn shared context,
  exact accepted message ID/body proof, owner reply-to approval, wrong/plain
  approval rejection and one verified Gmail fixture send with exact Sent
  recipient, subject and body. Duplicate approval, crash recovery, old carrier
  task exclusion, per-chat pacing and old-offset recovery exercised. An
  owner-referenced native reply proves a provider-observed reference, not
  physical handset receipt. No live Telegram, Google action, new account,
  credentials, money or native carrier evidence.
- Protected Windows `pair`, `run`, `revoke` launchers reuse the opt-in pinned
  local warm model without loading carrier keys/public ingress. Real owner
  bot, explicit pairing and device-observed conversation remain gates.
  Frozen wheel verified **210** byte-identical runtime paths and **224**
  targeted package tests (397.243s under concurrent local verification);
  two focused source rechecks also pass, including general-worker exclusion
  across the exact review/action path and persisted acceptance recovery.
  Ruff and Mypy checks passed. The current original SMS uncertainty and
  later 403 were not retried.
  [Telegram owner launcher and evidence](docs/telegram-owner-launch.md).

## Searchable connection directory in the actual Studio

- Consolidates repeated provider rows into a compact grouped searchable
  directory (Work & planning, School, Developer), honest Saved authorization,
  Needs setup and unavailable states. Google account plus five independently
  implemented read-provider families; Workspace groups Drive/Docs. No
  invented provider tiles or live reachability claims. Exact local removal
  review and host-only Notion/To Do inert setup guides reuse actual controls.
- Host metadata-only projection omits subject/workspace/tenant/resource
  identifiers, secret paths or provider content. Private/Company, mute,
  crew/offline/end clear the directory and old search/guide/removal state.
  No provider calls or new authority. Actual Chromium 1440 and 390px:
  search/saved/setup/empty filters, five saved fixture grants plus one
  setup-needed, both guided paths, removal cancel, context/end purge and
  zero horizontal overflow. Screenshots inspected. Legacy mock UI plus
  actual individual GitHub, Notion, To Do exact review/revoke/peer browser
  paths pass after directory change. [Connection directory](docs/studio-connection-directory.md).
  32 focused source checks and 4 projection cases pass; frozen wheel
  **207** byte-identical runtime paths and **67** targeted package tests
  (54.234s). No model, live
  provider or carrier, $0.

## Guided Notion and Microsoft To Do owner-local setup

- Notion exact loopback OAuth callback, provider-native page picker, expiring
  state and Basic-auth exchange; separate read-content-only/no-template
  portal review, verified bot/workspace/owner and exact page metadata before
  and after final local review, encrypted grant CAS, finite expiry and no
  automatic token refresh. Actual synthetic local callback/HTTP + protected
  DPAPI wrapper fixtures: 32 Notion tests, 16 setup/launcher checks. Official
  docs do not independently prove this portal accepts HTTP loopback or can
  introspect absence of write capability; real registration/consent remain
  gating. [Guided Notion setup](docs/notion-owner-setup.md).
- Microsoft To Do desktop public-client authorization-code PKCE/OIDC,
  exact callback, fixed issuer/JWKS and cryptographically verified RS256 ID
  token via pinned PyJWT optional dependency already present in environment,
  exact user/tenant/Graph scopes, opaque access token, owned selected list
  metadata and final digest/expiry/CAS. Actual disposable local callback,
  synthetic signed token, fixture Graph metadata and DPAPI launcher tests;
  36 To Do tests, 3 copied Windows setup wrapper checks. No new package
  installation, no real app/consent. [Guided To Do setup](docs/microsoft-todo-setup.md).
- Normal Studio Windows wrapper unlocks only configured Notion/To Do
  independent encryption keys from existing process or CurrentUser DPAPI;
  other four provider key semantics retained. OAuth/client/token/carrier
  ambient secrets aren't sent to its child; offline bypasses provider key
  loading. Four actual copied-wrapper fixture checks, seven combined To Do/
  Studio launcher checks; warm/cold shortcut plan preserved. Setup itself
  passes the frozen wheel gate: **206** byte-identical runtime paths and
  **107** targeted packaged tests (57.447s), including actual copied DPAPI
  wrapper fixtures. Setup itself
  opens no owner session, creates no real grant/key, performs no live OAuth
  or provider request and spends $0. Both require real portal registration,
  exact owner consent and live reviewed read evidence; not yet connected.

## Expressive pronunciation guides and a rejected local timing cue

- Saved literal pronunciation guides no longer force an otherwise compatible
  local Pocket reply onto system speech. Negotiated immutable Unicode spans
  bind exact current original text and host-transformed ranges, no arbitrary
  browser text, guide splits or altered written receipts. Unmatched names
  retain the stock voice; conflicting ranges, stale context, preview and
  interruption are fenced. Actual pinned Pocket + muted Chromium: matched
  George sample original vs guided Zoë/José Luis retained all 39 written
  characters (first PCM 111.5/135.3 ms), real guide preview, unmatched name,
  0.9x buffered path, and mid-range stop heard=0. Five synthetic clips preserved
  for listening; no human pronunciation quality claim. 145 integrated
  source tests, 12 focused + full JS contract. Frozen wheel **203**
  byte-identical runtime paths; **130** targeted package tests (60.001s)
  and archived browser JS contract pass. See
  [expressive pronunciation](docs/studio-expressive-pronunciation.md).
- Local word-timing adaptation study rejected before deployment. Actual
  192 Vosk cases, 16 matched source clips × 12 conditions; 0/48 authored
  repeated-gap positives changed and 0/144 neutral conditions changed.
  Clean calibration itself insufficient; mono source ambiguity unresolved.
  No runtime integration, no lowered gate, no raw real audio/derived personal
  scores. [Negative study](docs/local-word-timing-study.md). $0, live Hume
  and physical listening still open.

## Notion and Microsoft To Do independent read providers

- Shared closed operation registry now supports five independently admitted
  read provider profiles (Canvas, Workspace, GitHub, Notion, Microsoft To Do)
  in addition to the separately verified historical Gmail/Calendar connector.
  Common exact-input/admitted-target/receipt hooks, distinct protected keys,
  owner and provider epochs, revoke cleanup, selection and offline isolation.
  No blanket provider scopes or inventory claims. See
  [Notion](docs/notion-portable-read.md) and [Microsoft To Do](docs/microsoft-todo-portable-read.md).
- Notion verifies exact bot/workspace and admitted page UUID before/after;
  bounded direct top-level text with explicit omissions, full exhausted
  pagination, no unknown page/link/body instructions reaching the model.
  Signed SMS and actual Chromium fixture: four simultaneous saved grants,
  unavailable page denied without model/HTTP, exact reviewed 5 GETs, inert
  Activity content, offline hidden result with unchanged admissions, cancel
  then confirm local removal, old data purged and new peer Canvas read.
  `.vance/studio-notion-browser-20261127-000733/report.json`.
- To Do verifies exact delegated tenant/principal and explicitly admitted
  list, resolves one exact literal name/ID and bounded task metadata; no
  bodies, writes or attachments; truthful partial catalog and time-zone
  source retained. Actual Chromium fixture: three simultaneous grants,
  wrong list zero model/HTTP, exact reviewed seven GETs, separate limited
  catalog six GETs with partial receipt, inert title, offline isolation,
  cancel/confirm removal and fresh peer Canvas after rejoin.
  `.vance/studio-microsoft-todo-browser-20261127-001325/report.json`.
- 265 broad source checks, 63 additional focused checks, 25 To Do targeted
  cases, Ruff/narrow mypy/PowerShell checks passed. Both actual browser
  rehearsals and frozen staged wheel **202** runtime path byte parity;
  **327** targeted packaged tests passed (84.618 s). Both actual browser
  reports use disposable loopback provider fixtures only. No real token,
  consent, provider/hardware/handset effects, or spending. Live OAuth
  registration/consent and exact account/list/page admission remain
  unverified; guided host-only setup work in progress. Scope is read-only,
  not 100+ live apps. Continue voice/connection setup and free messaging
  fallback alongside native-phone dependencies.

## Stock expressive voices and exact text-only conversation continuity

- Actual private Pocket stock voice choice now appears in Studio. Audio
  setup plays a live local reference and stops on navigation; workspace
  Preview, Use this voice, and Reset are independent of wording and the
  system voice. George plus optional hash-verified public Alba, Anna and
  Marius; no cloning or runtime downloads. Actual native Pocket/Chromium
  sample, cancellation, save, selected dialogue render, rejoin, missing
  optional asset fallback without changing stored choice, reset, and
  390px mobile width passed. Actual single-renderer 24 matched clips:
  median first PCM George/Alba/Anna/Marius 148.5/117.5/140.5/109.5ms,
  Vosk exact 6/5/4/1 of six. George remains default. Recognizer-only,
  no human listening or carrier evidence. See [stock voices](docs/local-stock-voices.md).
- Text-only Studio replies were previously displayed but not retained as
  assistant context. Separate authenticated exact display acknowledgment
  persists only current action-free, fully displayed text with distinct
  `displayed` state and heard=0. Consequential proposals and heard-prefix
  approval/receipt rules remain separate. Actual Chromium verified two
  visible turns including context-dependent follow-up; hidden, stopped
  and altered displays rejected, reminder review remained unapproved.
  Scoped/rejoin/offline and contention unit tests pass. See
  [displayed-text contract](docs/studio-text-display.md).
- Frozen staged wheel verified **196** byte-identical runtime paths and
  **145** targeted package tests (61.884s), including exact speech/media,
  display continuity, offline owner, local review, warm launcher, and
  saved preferences. The tracked Vosk grader reproduced all 24 scores.
- Previous checkpoint optional warm host shortcuts installed and exact
  per-user link targets/arguments verified (nine total, existing five
  preserved); actual installed device is Vulkan matching existing Studio.
  No host, Studio, or automatic service started. Full handset, live
  provider reconsent, Hume and physical listening gates remain open; $0.

## Private offline owner projection, connection removal and optional warm model

- Normal Studio's saved read connections now have an exact local removal
  review, cancel, and confirm. Actual Chromium repeated the exact GitHub
  five-GET fixture, cancelled removal without change, then confirmed; local
  tombstone and purge, session exit, and fresh peer Canvas review passed.
  No additional provider HTTP or remote consent change. Five focused tests;
  actual report `.vance/studio-github-local-removal-final/report.json`.
  See [the removal contract](docs/local-read-connection-removal.md).
- Explicit owner-offline now starts even with connected provider mirrors,
  without constructing provider managers, loading secrets, claiming old
  work, or retrieving imported/unknown facts. Same-session conversation,
  explicit owner facts, exact local reminders and local-only briefing work;
  connected status, private home drafts and check-ins remain unavailable.
  Actual Chromium verified three preserved grants, hidden old receipt and
  pending operation, approved local reminder, separate Company controls and
  fresh online rejoin. Ten focused tests (including direct WebSocket bypass)
  and 158 related source tests passed. See [offline projection](docs/offline-owner-projection.md).
- Explicit separate warm Qwen host retains only pinned weights while idle.
  Actual matched bounded Vulkan runs: cold Studio launcher 62.063 s,
  warm 3.312/3.328 s; launch through first correct answer 74.891 s cold,
  48.360/51.438 s warm. First-turn prefill moves after the lease reset;
  isolated host setup 81.219 s, not eliminated. Actual slot erase/idle,
  unique leases/closed ports and process cleanup proved. Prior synthetic
  marker absent in fresh session; uncertainty-language heuristic failed
  and raw text was unrecoverable, not a passed uncertainty grade. Cold
  remains default; no autonomous startup. Explicit owner wrapper and
  optional matching Start Menu shortcut plan, 48 tests and copied-wrapper
  fixture checks. [Warm mode and evidence](docs/studio-warm-model.md).
- Optional local clock-only prompt compaction retains full instruction
  semantics: 34 matched actual warm turns, 7/8 crew and 7/9 owner in each
  recipe, no raw critical false success, wrong action, or dispatch. Modest
  measured median savings; broader compaction rejected for degraded quality.
  Exact briefing schedule status now bypasses model with 16 actual isolated
  reads (42.7/44.6 ms median, 61.1/50.5 ms p95), journal freshness checks,
  voice/SMS result refresh, and no provider/briefing job. 80 final related
  tests plus 42 earlier status regressions. See [measurement](docs/local-dialogue-performance.md).
- These are actual local/browser/fixture results, not live phone, Google
  reconsent, carrier, Hume, or physical listening acceptance. $0, no owner
  grant mutation, no public ingress. The frozen staged wheel had all **195**
  runtime paths byte-identical to source and **227** package-level targeted
  tests passing (77.390 s) in the isolated archive/wheel import, including
  the new offline, removal, warm, briefing, local speech and provider peer
  paths. Next: in-session public stock voice
  choices and displayed-text continuity; extend independent read services
  and prove actual actions after owner/provider access is available.

## Live carrier support evidence — November 26/27

- Read the exact existing Bandwidth case by the saved Gmail thread in the
  owner's signed-in web session despite expired API consent. Human reply:
  free Build is self-service; they cannot directly change its account or
  provide human account assistance. They referred to Synthi/docs, mentioned
  upgrade (not authorized). Latest automated follow-up says Waiting on you
  and warns of automatic closure. No technical fix/outbound eligibility
  confirmation. No new ticket, reply, SMS, changes or spending. Private
  sanitized original record and unsent follow-up saved; owner notified;
  the previously unread thread was opened and temporary tab closed.
  [Carrier evidence](docs/bandwidth-provider.md#november-26-existing-support-thread-disposition).
  Original uncertain and 403 journals intact. Continue $0 local gates;
  same-case self-service guidance or another actually free authorized
  transport may be considered, never claim live handset from this evidence.

## Third read provider and exact offline saved-fact management

- GitHub now joins Canvas and Workspace via shared closed read-provider
  registry, separate protected grant/admission, exact OWNER/REPO and issue
  or PR number, stable numeric identity/repository pin and reviewed GET-only
  executor. Signed SMS fixture and actual Chrome: three saved authorizations,
  unadmitted repo denied without model/HTTP, exact issue review, five real
  loopback GETs (identity, repo, issue, repo, identity), natural verified
  receipt and literal title/body only in activity. Revoke purges GitHub
  result and ends session; same peer admissions survive and fresh Canvas
  GET after rejoin. Repo metadata/PR path, expiry, stale mirror and late
  body/replay tests. No live token or GitHub account/permission setup;
  public GETs cannot prove live token scope. No repository code or writes.
- Human-readable saved source views for GitHub issue/PR/repo, Drive metadata
  and Docs first-tab text; all literal DOM text, no markup/links activated,
  exact structured technical receipt remains. Actual GitHub and Docs Chrome
  source preview and revoke; no raw body in model context.
- Normal owner Studio saved facts now supports exact Add/Edit/Forget locally,
  without handset. CAS binds current account/context/record digest/request;
  stale overwrite refused, old queued signed memory tasks fenced by new
  conversation scope. Save preserves stored history; Forget explicitly
  confirms existing account-wide conversation-copy cleanup (including
  Company history), other facts and external/audit/backups separate, ends
  session. Real Chrome edit/add/stale overwrite/cancel Forget/confirm/rejoin;
  two saved events, one forget, no external action or old conversation text,
  other fact retained. Nine focused tests. Desktop conversation sticky
  while browsing settings, mobile form 390px no overflow. No owner data.
- GitHub provider 43 related tests, integrated host suite 133 pass, targeted
  migrations/owner launcher keys/reply guard and type tests, browser evidence
  `.vance/studio-github-browser-final/report.json`,
  `.vance/studio-memory-edit-browser-final/report.json`.
  [GitHub record](docs/github-portable-read.md),
  [local memory record](docs/studio-memory-and-admissions.md).
- Frozen package: 192 runtime paths matched archived sources exactly;
  152 targeted packaged tests passed (98.590s), with previous 133
  integrated source suite and actual browser proofs. All root memory, UI
  and provider static checks passed. No real owner facts or grant changed.
- Live Bandwidth case read is still gated: browser access host unavailable;
  last Google support-thread recheck required reconnect. No new reply
  evidence or repeated SMS. Compact no-tool/local prompt v1 failed raw
  completion and local planning holdouts despite some speed gains; do not
  ship; narrower clock-only comparison isolated and unpromoted. $0.
- Next: safe offline normal context with existing connected grants but no
  provider credentials, scoped truthful briefing schedule status, explicit
  warm local model across bounded private joins, then more real integrations
  and live owner/participant/Hume/native messaging evidence when available.

## Independent read grants, private saved facts, and longer-thought capture

- Canvas and Workspace now have distinct monotonic provider admission
  epochs; task/context epoch remains a conservative cross-channel fence.
  Legacy grants cannot be rebound to a new epoch. Protected grant and
  shared admission mirror must agree at planning, approval, dispatch,
  result presentation and startup. Explicit revoke, identity/route change,
  STOP, provisioning and disable/re-enable fence admission. Old peer tasks
  may require fresh review after global epoch changes; the peer grant remains.
  Actual Chromium: two saved authorizations at once, exact Canvas/Drive
  reviews, two Canvas GETs and three Workspace GETs, one revoke clears
  its result and ends old session, rejoin fresh Canvas read. No replay,
  Gmail/carrier/live provider calls. Disposable fixtures only.
- New owner-started Windows reminder monitor: generic due cue from exact
  local reviewed journal with no writer, notification, amount/count/body or
  provider; quiet/private/mute/epoch/file/desktop fences. Independent
  processes see same cue and leave journal unchanged. Native Tk controls
  and five Start Menu shortcuts verified; the fifth monitor shortcut is
  inactive until explicit Start. Not a service or physical delivery proof.
- Studio Company & memory now shows bounded current-context saved facts,
  last saved time and source class on explicit request. Provider-derived and
  erased copies excluded; context/mute/end clears presentation, normal and
  company never mixed. Actual Chrome synthetic owner: idle cross-channel
  scope switch, exact private correction/Forget, rejoin normal, DOM clears;
  mobile 390px no horizontal overflow. Normal fact edits still use the
  existing authenticated text command; no new mutation authority. Voice
  settings now expose saved speed, independent wording profile, and literal
  pronunciation save/preview/reset via existing controls, proven in Chrome
  and SQLite with no model/provider calls. Preview text not hearing proof.
- Endpoint: real Vosk matched 132 synthetic traces, 84 internal-gap cases,
  early cutoffs 48 to 18 (30 exact continuation rescues), zero added cutoffs;
  132 explicit patience decisions unchanged. Six of 48 complete cases add
  800ms; 42 unchanged. Eight real muted Chrome sessions verify two rescued
  speech turns, zero model/tool calls; first contention backlog failure
  preserved and retry passed. Experimental automatic end-of-turn remains
  opt-in. Mono acoustic cadence/speaker-confidence experiment rejected.
- Frozen package: 188 runtime paths byte-for-byte match, 130 targeted
  packaged tests passed (21.649s). Provider-focused 73, separate owner
  readiness 6 and prior broad 451 run passed after correcting two stale
  route-change fixtures to require rejoin; those two cases then passed.
  Combined memory/monitor/endpoint focused 49 passed, real browser
  and native Tk evidence included. No money or live provider effects.
- Evidence: [admissions and Studio controls](docs/studio-memory-and-admissions.md),
  [reminder monitor](docs/local-reminder-monitor.md),
  [endpoint timing](docs/asr-endpoint-quality.md).
  Next: third read provider (GitHub fixture first), model-driven voice
  latency, normal local memory editing and autonomous local workflow,
  actual Google reconnect, Bandwidth technical unblock/handset, native
  rich messaging, Hume eligibility and participant listening/analog tests.

## Owner offline launch, durable reminders, Workspace and transcript review

- Actual existing owner offline Vulkan startup/authenticated metadata
  (81.594 s) enables local exact review/reminders, external execution false;
  no provider keys/requests, owner messages or actions. Owned processes
  and ports closed, URL removed. New explicit same-identity Google reconnect
  launch (fixture: same subject/revision, wrong subject/revoke denied) opens
  existing PKCE only after user chooses, no fresh consent attempted; separate
  provider read remains required. `-Offline`, `-OpenBrowser`,
  `-RecognitionReview`, `-ReconnectGoogle` launch options and Start Menu
  shortcut installer with original V logo. Four shortcuts actually installed
  and verified, no session or consent started. No carrier worker.
- Exact local reminder review now binds actual owner date/AM-PM/offset or
  relative duration, not model-guessed time. Real Chrome scheduled corrected
  2099 proposal to owner ISO, all-day quiet held, independent due poll after
  quiet release, private/mute clears, normal/fresh rejoin, one acknowledgment,
  exact future cancellation. Durable separate table, no carrier schedule,
  audible alert or SMS, no provider effect. Missed-window expiry, atomic
  rollback, wrong scope/digest and default disabled tested. Bounded local
  runtime, not always-on delivery. Global owner epoch still fences prior
  local reminders.
- Independent Workspace encrypted grant lifecycle/three read operations
  (Drive prefix search/metadata, Docs first-tab projection), scoped planner,
  signed SMS and actual Chromium review. 3 disposable GETs for Docs including
  pre/post identity, correct literal body rendered inert in structured detail,
  no untrusted instructions in model, revoke clears result/replay. Existing
  Gmail grant and independent verified Google outcome preserved. No consent,
  real drive/school/provider account. Canvas+Workspace concurrent admission
  needs provider-specific epoch migration; prior provider retires safely.
- ASR: 1,056 actual local recognitions, corrected grading preserves raw
  transcripts and conventional attached AM/PM. Vosk 172/264 vs Whisper
  208/264 correct critical details, noisy-phone 26/66 vs 44/66; names 0/16,
  WER not uniformly improved. Vosk live gate remains. Actual opt-in local
  second-review Chrome captured incorrect France/friends; primary 172 ms
  after Finish, Whisper alternate correct at 1,234 ms. Only explicit Use
  then Send persisted correction, Qwen answered Paris (8.156 s model) and
  streamed Pocket. No auto replace/approval/late result or owner audio.
  12-trial sealed first-sentence prefetch negative end-to-end result kept
  unpromoted; no speculative speech. $0.
- Frozen staged wheel built on November 26: all 186 runtime paths matched
  their archived sources byte-for-byte. The first 939-case package run had
  two harness errors (archive omitted the tracked Gmail fixture; the sealed
  probe imported an unstaged helper). Restored the tracked fixture to the
  archive and made the probe use the existing pinned Studio process contract;
  the failed Gmail case and all three sealed probe tests then passed against
  the same wheel. The one opt-in native Whisper case also passed separately
  against that wheel. Across the run and focused repairs, 941 actual test
  cases passed; not a single uninterrupted green run. The repaired Pocket
  helper actually produced 29,760 frames at 24 kHz and closed its listener.
- [Commands and evidence](docs/local-voice-lab.md#owner-offline-launch-local-reminders-independent-workspace-and-better-transcript-review).
  Next: per-provider admission epoch (simultaneous Canvas/Drive/Docs,
  preserve task fences), local cadence/human comfort, broader workflow
  quality, actual Google reconnect/handset and native rich channels. Hume
  credentials/consent/retention/free entitlement, participant listening,
  offline analog and always-available acceptance still open. Goal active.

## Stream exact audio, recover interrupted local work, route another provider

- Shared Studio now streams generation-bound exact Pocket PCM to a bounded
  AudioWorklet; scopes recheck before and during media/drain, strict HTTP
  completion, no stale fallback or incomplete-range acknowledgment. Matched
  local browser signal median 918.5→388.4 ms (short), 1478.5→517.3 ms
  (Calendar); five per condition, interruption median/p95 4.8/9.6 ms on
  worklet, zero late nonzero samples/underruns. Actual strict Pocket Studio
  completed 90 chars then preserved 21 of a stopped turn; no extra finish.
  No acoustic/intelligible-word claim. Current CPU default unchanged; pinned
  Vulkan optional real Qwen warm median 9.008→5.602 s (n=4 each), all 10
  matched scenario turns passed. Full Vulkan Chrome/Vosk/Pocket run: exact
  speech arithmetic reviewed-submit→render 609.6 ms, zero model calls;
  Paris/Rome correction 11.078/7.415 s to render, 0.9 ms browser stop.
- Scoped read-only action detail across authenticated rejoin. Journal-only
  recovery settles expired ready work without reissuing; actual abrupt
  child exit after fixture Gmail submission ID led to uncertainty and zero
  replay. Exact saved verified receipt restores original observation time;
  wrong scope/revocation hide detail. Real Chrome rejoin/context change passed.
- Registry selects a bounded operation reference; actual serialized 1-app vs
  120-app fixture request identical 11,945 bytes, one allowed operation
  plus null (not 100 connected apps). Independent encrypted Canvas grant,
  protected lifecycle/epoch/revocation, course and assignment read contracts,
  shared SMS and actual Studio fixture review/receipt verified. Exact course
  membership then assignments: two GETs, no writes/SMS; revoke clears data.
  Live consent and real school identity binding remain open. Google-only
  owner path unchanged; Canvas-only fixture startup supported. Full Canvas
  + RBM egress not activated. [Integration](docs/integration-catalog.md).
- New read-only check of existing Bandwidth support thread returned
  `google-reconnect-required`; no newer reply verified, old acknowledgment
  archived. Original uncertain send/403 untouched, actual protected owner
  store unchanged, no new requests/writes to carrier. Need owner Google
  reconnection/consent or existing Bandwidth case access; actual saved-key
  Studio metadata is not live provider reachability. All owned runtime
  processes closed. $0. Batches A/B/C still open. Next independent work:
  ASR accuracy, measurable safe model responsiveness, Drive/Docs fixture
  adapter, broader connected work and local scheduling/recovery.
  Final staged-source wheel: 178 runtime paths exactly matched; 824 packaged
  regression tests passed (235.008 s). Three browser contract suites and
  real Chromium setup/Gmail rejoin/Canvas flows passed; 19 targeted mypy
  modules, Ruff/format, compilation, PowerShell parse and dependency checks.
  [Voice, recovery and reproducible commands](docs/local-voice-lab.md#incremental-exact-speech-local-activity-recovery-and-a-second-provider).

## Unified VANCE Studio and local owner review

- The approved onboarding now opens the actual authenticated shared
  browser assistant: mic/text, wording and voice settings, context,
  saved connection state, scoped activity and exact in-window review.
  Real Chrome desktop/mobile and fixture workflow proof passed.
  One-turn complete quoted Gmail correction retires the old payload,
  creates a fresh digest, and still requires a distinct explicit click;
  one fixture MIME submission and Sent-folder readback, no SMS. Calendar
  window, wrong/duplicate/stale approvals, context change, cancellation,
  revoked access and uncertain dispatch exercised. Natural foreground
  receipt/playback offers recheck the journal without new model calls.
- Actual Qwen/Pocket/Vosk crew Studio: two correct replies after
  15.109/7.875 s, browser audio start after 16.036/8.492 s, active
  playback stop at browser boundary 1.7 ms. Vosk misheard France as
  friends; reviewed correction recovered the question. No physical
  listening, carrier or live action acceptance. Existing owner saved
  protected grant startup/metadata handshake passed (74.0 s), no real
  owner utterance or provider request. Owner enabled/provisioned;
  scheduled worker Disabled, pending work/SMS 0, SMS allowance 0, no
  origin; all transient processes/ports closed. $0.
- Run local profile with `ops/run_shared_voice_studio.py` or explicit
  protected owner mode with `ops/vance-owner-studio.ps1 -Account YOUR_ACCOUNT_ID`.
  Bounded local session; next live step is owner testing one exact
  approved Google action and local listening. Next independent work:
  bounded connector catalog/second provider, streamed first PCM and
  ASR/latency, exact local-review reconciliation after interruption;
  Bandwidth 403, iMessage/RCS, live Hume and all A/B/C remain open.
  Final wheel: 172 runtime paths matched source; 699 packaged
  regression tests passed (221.945 s), eight launcher tests rechecked
  after type cleanup, both browser contracts, Ruff, targeted mypy,
  compilation and dependency checks passed.
  [Commands and evidence](docs/local-voice-lab.md#shared-vance-studio-and-exact-local-owner-work).

## Expressive speech in the shared assistant

- The authenticated shared browser lab can now render the actual
  assistant reply with optional local Pocket TTS; generation-bound
  exact text slices and completed-chunk acknowledgments preserve
  action authority, context, correction and interruption. The separate
  LFM3 demo is unchanged. Buffered chunks, not first-PCM streaming.
- One signed Calendar fixture read after exact delivered approval
  selected the verified receipt and rendered it locally (3745 ms,
  12.64 s audio); Vosk recovered the date, requested window, busy
  period and coverage. Real muted Chrome played two chunks, saved
  58 characters, then stopped a new turn with zero heard characters.
  112 packaged checks passed, 162 runtime files matched.
  Physical listening/owner integration and carrier still open. $0.
  [Evidence](docs/local-voice-lab.md#expressive-exact-reply-narration).

## VANCE welcome workspace concept

- Replaced only the welcome image: transparent workspace, hand-module
  CAD illustration, assistant feature labels and time, adjacent matching
  mechanical hand concept. The approved sound and rhythm PNGs are
  unchanged. Both subjects remain visible in the desktop portrait frame.
- Desktop/mobile setup artwork, transitions, audio device checks,
  preference, reload/revisit passed; asset unit tests and lint passed.
  No CAD/hardware capability claim, no paid services. $0.
  [Evidence](docs/native-voice-lab.md#welcome-workspace-concept).

## Refined industrial VANCE artwork

- Restored the earlier industrial editorial direction at owner's
  request without changing the UI. Refined the original speaker/mic
  and metronome images, replaced the welcome hardware concept with
  an illustrative software conversation on a conventional smartphone.
  Three edits generated 1122 x 1402, enlarged via bicubic export to
  1683 x 2103. Previous assets retained, not active.
- Desktop/mobile image loads, transitions, back/finish/revisit,
  input and speaker tests, cleanup and saved timing passed.
  Refreshed voice returned Paris; interruption had zero late
  schedules. Two asset tests and lint passed. No physical or
  provider test; $0. [Evidence](docs/native-voice-lab.md#refined-industrial-art).

## Photography-led VANCE design

- Replaced three AI-generated onboarding visuals with original design
  plates: an explicitly illustrative software conversation and approval
  example, an editorial diptych of real recording-studio photographs,
  and a real long-exposure mechanical metronome photograph. Voice room
  uses the studio photograph plate too. Source and license credits
  visible locally; editable vector sources and exported PNGs committed.
- All artwork and font loads, stage transitions/back/finish/revisit,
  microphone input, speaker scheduling, cleanup, preference and refresh
  passed on desktop and mobile. Voice answered Paris; no late schedules
  following interrupt. Two allowlist tests, lint/format, byte-identical
  live PNG/credit reads and closed source route passed. $0.
  Physical listening/unified onboarding remain open.
  [Evidence](docs/native-voice-lab.md#photography-led-design).

## Stage-specific VANCE artwork

- Three coordinated original PNG studies: transparent CAD concept,
  microphone and speaker, and mechanical metronome. Each setup stage
  has its own art and caption, with a 360 ms crossfade and reduced-motion
  fallback. All art loads locally; prior sculpture remains in voice room.
- Desktop and mobile Chrome checked all images and font loaded, correct
  visible/accessibility state, back, next, finish, reload and revisit.
  Input check, speaker scheduling, saved pace and mic cleanup passed.
  Voice fixture answered Paris; zero late audio schedules after interrupt.
  Asset allowlist contract tests (2) and lint passed. Physical audio and
  unified onboarding remain unverified. Idle lab restarted; $0.
  [Evidence](docs/native-voice-lab.md#stage-specific-artwork).

## Artwork-led VANCE Studio

- Replaced the SVG-led template with original imported editorial artwork,
  locally bundled IBM Plex Sans, a restrained cream/ink/vermilion palette,
  simplified numbered progression and native controls. Asset provenance
  and generation prompt are in ops/native_voice_lab/assets/README.md.
- Local HTTP allowlist serves exact PNG and WOFF2 bytes with correct MIME
  type and length; unrelated files stay unavailable. Two contract tests
  passed. Desktop and mobile browser fixtures checked actual image and
  font load, microphone input, test-tone scheduling, cleanup, saved pace
  and reload. Reloaded voice answered Paris; no late schedules after
  interrupt. Physical listening remains unverified.
- Restarted idle local lab to load new asset routes. Owner background
  and integrations unchanged. $0; persistent goal remains paused.
  [Evidence](docs/native-voice-lab.md#artwork-led-interface).

## VANCE Studio visual redesign

- Replaced the first voice onboarding layout with an original editorial
  studio: dark signal stage, warm paper surface, distinct type hierarchy,
  clear numbered steps, and a stable action footer. The sound-check
  illustration responds to measured input; rhythm preview reflects the
  selected preference. The welcome conversation is explicitly an example,
  not a generated reply. Revisit setup opens the full guide.
- Final desktop (1240 x 900) and mobile (390 x 844) Chrome fixture runs
  passed onboarding, input detection, speaker scheduling, mic cleanup,
  preference persistence and refresh. Reloaded voice answered Paris;
  interruption stopped two scheduled sources with zero late schedules.
  Physical listening and unified accounts/handset onboarding remain open.
  No paid services, provider changes or goal restart.
  [Design and evidence](docs/native-voice-lab.md#studio-visual-redesign).

## Guided voice onboarding and reload recovery

- The voice lab now guides users through welcome, audio checks and
  reply timing with a distinct VANCE interface. The private link
  survives reload in the same tab, and the live room shows mic level
  and device choice. Desktop and mobile Chrome fixtures passed.
  Refreshed-page voice returned Paris and interrupted without late
  playback scheduling.
- The existing desktop account chooser has a clearer welcome and
  connection controls. A synthetic Chrome bridge verified the
  controls, continuing to chat and reopening the chooser. Native
  backend execution on Windows hit the existing POSIX dependency.
  Integrated account, voice and handset onboarding remains open.
  $0. [Onboarding evidence](docs/native-voice-lab.md#first-run-onboarding-and-audio-recovery).

## Voice lab reply timing

- The local voice lab offers **More time to speak** and **Quick replies**.
  With the same synthetic question and 1.08-second pause, the new
  default submitted once and answered Paris. Quick timing submitted
  twice. Browser interruption cleared scheduled audio with no late
  scheduling in the next 750 ms.
- Smart Turn v3.2 and Vosk ran locally as an optional timing experiment.
  The transcript gate caught one overconfident audio prediction. The
  combined check took up to 4.8 seconds for the standalone short
  clips, so the standard lab uses the tested silence settings.
  Listening quality, room acoustics and live calls remain open. $0.
  [Timing evidence and commands](docs/native-voice-lab.md#give-mid-sentence-pauses-more-room).

## Audio-native browser lab

- LFM3-Audio-2B ran on this Windows PC using the existing signed
  llama-server. Four spoken synthetic turns shared session context.
  Median post-turn first PCM was 432 ms. Cancelling at the first frame
  took 110 ms to acknowledge. The client dropped late audio and the
  next spoken turn recovered.
- The local Chrome mic lab runs audio through the existing capture
  worklet and schedules the model's speech. A browser interrupt stopped
  both queued buffers and scheduled no additional audio over 750 ms.
  The lab has no account or tool access. Factual accuracy, vocal-cue
  sensitivity, independent listening and an actual call remain open.
  $0, owner service disabled.
  [Run and compare the lab](docs/native-voice-lab.md).

## Active increment — EVI architecture and Pocket TTS streaming

- Hume's EVI 3 combined audio and text generation with parallel
  reasoning. TADA is a separate Hume synthesis candidate. The
  documented Llama 3.2 dependency is gated and returned 401 without
  authentication. Moshi and PersonaPlex offer a full-duplex research
  comparison, with current Windows hardware still untested for it.
- A pinned Pocket TTS runtime streamed 10 synthetic replies through
  local HTTP using public, cached assets. Clock and Calendar median
  first signal was 187 and 226 ms. After phone-format conversion,
  Vosk recovered both Calendar times in five of five and Joe in
  three of five. No heard-audio or carrier test. Owner disabled, $0.
- Next, run Pocket and Kokoro through the same signed phone harness,
  grade first intelligible word, cancellation and contact read-back,
  and compare matched clips with listeners.
  [Research and reproducible probe](docs/hume-integration.md#reproduce-the-evi-experience).

## Active increment — neural phone playback and interruption

- Kokoro George and SAPI each played through six signed loopback calls.
  Both preserved the full clock audio, stopped for corrections and
  continued through brief backchannels. Median first complete word was
  1.96 s for George and 1.12 s for SAPI. George cleared corrections in
  0.83 s median. One active neural render cancelled without returning
  audio and took 1.23 s to exit.
- The current renderer stays in place. Verified phone-format WAVs are
  in the private workspace. All 80 related tests passed. Hume live
  access and actual handset playback remain open. Owner disabled, $0.
  [Signed comparison](docs/hume-integration.md#play-neural-speech-through-the-signed-phone-loopback).

## Active increment — Hume access and a local neural voice preview

- The metadata-only CLI checks Expression Measurement and Audio
  Decisions separately. Neither product has a local key. Unauthenticated
  endpoint checks returned 401 and sent zero audio. Hume remains an
  analysis sidecar. Vosk handles speech recognition.
- Three Kokoro voices rendered the same calendar reply locally.
  Vosk recovered the time and name after 8 kHz μ-law conversion for
  each and the SAPI baseline. The neural renderer exceeded one second
  to its first callback on this sample. The active owner voice is
  unchanged. Human listening and the signed phone playback trial are
  open. Owner runtime disabled, $0.
  [Hume connection and voice evidence](docs/hume-integration.md).

## Pilot launch priority

- The immediate dependency is Bandwidth's outbound Build HTTP 403.
  The owner approved the support request. Bandwidth acknowledged a
  submitted ticket on November 23. The request preserves the original
  request ID and asks for the minimum change on the free trial. The case
  number is saved privately. Bandwidth's technical response is pending.
- After access is confirmed, run one bounded owner handset session
  through Calendar, an approved Google action, a correction and
  receipt verification. Keep the original uncertain send untouched.
  [Support handoff](docs/bandwidth-provider.md#november-16-owner-handset-checkpoint).
- The current wheel matched all 160 runtime paths and passed the
  complete signed handset fixture with exact approval and uncertainty.
  Start the live run with a new greeting. Match acceptance, delivery
  and handset receipt before exercising Google.
  [Current rehearsal](docs/batch-a-evidence.md#launch-rehearsal-on-the-current-package).
- The local turn journal now collects the related action and outbound
  parts from one inbound receipt ID. The signed rehearsal distinguishes
  an uncertain action from a verified Google receipt. Handset delivery
  still needs independent observation.
  [Turn journal](docs/bandwidth-provider.md#read-one-handset-turn-and-its-related-sms-parts).

## Active increment — grow toward 100+ connected apps

- The owner reiterated 100+ apps as a product target. Gmail and Calendar
  have live pilot evidence. The portable executor still routes through
  one Google connector. Canvas and Discord have separate desktop work.
- A synthetic 100-app catalog with four operations each hit the planner's
  input guard. Offering four operations with the full reference still
  produced 224,734 bytes. A four-operation reference produced 15,553
  bytes. The fixture made zero network or model calls.
- Keep the full inventory outside individual model turns. Next, prove
  a second provider through a bounded shortlist and the existing
  permission, receipt and disconnect paths. Owner runtime disabled, $0.
  [Integration plan and measurements](docs/integration-catalog.md).

## Active increment — test ambiguous scope and privacy claims

- Added two unseen signed RCS conversations and a scope control to the
  wording benchmark. Both prompt versions misread all three initial
  packing requests. The retained build addressed the intended object
  in all three profiles when the object and its location were explicit.
- The prompt candidate claimed who could see an exported note without
  evidence, so it was discarded. The runtime stays on v25. All 69
  fixture messages matched their saved replies, with zero action proposals
  or Google calls. The retained package passed 93 current checks.
- The next replay should test a focused clarification or stated assumption
  where the referent changes the advice. Bandwidth outbound access and
  live iPhone RCS delivery remain open. Owner runtime disabled, $0.
  [Signed wording evidence](docs/wording-evaluation.md#check-the-effect-of-a-precaution-in-fresh-conversations).

## Active increment — keep the earlier advice through a correction

- Versioned wording examples now give Butler, Robotic and Friend distinct
  patterns for everyday advice. Current-turn instructions help the model
  preserve the roles and goal of earlier advice after an owner correction.
- In a signed RCS fixture with local Qwen, all three profiles applied the
  correct detail and mentioned a remaining risk. The previous build
  reversed all three corrections and gave absolute assurances. Two
  updated explanations still misstated or obscured how the risk changes.
  The styles remain similar in some turns. All 18 messages matched their
  saved replies, and the trial generated zero actions or Google calls.
- All 554 packaged checks passed. The owner runtime stayed disabled and
  spending was $0. Bandwidth HTTP 403 and iPhone RCS handset evidence
  remain open. See [wording replay](docs/wording-evaluation.md#replay-a-correction-and-an-uncertain-premise-on-signed-text).

## Active increment — restore a verified home send after worker loss

- Startup can recover an exact saved Gmail verification for a home
  message. The old approval clears and the link stays unconfirmed.
  A saved acceptance ID alone stays uncertain.
- Actual child exit and torn-WAL fixtures verified one original send and
  no restart or reconnect requests. `HOME STATUS` reports the saved
  Sent-folder evidence and keeps recipient delivery unconfirmed. All 581
  packaged checks passed. Owner runtime disabled, $0. Physical outage
  and live carrier gates remain open.
  [Receipt recovery](docs/company-offline-analogs.md#restore-a-verified-home-send-after-worker-loss).

## Active increment — recover a home send that stopped before dispatch

- The worker can settle a previously interrupted home send when the
  encrypted journal proves the same operation and payload stopped before
  dispatch. `HOME STATUS` says the draft is saved and needs a fresh review.
- The previous worker left this outcome uncertain after actual process
  exit and a detached torn-WAL replay. The updated worker recovered it.
  Reconnect sent nothing. One exact fixture send followed a new approval.
  All 579 packaged checks passed. Owner runtime disabled, $0. Physical
  outage and participant gates stay open.
  [Recovery evidence](docs/company-offline-analogs.md#recover-proof-that-a-home-message-stopped-before-dispatch).

## Active increment — bind queued Google read replies to their receipts

- The last SMS and native text dispatch check now includes Gmail and
  Calendar reads. A missing or changed receipt stops the unsent parts.
  Google disconnect clears cached receipt data, text and its fingerprint.
- Signed Calendar and Gmail fixtures reproduced three stale submissions
  on the previous package. In the updated runs the old text stayed local,
  a previously issued prefix kept its delivery receipt, and an unchanged
  legacy part kept its exact text and outbox ID. The package passed 704
  broader and six signed phone checks. Owner runtime disabled, $0. The
  saved Bandwidth 403 still gates live handset acceptance.
  [Read evidence](docs/receipt-grounded-replies.md#bind-queued-google-reads-to-their-saved-receipts).

## Active increment — retire delayed notices after separate Calendar updates

- Delayed confirmations now check for a newer verified version of the
  exact event. Separately reviewed updates count. Another event with
  the same title and a merely proposed update preserve the earlier notice.
- The previous Bandwidth and RCS fixtures sent the obsolete date. The
  updated fixtures withheld it and kept the verified update on its own
  route. The tied timestamp replay used the predecessor ETag. All 652
  broader tests passed, and 15 focused checks passed three times. Owner
  runtime disabled, $0. The saved Bandwidth outbound HTTP 403 still
  gates the real handset attempt.
  [Calendar notice evidence](docs/receipt-grounded-replies.md#retire-a-delayed-calendar-reply-after-a-separate-verified-update).

## Active increment — keep quotes readable in verified SMS replies

- Verified Google receipt texts and saved work status keep printable ASCII
  punctuation on the Bandwidth wire. Exact reviews and unsupported text
  retain the established reversible encoding. Persisted parts remain durable.
- The signed Calendar replay exposed literal backslashes around the title
  and a report that joined separate replies. The fixture now exposes each
  message and attributes the receipt to the verified action. It made one
  exact fixture Calendar write. All 551 packaged checks passed. Owner runtime
  disabled, $0. Saved Bandwidth HTTP 403 still gates live handset acceptance.
  [Wire evidence](docs/bandwidth-provider.md#keep-literal-punctuation-in-verified-receipts).

## Active increment — grade the beginning of a phone reply

- The signed local measurement now records the arrival of the packet at
  the decoder-aligned opening separately from the first packet and the
  complete first word. It checks the received reply hash against the
  actual synthesized bytes.
- Keep the original leading padding. Each lab-only shortening lost
  opening verification in both rounds. The final four baseline calls had
  median onset at 899 ms and a complete first word at 1,102 ms. All 106
  focused tests passed. Owner runtime disabled, $0. Saved Bandwidth HTTP
  403 still gates the live handset round trip.
  [Receiver evidence](docs/speech-pipeline-timing.md#measure-the-opening-before-trimming-phone-reply-padding).

## Active increment — distinguish OAuth client and grant failures

- A confirmed `invalid_grant` can disconnect only the Google credential
  revision that received it. Client setup and other HTTP errors preserve
  the grant and context. The signed RCS fixture reported the setup failure
  with zero Gmail sends and no second model call. The 940 related candidate
  tests and 210 final Google, privacy and RCS checks passed.
- Two live read-only rechecks refreshed the existing grant in copies and
  matched both original approved Gmail messages. The original owner
  database and configuration matched their hashes. Owner runtime disabled,
  $0. Saved Bandwidth HTTP 403 still gates the live handset round trip.
  [Token error evidence](docs/google-provider.md#distinguish-invalid-grants-from-oauth-client-failures)
  · [Live recheck](docs/google-live-evidence.md#november-23-read-only-refresh-recheck).

## Active increment — recover a recorded SMS throttling refusal

- The outbox can resume after worker loss when the exact authorized
  Bandwidth attempt has one HTTP 429 and no contradictory response or
  callback. The provider deadline, attempt cap and delivery and approval
  checks still apply.
- A separate process exited immediately after the journal commit. The
  previous wheel left the task uncertain. The new wheel resumed at the
  saved deadline and made one exact fixture retry. The full review case
  reached one verified fixture Gmail send after fresh approval. The 717
  related tests included signed STOP, expiry and callback conflicts.
- Live handset acceptance still needs Bandwidth outbound authorization.
  Owner runtime disabled, $0. See [recovery evidence](docs/bandwidth-provider.md#recover-a-recorded-throttling-refusal-after-worker-loss).

## Active increment — respect Bandwidth's retry deadline

- A valid `Retry-After` on HTTP 429 defers SMS for the affected provider
  account. Saved deadlines survive restart and are checked again after
  OAuth. A deferred reservation returns its unused attempt.
- In the signed-route runtime fixtures the previous package waited two
  seconds on a 45-second response and sent another task during the hold.
  The updated package resumed eligible work at the deadline, let an expired
  message lapse, and left the interrupted original uncertain. All 660
  related packaged tests passed.
- The dashboard check reached a browser access error. Saved Bandwidth HTTP
  403 still needs outbound authorization for the existing free route.
  Owner runtime disabled, $0. See [retry timing evidence](docs/bandwidth-provider.md#respect-the-providers-retry-time-after-throttling).

## Active increment — confirm unresolved named email recipients

- A recognized named Gmail draft needs a confirmed contact or an explicit
  address answer. A model-supplied address from a saved note or the message
  body cannot start the review. Text and voice reuse the delivered question
  and open a separate exact review.
- In matched signed RCS replays, the exact request asked in 0.11 seconds
  with zero model calls, compared with 17.28 seconds with one Qwen call.
  The new flow verified one exact fixture Gmail send after separate approval.
- All 696 related packaged tests passed. The local voice replay bound an
  address answer after acknowledged playback and opened an exact review.
- Owner runtime disabled, $0. Live handset acceptance still needs Bandwidth
  outbound authorization. See [named recipient evidence](docs/mail-recipient-review.md#confirm-an-unresolved-named-recipient-before-review).

## Active increment — ask for a usable email destination before review

- Text and voice apply Gmail's single-address check before creating a
  review. “Email Chen” can ask for the exact address and carry forward
  the original subject and body into a fresh review. The signed RCS
  replay used pinned Qwen3-4B and verified one exact fixture send after
  separate approval. It reused the exact quoted fields without inference
  on the address answer.
- Older invalid queued tasks stop before opening the connector. The
  Google connector rejects invalid destinations before credential use.
  All 528 related packaged checks passed. Owner runtime disabled, $0.
- Live handset acceptance still needs Bandwidth outbound access. See
  [destination evidence](docs/mail-recipient-review.md#ask-for-a-usable-email-address-before-review).

## Active increment — bind an email draft to a unique saved short name

- When a supported short name such as “Chen” matches one confirmed
  address, the draft uses that address and a separate exact review.
  Directory changes before proposal and contact expiry before dispatch
  still fence the action.
- The exact quoted draft took 0.09 seconds with zero model calls in the
  final signed RCS replay. The model drafted the open request in 22.64
  seconds. Both reached one exact fixture Gmail send after fresh approval.
  All 346 related tests passed. Owner runtime disabled, $0.
- Live handset acceptance remains open. See [short-name draft evidence](docs/mail-recipient-review.md#draft-to-the-confirmed-address-for-a-unique-short-name).

## Active increment — ask which contact shares a surname

- Authenticated requests like “Email Chen” check distinct recipients at
  either end of a saved name. An ambiguous surname opens a clarification
  before drafting, including if the second contact appears during inference.
- The previous local model proposed one guessed recipient. The new Friend
  and Butler replies asked in 0.09 and 0.06 seconds, without inference.
  Each test selected the exact recipient and verified one fixture Gmail
  send after delivery and separate approval. All 247 related tests passed.
- Owner runtime disabled, $0. Live handset acceptance remains open. See
  [surname clarification evidence](docs/mail-recipient-review.md#ask-which-person-when-a-surname-is-shared).

## Active increment — measure keypad stop through the phone receiver

- Sixteen signed fixture keypad stops reached local digital silence
  at 74 ms median and 82 ms p95 from the synthetic callback POST. Four
  used Vosk and Windows speech. The callback-to-clear median was 20 ms.
- The continuous reader resolved a receiver overflow in the first
  speech replay. The corrected runs verified another reply after Stop
  and preserved the independent scheduled task. All 86 related tests passed.
- Physical key-to-callback and handset playback remain open. Owner
  runtime disabled, $0. See [keypad render evidence](docs/process-audio-stop.md#measure-a-keypad-stop-through-the-phone-playback-receiver).

## Active increment — measure a reversible phone hold on an early wait cue

- The experimental hold stopped submitting new original audio earlier
  while the existing interruption gate still owned clears. Four matched
  local Friday replays brought the last original signal forward by
  29–108 ms. It went quiet 466–536 ms from caller onset.
- Seven controls completed playback in the wider replay. Two injected
  false cues expired after roughly 0.5 seconds, sending the full original
  reply in order with no clear or extra caller turn. All 77 related tests
  passed.
- The hold stays in the lab. Actual handset timing and the 300 ms target
  remain open. Owner runtime disabled, $0. See [measured hold evidence](docs/process-audio-stop.md#measure-a-reversible-hold-on-an-early-wait-cue).

## Active increment — run an early interruption observer beside signed phone audio

- The warmed decoder heard `wait` in the two overlapping Friday fixtures
  359–472 ms after the caller began across the original and repeated runs.
  Its first result preceded the existing clear receipt by 251–438 ms.
  The streaming path still owns all clears, caller turns and approvals.
- A forced stall displaced two pending prefixes. The corrected observer
  discarded the remaining queued prefix at clear receipt. It kept the
  existing repeat prompt. Both exact Calendar correction tests passed
  among the 122 related packaged checks.
- Owner runtime disabled, $0. See [signed timing evidence](docs/streaming-recognizer-comparison.md#run-the-warmed-decoder-beside-the-signed-phone-stream).

## Active increment — warm a decoder for early interruption commands

- On 35 paced synthetic inputs, the warmed prefix worker and streaming
  each recognized 12 of 14 intended commands, with zero false commands
  on 21 controls. Median worker readiness fell from 755 to 528 ms.
- On signed phone echo residuals, both Friday corrections yielded `wait`
  at 363 and 412 ms in the concurrent replay. The original gate still
  decides playback. All 120 related packaged tests passed. Owner runtime
  disabled, $0. The sustained 300 ms target and live handset proof remain
  open. See [warm decoder evidence](docs/streaming-recognizer-comparison.md#reuse-a-warmed-decoder-for-short-interruption-prefixes).

## Active increment — compare outgoing packet sizes on local phone playback

- The matched 40 ms and 20 ms replay passed all 20 call cases, including
  the jitter repeat. Receiving shorter packets saved about 3 ms at the
  median across interruptions and stretched uninterrupted renders by
  60–110 ms. The shipping size stays at 40 ms.
- All 61 related packaged tests passed. Owner runtime disabled, $0.
  The 300 ms sustained-stop target and live handset evidence remain open.
  See [packet-size evidence](docs/process-audio-stop.md#compare-20-and-40-ms-outgoing-phone-packets).

## Active increment — measure digital output from the local phone receiver

- The Windows capture distinguishes a draining playback queue from a
  queue reset. The matched tone left 389 ms of signal when allowed to
  drain and 49 ms after reset. The replay keeps original and replacement
  audio in different channels and checks the exact signed media payloads.
- All nine intentional interruptions rendered replacement audio. All six
  backchannel and noise controls received the complete original reply
  with no clear. The ordinary Friday correction's final original signal
  arrived at 879 ms median and 894 ms p95 from fixture onset. It stopped
  within 61 ms of clear receipt in those three replays.
- All five final-code smoke replays passed. The broad suite passed 477
  of 478 tests and exposed a fixture SQLite cleanup race. The fixed
  fixture passed 12 repeats and all 30 related packaged tests passed.
- Owner runtime disabled, $0. Physical output and live handset acceptance
  remain open. See [phone receiver evidence](docs/process-audio-stop.md#measure-output-from-the-signed-local-phone-receiver).

## Active increment — verify a stop before the first audio packet

- Distinct reply renders showed why the previous during-synthesis
  fixture counted a miss. In all three standalone corrections the
  receiver got the complete replacement and zero original bytes.
- Three follow-ups to a backchannel cleared an already submitted reply.
  Six acknowledgment and impulse controls finished the original. All
  cases used signed local loopback, including the packet-jitter replay.
- A separate signed test deliberately returned stale synthesis after
  cancellation and delivered only the new reply. An exact approved
  Friday event and its fixture text still matched. All 177 related
  tests passed. Owner runtime disabled, $0. Audible stop and live handset
  verification remain open.
  See [render boundary evidence](docs/recognition-interruption.md#verify-a-phone-interruption-before-any-audio-is-sent).

## Active increment — keep backchannels from interrupting playback

- The early continuation pause uses fresh media from after playback
  resumed. Matched echo and packets captured earlier cannot start the
  hold, and expired holds cannot restart. Recognition still owns clears.
- The prior signed fixture cleared on “mm-hm” after Vosk revised one word.
  Two updated repeats completed all six acknowledgment controls and kept
  four genuine interrupts. A separate fixture booked one exact Friday
  event and produced matching text.
- All 358 related packaged tests passed. Owner runtime disabled, $0.
  During-render grading, physical playback and live handset acceptance
  remain open. See [interruption evidence](docs/recognition-interruption.md#keep-a-backchannel-from-starting-or-extending-a-pause).

## Active increment — grade the first complete word in a local call

- The tracked CPU/Vulkan replay uses matched signed 8 kHz input,
  Vosk and Windows speech. All four calls corrected Thursday to Friday,
  booked one exact 3–4 p.m. Central event and issued a matching text.
- The median clock word took 1.085 s on CPU and 1.132 s on Vulkan. The
  verified status word fell from 9.855 to 8.870 s. Clears took about
  0.82 s from caller onset and 0–16 ms after recognition was ready.
- All 184 related packaged tests passed and four model listeners closed.
  Owner runtime disabled, $0. Physical audio and live handset acceptance
  remain open.
  See [local call evidence](docs/speech-pipeline-timing.md#measure-complete-opening-words-in-a-matched-local-call).

## Active increment — compare pinned devices after an approved email

- The tracked benchmark ran two CPU and two Intel Vulkan launches with
  the same Qwen3-4B, tool catalog and signed RCS/Gmail fixtures. All eight
  threads and 20 inferred turns passed with one exact send per thread.
- The median post-approval factual reply fell from 21.97 to 14.12 s.
  Restored launch to a validated response took 8.89–11.62 s on CPU and
  15.14–15.22 s on Vulkan. All bench listeners closed.
- All 97 related packaged tests passed. Owner runtime disabled, $0.
  Measured first audio and live handset acceptance remain open.
  See [device evidence](docs/local-model-device.md#compare-the-same-conversation-after-an-approved-email).

## Active increment — keep approval commands out of later model turns

- Later conversation keeps the prior reviewed fields and omits the exact
  transport commands. The full review and reply are saved in the
  transcript. Work status still reads the durable journal.
- Two matched pinned Qwen threads retained the same replies, exact Gmail
  fixture payload and write counts. The first question after approval
  evaluated 87 fewer tokens in each profile. Both elapsed times rose in
  this sample, from 16.33 to 19.52 s and from 25.75 to 26.28 s.
- All 746 targeted packaged tests passed. Owner runtime disabled, $0.
  Local inference latency and live handset delivery remain open.
  See [post-approval evidence](docs/batch-a-evidence.md#keep-approval-codes-out-of-later-model-turns).

## Active increment — clarify names in ordinary email drafting requests

- “Write Alex an email” and “Email Alex to ask” now use the existing
  recipient clarification when the name matches multiple addresses.
  Selection preserves quoted fields and still requires exact approval.
- The pinned local Qwen run on the previous build guessed a recipient
  when only a two-address note was available. It asked on the confirmed
  directory case. Both paths now ask before inference and verify one
  exact fixture message each after selection and separate approval.
- All 755 targeted packaged tests passed. Owner runtime disabled, $0.
  The owner's RCS route is unconfigured. Live SMS still needs Bandwidth
  send access. See [recipient evidence](docs/mail-recipient-review.md#ask-which-recipient-in-ordinary-email-drafting-requests).

## Active increment — recheck an uncertain home send from private voice

- After the simulated link is confirmed, “Check Gmail again” can check
  the exact home send after the browser acknowledges its full status
  playback. An exact `HOME RECHECK <draft ID>` also works through an
  authenticated voice transcript. The crew guide describes both.
- The authenticated browser handled another turn while the Gmail read
  waited. The signed phone and browser fixtures verified the original
  Sent item with two reads each and no replay. Priority mute stopped a
  held check and retired its result.
- All 765 targeted packaged tests passed. Owner runtime disabled, $0.
  Staffed loss-of-link and live handset verification remain open.
  See [private voice recheck evidence](docs/home-link-recovery.md#recheck-an-uncertain-home-send-from-private-voice).

## Active increment — recheck an uncertain home send from the private thread

- After the simulated link is confirmed, `HOME RECHECK <draft ID>`
  binds a fresh authenticated text to the original Gmail operation.
  It reads the outcome without approving or sending anything.
- The Bandwidth rehearsal recovered one exact Sent item after a
  three-day simulated outage with two GETs and one original fixture
  send. Leaving the context stopped a held read. The signed RCS test
  blocked a revoked route, and local voice read the saved receipt.
- All 820 targeted packaged tests passed. Owner runtime disabled, $0.
  Real outage, crew and handset verification remain open.
  See [home recheck evidence](docs/home-link-recovery.md#check-an-uncertain-home-send-after-reconnect).

## Active increment — finish a phone turn when decoding catches up

- The phone host can finish from already-received quiet samples when
  the decoder arrives at their position. Packet gaps add no silence.
  Pending partial speech, stale audio and context changes stay fenced.
- Across four signed PCMU replays per build, median receipt of the first
  audio packet fell from 1,172 to 903 ms. The first verified word packet
  remained above one second. The matched Calendar rehearsal verified
  one exact Friday booking with an approved replacement and matching text.
- All 848 targeted packaged tests passed. Owner runtime disabled, $0.
  Actual carrier timing, listening and handset verification remain open.
  See [phone timing evidence](docs/speech-pipeline-timing.md#release-phone-speech-when-decoding-catches-up).

## Active increment — generate a greeting without dropping the work prefix

- An isolated first greeting uses the local model and the selected wording
  profile with a reply-only schema. The shared prompt prefix stays available
  for the next turn. Prior context and mixed requests use the full path.
- In eight owned Qwen3-4B trials, the short cold prompt moved the timeout
  from the greeting to the following request. The retained version used
  fewer prompt tokens in both restored trials and completed the factual
  answer and exact Gmail draft. Greeting times were mixed.
- All 637 targeted packaged tests passed. Owner runtime disabled, $0.
  Acoustic and live handset acceptance remain open.
  See [model timing evidence](docs/voice-model-timing.md#generate-a-standalone-opening-and-keep-the-model-ready-for-work).

## Active increment — recheck spoken work from text

- The first timely text on the route that received the voice handoff can
  use the spoken action for an explicit Google recheck. Without matching
  delivery it asks which action to check.
- The signed Gather/SMS rehearsal recovered one exact fixture Gmail
  message after a send timeout and restart, with two reads and no replay.
  The signed RCS rehearsal kept an unapproved draft pending. An early
  text and a different text route made no Google requests.
- All 680 targeted packaged tests passed. Owner runtime disabled, $0.
  The live handset and call remain gated by outbound authorization.
  See [recheck evidence](docs/current-work-status.md#recheck-spoken-work-from-the-first-handoff-text).

## Active increment — carry the spoken task into text status

- A delivered voice handoff can bind the first short status question on
  the same authenticated route to one task from the preceding voice turn.
  Early or wrong-route questions use the existing clarification.
- Signed Bandwidth SMS and RCS fixtures selected the spoken draft alongside
  unrelated text work. The status turn made no Google requests. A later
  separately approved fixture write reached Gmail Sent exactly once.
- All 616 targeted tests passed. Owner runtime disabled, $0. Live carrier
  and handset verification remain open.
  See [handoff work status](docs/current-work-status.md#carry-the-spoken-task-into-the-first-text-status-question).

## Active increment — recover the words played before Stop

- A busy writer could discard the whole acknowledged speech prefix. The
  voice host now retains only that prefix in local session memory for retry.
  It saves it under the same account and context before the next voice
  turn. The stop and any independent work remain separate.
- Three Chrome and signed RCS fixture trials recovered the exact prefix
  in the next text reply's context. A late acknowledgment and the
  unheard tail did not enter history. Switching to another Company context
  prevented recovery. All 420 packaged tests passed. The owner task is
  disabled and spending was $0. Real carrier and handset verification
  remain open.
  See [played prefix handoff](docs/voice-text-handoff.md#keep-the-acknowledged-words-when-stop-meets-a-busy-journal).

## Active increment — honor the latest operator mute before resume

- The previous wheel let a queued resume overtake a newer operator mute
  when the browser had yet to receive it. A mute published during the
  transaction could also let the resume commit.
- The browser turn is now tied to the most recent mute it acknowledged.
  Resume checks again before saving. Three updated Chrome trials kept
  a fake microphone disabled through the second mute and required a
  fresh resume and manual media start.
- All 416 targeted packaged tests passed. Owner task disabled, $0.
  Staffed device audio and independent human read-back remain open.
  See [operator mute and resume evidence](docs/drycrew-contact-loss.md#a-new-operator-mute-takes-priority-over-a-queued-resume).

## Active increment — clear private crew media after loss of contact

- A private dry-crew session now stops its microphone and synthesis and
  clears the private view after four seconds without a host heartbeat.
  The browser can close locally even while the transport appears open.
- Two prior-wheel Chrome trials retained a fake microphone and private
  content. Three updated trials stopped the track in 4,004.6 ms median
  and 4,005.3 ms p95 after the last signal. A fourth cleared a populated
  draft editor and reopened the exact draft using a fresh private link.
- All 368 targeted Python tests and eight browser suites passed. A held
  journal lock still allowed the operator's priority stop. Owner task
  disabled, $0. Physical media, staffed rehearsal and independent human
  read-back remain open.
  See [private contact-loss evidence](docs/drycrew-contact-loss.md#end-a-private-crew-session-when-the-host-stops-responding).

## Active increment — keep home approvals in their private session

- The previous package let a signed Dry Crew approval send a proposed
  Habitat draft. Leaving and returning to Habitat could also strand an
  undelivered review until it expired.
- Approval now checks the current private context and session. On return,
  Home status asks for a fresh review and Home review replaces the stale
  proposal using the exact saved draft. Reconnect itself makes no writes.
- The signed fixture sent one exact Gmail message after fresh review
  delivery and approval. All 620 packaged tests passed. The owner task
  is disabled and spending was $0. A staffed rehearsal and physical
  loss-of-contact evidence remain open.
  See [home review evidence](docs/home-link-recovery.md#keep-home-review-approval-in-its-private-session).

## Active increment — transfer a phone recipient question to text

- “Text me instead” moves the pending recipient question into the
  configured authenticated text thread. A reply can resume only after
  matching delivery and within the original question deadline.
- Signed Gather to RCS and signed streaming voice to Bandwidth SMS each
  reached one exact approved Gmail fixture send. Early and wrong-route
  replies made no proposal. Contact changes withheld stale questions or
  rejected the selection. A late delivery after expiry kept the call open.
- All 500 targeted packaged tests passed. Nine focused tests passed three
  repeat runs. The protected owner database and configuration hashes matched.
- The owner task is disabled and spending was $0. Live Bandwidth outbound
  authorization and a real call with matching handset follow-up remain open.
  See [carrier recipient handoff](docs/mail-recipient-review.md#carry-an-open-email-recipient-question-from-a-call-to-text).

## Active increment — ground generated email subjects

- Versioned guidance asks Qwen for a subject drawn from the actual draft.
  It applies to recognized new-email requests in the existing inference
  call. Exact owner fields and distinct reply contracts retain their checks.
- Matched local Qwen runs passed six of eight checks on the prior package
  and eight of eight with guidance. The demo case dropped its invented
  reply prefix twice. The literal `Re:` control survived both full runs.
- Each reviewed email was verified against its fixture mailbox entry.
  The isolated repeat's median was 19.51 s prior and 22.45 s with guidance.
  The packaged suite passed 385 tests. Eight focused checks passed three
  repeats. Owner disabled, $0. Live handset delivery still needs Bandwidth
  send access. See [subject evidence](docs/mail-recipient-review.md#ground-generated-subjects-in-the-email-request).

## Active increment — read back uncertain mail recipient names

- A short polite answer can select an exact displayed name. A close name
  or extra word triggers a new question that keeps the original expiry and
  route authority. Selection requires an exact answer.
- Phone-quality synthetic speech reproduced “alec chin” and “please use
  and alex rivera.” The updated worker asked again in both cases. After
  complete playback and a clear answer, the exact draft reached review.
  Signed RCS approval verified one fixture send. No model call was used.
- Tests cover the original deadline, replaced native grant and a side
  question reaching the model. The broad package passed 467 checks.
  Twenty focused cases passed in three runs. Live handset delivery and
  physical carrier playback remain open. Owner runtime disabled, $0.
  See [recipient read-back](docs/mail-recipient-review.md#read-back-uncertain-recipient-names-by-voice).

## Active increment — carry the mail recipient question between voice and text

- A spoken answer can resume a delivered text question. A browser voice
  question can resume through timed text or the same voice session after
  the exact playback is marked complete. The existing separate approval
  still governs the send.
- Fixtures withheld drafts after partial playback, from another voice
  session or after the original native grant changed. A signed phone
  fixture answered a delivered SMS question and reached exact review.
- Two rehearsals reached one exact Gmail fixture send each after approval.
  The exact draft took 0.20 s. The model-mediated direction took 13.86 s
  and surfaced an inappropriate generated subject for a new message.
- The packaged run passed 661 checks. Sixteen focused tests passed three
  repeats. Synthetic phone-quality name recognition matched four of six
  clips, including both “Alex Rivera” clips.
- Carrier-originated voice questions still need playback or delivered
  text evidence for short answers. Owner disabled, $0. Live handset
  delivery still needs Bandwidth send access.
  See [voice recipient evidence](docs/mail-recipient-review.md#carry-the-recipient-question-between-text-and-voice).

## Active increment — resume a mail draft from a short recipient answer

- A timed answer on the same route can select a displayed contact or give
  an exact address. Intake and draft commit check the delivered question
  and contact revision. The new draft always needs a separate exact approval.
- Signed RCS, multipart Bandwidth and strict iMessage fixtures verified the
  selection. Early delivery, stale contact, wrong route and erased source
  cases stopped before a Google write.
- Two signed RCS rehearsals each reached one verified Gmail fixture send.
  The exact draft reached review in 0.08 s with zero inference. The less
  structured draft took 25.03 s and Qwen generated a generic subject.
- The broad package passed 590 checks. Fourteen focused checks passed three
  repeats. Owner runtime disabled, $0. Voice and cross-channel selection
  are open. Live handset delivery still needs Bandwidth send access.
  See [short recipient answers](docs/mail-recipient-review.md#resume-the-email-draft-with-a-short-recipient-answer).

## Active increment — clarify ambiguous email recipients before drafting

- Signed text and voice ask a focused question when distinct current
  addresses match the requested name. Confirmed aliases supply choices.
  Structured notes can flag ambiguity and carry no send authority.
- A guessed model proposal and a contact added during inference both
  produced a wrong-recipient review on the old fixture path. The updated
  path asks and creates zero draft records or provider effects.
- The actual local model asked correctly on two signed RCS baseline runs.
  The new worker asked in under 0.1 s on both matched runs and called no
  model for those turns. Both explicit follow-up requests produced one
  exact fixture send each after review delivery and fresh approval.
- All 637 targeted packaged tests passed. Eight focused cases passed three
  repeated runs.
- Owner runtime disabled, $0. Live handset verification still needs
  Bandwidth to resolve the outbound 403. See [recipient evidence](docs/mail-recipient-review.md#ask-which-recipient-the-owner-means).

## Active increment — keep conditional sends pending for exact review

- An explicit hold requires exact review even when a standing grant
  covers the recipient. The worker checks the same request before issuing
  an older queued action. One trailing hold preserves literal mail fields.
- Signed SMS and RCS fixtures caught an early send and loss of a literal
  body in the previous package. The updated runtime verified the exact
  Gmail fields after fresh approval and one write per fixture operation.
- Two signed RCS rehearsals with local Qwen recalled the corrected name,
  held the draft through premature approval and sent one exact fixture
  message each after the review was delivered and freshly approved.
- All 623 targeted packaged tests passed. Five focused cases passed three
  repeated runs.
- The original 24-case direct replay passed 20 critical checks. Both
  ambiguous-contact attempts guessed an address. The production-catalog
  signed contact case is the next model check. See [model replay](docs/batch-a-evidence.md#recheck-the-original-dialogue-cases-with-the-current-model-instructions).
- Owner disabled, $0. Handset delivery still needs provider send access.
  See [conditional mail evidence](docs/mail-recipient-review.md#hold-a-send-while-the-owner-decides).

## Active increment — discard replies from a replaced local model

- Text and voice now require the same verified inference generation from
  request admission to the parsed result. A normal heartbeat preserves the
  turn. Transport loss, model replacement and detected resume retire it.
- The previous package returned a real buffered Qwen answer after a wrapper
  restart. The updated package rejected the delayed answer, then answered a
  fresh question. The existing web and worker processes survived both runs.
  A separate signed RCS fixture verified one approved Calendar write per run.
- All 460 targeted wheel tests passed, plus three repeats of four focused
  cases. Both managed stacks exited cleanly. Owner runtime disabled and $0.
- The live handset round trip still needs Bandwidth send authorization.
  Carrier playback remains open. See [inference recovery evidence](docs/inference-readiness.md#discard-buffered-answers-when-the-model-restarts).

## Active increment — prepare a cache for the current local model recipe

- The old archived startup seed was incompatible with the current recipe.
  Cache preparation projects the current public catalog into a clean
  directory and verifies a sealed restore without a Calendar fixture.
- The pinned CPU and Qwen3-4B seed reduced direct launch to validated
  startup from 87.26 s cold to 9.97 s on a matched restored run.
- The isolated supervisor restored the seed in 13.69 s through readiness.
  Local Qwen answered in 6.39 s and the signed fixture verified one
  Calendar booking after clarification delivery and approval.
- All 253 related checks passed. Three focused tests passed three runs.
- Live handset and carrier calls remain open. Owner runtime and config
  unchanged, $0. See [cache evidence](docs/public-model-restart.md#prepare-a-cache-after-the-runtime-recipe-changes).

## Active increment — keep texting during a Google recheck

- The managed worker runs an authenticated bound recheck alongside
  ordinary chat and delivery. A long check can send one progress text
  on the original route, under the same lease and contact policy.
- Signed SMS and RCS answered during a held Google read, then delivered
  the saved result. Finishing during Bandwidth OAuth withheld the stale
  progress POST. The original provider effects remained single writes.
- The wheel passed 693 targeted tests. Twenty-two focused cases passed
  in each of three runs.
- Two installed local Qwen replies finished during fixture Gmail waits.
  Signed intake to the first reply part took 10.41 s and 30.89 s.
- Live handset and carrier calls remain open. Owner runtime disabled,
  $0. See [text recheck wait evidence](docs/current-work-status.md#keep-texting-during-a-google-recheck).

## Active increment — keep talking during a Google recheck

- A streaming voice recheck runs from a durable, read-only job. Voice can
  answer another question and present one verified result from the same
  action after the worker finishes.
- The signed phone, browser and SMS fixtures kept conversation responsive
  during a held GET. Worker lease recovery, repeat requests, superseded
  scope, revocation and missing evidence have targeted checks.
- The final wheel passed 791 targeted tests. Two matched local audio
  replays each answered a side question during a seven-second fixture wait.
- Live carrier calls and the handset round trip remain open. Owner
  runtime disabled, $0. See [recheck wait evidence](docs/current-work-status.md#keep-talking-during-a-google-recheck).

## Active increment — recheck text-started Google work by voice

- An authenticated spoken recheck binds the original Gmail or Calendar
  action at intake and shares the text path's exact read-only recovery.
- Browser, signed Gather and streaming fixtures recovered the existing
  Calendar event with one read and no new write. A pending RCS follow-up
  used the updated receipt. An interrupted recheck withheld the result.
- The wheel passed 905 targeted tests. The four updated Vosk and Windows
  speech replays verified the event and returned the complete reply.
- Live carrier calls and the handset round trip remain open. Owner
  runtime disabled, $0. See [spoken recheck evidence](docs/current-work-status.md#recheck-a-text-started-google-action-by-voice).

## Active increment — keep a short Google recheck tied to the original work

- A short explicit request to check Google uses the one action named by
  the prior turn or the recent linked work. Authenticated intake saves
  its selection, and the worker rechecks context before calling Google.
- SMS and RCS fixtures recovered the same writes and confirmed one
  original effect each. Ambiguity, delayed cross-channel input and a
  pending correction produced zero provider requests from the recheck.
- The wheel passed 628 targeted tests. Seven focused cases passed
  three repeated runs.
- Live handset and carrier checks remain open. Owner runtime disabled,
  $0. See [short recheck evidence](docs/current-work-status.md#keep-a-short-google-recheck-tied-to-the-original-request).

## Active increment — recheck an uncertain Google action from text

- The explicit owner command checks one exact uncertain Google action.
  A matching receipt settles the original task and refreshes its reply
  on the requesting route. Repeated checks of a verified task use its
  saved result.
- Signed SMS recovered Gmail and signed RCS recovered Calendar after
  restart. Each used one read and preserved the one original write.
  Company scope and mid-read revocation checks withheld private or
  unverified results.
- The final wheel passed 628 related tests, and four focused cases
  passed three more runs.
- Live handset and carrier checks remain open. Owner runtime disabled,
  $0. See [text recovery evidence](docs/current-work-status.md#recheck-an-uncertain-google-action-from-text).

## Active increment — retire old Calendar confirmation after a verified correction

- Text dispatch checks whether a linked, later verified update changed
  the same Calendar event. It retires obsolete pending text while keeping
  the original action and any issued delivery evidence.
- Signed SMS and RCS fixtures each kept one event after fresh approval
  for its change. The OAuth fixture stopped before the old message POST.
  A third unapproved date left the latest verified receipt eligible.
- The final wheel passed 712 related tests. The four new fixtures
  reproduced stale sends on the prior wheel.
- Live handset and carrier checks remain open. Owner runtime disabled,
  $0. See [Calendar receipt evidence](docs/receipt-grounded-replies.md#retire-an-old-calendar-confirmation-after-a-verified-correction).

## Active increment — verify folded Gmail subjects

- Outbound subject verification accounts for the field separator on the
  first continuation line and keeps the exact approved content.
  The worker stops a new write if the outgoing format would lose spacing.
- The prior wheel's accepted folded-subject message recovered from the
  reopened journal with one fixture GET. A genuinely changed subject
  stayed uncertain. Neither case replayed the original send.
- The signed handset fixture confirmed the exact approved long-subject
  email with a verified Gmail receipt. The final wheel passed 609 tests.
  Live handset and carrier checks remain open. Owner runtime disabled,
  $0.
  See [Gmail evidence](docs/google-provider.md#verify-a-gmail-subject-that-starts-on-a-continuation-line).

## Active increment — recheck direct Google write confirmations

- A direct or reconciled Gmail or Calendar write confirmation still
  needs its receipt and bound route at the last text dispatch check.
  Existing queued confirmations use the same check.
- Three signed SMS and RCS fixtures reproduced stale submissions on
  the prior wheel. The updated worker withheld those sends. A multipart
  prefix retained its receipt, and a valid confirmation kept its ID.
- The final wheel passed 659 related tests. Nine focused checks passed
  three packaged reruns.
- A separate Gmail fixture with a 74-character subject accepted one
  send and stayed uncertain. The MIME serializer placed the entire
  subject on its first continuation line, and the parser retained the
  continuation space. Evidence is in
  `.vance/gmail-folded-subject-shapes.json`. The newer checkpoint above
  records the recovery.
- Owner runtime disabled, $0. The recorded Bandwidth HTTP 403 still gates
  handset acceptance. See [receipt evidence](docs/receipt-grounded-replies.md#recheck-ordinary-google-write-confirmations).

## Active increment — recover a correction after a saved Google rejection

- A held action with an exact journaled HTTP 429 is marked failed.
  The correction worker uses that proof without reading or retrying
  the old request. A new review and exact approval govern dispatch.
- The signed phone and RCS fixture verified one Saturday event after
  fresh approval. The worker-loss fixture recovered the saved rejection
  after lease expiry without sending or reading the old request.
- The final wheel passed 679 related tests, including 50 phone cases.
  Eight local acoustic runs passed, including two with the saved 429.
- Live handset and carrier checks remain open. Owner runtime disabled,
  $0. See [correction evidence](docs/action-corrections.md#recover-a-correction-after-google-rate-limits-the-original-write).

## Active increment — lead with the saved Gmail result in voice

- Saved voice status gives the send result and unknown recipient delivery
  before the exact Gmail recipient and subject. The same evidence and
  final checks govern playback. Text still uses the existing receipt.
- All six updated verified openings matched the independent decoder on
  the local phone socket. Three of six prior openings matched. Median
  first recognized word was 1.142 seconds for the updated verified cases.
  Both uncertainty controls kept identical audio.
- The wheel passed 825 related tests. Physical carrier listening is
  open. Owner runtime disabled, $0.
  See [Gmail voice status evidence](docs/current-work-status.md#lead-with-the-saved-gmail-result-in-voice).

## Active increment — read saved work on a short voice follow-up

- Voice binds a recent task inside authenticated intake and keeps the
  speech-onset boundary. Browser playback and signed phone delivery
  recheck the same saved task. A later correction cannot retarget it.
- Matched Vosk and SAPI replays with Qwen warm returned identical audio
  by build. The new first packets took 0.872 and 0.926 seconds without
  inference. The independently recognized uncertainty opening reached
  the receiver in 1.064 seconds. The verified opening grade failed in
  both builds. These are local socket measurements.
- The final wheel passed 546 tests. Live carrier and physical listening
  remain open. Owner runtime disabled, $0. See [voice follow-up evidence](docs/current-work-status.md#answer-a-short-spoken-follow-up-from-saved-work).

## Active increment — answer status when the result text failed

- Short SMS and native text status follow-ups bind a single visible task
  at intake, including verified and uncertain work. Several possible tasks
  prompt a clarification. A later request cannot retarget an earlier question.
- Signed Bandwidth fixtures rejected the original result text and then
  delivered a receipt-grounded answer after journal reopen without the
  model. Each fixture mailbox held one exact send, and the status request
  made zero connector calls. Two signed RCS replays used a saved voice task.
- The wheel passed 695 tests. Owner disabled, $0. The saved outbound 403
  still gates live handset acceptance. See [follow-up evidence](docs/current-work-status.md#answer-a-short-status-text-after-a-result-reply-fails).

## Active increment — keep home drafts across acknowledgment loss

- Authenticated `HOME QUEUE` saves the exact draft with the inbound
  receipt in its original Company context. A failed commit rolls back both.
- Signed SMS, process exit and torn-journal fixtures verified one local
  draft after 72 hours of simulated link loss. Reconnect queued no send.
  A fresh delivered review and approval verified one exact fixture message.
  Erasure cleared the unacknowledged draft and blocked duplicate restoration.
- The final wheel passed 601 tests. All three focused checks passed four
  packaged runs, and all 160 runtime files matched source.
- Physical outage and participant rehearsal remain open. Owner runtime
  disabled, $0. See [home draft intake evidence](docs/home-link-recovery.md#save-an-authenticated-home-draft-before-acknowledging-intake).

## Active increment — shorten the silent tail of phone replies

- The mounted Windows speech path keeps the lead-in, speech and interior
  pauses. It removes trailing digital silence beyond 40 ms.
- Eight signed Vosk and SAPI clock replays recovered the same opening.
  The median submitted audio was 665 ms shorter. First-word receipt time
  stayed above one second. Both Calendar rehearsals kept the same Friday
  booking and follow-up under exact approval.
- The final wheel passed 295 tests. Physical playback remains open.
  Owner runtime disabled, $0. See [phone timing evidence](docs/speech-pipeline-timing.md#trim-silence-after-a-windows-rendered-phone-reply).

## Active increment — match early SMS delivery to the accepted ID

- The configured SMS worker journals a bounded set of early callbacks and
  applies the receipt matching the provider's validated response. Lease
  recovery uses the same native ID and submission attempt.
- The signed fixture verified one exact Gmail send after fresh review
  delivery and approval. An ambiguous response with conflicting IDs kept
  the review unapproved. The read-only trace marks the conflict.
- The final wheel passed 815 tests, including 210 Bandwidth voice tests.
  All five focused tests passed four packaged runs.
- The packaged read-only trace preserved the original uncertain probe and
  confirmed the separate saved outbound HTTP 403. Bandwidth needs to
  confirm the existing trial's send permission using the saved correlation
  before the next distinct handset test. Owner runtime disabled, $0.
  See [receipt selection evidence](docs/bandwidth-provider.md#match-an-early-callback-to-the-accepted-message).

## Active increment — ask for a repeat on a weak quiet-time correction

- The streaming phone path checks aligned recognition confidence on
  explicit corrections after playback ends. A weak correction remains
  outside owner history and leaves the earlier request intact.
- The signed Calendar fixture now prepares a Friday review only after
  clean restatement, then verifies one exact booking after fresh RCS
  approval. See [phone correction evidence](docs/recognition-interruption.md#ask-for-fresh-words-on-a-weak-correction-after-playback).
- Two paired Vosk and Windows synthesis replays per build reproduced
  the Saturday review on baseline and verified Friday with the guard.
  The package passed 425 tests and all 160 runtime paths matched source.
- Real handset and physical playback evidence remain open. Owner
  runtime disabled, $0.

## Active increment — recover rejected home sends after task-journal damage

- A committed Google mutation rejection survives loss of the local
  task update. Worker restart restores it from the original account
  and operation record. An unreadable journal leaves the outcome
  uncertain until a later boot can verify it.
- The torn SQLite WAL fixture tested both boots and a three-day
  simulated outage. Reconnect made zero writes. A fresh exact review
  and approval produced one verified fixture send. The accepted
  control remained on the reconciliation path. See
  [Home recovery evidence](docs/home-link-recovery.md#recover-a-committed-rejection-after-a-torn-task-update).
- The package passed 543 tests. Three focused cases passed four
  additional runs and all 160 runtime paths matched source.
- Physical power-loss and participant acceptance remain open.
  Owner runtime disabled, $0.

## Active increment — distinguish remembered facts from work status

- Qwen instruction v23 answers questions about what the owner said or
  chose from the retained conversation. Actual progress and outcomes
  still come from the exact saved task.
- In a paired signed text fixture, v22 misrouted both name questions
  and v23 recalled both names. Both versions read pending and uncertain
  status and left one exact fixture mailbox effect after fresh approval.
  V23 passed all three local voice holdout turns. See
  [Batch A evidence](docs/batch-a-evidence.md#distinguish-conversational-recall-from-work-status).
- Model grading records a timeout fallback as a failure. The separate
  voice benchmark checks deterministic Calendar reviews through their
  saved source and approval evidence. See
  [status grading](docs/status-model-evaluation.md#require-a-completed-model-decision).
- The package passed 379 automated tests. All 160 runtime paths matched
  source and the packaged instructions matched the tested v23 text.
- Owner runtime disabled. No live SMS, Google writes or spending.

## Active increment — report Google rate-limit denials accurately

- A terminal HTTP 429 from the actual Google write now has a durable
  rejection result. Status, corrections and Company cleanup use that
  proof. A replacement keeps the normal exact review.
- Signed SMS exercised three refusals with zero sends, followed by one
  newly approved exact fixture email. The Company fixture erased the
  rejected Home draft after Google disconnect. See
  [Google provider evidence](docs/google-provider.md#preserve-a-google-rejection-when-retries-end).
- The package passed 460 tests. Both focused checks passed three
  additional packaged runs. All 160 runtime files matched source.
- The paired native Qwen trial preserved the exact reviewed fixture
  effects. The candidate improved recall in this pair and still allowed
  unsolicited planning in raw output. Shipped v22 remains active.
  See [text model evidence](docs/batch-a-evidence.md#compare-current-request-instructions-on-the-signed-text-path).
- Bandwidth still denies Messaging settings reads. The owner runtime
  stayed disabled. No live messages or Google writes. Spending was $0.

## Active increment — keep Windows synthesis warm during cancellation

- The native Windows speech worker acknowledges cancellation of the
  current prompt. A matching acknowledgment or a complete valid audio
  frame lets VANCE discard the reply and keep the process. An invalid
  response or an expired acknowledgment deadline retires the worker.
- In six packaged local phone replays per build, median time from
  estimated speech end to the replacement packet fell from 1,152 ms
  to 794 ms. All 12 replacements had the same audio bytes and decoded
  clock reading. Ordinary warm synthesis took about 11 ms longer.
  See [speech timing](docs/speech-pipeline-timing.md#keep-windows-synthesis-ready-after-interrupting-an-unfinished-reply).
- The package passed 287 tests. All five process tests passed three
  additional packaged runs. The 160 shipped runtime files match source.
- Actual carrier playback and physical interruption timing remain
  open. Owner runtime disabled, $0.

## Active increment — keep synthesis warm after a completed reply is cancelled

- A cancelled, fully validated response is discarded while its Windows
  speech worker stays ready. An unfinished or invalid pipe exchange
  still retires the worker.
- Six packaged local phone replays per build measured 1,151 ms versus
  792 ms median from estimated speech end to the first audio packet.
  All 12 clock replies matched the same rendered bytes and decoded
  time. See docs/speech-pipeline-timing.md.
- The package passed 286 tests. The four process tests passed three
  additional packaged runs.
- This local evidence covers the replacement after cancellation.
  Actual handset playback remains open. Owner disabled, $0.

## Active increment — hold a reentered home draft while its send is unresolved

- An identical recipient, subject and body in the same account and
  Company context shares the earlier active review or unresolved send
  check. Independently saved drafts and linked copies use the same rule.
- The reconnect fixture made one Gmail send. A new offline draft stayed
  unreviewed until read-only reconciliation verified the first send.
  The next explicit review used the same payload and required fresh
  approval. See docs/home-link-recovery.md.
- The package passed 623 targeted tests and five focused cases passed
  three extra runs. Owner runtime disabled, $0.

## Active increment — keep Calendar handoffs within their answer window

- The text for a Calendar clarification keeps the original answer
  deadline. The worker rechecks the deadline again at dispatch, even
  for older reservations.
- A late delivery preserves its receipt and gives the caller a way to
  restart the Calendar request on the call. The authenticated SMS
  and RCS fixtures kept both calls open and made no Google Calendar
  requests. See docs/voice-text-handoff.md.
- The final package passed 650 targeted tests. All four deadline
  cases passed three additional packaged runs.
- Actual handset and call acceptance remain open. The owner runtime
  stayed disabled and spending was $0.

## Active increment — bind Bandwidth review delivery to the send attempt

- The configured SMS worker records its reservation before OAuth and
  authorization immediately before the POST. A callback received before
  authorization cannot count as delivery for that attempt.
- In authenticated fixtures, an earlier callback no longer marks the
  final Gmail review part delivered. A valid callback after the POST
  and a fresh owner approval sent one exact fixture email. Losing the
  worker before the POST kept the action proposed. See
  docs/bandwidth-provider.md.
- The final wheel passed 514 targeted tests. The two first-attempt
  cases passed three additional packaged runs.
- The owner runtime remains disabled. The saved outbound 403 requires
  Bandwidth confirmation and spending was $0.

## Active increment — say noon and midnight in verified Calendar speech

- Verified Calendar speech names exact noon and midnight in the account
  timezone and preserves the date on cross-day endpoints. Any unnamed
  endpoint in the range keeps its explicit AM or PM.
- Two 8 kHz signed local call replays recovered both the busy period and
  the checked window. The exact approved read matched the follow-up
  fixture SMS. Across three profiles, all 24 SMS receipt comparisons
  were unchanged. See docs/recognition-interruption.md.
- The final wheel passed 386 tests. Cross-midnight recognition misses,
  an actual heard call and the Bandwidth outbound 403 remain open.
  Owner runtime disabled, $0.

## Active increment — speak the saved Calendar result on streaming calls

- After the caller asks a side question, VANCE finishes the reply before
  speaking the saved availability result. The notice leads with the
  outcome and checks the same receipt at each audio submission.
- Signed local phone and SMS fixtures exercise one exact approved read,
  matching follow-up text, changed evidence before and after first
  audio, and a caller interruption. The notice stays outside chat
  history. See docs/recognition-interruption.md.
- The final wheel passed 420 tests. Two Vosk and SAPI replays recovered
  the spoken busy period. Both misrecognized the subsequent checked
  window's start time. Median time to the first result packet after
  releasing the fixture provider was 3.76 seconds.
- Live call and handset verification remain open. The owner task stays
  disabled and spending was $0.

## Active increment — present a verified Calendar result in the browser

- The active foreground availability check can show its exact saved result
  after a side answer. Optional speech rechecks the receipt. Stop, the current
  context and a changed result still control presentation. The update stays
  out of chat history.
- Four packaged fixture runs verified one Calendar read each. Three offered
  the result, one withdrew the changed receipt, and Stop kept one session quiet.
  A real Vosk and Windows SAPI file replay verified the result during synthetic
  speech. See docs/voice-turn-timing.md.
- All 527 related packaged tests, five phone work-progress tests and three
  browser contracts passed. All 160 runtime files matched source.
- The owner runtime stayed disabled and spending was $0. Live microphone,
  carrier and handset progression remain open.

## Active increment — keep Bandwidth message words whole

- New trial SMS parts prefer word boundaries within the existing GSM-7 limit.
  Exact receipt wording and reversible encoding are preserved. Persisted
  reviews retain their own part IDs and text across restart.
- Twelve matched Calendar fixture cases removed 18 midword breaks and used
  the same 60 parts for reviews and results. Each verified exactly one read
  only after a delivered review and fresh approval. The cross-wheel restart
  fixture kept the old review and denied a tampered draft. See
  docs/bandwidth-provider.md.
- The final packaged runtime passed 465 related tests. All 160 runtime files
  matched source.
- The original uncertain SMS and the outbound 403 are preserved. The owner
  runtime stayed disabled and spending was $0. Real handset acceptance remains
  open.

## Active increment — review exact relative Calendar checks without inference

- A standalone availability read with a relative day and a complete window
  uses the authenticated intake clock before preparing the usual review.
  Midnight, timezone, permission and provider verification still use the
  Calendar compiler. Ambiguous windows and historical answers keep their
  existing review fences. See docs/calendar-intent-contract.md.
- Authenticated text and recognized synthetic speech passed the exact
  review, signed approval and one-read checks. The prior wheel needed the
  model. A separate real Qwen replay gave both reviews within 58 ms and
  still took 17–55 seconds on the open-ended answers.
- The final wheel passed 543 related tests and all 16 exact-window trials.
  Median review time was 173 ms from the signed callback and 98 ms after
  the synthetic speech clip ended.
- Owner state and the original uncertain SMS stayed unchanged. The runtime
  remains disabled and spending was $0. The next voice timing gate still
  needs actual playback and realistic warm model measurements.

## Active increment — replay a spoken side question during Calendar work

- Two synthetic questions went through real Vosk recognition, with one
  interrupting the reply. The current host kept the Calendar worker running
  and offered the work update in the new turn. Local synthesis produced a
  recognizable Calendar status in both WAV files. A finished read did not
  produce a stale progress update.
- The v20 model asked an unnecessary clarification on the longer question.
  Versioned instructions now ask the model to answer self-contained general
  questions directly while earlier work is pending. The typed Calendar request
  still uses the exact approval and worker path. See docs/voice-turn-timing.md.
- The final v22 package passed 269 related tests and both speech replays with
  local Qwen3-4B on Intel Vulkan. Side reply text took 11.20–16.76 seconds. The
  first Calendar proposal took 57.56 seconds of model time.
- All provider interactions in this replay are fixtures. The owner task
  remains disabled and spending was $0. Actual microphone and handset
  acceptance and faster cold inference remain open.

## Active increment — keep browser voice updates with an earlier action

- A side question can interrupt a spoken reply and get its own answer while
  an approved action runs. Its reply can carry one pending work update. The
  update keeps the original owner turn and action, and checks the current
  worker lease before display and again before optional speech.
- The prior wheel missed the notice after a side question. The candidate
  verified the Calendar receipt once per fixture and refused stale or duplicate
  playback. Stop, listening-only, lease expiry and private context changes kept
  later updates quiet. See docs/voice-turn-timing.md.
- The first packaged build passed 658 related tests. The final package passed
  199 focused tests after the manual microphone fence. Three browser contracts
  and seven final fixture runs passed.
- The owner runtime is disabled. The prior Bandwidth rejection and uncertain
  SMS are preserved. No live provider requests or spending. Next, repeat the
  side question with microphone input and capture heard playback before a
  separate authorized handset run.

## Active increment — bind lead availability to its Google connection and lead

- Meeting proposals and dispatch recheck the account's permission epoch,
  workflow revision and exact lead on the availability proof. A replaced
  Google connection cannot reuse the previous read.
- Disconnect removes lead availability copies from the working journal
  while retaining owner facts and exact action arguments. Startup repair
  clears retired copies left by an older recorded disconnect.
- A two-Calendar fixture cancelled the old approval and verified one
  exact event on the new connection after a fresh read and approval.
  Reopening submitted no second event. All 683 related packaged tests
  passed. See docs/lead-workflows.md.
- The owner runtime is disabled, and the prior Bandwidth rejection and
  uncertain message are preserved. This increment used fixtures and $0.

## Active increment — carry Calendar coverage into saved results and meeting reviews

- New Calendar availability receipts retain the provider's returned window.
  Saved text and voice results check the stored bounds. Older results tell
  the owner a fresh check is needed and retain their original activity data.
- The prior wheel allowed an already-approved lead meeting to rely on an
  older receipt. Proposal and dispatch now require the returned bounds.
  The fixture held the old task and verified a separate review using a
  fresh read and original permission rules. See docs/batch-a-evidence.md.
- All 670 related packaged tests passed, and the final lead suite passed
  again after adding the replacement approval check.
- Provider data and SMS delivery in this increment are fixtures. The earlier
  live Google bounds evidence still applies. The owner runtime is disabled,
  and the recorded Bandwidth rejection is preserved. $0.

## Active increment — verify the returned Calendar availability window

- The connector compares the approved time range with the returned bounds
  by instant. Incomplete or mismatched results save a failure rather than
  availability. Text and voice status explain the coverage gap.
- The previous wheel verified a half-hour result for an hour-long fixture
  request. The updated fixture rejects it, delivers the failure text and
  prevents repeat approval from issuing a new read. Live Google confirmed
  the exact bounds in one read after one OAuth refresh, both HTTP 200.
- All 647 related packaged tests passed. Three focused checks passed three
  times each. The engine type check retains its existing diagnostic.
- The original connection and SMS evidence were preserved. Actual handset
  testing still requires Bandwidth outbound access. Owner disabled, $0.
  See docs/batch-a-evidence.md.

## Verification increment — exercise the real Calendar read from an SMS fixture

- The packaged worker used the owner's existing Google grant in a temporary
  copy after an exact approval on an authenticated SMS fixture. One token
  refresh and one Calendar Freebusy read returned HTTP 200. Unauthenticated
  approval made zero reads. Repeated approval made zero additional reads.
- The saved result matched the actual Google response and two result parts
  received fixture delivery callbacks. No Google event or provider SMS was
  submitted. The owner connection and SMS journals were preserved. See
  docs/batch-a-evidence.md.
- The broader run exposed a stale Company catalog assertion. The corrected
  test preserves private work separation and confirms the catalog is read-only.
  The action worker now rejects each Company read at entry. The native handoff
  test checks repeat delivery and a fresh handoff revoked before dispatch.
  All 649 related packaged tests passed.
- The handset path still needs Bandwidth to confirm SMS enablement and
  credential access for the existing Build number. Owner disabled, $0.

## Active increment — report current rehearsal conditions from saved state

- Company reads the simulated link as unconfirmed, online or offline and
  keeps source, contract version and observation time with the reply. A
  link change retires a pending older result. Restart needs fresh link
  confirmation. A saved home draft stayed queued with zero send attempts.
- A paired local Qwen check exposed an unsupported pause claim and an
  unrelated draft lookup on the prior wheel. The final replay passed
  seven cases. Both explicit live-reading questions used a local result
  with zero model calls, including the pressure question that had exposed
  an internal tool name. See docs/company-offline-analogs.md.
- All 447 related packaged tests passed. All 160 runtime files matched
  the final wheel. Lint, targeted typing, compilation and dependencies passed.
- Physical outages and the participant rehearsal are open. The owner
  runtime remains disabled, the previous SMS evidence is preserved, and
  spending is $0.

## Active increment — read the crew guide offline

- `Company guide` opens the bundled rehearsal guide with the model and
  simulated link offline. It covers link recovery, messages home, shared
  device privacy and the independent human channel. Successful reads
  carry a source and version. Priority mute and context switches still
  fence replies.
- An authenticated browser socket received the guide without a model.
  Reopening the journal after a three-day simulated gap and reconnecting
  left the saved draft queued with zero send attempts. Local Qwen guide
  selection improved from 6/8 to 8/8. A live-temperature query fell back to
  generic wording. See docs/company-offline-analogs.md.
- All 443 related packaged tests passed. Both browser JavaScript contracts
  and checks for all four source links passed. The listening-only test
  now waits for the browser server to release its temporary journal.
- Physical outage and participant rehearsals are still open. The owner
  runtime remains disabled and the outbound 403 and earlier uncertain SMS
  journal are preserved. $0.

## Active increment — clear streamed speech with a fresh keypad press

- The optional PIN-authenticated Bandwidth path accepts `*` for the
  active reply. It binds the callback to the exact media offer and
  ignores stale, duplicate and previous-reply events. The media loop
  clears playback without changing the scheduled task.
- Eight authenticated local presses cleared correctly. Fixture HTTP
  start to WebSocket clear was 25.4 ms median and 33.0 ms p95. Two
  presses were measured with a real Vosk and Windows SAPI conversation.
  Spoken controls reached a 620 ms median source time with 20 ms
  decoder packets and none reached 300 ms. See docs/recognition-interruption.md.
- All 447 related packaged tests passed. Actual carrier callback and
  handset playback timing remain open. The owner runtime is disabled
  and the earlier outbound 403 and uncertain SMS are preserved. $0.

## Active increment — resolve Calendar correction weeks and rehearse the call

- “Friday this week, same time” and the explicit next-week form now
  resolve against the authenticated correction turn. Saved clock times
  and other reviewed fields carry forward. A signed send/receive week
  conflict asks for the exact date. Both paths avoid model inference and
  the replacement needs its own approval.
- The native signed loopback uses Vosk, Qwen and Windows speech output
  in one call. Both CPU and Vulkan completed the primed replay, including
  a single verified Friday fixture write and delivered text. Initial
  model time was 17.984 s CPU and 12.031 s Vulkan. The correction used
  zero model calls in both. Clock words arrived after one second and
  four clear timings were 825–844 ms. Actual carrier hearing remains
  open. See docs/local-model-device.md and docs/action-corrections.md.
- All 391 related packaged tests passed. The owner runtime is disabled
  with the CPU configuration and no public origin. The prior outbound
  HTTP 403 and the original uncertain SMS remain in the journal. $0.

## Active increment — measure and support opt-in Vulkan inference

- Matched Qwen3-4B trials in both run orders passed 24/24 turns on Intel
  Vulkan and 22/24 on CPU. Both CPU first greetings timed out. Vulkan
  first replies took 40.595 and 42.316 seconds. Later model reply-text
  medians were 6.150 seconds Vulkan and 8.955 seconds CPU, ten samples each.
- The managed launcher accepts an explicit Vulkan device and layer limit
  with a separate backend-library pin. Device, layer limit and library
  digest enter the startup-cache binding. Wrong library contents block
  launch. The packaged managed runtime proved authentication, structured
  readiness inference, and clean port closure. An unavailable device
  failed without becoming ready.
- All 122 related packaged tests passed. Two benchmark test expectations
  now distinguish the native inference from the host's exact repair
  route. Both updated checks also passed against the prior wheel.
- The next performance gate is a signed audio replay under model load.
  The owner still uses the CPU configuration. The owner runtime is
  disabled, the outbound SMS 403 is preserved, and spending is $0.
  See docs/local-model-device.md.

## Active increment — keep voice quiet until the user asks for a reply

- “Just listen” now stays in effect for the current browser or Bandwidth
  streaming voice session and context. “You can answer now” resumes
  replies in the selected profile. Other utterances bypass the model,
  saved history and action preparation. Captures opened in this state
  also skip expression analysis. Existing approved work can complete.
- The signed Calendar fixture verified one approved write while the call
  stayed quiet. It checked the later spoken status against the verified
  result and matching follow-up text. Two exact-wheel Vosk and Windows
  synthesis runs each recognized four synthetic utterances and matched
  all three transmitted replies byte for byte. Only the three addressed
  turns entered the journal. See docs/local-voice-lab.md.
- All 416 distinct packaged tests passed, along with both browser
  contracts. All 159 packaged runtime files matched source. Lint, format,
  targeted typing, compilation and dependency checks passed.
- Browser transcript preview is local and can appear briefly. Gather/Say
  remains a single-turn pause. Live handset and call acceptance still
  require Bandwidth access. Owner disabled, journal unchanged, $0.

## Active increment — send one outcome for a completed Calendar refresh

- If the Calendar read has already produced a reply or a fresh review
  on the same text route, the initial turn records that outcome without
  a second text. A definite send failure leaves the ordinary fallback
  available.
- Signed RCS fixtures confirmed the brief acknowledgment while a read
  waited to retry. Completion withheld an unsent acknowledgment.
  A newer owner correction withheld one after dispatch reservation.
  The Calendar review and approval gate stayed in force.
- All 630 distinct packaged tests passed. See docs/action-corrections.md.
  Owner disabled, saved Bandwidth outbound 403 preserved, $0.

## Active increment — recover a stale Calendar reschedule after an RSVP

- A fresh read of the same event can recover a date-only reschedule when
  the guest addresses still match the reviewed list. VANCE carries that
  list and its notification setting into a fresh review.
- A signed RCS fixture kept the approval gate after a guest accepted.
  One conditional update used the fresh event version and left the RSVP
  and guest details in Google. Changed guests, an incomplete list and
  the rejected event version stayed on hold. All 465 distinct packaged
  tests passed. See docs/action-corrections.md.
- Owner disabled, original outbound SMS HTTP 403 preserved, $0.

## Active increment — preserve Calendar guest details during rescheduling

- The exact approved guest list remains in the review and receipt check.
  Google keeps the existing attendee records when the addresses match.
  An approved change to the guest list still submits the exact list.
- A partial attendee read stops an unissued update. If Google has already
  accepted the update, a partial read keeps the outcome uncertain until
  a complete read verifies it. Recovery does not send another PATCH.
- Connector and local voice correction fixtures kept an accepted RSVP
  and optional-guest flag across correction and recovery. All 382
  distinct packaged tests passed. The six focused cases passed three
  runs. See docs/action-corrections.md. Owner disabled, saved SMS HTTP
  403, $0.

## Active increment — carry the Calendar time question to text

- A caller can move a Calendar AM/PM or start-and-end-time question to
  the verified text thread. The short answer keeps the original date
  and needs the exact text delivery receipt. The result requires a
  fresh review and approval.
- Signed fixtures exercised midnight and journal reopen, an early
  response followed by an approved RCS availability check, a different
  message route and an erased question. The prior guest handoff record
  still works. All 716 distinct packaged tests passed, and the 12
  focused tests passed three runs. See docs/voice-text-handoff.md.
- Bandwidth again allowed the number assignment and product reads and
  denied the Messaging settings reads. The original outbound HTTP 403
  remains saved. Owner disabled, $0.

## Active increment — move a Calendar guest question from phone to text

- The owner can say “text me instead” after a phone Calendar guest
  question. The explicit handoff sends a short question on the existing
  verified route and keeps the meeting and guest guesses out of the text.
  A matching receipt and fresh reply complete the saved draft for review.
- Signed Gather, streaming loopback, SMS and RCS fixtures cover the
  approval boundary, delivery ordering, exact guests, no guests, a
  different route, Google disconnect, repeats and a change of topic.
- A signed priority mute between phone packet admission and capture now
  clears submitted audio before ending the stream. A synchronized
  loopback fixture reproduced the missing clear and verified the repair.
- All 589 distinct packaged tests passed. The ten focused handoff and
  mute tests passed on three runs. See docs/voice-text-handoff.md. Owner
  disabled, saved outbound 403 unchanged, $0.

## Active increment — reuse a handoff when the caller repeats it

- A repeat on the same authenticated call or local voice session observes
  the original text task and delivery receipt. A definite failure can
  still be retried. The original native binding and deadline stay in place.
- Signed Gather, streaming loopback and native route-removal fixtures
  sent one text per handoff. Local tests covered a late receipt and a new
  session. All 161 targeted packaged tests passed. See
  docs/voice-text-handoff.md. Owner disabled, saved outbound 403
  unchanged, $0.

## Active increment — continue a Calendar draft after a guest question

- A short reply with exact addresses or “no guests” can complete the
  saved meeting draft without another model call. The original time and
  review fields are preserved. The replacement needs fresh approval.
- Fixtures covered a local midnight and restart, interrupted voice,
  an early signed Bandwidth answer followed by fresh delivery evidence,
  and Google disconnect. All 244 targeted packaged tests passed.
  See docs/batch-a-evidence.md. Owner disabled, saved outbound 403
  unchanged, $0.

## Active increment — ground the guest list for a new Calendar event

- A proposed Calendar create uses the exact guest addresses in the current
  owner's invitation. Ambiguous, omitted or additional guests prompt
  clarification. Quoted event content supplies no guest identity.
- Review, approval and dispatch recheck the saved guest list. A fixture
  date correction held its original guessed invite, and a separate
  approved booking verified both exact guests. All 238 targeted packaged
  tests passed. See docs/batch-a-evidence.md. Owner disabled, saved
  outbound 403 unchanged, $0.

## Active increment — recover a pending draft with an exact recipient edit

- The stale-contact refusal gives the draft ID. An exact edit recovers
  that draft with the model offline and requires its own review. Only
  the recipient changes. The review is bound to the saved draft and edit.
- Signed Bandwidth fixtures withheld approval until the replacement
  review was delivered. The complete flow wrote one exact fixture email
  after reopen. Local voice held dispatch after source removal. All 190
  targeted packaged tests passed. See docs/batch-a-evidence.md. Owner
  disabled, saved outbound 403 unchanged, $0.

## Active increment — withhold a review after its saved contact changes

- An unsent review or queue notice rechecks its contact revision before
  dispatch, including after OAuth. Submitted parts keep their receipts.
  Approval refusal and work status ask for the current address.
- Signed Bandwidth and RCS fixtures withheld stale reviews. A reopened
  Bandwidth worker preserved the issued part of a multipart review and
  stopped the unsent suffix. All 306 targeted packaged tests passed.
  See docs/batch-a-evidence.md. Owner disabled, saved outbound 403
  unchanged, $0.

## Active increment — preserve recipient identity through a correction

- A recipient edit uses the exact unquoted owner address. Unclear requests
  ask for one address. The replacement retains its saved contact revision
  when the recipient is unchanged and rechecks it at review and dispatch.
- Signed text and local voice fixtures exercised the corrected recipient,
  quoted message data, fresh approval, and a contact edit before restart.
  All 654 targeted packaged tests passed. See docs/batch-a-evidence.md.
  Owner disabled, saved outbound 403 unchanged, $0.

## Active increment — preserve priority mute and clear queued phone audio

- A reordered authenticated mute can take effect within the existing
  delivery window, including after a Company context change. A signed
  resume needs a newer timestamp. The retired call stays closed.
- In six matched synthetic-audio loopback trials the updated package
  sent a terminal `clear` before closing. Median callback-to-clear time
  was 36.64 ms. The prior package closed before clearing fresh mutes and
  dropped delayed mutes. All 463 targeted packaged tests passed. See
  docs/drycrew-contact-loss.md. Owner disabled, saved outbound 403
  unchanged, $0.

## Active increment — honor home link loss after leaving Company

- Explicit link loss retires an unissued home approval even if Company
  is off. A previously issued operation stays available for verification.
  A newer online confirmation restores the analog link without launching
  a review or send. Normal conversation keeps its context.
- The paired crash rehearsal held the former lease after a separate
  intake process exited. The prior package wrote once to the fixture
  mailbox. The updated package wrote only after a fresh review and
  approval following a 72-hour simulated delay. All 457 targeted packaged
  tests passed. See docs/home-link-recovery.md. Owner disabled, saved
  outbound 403 unchanged, $0.

## Active increment — keep follow-up status tied to its original turn

- An implicit work status request uses owner links from the current
  conversation and stops at a later correction. A new status request can
  select the corrected task. Explicit task IDs still select the exact task.
- Signed SMS, signed phone result and local browser fixtures passed the
  replacement and context boundaries. All 442 targeted packaged tests
  passed. There were zero provider writes in the new status fixtures.
  See docs/current-work-status.md. Owner disabled, saved outbound 403
  unchanged, $0.

## Active increment — reflect correction holds in work status

- Text and voice now report the durable correction hold. A delivered
  review keeps its receipt, and status stops prompting for approval while
  that review is held. Issued work keeps its uncertainty or saved result.
- The Bandwidth fixture replaced a stale status during OAuth, with zero
  requests to send its old text. The exact hold survived voice playback
  refresh. All 430 targeted packaged tests passed. A fresh live read-only
  check found four HTTP 200s and four HTTP 403s. Owner disabled, saved
  outbound 403 unchanged, $0.
  See docs/current-work-status.md and docs/bandwidth-provider.md.

## Active increment — speak saved Calendar availability and event lists

- Voice status speaks local Calendar times, retains coverage limits and
  distinguishes the repeated hour at daylight-saving changes. Long results
  get a counted preview sized for the saved speaking speed. The full
  receipt stays in activity.
- Paired signed phone fixtures with local Windows synthesis reduced a
  one-period availability reply from 29.24 to 15.93 seconds. The five-event
  case previously failed to render. It now finishes a preview in 31.27
  seconds at 1× and 40.68 seconds at 0.5×. All 345 targeted packaged tests
  passed. See docs/current-work-status.md. Owner disabled, saved outbound
  403 unchanged, $0.

## Active increment — keep private and retired activity out of briefings

- Ordinary completed-work briefings exclude Company actions and their
  replacements, retired account sessions and erased work. The saved
  briefing keeps its original set of completion events through dispatch
  and recall and rechecks which events are visible.
- Two fixture journals generated by the prior wheel reopened on the
  updated package. The regular briefing reached the fixture adapter.
  The one with private activity was retired. All 610 targeted packaged
  tests passed. See docs/policy.md. Owner disabled, saved outbound 403
  unchanged, $0.

## Active increment — recall the latest saved briefing across channels

- The regular assistant can read back a verified saved briefing by text
  or voice. `LATEST BRIEFING` bypasses inference. The reply stays bound
  to the same record and checks freshness and permissions again before
  SMS dispatch or during browser playback.
- Signed SMS and local voice fixtures cover the lookup, outbox and
  playback checks, Company isolation and Google disconnect. All 363
  targeted packaged tests passed. Local Qwen routed four intents correctly
  across five attempts, including a voice retry after a timeout. See
  docs/policy.md. Owner disabled, $0, saved outbound 403 unchanged.

## Active increment — ground news and yield briefings in public sources

- The briefing worker can use Federal Reserve Board releases and FRED
  daily 2- and 10-year Treasury yields. Both are opt-in. It keeps
  publication or observation dates separate from retrieval times.
- A signed fixture schedule ran after worker restart and made two
  public HTTPS reads, both HTTP 200. The delivery receipt was synthetic.
  Local regressions covered outage, stale data and disabling a source
  during retrieval or while a reply was queued. All 1,154 packaged
  cases passed across the initial run and timing-case reruns. See
  docs/policy.md. Owner disabled, $0, saved outbound 403 unchanged.

## Active increment — summarize recent lead intake in scheduled briefings

- Business briefings show counts and saved qualifications for recent
  owner and currently permitted Gmail lead records. They retain source
  scope and snapshot time. Contacts and estimates stay in the journal.
- A signed schedule and reopened worker produced one aggregate from
  a fixture Gmail discovery and an owner record. The dispatch check
  blocked an obsolete aggregate after Bandwidth authentication.
  Google disconnect cleared imported results and retained the owner
  record and the issued delivery receipt. All 1,148 packaged tests
  passed. See docs/policy.md. Owner disabled, $0, saved outbound 403
  unchanged.

## Active increment — honor the owner's briefing categories at dispatch

- Scheduled briefings collect Calendar only when meetings are selected.
  The outbox rechecks the saved selection at pickup and transport. It
  retires stale unsent parts and preserves already submitted receipts.
- A signed schedule fixture verified two occurrences without a new chat.
  The completed-only occurrence made zero Calendar requests. After
  reopening the worker, the meetings occurrence made one fixture GET.
  The Bandwidth and RCS request checks held stale payloads. All 1,270
  packaged tests passed. See docs/policy.md. Owner disabled, $0, saved
  outbound 403 unchanged.

## Active increment — stop a stale browser voice status reply

- A selected status that changes during browser playback now cancels
  the old speech and clears the displayed reply. The acknowledged prefix
  stays in history. A later request and the action keep their own state.
- Three muted native Chrome trials measured a 105 ms median from the
  saved change to the browser's cancel call. The prior wheel was still
  speaking stale status after 650 ms. Acoustic and carrier timing remain
  unverified. All 1,086 packaged tests and 26 browser checks passed.
  See docs/local-voice-lab.md. Owner disabled, $0.

## Active increment — check read access to Bandwidth HTTP Messaging settings

- The read-only preflight distinguishes the catalog's HTTP V2 listing
  from the credential's access to account HTTP Messaging settings.
- Live reads confirmed the dedicated number's linked location and the
  SMS and HTTP V2 catalog entries. The account's HTTP settings read
  returned 403. Its private correlation is in the support draft. All
  865 packaged tests passed.
- The saved outbound 403 still gates the physical handset round trip.
  Provider confirmation is needed for the current number's SMS enablement
  and minimum access. Owner disabled, $0. See docs/bandwidth-provider.md.

## Active increment — verify Gmail recovery against existing live messages

- The packaged connector recovered the November 16 self-send and reply
  through the new combined Sent lookup. Both had rewritten RFC IDs.
  It verified the exact owner recipient and original thread from real
  Gmail. Only the temporary journal copy simulated a missing receipt.
- The final run made seven Gmail reads and one OAuth refresh. All
  returned HTTP 200. The unrelated-identifier check returned no results.
  No Gmail writes or new recipient contact. The owner databases and
  original records matched their pre-probe hashes. Owner disabled, $0.
- See docs/google-live-evidence.md. The earlier legacy probe remains
  uncertain, and the saved Bandwidth 403 still gates physical handset
  verification.

## Active increment — reconcile Gmail writes using both message identifiers

- Reopening an operation without a saved Gmail API ID can now recover
  its exact rewritten message through the same bounded Sent query as
  owner reconciliation. A second candidate leaves the action unconfirmed.
- Fixture recovery used Gmail reads only and preserved the original
  send, exact recipient and reply thread. All 834 packaged tests passed.
  The old legacy probe remains uncertain. See docs/google-live-evidence.md.
  Owner disabled, $0. The saved Bandwidth 403 still gates physical handset
  verification.

## Active increment — refresh pending action notices when reconciliation verifies a result

- An unsent uncertainty notice is replaced by the current saved receipt.
  The check runs at pickup and at final transport authorization.
  An already-submitted part keeps its callback evidence and any unsent
  remainder is retired.
- The fixtures preserve prior delivered review parts, use read-only
  Gmail reconciliation and record one exact mailbox write per case.
  A receipt removed during OAuth cannot reach the synthetic SMS provider.
  All 832 packaged tests passed. See docs/model-selected-status.md.
  Owner disabled, $0. The saved Bandwidth 403 still gates physical
  handset verification.

## Active increment — describe failed Google writes from saved evidence

- A worker failure after issuing reports the external outcome as
  unconfirmed in the action notice, detailed status and overview.
  Read-only reconciliation can settle the original without a new write.
- If the connector proves no request entered transport, the worker
  records that fact. Reopening the runtime preserves the no-dispatch
  reply without a provider check or new inference.
- Fixture evidence includes one exact message accepted despite a
  conflicting error and zero provider requests after cancellation at
  reservation. All 828 packaged tests passed. See
  docs/model-selected-status.md. Owner disabled, $0. The saved Bandwidth
  403 still gates physical handset verification.

## Active increment — preserve an unresolved Gmail outcome through Company deletion

- Company clear keeps the local draft attached to a failed issuing send
  while the outcome is unconfirmed. Company erase fences it and keeps
  only the recovery payload for that operation until reconciliation.
- The earlier package bypassed both holds. The fixture used read-only
  mailbox checks to verify one exact send after reconnection and restart.
  Resuming erasure removed the scoped recovery copies, preserved the
  separate context and left the original operation blocked from replay.
- A terminal same-account no-send record allows deletion without a
  Google connection. A different account's proof cannot clear the hold.
  All 825 packaged tests passed. See docs/privacy-lifecycle.md. Owner
  disabled, $0. The saved outbound Bandwidth HTTP 403 still gates physical
  handset verification.

## Active increment — hold matching home drafts after an unresolved send failure

- A linked copy or copy of a copy stays on hold if a matching original
  failed after reaching the issuing stage. Recovery needs a verified
  mailbox result or proof that transport never started.
- The existing owner reconciliation command can now verify that
  original through provider reads. The fixture found its one saved
  message and released a fresh, unapproved review. The wrong owner
  and Google subject could not reconcile it.
- An exact `not-submitted` receipt can also retire the original and
  clear the copy for review across an account epoch change. That path
  made zero provider requests. All 822 packaged tests passed. See
  docs/home-link-recovery.md. Owner disabled, $0. The saved Bandwidth 403
  still gates handset verification.

## Active increment — reopen an expired home send for exact review

- An explicit `HOME REVIEW` can replace a send that expired before it
  marked issuing, even while the analog link stays online. Recovery
  compares the exact saved draft and current account epoch.
- The previous wheel refused recovery after a Gmail preparation expiry
  and while OAuth held a live lease for a task past its deadline. The
  new path retires the lease, preserves the expiry, and gives the exact
  draft a fresh proposal with no approval. Repeating review opens no
  duplicate. A changed recipient cannot use the expiry evidence.
- One Gmail fixture message was verified after a separate approval.
  The transport-timeout control kept its original operation. All 820
  packaged regressions passed. See docs/home-link-recovery.md.
- Owner disabled, $0. The saved SMS HTTP 403 still blocks live outbound
  handset verification.

## Active increment — enforce task expiry at the Google write boundary

- An action now checks its saved deadline at entry and before it records
  issuing. The managed Google connector also checks immediately before
  the write. A live lease and approval cannot extend the task deadline.
- Gmail token refresh and Calendar preflight crossed the deadline with
  zero business writes. Gmail expiry after reservation preserved exact
  `not-submitted` proof after reopening both journals. Status accurately
  reported expiry before dispatch.
- A Gmail fixture already in transport kept its verification after the
  deadline and recorded one exact mailbox message. All 818 packaged
  regressions passed. See docs/home-link-recovery.md.
- Owner disabled, $0. The saved outbound Bandwidth 403 still gates the
  physical handset check.

## Active increment — stop approval prompts when the proposal expires

- SMS and native review tasks bind to the exact proposal. Each part's
  deadline is the earlier of its own deadline and the proposal's.
  Twilio's conversation reply keeps its existing parent and operation ID.
- The previous wheel sent a legacy Twilio prompt after the proposal
  expired during adapter setup. The updated dispatcher found the saved
  proposal and withheld the prompt. A quiet-hours fixture expired the
  new review at pickup with zero attempts.
- A partially submitted Bandwidth review expired its unsent parts.
  The first part's late delivery receipt remained valid and could not
  reopen approval. An OAuth delay at expiry made no SMS POST.
- All 706 distinct packaged tests passed. See docs/batch-a-evidence.md.
  Owner disabled, $0. The saved outbound Bandwidth 403 still gates the
  physical handset check.

## Active increment — explain review delivery and task expiry in status

- Shared SMS, native Messages and voice status use the saved review
  evidence. A submitted or partly delivered review stays unconfirmed.
  A rejected review reports failed delivery. Complete review delivery
  leaves the action waiting for exact approval.
- A late final callback replaced a stale status reply before SMS
  dispatch. The 403 fixture rejected a conflicting
  callback and preserved the unapproved proposal. The native fixture
  required a separate approval and verified one exact Gmail write.
- Requests expired before dispatch report expiry both before and after
  the worker sweep. A stopped issuing attempt stays uncertain. All 678
  packaged regressions passed. See docs/model-selected-status.md.
- Owner disabled, $0. The saved Bandwidth outbound HTTP 403 still gates
  actual handset verification.

## Active increment — retain Bandwidth submission rejection types

- A new SMS attempt journals its HTTP status and correlation immediately.
  A subsequent bounded, documented error type can appear in the
  read-only trace. Provider descriptions stay outside the journal. The
  type has no effect on delivery, retry or Google approval.
- The exact-review fixture kept a 403 failed despite a later callback
  and preserved the correlation and `forbidden` type. The saved owner
  403 predates this field. Its trace and original probe stayed unchanged.
- All 644 distinct packaged tests passed, including 175 phone fixtures.
  The four focused checks passed four additional packaged runs.
- Fresh read-only provider checks verified the application and number
  assignment. The SMS settings still returned 403 and the Chrome window
  title showed sign-in. The new correlations are in the private support draft.
  SMS send eligibility still needs a Bandwidth determination. Owner
  disabled, $0. See docs/bandwidth-provider.md.

## Active increment — verify crew recovery from a torn SQLite write

- An actual local voice process saves a draft edit. The fixture kills
  it with a pending operator mute and reopens disposable database copies
  with complete and partly written SQLite logs. The torn copy keeps the
  prior revision. The complete copy keeps the exact edited draft.
- Both copies start with an unknown link, discard early Resume, and
  reconcile the mute. A fresh Resume allows an exact retry. Reconnect
  leaves one draft and no dispatch task.
- Eight packaged fault runs passed both images each. All 188 distinct
  packaged regressions passed on the unchanged runtime wheel.
  Hardware power loss, separate Windows sign-ins and staffed crew
  testing stay open. Owner disabled, $0. Saved owner SMS is HTTP 403.
  See docs/home-link-recovery.md for the commands and evidence.

## Active increment — revalidate the link when a private crew session restarts

- An authenticated browser session holds its local profile exclusively.
  A fresh session changes a saved online link to unknown and keeps the
  exact draft and priority mute after a process kill. An old launch
  token or a competing session leaves the active profile unchanged.
- After the trusted Resume control, the draft can reopen for local review.
  Explicitly restoring the link creates no external task. A second
  profile opened independently and could not retrieve the first draft.
  All 674 distinct packaged tests passed. See docs/home-link-recovery.md
  for commands and fixture results.
- This was a loopback browser protocol test with an actual process kill.
  Physical power loss and a staffed, private dry crew exercise remain
  open. Owner disabled, $0. The saved SMS rejection is still HTTP 403.

## Active increment — recover opted-in cadence after a busy context read

- A nonblocking SQLite busy or locked result discards that cue and
  keeps normal delivery. A fresh cue can adapt speech after the same
  context verifies. The worker still authorizes each audio send.
- The fixture kept the capture through simulated SQLite recovery,
  discarded the original cue and accepted a fresh measurement. A
  confirmed context change or other read failure still retires the
  analysis. See docs/voice-analysis-lab.md.
- All 755 packaged tests passed. The ordinary browser opt-in test
  passed 10 of 10 alternating runs on the new wheel and 8 of 10
  on the prior wheel.
- Owner disabled, $0. The saved outbound SMS result is still HTTP 403.

## Active increment — use saved voice settings for spoken work status

- The phone and browser use the saved voice speed for journal-backed
  work status. The browser loads it when releasing the playback offer.
  A scripted cue can still adjust an ordinary clock reply.
- The matched Calendar comparison checks byte-identical final receipt
  audio and exact approved work. The local recognizer matched all
  eight final openings. Human listening, live Hume and the physical
  handset remain open. See docs/voice-analysis-lab.md.
- All 754 packaged cases passed with a rerun of the 193-test voice
  group after an existing ordinary-analysis failure. A diagnostic
  captured SQLite recovery contention followed by neutral delivery.
- Owner disabled, $0. The saved outbound SMS result is still HTTP 403.

## Active increment — honor analysis preferences at phone playback

- Phone playback rechecks current opt-in and explicit speed. When
  either changes during synthesis, the same unsent answer can render
  once at the chosen or normal speed. If adapted playback has begun,
  the queued tail is cleared.
- The local comparison exercises the corrected Calendar call with a
  fresh fixture cue and with delayed, lost and throttled analysis.
  All seven calls verified the fixture event and all 753 distinct
  packaged tests passed. The local recognizer missed the slowed final
  opening in two of two tries. Human listening, live Hume access and
  the physical call stay open.
- The owner runtime stayed disabled and the saved Bandwidth 403
  remains open. See docs/voice-analysis-lab.md.

## Active increment — keep a spoken work update after a side question

- A streamed phone call retains the exact Calendar action while
  answering an unrelated question. A later progress update names the
  Calendar request and rechecks its saved running lease.
- “Just listen” suppresses that update. The already approved work
  still verifies and the follow-up text matches the fixture event.
- Three packaged audio replays passed the sequence. All 691 distinct
  packaged regression tests passed. The clock and interruption times
  remain above the initial lab targets.
- This is loopback and synthetic Google evidence. The physical call
  and handset test remain open. Owner disabled, $0. See
  docs/recognition-interruption.md.

## Active increment — stop Bandwidth retries on conflicting delivery receipts

- An authenticated SMS delivery or failure callback can retire a
  rate-limited retry while it waits, after claim or during OAuth.
  Conflicting evidence stays uncertain. Each stopped fixture made one
  SMS POST and none after reopening.
- An expired delivery receipt kept the exact Gmail review unapproved.
  An already authorized retry settled on its own validated native ID.
- All 589 distinct packaged tests passed across messaging, native
  channels, privacy and phone fixtures.
- The owner journal still shows the saved HTTP 403. Live outbound
  access and SMS eligibility for the existing trial are open. Owner
  disabled, $0. See docs/bandwidth-provider.md.

## Active increment — fence a Bandwidth retry at the final dispatch check

- A handoff for a rate-limited SMS can still stop the retry after a
  worker claims it or while it obtains an OAuth token. Each fixture
  made one SMS POST total and made no further write after reopening.
- Once authorized, a new request keeps its own ledger entry. A stale
  receipt could not settle the new request. Its exact native ID was
  required for delivery.
- All 584 distinct packaged tests passed across messaging, native
  channels, privacy and phone fixtures.
- The saved owner send is still HTTP 403. Bandwidth must confirm
  outbound access for the existing trial number. Owner disabled, $0.
  See docs/bandwidth-provider.md.

## Active increment — distinguish Bandwidth handoff from delivery

- The SMS trace records the downstream handoff for an authenticated
  single-segment callback after it matches the current attempt and
  bound native ID. An early or out-of-order callback can be retained
  without changing delivery or unlocking a reviewed action.
- A handoff that conflicts with HTTP 429 while the send is issuing or
  waiting for retry leaves the operation uncertain. Both fixtures
  reopened the journal and made zero additional submission requests.
- All 583 distinct packaged tests passed across messaging, native
  channels, privacy and phone fixtures.
- The saved owner rejection still shows HTTP 403 without a native ID
  or downstream event. Actual outbound access and SMS eligibility
  still need Bandwidth confirmation. Owner disabled, $0.
  See docs/bandwidth-provider.md.

## Active increment — retain the Bandwidth callback cause in the trace

- The read-only journal reports the bounded carrier error code for the
  current held or applied callback. Older applied receipts can recover
  their reason from the exact task. A late delivery supersedes a prior
  expiry in the current trace while the prior evidence stays saved.
  All 580 distinct packaged tests passed.
- The live read confirmed the SMS application and number location.
  Messaging settings, general number details and location SMS settings
  still returned 403. The browser reached Passport sign-in. The private
  draft has fresh read correlations and the saved outbound rejection.
- Next get Bandwidth's decision on SMS enablement and the minimum
  outbound access for the current trial. Owner disabled, $0.
  See docs/bandwidth-provider.md.

## Active increment — compare early phone interruption cues

- The signed holdout records aligned raw and echo-filtered frames of
  synthetic calls while their first reply is playing. Offline Silero
  and two local Zipformer configurations score the same received bytes.
  The comparison excludes activity that began before the intended onset.
- Filtered activity raises cues before 300 ms on all six intended
  interruptions and flags four of eight controls. Both alternate
  recognizers catch only the two quiet inputs after roughly 1.5 seconds.
  All 85 packaged checks passed. See docs/recognition-interruption.md.
- Owner disabled, $0. Real call listening and the 300 ms audible stop
  target remain open. The saved Bandwidth outbound 403 still needs an
  eligibility and minimum-access decision before an owner handset probe.

## Active increment — request a repeat on stable overlapping phone speech

- Three Vosk acoustic chunk settings missed the same quiet request over
  a second voice. The trace showed a single echo-like word followed by
  settled, materially different wording. The gate can now ask for a
  fresh repeat after quiet. Ambiguous words stay out of history and
  action review.
- All six decoder comparison calls completed a corrected Calendar
  fixture flow with one verified write each. The shorter settings
  showed no consistent clear-time gain across the full calls.
  See docs/recognition-interruption.md.
- The final wheel requested a repeat in both previously missed clips
  and preserved playback in the four acknowledgment or keyboard
  controls. The uncertain wording stayed out of caller history.
  All 629 distinct packaged tests passed.
- Owner disabled, $0. Actual listening and the 300 ms target remain
  open. The saved outbound 403 still needs trial-number eligibility
  and outbound access confirmed before the owner handset run.

## Active increment — bind phone echo checks to submitted audio

- A completed reply's expired words no longer hide a new “wait” during
  synthesis. A reply that begins during an open capture can explain later
  inputs as echo. The new echo reference starts at the first admitted
  input sample after submission, so earlier decoder results keep their
  original comparison.
- A paired native replay restored the missing pause. A second signed
  regression preserved playback through an acknowledgment and returned
  echo. The three- and nine-frame Vosk lab settings had faster clears in
  this small replay. The playback target and real listening remain open.
- All 616 distinct packaged tests passed. The packaged Calendar replay
  verified one fixture write and returned matching follow-up text.
  The six-frame comparison repeated with four intended clears and no
  false clears on six negatives.
- Owner disabled, $0. Next verify timing with held-out mixed speech while
  pursuing the minimum outbound grant and trial-number eligibility behind
  the saved Bandwidth 403. See docs/recognition-interruption.md.

## Active increment — retire old phone media on a context switch

- The streaming host retires open recognition and old buffered playback
  when the saved context changes. The same private call accepts a fresh
  utterance after quiet. An idle switch discards the previous input buffer.
- Three signed local loopback cases reproduced and closed the gaps. Owner
  disabled, $0. Physical hearing and carrier acceptance remain open.
  See docs/drycrew-speech-review.md.
- All 600 distinct packaged tests passed. In paired synthetic speech
  replays, both builds completed one exact Calendar fixture write. The
  new build's interruption clears took 600 and 691 ms, above the 300 ms
  lab target. The Bandwidth outbound SMS 403 remains open.

## Active increment — retire expression analysis when context changes

- Browser and phone analysis bind worker checks to the context at capture
  start. In signed phone loopback, an old capture could no longer open
  analysis or send a queued frame after a private context switch. Cached
  cadence became neutral while the analysis reader was still held.
- All 618 distinct packaged tests passed. Nine neutral Vosk and Windows
  SAPI loopback replies submitted their first audio at a median 782 ms
  and p95 814 ms after estimated speech end.
- Owner disabled, $0. Live Hume eligibility, physical listening and the
  Bandwidth outbound 403 remain open. See docs/voice-analysis-lab.md.

## Active increment — keep scheduled lead work at its reviewed time

- Scheduled lead reviews show the exact date, time and offset. Too-early
  approval stays unqueued, even if the worker handles it after a delay.
  The worker and final authorization enforce the original schedule.
- The fixture resumed after a queue date was moved earlier, sent one
  exact message at the original time and ignored the duplicate approval.
  A read-only owner check found no saved lead actions. Owner disabled, $0.
  Live handset verification still needs the Bandwidth outbound 403
  resolved. See docs/lead-workflows.md.
- All 632 distinct packaged tests passed, including the phone group.

## Active increment — match older proposals to their original reviews

- Approval binds an older proposal only after its exact details match the
  saved review. RCS, multipart Bandwidth and scheduled lead fixtures
  exercised changed details and successful recovery of the original.
- All 619 distinct packaged tests passed, including signed RCS and phone
  approval and correction cases.
- The owner journal had zero legacy proposals and stayed unchanged.
  Owner disabled, $0. The saved Bandwidth outbound 403 still gates the
  distinct live handset test. See docs/batch-a-evidence.md.

## Active increment — require exact approval evidence after restart

- A queued legacy approval without a payload digest cannot authorize
  dispatch. The previous wheel sent a changed draft in the local signed
  RCS fixture. The new wheel refused it and asked for a fresh review.
  A distinct newly approved draft produced exactly one Gmail fixture send.
- All 597 distinct packaged tests passed, including signed RCS and phone
  approval, handoff and correction cases.
- The disabled owner journal had no such pending approvals. The Bandwidth
  portal redirected to sign-in. The later outbound 403 remains open.
  No live write and $0 spent. See docs/batch-a-evidence.md.

## Active increment — recheck the original Bandwidth probe safely

- The packaged read-only log lookup accepts the original private probe
  journal. Bandwidth returned zero rows in the exact window. The original
  result stays uncertain and the owner database, configuration and journal
  were unchanged. No handset confirmation, sends or spend.
- A separate saved HTTP 403 still gates Batch A. Use its correlation to
  confirm free-trial outbound access and SMS eligibility on the existing
  number. The owner task remains disabled. See docs/bandwidth-provider.md.
- All 473 distinct packaged checks passed after updating the stale RCS
  assertion for a revocation during cancellable Google setup.

## Active increment — finish erasure of a provably unsent Google write

- Company erasure uses terminal local Google proof after disconnect. The
  draft and task payload are erased, and the old ID retains its fence.
- A reopened fixture resumes connector cleanup after an injected failure.
  Timeouts with possible submission and proof from a different account
  remain unresolved. Owner disabled, $0.

## Active increment — recover Google reservations with proof of no send

- The final connector refusal proves when a reserved write never reached
  transport. Home reviews and spoken corrections can use that proof to
  retire the original and request fresh approval. A transport timeout still
  keeps the original for reconciliation.
- Local mail and Calendar fixtures verified one exact write each after
  the replacement was freshly approved. Owner disabled, $0.

## Active increment — keep Google preparation cancellable through reconnect

- Gmail and Calendar write preparation stays outside the issuing stage.
  The connector rechecks authority after committing the write marker.
- Local fixtures cancel an approved home draft during OAuth refresh and
  a Calendar action during its initial GET. Reconnect leaves the old
  approval retired. One fresh home review writes the exact fixture message.
  Owner disabled, $0. Live outbound Bandwidth access remains open.

## Active increment — measure a brief volume reduction during phone overlap

- The signed local harness verifies outgoing volume and sample order with
  fixed and continuous returned audio. It completed 24 synthetic calls.
- Genuine interruptions began reducing volume in 94–166 ms. Continuous
  echo had the same 740 ms median clear time in both arms. Five of six
  intervention controls received unwanted volume changes. Keep this arm
  in the lab. Live carrier verification and the 300 ms target remain open.

## Active increment — keep retired phone calls closed after resume

- Priority mute and entry into `drycrew` expire existing carrier call
  sessions. Resume permits a fresh PIN-authenticated call. The journal
  rejects delayed speech from the earlier call even if a stale check passed.
- Three local regressions reproduced the prior behavior. The owner task
  stayed disabled and spending was $0. Live Bandwidth outbound permission
  and physical phone evidence are still open.

## Active increment — enforce the shared-room policy on phone callbacks

- Signed carrier speech is refused during priority mute or required
  shared-room review. A stale session check cannot save a blocked
  transcript. Use the private browser to review shared-room speech.
- Four local regressions reproduced the gap on the prior build. The
  owner runtime stayed disabled and spending was $0. Live Bandwidth
  outbound authorization and physical phone evidence are still open.

## Active increment — preserve definite Bandwidth rejections on recovery

- The journal restores an unambiguous rejection for the same attempt.
  A held callback cannot settle conflicting HTTP evidence.
- The fixture recovered HTTP 402 and 403 after worker loss and cleared
  a pending local erasure when a 403 arrived after its lease was fenced.
  The owner journal still shows the saved outbound 403 with no handset
  evidence. Owner disabled, $0. Bandwidth outbound authorization remains open.

## Active increment — recover a validated Bandwidth acceptance

- The configured adapter journals the exact accepted message ID
  after response validation and before the worker saves completion.
- Recovery restores submitted status, then applies only matching
  delivery. The fixture preserved that distinction after worker
  exit and late lease completion, with one POST each. Invalid 202
  content remained uncertain. Owner disabled, $0. Live Bandwidth
  outbound authorization remains open.

## Active increment — settle early RCS receipts after the attempt

- Configured RCS holds terminal receipts during a send. A definite
  rejection leaves the message failed, including on lease recovery
  or during local erasure.
- A fixture that previously queued Gmail from a rejected review
  now leaves it proposed. Legitimate held deliveries still settle
  the original message after response or recovery. Owner disabled,
  $0. Live RCS and separate Bandwidth outbound authorization remain open.

## Active increment — recover and erase unsent RCS

- A configured RCS reservation that never reached the final send
  check now records a pre-send failure after interruption. Erasure
  and Google disconnect can cancel the unsent reservation directly.
- The prior package saved a blocked erasure job with zero fixture
  POSTs. The current package reopened and completed it without
  replay. Post-send uncertainty still reconciled on the original ID.
  Owner disabled, $0. Live RCS and the Bandwidth 403 remain open.

## Active increment — require RCS request authority for delivery receipts

- The configured RCS worker records final request authorization after
  OAuth. A reserved UUID alone cannot settle a signed receipt.
- The fixture withheld approval of the unsent review and rejected
  late delivery for a crash before the final check. A callback
  inside the actual fixture POST still settled the original message.
  Owner disabled, $0. Live RCS and the Bandwidth 403 remain open.

## Active increment — reconcile a bound iMessage during local erasure

- The Mac receipt watcher can read delivery evidence for an uncertain
  operation that retains its exact accepted dispatch and Apple GUID.
- A fixture reopened the erasure journal, rejected a different GUID
  and a GUID without acceptance, verified the original delivery mark,
  and removed the scoped local copy with zero retries. Owner disabled,
  $0. Live Mac relay correlation and iPhone observation remain open.

## Active increment — retire reserved Company text before provider submission

- The final Bandwidth and configured RCS checks compare the reserved
  text's context generation with current Company state.
- A signed switch to dry crew during OAuth withheld a fixture private
  reply. Signed offline and online controls withheld a reserved RCS
  check-in during the same slot. Reopening and ticking did not replay it.
  The future schedule stayed in place. Owner disabled, $0. Physical
  crew acceptance and Bandwidth outbound authorization remain open.

## Active increment — check authority at Google submission

- Google rechecks action authority after reading the token revision
  and preparing the request. The worker checks the current lease and
  recorded cancellation after checking the route and applicable grant.
- The prior wheel made three unauthorized fixture writes across Gmail
  send and Calendar create and update. The updated wheel issued zero
  writes in those cases and withheld authority after a late owner
  cancellation. Existing post-submission effects still need receipts or
  reconciliation. Owner disabled, $0. The live Bandwidth 403 is open.

## Active increment — keep uncertain Calendar writes read-only

- A previously reserved Calendar create or update uses the same exact
  receipt check as explicit reconciliation. An absent event or stale
  view leaves the outcome uncertain. A definite rate-limit rejection
  can be retried.
- The prior fixture recreated a deleted event after losing its creation
  response and attempted a second PATCH after a stale read. The new
  package made only GETs in those cases. Two connectors sharing an
  encrypted journal produced one POST and one event. Owner disabled,
  $0. The live handset and Bandwidth outbound authorization remain open.

## Active increment — recheck exact reviews after OAuth

- Before submission, the outbox checks that a tagged review still has
  a live proposal with the exact saved digest. A correction can retire
  a reserved review, and an ambiguity hold can keep it waiting.
- Signed Bandwidth and configured RCS SDK fixtures injected a correction
  during credential refresh. The prior package sent the original review.
  The corrected package suppressed it. The Bandwidth hold fixture stayed
  queued without submitting. Owner disabled, $0. The live 403 remains open.

## Active increment — keep smart punctuation out of the correction path

- An exact “Actually, let’s drop it” now clears conversational focus
  without holding the earlier action. Text, RCS and voice share control
  matching. Genuine corrections and exact cancel retain their own paths.
- In a signed RCS fixture the original proposal survived reopen, and a
  later exact approval sent one email to the reviewed recipient. Text
  tested the phrase under all three profiles. Voice retained the original
  work after direct, prefixed and acknowledgment-prefixed controls. Owner
  disabled, $0. Live handset acceptance remains open.

## Active increment — inspect an unvalidated SMS ID without unlocking review

- The journal distinguishes the saved accepted ID from a unique
  candidate in the current HTTP 202 attempt. A read-only message log
  lookup checks the route and receipt time. Conflicting IDs and stale
  results stay inconclusive.
- A fixture reported matching candidate metadata while VANCE kept the
  SMS uncertain and the Gmail action proposed. No receipt or approval
  changed. The original owner probe and later 403 remain open.
  Owner disabled, $0.

## Active increment — bind SMS delivery to validated acceptance

- Bandwidth HTTP 202 metadata can contain a candidate ID before exact
  response validation. A matching callback now waits for the validated
  acceptance. Wrong response text stays uncertain and blocks review.
- Valid acceptance saves the native ID before usage accounting. A
  worker exit preserved the submission across reopen, and the matching
  receipt settled it without another POST. The owner journal still
  shows the original unknown probe and later 403 with no native ID or
  callback. Owner disabled, $0.

## Active increment — isolate late phone audio from a post-reply status question

- Delaying the second clock-reply chunk reproduced the earlier third
  clear. The old fixture counted the quiet gap from the first chunk.
  The corrected fixture observes the whole reply before starting the
  gap. A separate fixture still speaks inside the echo window.
- Phone interruption reports now include the estimated playback end
  relative to caller onset and the count of unsent samples when the
  clear reached the socket. Both Calendar cases retain exact approval
  and one verified fixture write. Owner disabled, $0. Handset playback
  and the live call remain unverified.

## Active increment — recover a frozen home draft without duplicating its send

- The private editor can save a versioned copy locally after a Gmail
  account change. Copies carry the original draft ID in the local
  journal. Exact copies wait while a matching review is active or a
  matching send is unconfirmed. A changed message needs its own review.
- A synthetic Gmail send lost its response after acceptance. After
  reconnect and journal restart, a copy saved offline stayed local as
  the link returned. Read-only reconciliation verified the original. A
  fresh review made a proposal and the send count stayed at one. Owner
  disabled, $0. Live handset acceptance remains open.

## Active increment — keep home drafts local until Gmail can review them

- A revoked grant, an unfinished reconnection or missing Gmail scopes
  leaves the draft local and explains what the owner can do. Review
  uses the current simulated link and account epoch.
- Publishing a connection created no task. A fresh review and approval
  produced one exact fixture email. A revoked draft preserved its
  contents across reconnect and still required a new draft under the
  new epoch. Owner runtime disabled, $0. Live handset proof remains open.

## Active increment — resolve a delivered Calendar date question offline

- An exact date answer can open review using the original request's
  saved title, window and timezone without waiting for the model.
  Dispatch rechecks the question and its delivery evidence. A missing
  clock range prompts for date and times together.
- Signed RCS and local voice fixtures exercised the path. The model-off
  booking verified once after approval. Removing delivery proof after
  approval withheld the Calendar read even with a standing grant.
  Owner runtime disabled, $0. Live handset proof remains open.

## Active increment — let the owner repeat an early Calendar answer

- If the original time or AM/PM question is now confirmed delivered,
  VANCE asks for a fresh answer and saves the original question binding.
  Another topic breaks the retry path. Review still requires the new
  answer and exact approval.
- Signed local RCS fixtures rejected two early PM replies and accepted
  a fresh morning answer after a database reopen. The only Calendar
  request followed approval. Owner disabled, $0. Live handset proof is open.

## Active increment — require delivery before binding Calendar answers

- Timed text answers for a conflicting date, AM/PM or a complete
  time range use the saved question and its delivery timestamp.
  A receipt that arrives after the answer cannot validate it later.
- The prior package opened reviews from three early answers. The
  updated fixture did so only after a fresh answer. A delivered
  Bandwidth SMS question also accepted a fresh RCS answer and led to
  one verified Calendar read after exact approval. Owner runtime
  disabled, $0. Live handset proof remains open.

## Active increment — keep delayed corrections from newer work

- Timed SMS and native corrections check newer owner turns across
  channels before changing a request or its replacement. The existing
  stale-input receipt prevents replay. A later callback for an older
  source does not block a correction authored after that source.
- Signed SMS and RCS fixtures preserved both newer requests. A fresh
  cross-channel correction passed review, approval and a single
  verified Friday Calendar create. Owner runtime disabled, $0.
  Live handset proof remains open.

## Active increment — fence streaming turns after socket loss

- The phone media stream checks its bound WebSocket alongside carrier
  authority. Once the transport closes, buffered media cannot start a
  correction and a handoff still waiting to commit cannot queue a text.
- Real loopback sockets with simulated carrier audio preserved the
  earlier Thursday request and withheld the late handoff. A handoff
  already queued delivered exactly once in the fixture. Live phone
  and handset proof remains open. Owner runtime disabled, $0.

## Active increment — carry browser priority mute across reconnect

- The dry-crew browser's Human channel control stops media locally and
  publishes the operator mute signal from the authenticated socket. On
  reconnect the host applies that pending signal before normal input.
- All three native Chrome fixture runs kept the mute through a busy
  journal and disconnect. All three runs on the prior wheel lost it.
  Explicit resume left capture and speech off until the user enables
  them. Owner runtime disabled, $0. Participant acceptance remains open.

## Active increment — explain what happened to an early approval

- VANCE distinguishes unconfirmed review delivery from an approval
  that arrived before the now-confirmed review. It asks for a fresh
  approval in the second case. Butler, Robotic and Friend use the same
  saved decision with different wording.
- Bandwidth SMS, RCS and iMessage relay fixtures blocked early
  approvals. Valid fresh approvals reached the same exact action.
  The packaged suites passed 465 tests with one skip. Owner runtime
  disabled, $0. Bandwidth outbound authorization remains open.

## Active increment — refresh text replies before sending

- SMS and configured RCS recheck the saved work state after transport
  setup. Completed or cancelled work can replace a stale status before
  its first send. Approval and queued-work notices use the same grant
  and journal checks at reservation and send.
- Twilio and RCS fixtures each sent one fresh cancellation status.
  Bandwidth withheld the queued notice after fixture grant expiry
  during OAuth. The exact wheel passed 462 checks with one skip.
  Owner runtime disabled, $0. Live handset proof remains open.

## Active increment — require native approval on the reviewed thread

- A native text review keeps its original thread through approval and
  dispatch. A fresh grant for that same thread still works. Voice
  reviews keep the exact saved native binding.
- Source fixtures blocked approval by SMS after an RCS review, approval
  from a different iMessage thread, and a mismatched saved approval on
  reopen. They verified the exact Gmail write after valid approval. The
  exact wheel passed 534 checks with one skip.
- Fresh Bandwidth reads returned HTTP 403 for both messaging settings
  checks. The private support draft has the correlations. Owner runtime
  disabled, RCS unconfigured, spending $0. Live handset proof remains open.

## Active increment — report a streaming handoff timeout

- A streaming caller hears when text delivery is unconfirmed at the end
  of the wait. If a matching receipt arrives during synthesis, VANCE
  confirms delivery and offers voice or text. The call stays available.
- Signed SMS and RCS fixtures each submitted one text. The saved owner
  SMS trace still shows one HTTP 403 with no provider ID or callback.
  The exact wheel passed 400 checks with two skips. Owner RCS
  unconfigured, runtime disabled, spending $0.

## Active increment — close a private voice session during a reply

- Normal close and abrupt TCP loss retire a reply without an error-send
  retry. The lab checks the socket before admitting a command. A playback
  report already read before disconnect can still save its exact prefix.
- Paired native Chrome runs cleared the private pane, rejected the used
  launch link and saved no unplayed reply. Socket fixtures confirmed that
  a late Habitat command did not run and independent approval was intact.
- The independent worker verified one exact Calendar fixture write. The
  exact wheel passed 463 checks with two skips.
- Participant, physical audio and live carrier checks remain open. The
  owner runtime stayed disabled, and spending was $0.

## Active increment — bind shared-room transcript review to its context

- The browser keeps the original capture ID through an edit. The host
  rejects a retired or reused ID and rechecks the capture's context at
  the journal write. A fresh typed message remains independent.
- Two matched Chrome cases showed the prior wheel changing Habitat to
  offline from a stale Drycrew transcript. The new wheel kept Habitat
  online with zero voice turns from the stale submit. The packaged
  suite passed 305 tests and eight browser suites passed.
- Owner disabled, $0. Next test closing a private session while its
  reply is in flight. Participant and physical audio evidence remain open.

## Active increment — separate voice cancellation from carrier clear

- A phone interrupt still retires late playback. A carrier clear is sent
  once for audio submitted since the last clear. The report now records
  why each clear was sent.
- The previous broad fixture's third clear did not reoccur in ten
  isolated baseline traces. A separate authenticated socket regression
  reproduced and now prevents empty-buffer clear packets.
- A shorter pause legitimately cleared newly submitted clock audio.
  The fixture still verified the exact Friday Calendar write after fresh
  RCS approval. The packaged suite passed 248 checks with two skips.
- Physical phone audio and carrier acceptance remain open. The owner
  runtime stayed disabled and there was no spend.

## Active increment — preserve the original thread during voice handoff

- A repeated voice event reports the existing handoff before considering
  a new route. A delivered receipt can stay visible while VANCE keeps the
  caller on voice because the original thread is unavailable.
- Gather and streaming read the same task eligibility. Signed fixture
  media continued when RCS access was lost before dispatch. Closing the
  call and running the worker produced no RCS or SMS submission.
- Live verification needs eligible phone ingress, an approved RCS agent
  and compatible accepted handset. Owner task remains disabled and $0.

## Active increment — preserve uncertainty after RCS expiry

- A matching signed RCS revocation failure leaves delivery unconfirmed.
  Evidence survives an issuing worker lease. Definite rejection stays
  failed. A later authoritative receipt settles the original operation.
- Fixtures cover exact UUID, wrong sender, duplicate and late callbacks,
  lease recovery, voice handoff and the separate approval gate. No
  provider request or spend.
- The owner RCS route remains unconfigured, and handset delivery still
  needs an approved agent and compatible accepted tester. Owner task
  disabled. The original SMS journal and send-authorization gate stand.

## Active increment — read exact Bandwidth submission and callback evidence

- The journal-only check reports submission status, allowed request
  correlation fields, saved native ID and callback stage for one outbound
  task. The check uses the existing owner/account scope.
- A current owner review confirmed the prior welcome's single 403
  and correlation without altering the database. The authenticated
  inbound proof remains. No send, callback change or spend.
- Live handset work needs Bandwidth to confirm that the trial number is
  SMS-enabled and identify the minimum credential grant for the saved
  denial. Next distinct authorized probe collects local trace, callback
  and actual handset observation. Owner task remains disabled.

## Active increment — preserve choice when pausing or asking for a person

- Company offers human-contact guidance on direct requests. Quoted,
  hypothetical and negated language stays on the conversation path.
- Wait cancels queued browser playback before the new turn asks what
  should change. An existing exact approval remains untouched.
- The dry-crew participant rehearsal now specifies separate human-channel
  read-back, shared speech review, device handover, saved draft recovery
  and participant ratings. Participant and physical audio evidence remain
  open, along with carrier handset acceptance. Owner task disabled, $0.

## Active increment — require fresh confirmations after simulated link loss

- Timestamped phone confirmations must follow the latest link boundary
  to restore the simulated link. A home review request with a trusted
  timestamp must follow restoration.
- A three-day fixture gap and the worker startup path preserved the
  offline draft and human-channel mute. The cancelled approval stayed
  retired. Fresh review delivery and approval produced one exact fixture
  mailbox write. No live provider access or spend.
- Participant/device audio and live handset acceptance stay open. Broader
  companion evaluation still needs a repeatable offline session with a
  distinct human channel and participant ratings. Owner task disabled.

## Active increment — show analog availability during model loss

- The lab opens after the isolated model supervisor publishes its identity.
  Company shows simulated link, model readiness and independent microphone
  status. The browser reads the proof while idle. Missing or expired proofs show
  the local fallback. A manual endpoint remains marked unverified.
- Three exact-wheel Chrome runs and two actual Windows launcher runs
  exercised readiness loss, local fallback, restore and priority mute
  with synthetic inputs. No inference requests, provider writes or spend.
- Next rehearse an extended offline crew session with a saved draft and
  independent human communication. Actual crew/audio sessions and carrier
  handset acceptance remain open. The owner task remains disabled.

## Active increment — hold browser priority mute before journal confirmation

- The Human channel button now immediately holds playback and microphone
  controls. The hold remains after a busy-journal response and allows a
  retry. Private fields and stale presentations stay hidden during the hold.
- The account can save the mute before Company is active. Company context
  switches and a delayed signed resume preserve it. A new authenticated
  resume enables controls without starting capture or playback.
- Three native Chrome runs with synthetic capture, eight browser suites,
  201 source tests and 332 exact-wheel tests passed.
- Next show the analog link and local conversation availability in the
  browser during an outage. Verify the independent human channel when agreed
  participants and real device audio are available. Carrier handset and call
  acceptance remain open.
  Owner task disabled, $0.
  [Browser mute evidence](docs/drycrew-contact-loss.md#hold-the-browser-mute-while-the-journal-is-busy)

## Active increment — compare live carrier callbacks with local routes

- The saved Bandwidth SMS application and number association returned 200.
  Messaging settings and the location SMS feature still returned 403.
  The original authenticated inbound proof and previous rejection are
  preserved. The provider's historical inbound lookup returned no rows.
- The Voice inventory confirms inbound and national outbound activation.
  The local Bandwidth Voice and RCS routes are unconfigured. The local SMS
  public origin is unset and its outbound limit is zero.
- The read-only diagnostics now compare configured callback origins and
  route paths without exposing URLs or credentials. The current provider
  evidence is attached to the private support draft. Free outbound Build
  entitlement and the live owner exchange remain open. Owner disabled, $0.
- Focused source 127/127, exact wheel 168/168, and all 158 runtime files
  matched source.
  [Carrier readiness evidence](docs/bandwidth-provider.md#compare-the-provider-callbacks-with-the-configured-vance-routes)

## Active increment — reread an event after a stale Calendar review

- An explicit repeated date correction now reads the exact event version.
  The new review keeps outside title and description changes, preserves
  the failed attempt, and requires fresh delivery and approval before
  dispatch. The renewed patch uses the version returned by the fresh read.
- An outside time change needs clarification. Disconnect during the read
  discards it and prevents a proposal. Disconnect after review cancels it
  and clears the saved read receipt. No stale approval can issue a write.
- Five signed synthetic voice and RCS replays passed. Focused source
  138/138, exact package 410/410 and 158 runtime files matched source.
- The renewed review currently applies to confirmed timed events without
  guests or recurrence. The next live acceptance gate remains the exact
  route from the approved owner's handset through a provider-confirmed
  action and receipt. Owner task disabled, $0.
  [Stale-review evidence](docs/action-corrections.md#recheck-the-current-calendar-event-after-a-stale-review)

## Active increment — keep Calendar receipts visible during spoken readback

- The signed fixture delivered a verified Friday receipt while the caller
  waited to repeat the correction. The clearer Saturday correction proposed
  an update to the same event. Voice explained that the original booking had
  been saved and directed the caller to the exact replacement review.
- A fresher Calendar event version made the stale approval fail. The outside
  edit was preserved and no update ran. The RCS reply and spoken status both
  explained why a new review was needed. Replaying the stale approval and
  asking for saved status caused no provider traffic.
- Four signed synthetic calls passed. Focused source 154/154, exact wheel
  369/369, and 158 package files matched source.
- Next, verify a fresh read of the changed event followed by a separately
  reviewed update. Actual carrier, handset and human speech proof remain
  open. Owner disabled, $0.
  [Readback evidence](docs/action-corrections.md#keep-the-original-receipt-visible-while-waiting-for-a-repeat)

## Active increment — correct an approved booking while its worker is active

- Real workers held before issuing or before a connector reservation made
  zero Calendar requests for Friday. An already accepted Friday event was
  verified by a read and moved to Saturday with one freshly approved update.
  Every fixture ended with exactly one event and a matching RCS receipt.
- In an outcome check, VANCE now explains that it is checking whether
  Google Calendar saved the original booking. It uses the channel's wording
  profile. A finished but unverified check still leaves the change on hold.
- All six signed acoustic fixtures needed a clearer repeat and then completed.
  Focused source 135/135 and 325 packaged cases passed across the full sweep
  and a corrected revisions rerun. All 158 runtime files matched source.
- Next exercise a worker that finishes while the repeat is still
  pending. Live handset and carrier-call proof remain open. Owner disabled,
  $0. [Worker-race evidence](docs/action-corrections.md#correct-a-booking-while-the-calendar-worker-is-active)

## Active increment — change an approved Calendar booking during a call

- After approval and before dispatch, a spoken “Saturday of that week,
  same time” cancelled a Friday booking in the signed local fixture.
  The earlier approval and an early Saturday approval produced zero
  Google fixture requests. A fresh approval after the Saturday RCS
  review was delivered produced one verified Saturday booking and a
  matching receipt in the same thread.
- A Sunday boundary that could change the date asks for clarification.
  If the prior work has already reached Google, recovery reads the actual
  result before proposing a review for the update to that same event.
- Three of four synthetic phone runs completed the correction on the first
  try. Quiet Zira required a clearer restatement. Friday stayed queued
  until the restatement was admitted. All four verified the Saturday
  fixture booking after fresh approval. Next, exercise the worker race
  around an uncertain spoken correction and its restatement.
- Focused source 121/121 and exact wheel 321/321 passed. All 158 runtime wheel files
  matched source. $0, owner task disabled. Actual carrier, handset and
  human speech acceptance remain open.
  [Calendar correction evidence](docs/action-corrections.md#change-a-reviewed-calendar-booking-by-phone)

## Active increment — use natural period answers for saved Calendar questions

- The exact Calendar continuation accepts “in the morning,” “in
  the afternoon” and “in the evening” against the immediately
  preceding saved question. The date and time window remain
  bound to the source. Following a topic change, the words stay
  in ordinary conversation.
- Nine signed synthetic replies with timely delivery reached
  exact RCS review and verified one Calendar fixture booking
  each after approval. Whisper read four out of four matched
  longer morning/afternoon clips and the extra evening clip,
  and three out of four initials. Vosk got all nine. The
  missing and late delivery controls started no work.
- Source 78/78 and exact wheel 318/318 passed, with three more
  signed RCS checks passing from the wheel.
- Next, compare matched human or more varied permitted acoustic
  inputs and exercise a caller's correction of an already-sent
  review. Owner disabled, $0. Live carrier and handset acceptance
  remain open.
  [Natural period evidence](docs/calendar-intent-contract.md#use-natural-morning-or-afternoon-answers-for-a-saved-calendar-question)

## Active increment — answer a delivered Calendar question by phone

- A short voice answer to a text clarification now requires the
  exact question's delivery receipt before speech intake. The
  work retains the original Calendar operation and exact review.
  The phone's own clarification asks for the full request and
  time because carrier submission provides no playback receipt.
- Four signed phone replays used actual Vosk on Windows phone
  audio. Delivered questions led to one fixture event creation
  and one availability check after independent RCS review and
  approval. Absent or late delivery caused zero proposals or
  provider calls. The title Rehearsal survived review and write.
  Focused source 77/77 and exact wheel 316/316 passed.
- Next, compare more natural period answers with real decoders.
  Shadow Whisper misheard isolated “P M” while Vosk recognized it.
  Owner disabled, $0. Live carrier and handset acceptance remain
  open.
  [Calendar clarification evidence](docs/calendar-intent-contract.md#continue-a-delivered-calendar-clarification-on-a-phone-call)

## Active increment — scope bare time answers to the phone prompt

- The opt-in phone host opens a bounded window after submitting a
  time prompt. Both decoders must agree on hour, minute and AM/PM.
  VANCE reads back the value and asks for the request. The bare
  answer does not enter task history or Calendar review.
- Five signed loopback replays used real Vosk and Whisper for
  Windows-generated short time answers. They covered two exact
  readings, a missing period, a newer RCS request and expiry. Old
  and new requests remained intact in the stale cases. The fresh
  date correction verified one fixture event after exact review
  and approval. Voice output on an actual handset remains open.
- The focused source suite and the new guard test passed. The
  packaged build passed all 314 selected regression tests.
- Next, exercise bare AM/PM and time-window answers inside a
  previously saved, operation-bound Calendar clarification. Keep
  that workflow separate from the read-only recognition prompt.
  Owner disabled, $0.
  [Short spoken time evidence](docs/speech-pipeline-timing.md#bind-a-short-spoken-time-to-the-phone-prompt-that-asked-for-it)

## Active increment — carry the pending window across a spoken question

- A clear spoken time question now reads back the immediately
  preceding exact pending Calendar request. A fresh date-only
  correction carries that window into exact review. A topic change
  leaves older pending work untouched.
- Four signed loopback work calls with pinned Qwen and controlled
  decoder outputs preserved the format-only question and held the
  garbled opening, minute and AM/PM disagreements. Each call
  completed one verified Friday 3:15–4:15 p.m. Central fixture
  write after delivered RCS review and fresh approval.
- Source 143/143 and exact wheel 313/313 passed. Owner disabled,
  $0. Next, exercise bare spoken time answers after the clock
  prompt with real acoustic decoders and check that stale
  confirmation cannot carry into a different request or caller.
  Live carrier call and handset acceptance remain open.
  [Spoken time continuity evidence](docs/speech-pipeline-timing.md#preserve-a-pending-calendar-request-through-a-spoken-time-question)

## Active increment — protect a spoken time when the opening changes

- The opt-in speech comparison recognizes bounded quarter-hour format
  differences across the two local decoders. Both signed acoustic
  replays now ask for a rephrase and keep the garbled time question
  out of history.
- In the full signed work fixture, the baseline sent the garbled
  turn to the real local Qwen and lost the later short Calendar
  correction. The updated call held the garbled turn and verified
  one Friday 3:15–4:15 p.m. Central fixture event after delivered
  RCS review and fresh approval. A format-only control reached Qwen
  without proposing work, but it still gave an unhelpful answer.
- Source 29/29 and packaged 271/271 passed. Model startup was
  87.2–101.8 seconds and both isolated listeners closed. Owner
  disabled, $0. Next, preserve the pending request through a clean
  spoken time question and test a genuine minute or AM/PM disagreement
  against the exact Calendar review. Live phone and handset still open.
  [Time question evidence](docs/speech-pipeline-timing.md#clarify-a-garbled-opening-before-using-a-spoken-time)

## Active increment — ask for different words after an unclear repeat

- The opt-in phone host asks for a rephrase after an opening disagreement
  on a fresh repeat. The replay now waits for each complete prompt and
  binds recognition to the actual sample window and journal event.
- Two matched 20-call samples covered both synthetic voices and two echo
  schedules. A second fresh recording recovered the studio question
  with different words. Exact admissions were 12 with the same words
  and 13 with rephrasing. All quiet cancellation and Friday correction
  cases were exact in both. Two rephrased time questions still entered
  history with garbled beginnings. A signed Calendar fixture verified
  one Friday write after delivered RCS review and fresh approval.
- Source 15/15 and packaged 270/270 passed. Owner disabled, $0. Next,
  exercise the numeric opening disagreement in a full signed work
  conversation with the real local model and Calendar/RCS fixtures.
  Grade the resulting exact review and the uncertainty path. The
  comparison stays opt-in. Live carrier and handset gates remain open.
  [Rephrase evidence](docs/speech-pipeline-timing.md#ask-for-a-rephrase-after-a-second-recognition-disagreement)

## Active increment — ask for fresh words on opening disagreement

- The isolated phone host can compare final openings after mixed playback
  or during a restatement. A localized disagreement asks for fresh words.
  The alternate has no authority. The 1.25-second deadline keeps the
  primary result and newer speech supersedes the checked capture.
- Twenty signed synthetic calls held both earlier opening errors. Nine
  admitted exact words, six needed a repeat, one was missed, one differed
  by an article and three controls completed. Host check median/p95 was
  172/234 ms over 12 checks. The signed Calendar fixture wrote one Friday
  event after an exact, delivered RCS review and fresh approval.
  Source and exact wheel each passed 270 tests.
- Next, replay the studio question with a second fresh recording in the
  same signed call, then use the quiet cancellation and correction cases
  to check recognition and retry behavior across more voices. Keep the
  comparison opt-in pending that evidence. Owner disabled, $0. Live
  handset and carrier-call verification remain open.
  [Phone comparison evidence](docs/speech-pipeline-timing.md#ask-for-fresh-words-when-local-decoders-disagree-about-the-opening)

## Active increment — compare opening words on the admitted capture

- The shadow comparison tracks the first capture and fresh
  restatement independently. It flagged both inexact openings in
  25 signed synthetic calls and zero of ten exact admissions. All
  six controls finished without a clear. Literal time formatting
  differed on two exact admissions and was graded separately.
- A separate signed test played one local tentative readback for
  the shifted studio question. A fresh full-level recording entered
  the exact words once. Offline Whisper median/p95 was 161/234 ms
  over 35 decodes. Source and the exact wheel passed 77 tests each.
- Next, exercise the opt-in opening comparison in an isolated phone
  host with a time budget, stale results and a complete signed work
  review. Owner disabled, $0. Live handset and call remain open.
  [Opening comparison evidence](docs/speech-pipeline-timing.md#compare-leading-words-on-the-capture-that-entered-history)

## Active increment — guide a second unclear quiet phone turn

- Five held-out phrases exposed both low confidence on dry speech
  and missing or substituted leading words during returned audio.
  A louder clean repeat recovered the Friday phrase in both tested
  conditions. Some turns still scored inexact or required another
  repeat. The new corpus grades the signed owner journal.
- After another low-confidence restatement in a clean gap, the
  phone asks for a louder repeat. Acknowledgments remain subject
  to the original repeat prompt. The packaged Calendar replay
  verified one Friday event after the bound review and fresh RCS
  approval.
- Source passed 88 checks and the exact wheel passed 267. The
  agreement comparison is recorded above. Owner disabled, $0.
  Live handset and carrier-call evidence remain open.
  [Quiet phrase evidence](docs/speech-pipeline-timing.md#test-fresh-quiet-phrases-and-guide-an-unclear-repeat)

## Active increment — grade speech after echo alignment shifts

- The synthetic trace shows where two unfiltered frames enter the
  decoder. A bounded same-stream candidate reduced RMS error in
  160–320 ms from 1,084 to 182. It still admitted the quiet request
  with “could” missing and confidence 1.0. The candidate stays in
  the lab. The new grade catches incomplete and duplicate turns.
- The current filter obtains exact quiet words on a fresh repeat.
  Both builds retained the steady cases and exact Friday correction.
  Source and the current wheel passed 77 focused tests each.
- Read-only SMS settings and the location SMS feature still return
  403, and the owner's RCS route is unconfigured. Owner disabled,
  $0. Next, use held-out quiet phrases to test recovery without
  accepting dropped leading words. Live handset and call remain open.
  [Echo admission evidence](docs/speech-pipeline-timing.md#grade-admission-after-an-echo-packet-shifts)

## Active increment — isolate quiet words lost during a shifted return

- Native decoder input and aligned caller-only audio show that a
  160–320 ms substitution recovers the exact quiet opening in the
  shifted-return fixture. A fresh replay after the repeat prompt
  enters history once. The steady return admitted the first capture.
- Four matched pending Calendar calls returned actual preview audio.
  The steady condition needed fresh words, and the shifted condition
  kept the exact date correction with the first “wait” masked. Each
  verified one event after delivery of the bound RCS review and
  fresh approval.
- Source and package each passed 77 tests. The later echo
  reacquisition experiment is recorded above.
  Owner disabled, $0. Actual handset and call remain open.
  [Quiet speech evidence](docs/speech-pipeline-timing.md#locate-the-quiet-words-lost-during-a-shifted-return)

## Active increment — compare early pauses before a phone restatement

- Matched synthetic phone trials compared shadow activity and 240 ms
  holds after three or eight consecutive speech windows. Both holds
  paused on returned speech and a backchannel. Every control reply
  finished byte-for-byte and the exact Friday correction cleared.
- Correction clear stayed at 619–620 ms across the three arms. Both
  holds stay in the lab. The 300 ms stop target and actual handset
  audio remain open. Owner runtime disabled, $0.
- All three matched Calendar replays produced one verified Friday
  fixture event after exact RCS review and fresh approval. Source and
  package passed 77 focused checks each. The quiet-word trace is
  recorded above.
  [Playback pause evidence](docs/speech-pipeline-timing.md#compare-early-pauses-before-a-calendar-restatement)

## Active increment — require fresh words after a phone repeat prompt

- Generic readbacks now keep the bounded restatement window already
  used by candidate readbacks. In the prior runtime, “yes” after
  playback became a new model turn. The signed regression now keeps
  agreement and low-confidence retries out of the review path.
- A clear Friday restatement carries the pending clock range into an
  exact RCS review. A confidently clipped word instead left the
  parser without a complete date and triggered a full-request prompt.
  Two split and two clipped phone-audio replays each reached one
  verified fixture event after RCS approval. Both split runs needed
  an extra restatement.
- Source passed 142 focused checks and the exact package passed 257.
  The newer playback test is recorded above. Owner runtime disabled,
  $0. Live handset and physical call evidence remain open.
  [Restatement evidence](docs/speech-pipeline-timing.md#wait-for-fresh-words-after-a-generic-phone-readback)

## Active increment — rehearse the exact correction with phone audio

- A signed local call interrupts its style preview while an exact RCS
  Calendar request is pending. The voice correction retires Thursday and
  keeps the original 3–4 PM Central slot in Friday's exact review.
  The correction itself makes zero model requests.
- Early signed RCS approval is refused. Delivery and fresh approval
  allow one Calendar fixture write. The client receives a recognizable
  progress opening and asks the time while fixture verification is held.
  The verified status and follow-up text match the saved event.
- Three matched local replays verified the exact result. The median
  clear was 618 ms. The focused suite passed 256 tests each against
  source and the exact wheel.
- The initial split clip asked for a repeat. The continuous clip
  exercises the exact repair. The newer restatement evidence is above.
  Actual handset and call evidence remain open.
  Owner runtime disabled and spend was $0.
  [Phone-audio rehearsal](docs/speech-pipeline-timing.md#correct-a-pending-text-request-during-spoken-playback)

## Active increment — move an exact pending Calendar window in one turn

- A complete pending primary-calendar check or simple booking can keep
  its clock and zone through an explicit date correction before review.
  An anchored weekday also works when the week boundary is unambiguous.
  Both sources and a fresh exact review guard dispatch.
- A local voice transcript moved Thursday to Friday. Fresh approval
  after the iMessage fixture review produced a single Calendar fixture
  event. Separate tests verified the exact read, clock-change and
  weekday clarification, and source loss before review and dispatch.
- Source passed 135 tests and the exact package passed 349. Three
  signed text fixtures verified the exact Friday availability window.
- Owner disabled, $0. The newer acoustic rehearsal is recorded above.
  Live handset and physical call evidence remain open.
  [Calendar repair evidence](docs/action-corrections.md#correct-an-exact-calendar-date-before-the-first-review)

## Active increment — correct one exact mail field before the first review

- A quoted subject or body edit can complete a pending, fully specified
  email draft in one turn with no model request. The original address
  and unchanged field stay exact. Fresh approval follows the review.
- Signed text and voice transcript fixtures verified exact payloads.
  Erasing the original blocks a queued review and a later approved
  send. The native boundary also rechecks the source after endpoint
  resolution. Owner disabled, $0.
- Source passed 133 tests and the exact package passed 340.
- Next, validate a one-turn Calendar date repair with the same review
  and source checks. Live handset and phone proof remain open.
  [Exact mail repair](docs/action-corrections.md#correct-one-exact-mail-field-before-the-first-review)

## Active increment — retire an earlier request before review when it changes

- An authenticated material correction can stop an immediately preceding
  connected-work turn before it prepares a review. Intake retires the
  pending request and unsent model status together. A late result cannot
  publish the old draft. VANCE asks for the full corrected request.
- The prior signed fixture sent the old Thursday email after the
  Friday correction. The updated fixture stopped that send after
  reopening the Store and verified one fresh approved Friday draft.
  A voice correction also stopped an actively reasoning text turn.
- Source passed 73 tests and the exact package passed 356.
- Owner disabled, $0. Live handset and physical call evidence remain open.
  [Correction evidence](docs/action-corrections.md#stop-an-earlier-request-before-its-first-review)

## Active increment — show a model retry and wait for its slot

- A timed-out text turn can queue one route-bound retry notice. The
  managed worker checks for an idle slot without spending inference
  allowance and uses a saved 75-second recovery window across restarts.
- The pinned Qwen fixture reported a busy slot after a forced deadline
  and verified a reply after the idle observation. It used two model
  requests and made zero actions. Native fixture tests kept the review
  and matching approval before one exact Gmail fixture send.
- Source passed 57 focused tests and the exact package passed 309.
- Owner disabled, $0. Model performance and live handset verification
  remain open.
  [Recovery evidence](docs/inference-readiness.md#tell-the-owner-when-a-model-retry-is-queued)

## Active increment — take an exact Calendar check straight to review

- A standalone absolute date and complete window now take the normal
  Calendar approval path with no model request. Text and local voice
  reuse the current account, capability, time zone and frozen payload.
- Twelve authenticated text fixtures reached the delivered review in
  139 ms median. All verified the exact provider window after approval.
  The prior wheel failed the model-unavailable text and voice cases.
  Source passed 117 tests and the exact package passed 334.
- The model-dependent timeout and live handset gate stay open.
  Owner disabled, $0.
  [Exact Calendar check evidence](docs/calendar-intent-contract.md#handle-a-complete-calendar-check-without-inference)

## Active increment — answer the update after holding unrelated Calendar work

- The shared Calendar compiler still holds a create without a request
  for that event. VANCE can give the latest words one local reply-only
  attempt with the current wording profile and the same daily request
  allowance. Normal replies and reviews require only their usual pass.
- Fixtures preserved an exact linked Calendar review, kept invalid
  acknowledgments out and verified interruption before voice playback.
  Source passed 114 tests and the exact package passed 328.
- The pinned Qwen replaced the hold message in the signed fixture
  with a short, generic acknowledgment. The separate requested
  read verified after a primary timeout and retry. The model still
  asked unsolicited logistics about the workshop. Owner disabled, $0.
  [Conversational recovery](docs/batch-a-evidence.md#reply-naturally-after-holding-an-unrelated-calendar-proposal)

## Active increment — keep the owner-addressed recipient in an exact mail draft

- Signed text and local voice now preserve the explicitly typed
  recipient inside the bounded exact-draft contract. The review shows
  that address, and the named address in the quoted body stays text.
  Standing permission for the model's substituted address cannot
  send the owner-addressed draft.
- The prior wheel failed three cases. A previously approved fixture
  with a different recipient reached the fixture provider. The updated
  parser blocked that stale action after restart and a fresh exact
  approval produced one write to the intended recipient.
- Source passed 52 focused checks and the exact package passed 244.
  Owner disabled, $0.
  [Recipient evidence](docs/mail-recipient-review.md#preserve-the-address-in-an-exact-mail-request)
- A matched Qwen test changed only the Butler wording example. Both
  arms asked for logistics after a casual update and each proposed
  unrelated Calendar work internally. The host held both proposals
  and both explicit requests produced one exact fixture read each.
  Keep the current prompt and improve the reply to the unrelated
  update while preserving the hold.
  [Matched wording evidence](docs/batch-a-evidence.md#test-declarative-examples-in-the-butler-prompt)

## Active increment — reconcile a bound iMessage reply from the Mac

- The relay can read the matching native delivery mark from the exact
  private chat and resolve its journaled reply after restart. It checks
  the active grant and skips submissions without a causal native GUID.
  An otherwise identical message cannot resolve the operation.
- SQLite fixtures checked a late WAL commit, scope and timestamp
  mismatches, a local error, rotated access and one submission across
  restart. Source passed 43 focused tests and the exact package passed 336.
- Next, verify the approved Mac's exact send-to-GUID path and actual
  owner handset receipt. The reviewed AppleScript history match alone
  leaves correlation uncertain. Owner task disabled, $0.
  [Delivery evidence](docs/messaging-channels.md#reconcile-a-bound-imessage-reply-from-the-mac)

## Active increment — watch one private iMessage chat

- The relay can poll the selected chat for recent GUIDs and feed them
  through the normal account-bound intake. The scan can revisit late
  chat links. A durable receipt skips a body after restart, and late
  older text cannot displace a newer accepted turn.
- SQLite fixtures exercised a deferred WAL commit, page wrap, restart,
  unavailable schema, revoked grant and relay replacement. Archived
  text produced one model turn and reply through the shared worker.
  The exact package passed 333 tests.
- Next, run the watcher on the approved Mac and attach a trusted sender
  that can capture the causal native GUID. Live iPhone receipt, free
  Bandwidth outbound access and the RCS route remain open. Owner
  disabled, $0. [Watcher evidence](docs/messaging-channels.md#watch-one-private-imessage-chat)

## Active increment — read attributed iMessage text from the selected row

- The optional Mac reader decodes the exact visible text from a bounded
  attributed archive after the same route, grant and freshness checks.
  The journal gets the text and keeps archive formatting data out.
- Public synthetic Mac archives reproduced six missing messages on the
  previous wheel. The updated wheel decoded all six exactly, including a
  400-byte message, and held out the empty and attachment-only cases.
  The packaged suite passed 326 tests with the optional reader.
- Next, verify the local watcher, causal native send and handset receipt
  on the approved Mac. Owner disabled, $0. The free Bandwidth outbound
  grant and configured live RCS route remain open.
  [Archived text evidence](docs/messaging-channels.md#read-text-stored-in-the-messages-archive)

## Active increment — admit fresh text from one Mac Messages chat

- The local inbox resolver verifies the exact route, grant, sender and
  native timestamp before the body read. It admits one fresh plain-text
  fixture through the shared worker and collapses a casing-only GUID
  replay into the same receipt.
- Native iMessage approvals check send time and local arrival after
  review delivery. Old synced and untimed approvals left the fixture
  action proposed. A fresh approval made one exact Gmail fixture write.
  The exact wheel passed 321 tests. Migration preserved the earlier
  RCS receipt's send time.
- The next live gate is the approved Mac's actual schema and scoped text
  decoder for records stored only as attributed bodies, plus the local
  watcher, exact native send evidence and receipt on the iPhone. Owner
  disabled, $0. Existing Bandwidth and RCS access gates remain open.
  [Mac intake contract](docs/messaging-channels.md#admit-only-fresh-messages-from-the-selected-mac-chat)

## Active increment — bind exact native iMessage receipts

- An opted-in relay persists the native receipt requirement before
  dispatch. It can bind one causal Apple GUID to that operation and
  reconcile only a matching delivery. Missing acceptance keeps the
  send uncertain and post-dispatch failure cannot queue a retry.
- Fixtures exercise a crash, early terminal evidence, conflicting
  GUIDs, and reopening through a legacy adapter. One matching review
  and a fresh approval produce one exact fixture Gmail message.
  The packaged suite passed 214 tests. A prior-wheel task migrated
  and reconciled its original receipt without a resend.
- Next, attach this contract to the approved Mac relay and verify the
  native GUID and handset observation. Owner disabled, $0. The free
  Bandwidth outbound and live RCS routes remain open.
  [Native receipt contract](docs/messaging-channels.md#bind-an-imessage-receipt-to-the-exact-native-message)

## Active increment — inspect one private Mac iMessage route

- `imessage-readiness` checks the exact account, iMessage service,
  sole participant and optional native message GUID in an explicitly
  selected Messages database. It reports bounded status labels. The
  pilot account and message bodies are outside the command's reads.
- Synthetic schema fixtures cover wrong aliases, groups, unrelated and
  duplicate GUIDs, carrier rows and fresh WAL delivery flags. A local
  delivery flag still leaves handset delivery unverified. The final
  package passed 178 tests and matched all 157 runtime paths.
- Next, verify the schema on an available approved Mac and correlate
  one distinct authorized native submission with the handset. Owner
  runtime disabled, $0. RCS and Bandwidth SMS stay open.
  [Mac route check](docs/messaging-channels.md#check-one-private-mac-imessage-route-before-enabling-a-relay)

## Active increment — save the voice turn pause

- Authenticated text and the shared voice lab support `voice patience`
  with 500–2,500 ms or `default`. The phone reads it per new capture.
  The browser loads it from account voice settings and supports a
  temporary override in the current tab.
- Two signed local clock replays at 520 ms delivered a verified
  word packet in 917–944 ms. Both replays with an 840 ms pause
  stayed in one turn at 1,200 ms. Both shorter settings split them.
  The normal phone and browser settings are 720 and 1,100 ms.
  The final wheel passed 297 tests and seven browser suites passed.
- Next voice acceptance needs real device playback and a full owner
  conversation. Bandwidth outbound authorization still gates the
  handset SMS round trip. Owner runtime disabled, $0.
  [Timing evidence](docs/speech-pipeline-timing.md#save-how-long-vance-waits-for-the-end-of-a-voice-turn)

## Active increment — keep shared-room recognition local

- In six matched 8 kHz μ-law replays, the previous wheel sent
  19–25 frames per clip to the local expression fixture despite
  requiring room transcript review. The new wheel opens no sidecar
  and sends zero frames in dry-crew capture. Transcripts match and
  the home review still waits for an explicit text command.
- The analysis worker checks current room and mute state before
  sending queued input. Private opt-in and transcript review still
  work. The final wheel passed 252 tests. Participant evidence and
  real Hume access remain open.
  [Shared-room verification](docs/drycrew-speech-review.md#keep-expression-analysis-off-in-the-shared-room)
- A fresh read-only Bandwidth check again listed SMS and confirmed
  the saved inbound proof. Account and location messaging settings
  returned HTTP 403. Confirm the free Build send grant before the
  next approved owner probe. Owner runtime disabled, $0.

## Active increment — filter readback overlap across consecutive replies

- A synthetic caller spoke over the delayed tentative readback.
  Two prior-wheel calls captured the correct words, then treated
  the end of the prompt as a second caller turn. The packaged fix
  kept the preceding readback eligible for strong waveform matching
  after the new reply began. Both matched replays and the generic
  control admitted exactly one caller restatement, with one clear.
- The wider suite caught an older recovery defect. A rejected
  capture now reaches the generic repeat request after fresh quiet.
  The final wheel passed 184 tests, including the full voice suite.
  The owner task stayed disabled and the original SMS receipt was preserved.
  Next, use an approved free carrier route to test a real conversation
  and separately verify the outstanding handset text path. $0.
  [Overlap evidence](docs/speech-pipeline-timing.md#keep-delayed-readback-echo-out-of-a-new-caller-turn)

## Active increment — filter returned readbacks before admitting fresh caller speech

- Returning the previous wheel's readbacks 800 ms late caused both
  prompt variants to write assistant words into caller history.
  The current wheel filtered the same returned bytes with its
  bounded readback history. Each exact fresh restatement produced
  one caller turn and each call cleared once.
- Two shifted trials at 1,600 ms also admitted the exact fresh
  turn with another synthetic voice. One replay was clipped.
  Source and packaged builds each passed 81 focused tests.
- Next, test handset-specific echo, including a caller talking
  over the returned readback. Carry the separate approval and
  carrier-evidence gates forward. Owner runtime disabled, $0.
  [Delayed readback evidence](docs/speech-pipeline-timing.md#reject-delayed-readback-echo-during-phone-restatement)

## Active increment — shorten tentative readbacks and verify fresh restatements

- The same clean and shifted input produced an exact fresh turn
  after all three prompt variants. Audio duration was 3.98 seconds
  for the generic prompt, 7.40 for the earlier tentative prompt and
  6.47 for the shorter tentative prompt. Both open-ended paraphrase
  trials were also exact. The generic prompt remains the default.
- Short affirmative and negative replies keep the bounded restatement
  window active. The signed Calendar fixture kept “yeah” and “no”
  out of history, and an exact restatement plus separate SMS approval
  produced one fixture event. Low-confidence restatements ask again
  even after playback ends. Source and wheel each passed 79 tests.
- Next, stress the boundary with delayed readback echo and compare
  caller recovery across additional voices and actual handset
  conditions. Human and carrier evidence remain open. Owner disabled, $0.
  [Restatement comparison](docs/speech-pipeline-timing.md#shorten-tentative-readbacks-and-test-open-ended-restatement)

## Active increment — ask for fresh caller words after tentative readback

- The optional local decoder is limited to six seconds of PCM
  and 1.25 seconds of wait. It can supply tentative wording only
  after the low-confidence gate. Agreement, late responses and
  recognizer failure use the generic repeat or leave the newer
  caller turn in charge.
- The signed restatement fixture kept the tentative words and
  “yes” out of history. Fresh wording saved one Friday Calendar
  proposal. Separate SMS approval led to one verified fixture
  event. In signed local audio, two cases used tentative readback
  and one used the generic repeat. All three controls completed.
- Next, test open-ended restatements with live speech and compare
  the time and accuracy of tentative readback against the generic
  repeat. Physical listening and carrier verification remain open.
  Owner disabled, $0.
  [Tentative phone readback evidence](docs/speech-pipeline-timing.md#ask-the-caller-to-restate-a-tentative-phone-transcript)

## Active increment — isolate date-correction substitutions and compare final decoding

- The exact archived Zira caller bytes reproduced “I'm in” for
  “I meant” on Vosk. Whisper tiny.en recovered it and preserved
  the literal “I am in” control. Direct comparison was 10/10
  exact for Whisper and 8/10 for Vosk.
- Whisper was exact on 21 of 22 completed signed synthetic captures.
  Vosk decoded 16 exactly and admitted 13. On a steady retry both
  agreed on the same wrong words and the host asked for a repeat.
  Both shifted-return corrections were exact in Whisper. All three
  playback controls completed, and the alternate also heard the
  assistant's returned words on controls.
- Next, evaluate a bounded confirmation flow for decoder
  disagreement after the existing playback and action gates.
  The independent replay took 878 ms median and 1,135 ms p95.
  Physical handset verification is open. Owner disabled, $0.
  [Date recognition evidence](docs/speech-pipeline-timing.md#compare-final-transcripts-on-caller-only-and-mixed-date-corrections)

## Active increment — stop a confident mixed-audio substitution from entering history

- Three incompatible opening words within one decoder segment now
  request a repeat at transcript admission when playback overlapped
  the caller. The archived high-confidence misread fails on the
  previous wheel and passes on source and the new wheel. The archive
  preserved all 31 exact turns and left six other misreads open.
- All three playback controls completed. Six of eight signed trials
  with new phrases were exact. The existing low-score gate preserved
  uncertainty in both versions of one date correction. Two alternate
  decoders used the same captured audio and missed the opening words
  of the one-second echo examples. The separate Calendar rehearsal
  verified one exact fixture event and matching text.
- Next, isolate date-correction confusions on caller-only audio and
  compare exact-word recovery with mixed playback. Carrier and quiet
  speech acceptance remain open. Owner runtime disabled, $0.
  [Opening revision evidence](docs/speech-pipeline-timing.md#ask-for-a-repeat-when-overlapping-speech-produces-unstable-opening-words)

## Active increment — filter delayed phone echo after a recognized interruption

- The signed phone host now preserves the prior submitted waveform
  for the still-open capture after the clear. The 300 ms filter
  window expires on idle polling and ends sooner at capture finish
  or cancellation. The regression passed from source and wheel.
- One exact Friday correction used 10 post-clear filtered frames.
  Two later clears still needed a repeat. One quiet utterance
  entered history with a confidently misheard opening. Three
  controls preserved their full replies. The separate Calendar
  rehearsal verified one exact fixture event and follow-up text.
- Next, measure how to detect high-confidence substitutions on
  mixed input while preserving genuinely spoken corrections.
  Physical handset timing and quiet speech acceptance remain
  open. Owner runtime disabled, $0.
  [Phone echo evidence](docs/speech-pipeline-timing.md#filter-returned-phone-audio-after-playback-clears)

## Active increment — distinguish the Build SMS listing from send access

- The signed-in dashboard showed 2,995 trial credits. The account catalog
  listed Messaging and SMS. The dedicated number matched the messaging
  application's location. The workload credential still gets HTTP 403 for
  messaging settings and location SMS configuration. The saved outbound
  denial and original uncertain SMS remain in the journal.
- Next, have Bandwidth trace the saved submission correlation and confirm
  the minimum grant for free Build sending. A distinct approved test still
  needs a matching provider submission, authenticated callback and real
  handset reply. RCS remains unconfigured. Owner runtime disabled, $0.
  [Read-only provider evidence](docs/bandwidth-provider.md#read-the-build-account-product-catalog)

## Active increment — protect the reply when a backchannel acquires guessed words

- The signed comparison replays the same captured phone speech into
  two local Zipformer variants. The earlier cue screen stayed in
  the lab. Chunk-16 emitted an incomplete quiet cue near two seconds
  and the 20m variant produced none.
- A mixed “mm hum” received a false clear when Vosk finalized two
  weak words beside it. The guard extends the existing confidence
  check to longer scored phrases containing filler. The packaged
  build preserved the full reply on all four matched backchannel
  runs. The Friday correction stayed exact.
- Next, verify quiet-speech recognition with the existing clear and
  readback gates. Physical handset timing and the 300 ms target
  remain open. Owner disabled, $0.
  [Provisional words and backchannel evidence](docs/speech-pipeline-timing.md#compare-early-decoder-words-and-protect-the-mixed-backchannel)

## Active increment — assess reversible pauses for overlapped phone speech

- The activity cue started a pause near 100 ms on the quiet request
  and also paused playback on the backchannel and echo-only controls.
  The transcript-assisted pause preserved all three controls and
  started at 2.11 seconds. Both policies stay in the lab. All three
  Friday corrections and nine exact original control replies passed.
- Next, compare a faster cue for words during overlap on these same
  packets. Keep separate grades for a reversible pause, a clear,
  transcription and safe execution. Physical handset verification
  remains open. Owner disabled, $0.
  [Reversible pause evidence](docs/speech-pipeline-timing.md#measure-reversible-phone-playback-pauses)

## Active increment — qualify interruption when phone echo timing changes

- Identical PCMU with two changing-delay schedules exposed quiet
  wording errors on both prior builds. A recovery experiment cut
  offline residuals and requested a repeat on the lower-gain case.
  In two louder runs it delayed the clear to 2.72 seconds. The
  experiment stays in the lab. All 18 signed controls and six
  Friday correction cases passed across builds and schedules.
- Next, trace the first overlapping words after the timing change
  and compare how early the caller can safely suspend playback.
  Physical handset playback and delivery remain open. Owner
  disabled, $0.
  [Changing-delay evidence](docs/speech-pipeline-timing.md#follow-changes-in-phone-echo-delay)

## Active increment — remove echo before the quiet first word

- The signed phone host can confirm a strong initial echo match from
  two disjoint parts of one frame. Quiet audio can use a recent
  alignment. Matched fixed-return trials now hear the quiet fixture
  exactly. The Friday correction and all three negative controls
  passed in source and wheel.
- Next, compare the same filter on held-out gains and changing packet
  timing. Preserve the separate interruption, exact wording and
  approved-action gates. Physical handset playback and delivery
  remain open. Owner disabled, $0.
  [Fixed echo and quiet repair evidence](docs/speech-pipeline-timing.md#repair-the-quiet-request-on-fixed-returned-phone-audio)

## Active increment — isolate phone recognition repeat prompts

- The signed local probe fingerprints the caller, mixed PCMU and exact
  decoder inputs. The first packaged returned-playback series
  transcribed four Friday corrections exactly. Four quiet requests
  produced two repeat prompts and two confident substitutions. The
  caller-only control got all eight requests exact.
- The next experiment pins the returned echo offset and gain, then
  compares attenuation and decoder backlog on the same packets. Keep
  the backchannel, echo-only and noise controls and the exact Calendar
  action rehearsal. Physical handset delivery remains open. Owner
  disabled, $0.
  [Phone repeat evidence](docs/speech-pipeline-timing.md#trace-repeat-prompts-on-the-phone-decoder)

## Active increment — preserve a quiet interruption and one-turn correction

- A short unresolved playback overlap gets the existing correction
  window. The signed Zipformer replay kept “wait, actually Friday”
  together and asked for a repeat on a mixed quiet request without
  admitting unclear words. Both decoders left all three negative
  controls alone in source and wheel.
- Vosk remains configured. Its repeat prompts varied on paired clips.
  The packaged Calendar rehearsal still verified one exact Friday
  fixture write with a matching follow-up. The next lab step is to
  reproduce the Vosk variation with recognition timing and confidence,
  then measure agreement across repeated signed runs before changing
  defaults. Final handset delivery remains open. Owner disabled, $0.
  [Quiet overlap and correction evidence](docs/speech-pipeline-timing.md#keep-the-quiet-interruption-and-its-correction-safe)

## Active increment — qualify alternate recognition on the signed phone path

Vosk and Zipformer were compared on thirteen identical synthetic
PCMU pairs through the signed phone host. The new interruption guard
waits for more evidence when a decoder returns isolated unscored
“M M” during playback.

- The same backchannel now leaves the complete reply in the
  loopback packet stream and adds no caller turn. Zipformer still misses
  the quiet request and splits the Friday correction. Removing its
  final context shortened the flush and lost transcript words. The
  next decoder trial needs exact quiet speech and a one-turn repair
  on these clips. Owner disabled, $0.
  [Signed decoder and guard evidence](docs/speech-pipeline-timing.md#replay-an-alternate-decoder-through-the-signed-phone-host)

## Active increment — identify the native phone decoder stalls

Matched replay separates Vosk waveform processing, transcript retrieval
and process CPU usage. Native waveform processing accounted for the
large spikes on the saved synthetic inputs.

- The alternate search kept the same 14 exact offline transcripts out
  of 16. Each signed profile preserved two exact turns out of eight
  and recovered from one overload. A full signed rehearsal on the
  alternate profile verified the exact Friday action once. The next
  comparison needs both stable paused transcripts and interruption
  quality. Owner disabled, $0.
  [Native decoder timing evidence](docs/speech-pipeline-timing.md#locate-the-phone-decoder-stalls-inside-vosk)

## Active increment — compare base phone silence across pauses

The signed synthetic replay grades complete turns and client-received
clock openings at 520, 720 and 920 ms of base quiet. It uses the
same input hashes from the source and packaged runs.

- The 520 and 720 ms packaged settings split the same 840 ms pause.
  The nine decoder recoveries include a feed that took 895 ms with
  12 ms of peak local media lag. The phone default is 720 ms.
  The 520 ms Calendar rehearsal split “same time” off the Friday
  correction. The 720 ms rehearsal verified the exact Friday event.
  The next lab step profiles feeds on the saved recovery cases.
  Owner disabled, $0.
  [Endpoint comparison evidence](docs/speech-pipeline-timing.md#compare-short-and-long-pauses-at-the-phone-endpoint)

## Active increment — measure recognized speech at the phone client

The signed Calendar replay can grade the opening words from the actual
PCMU bytes received by the local client. The report distinguishes the
first packet from the packet carrying the end of the first independently
recognized word. Each timing uses its own caller input or verification
origin. The analysis runs in the test harness after the call.

- Six calls verified the replacement review, progress update, clock
  reply and status openings. Each recorded one exact Friday fixture
  write. The warm clock's first packet took 982 ms at the median.
  Its first recognized word ended at 1,311 ms. Owner disabled, $0.
  The next endpoint comparison checks incomplete sentences, pauses and overlap.
  [Received phone timing and Calendar evidence](docs/speech-pipeline-timing.md#recognize-the-opening-words-received-by-the-local-phone-client)

## Active increment — carry the RCS approval grant into Google dispatch

Native text approvals now preserve the grant that authorized the
exact payload. The worker rechecks that grant before executing and
at the Google connector. An available review approved under a newly
recovered grant gets its receipt on that grant.

- [Signed RCS and Google evidence](docs/messaging-channels.md#keep-google-dispatch-on-the-rcs-grant-that-approved-it).
  Configured loopback tests retired the grant after queueing and
  during Google OAuth refresh. Both produced zero Gmail writes. A
  third case preserved an accepted provider ID without replaying
  the uncertain write. Three fresh approvals on recovered grants
  each yielded one exact Gmail write and a delivered RCS receipt.
  Owner disabled, $0. Real RCS agent and handset access remain open.

## Active increment — pause draft access at operator mute

The private Messages Home editor honors a local priority request during
the window before the journal records the mute. The browser checks again
before it can emit a draft result. An explicit resume restores access to
the saved draft and revision.

- [Priority mute and draft evidence](docs/company-offline-analogs.md#pause-draft-access-at-operator-mute).
  The previous package changed a draft during pending mute and sent a
  private snapshot over the loopback WebSocket. The new package passed
  20 repeats of each race regression. No dispatch tasks were created.
  Owner disabled, $0. The next dry-crew gate is a spoken session and
  operator mute on the intended shared device.

## Active increment — recover private edits without overwriting newer drafts

Home drafts use a durable edit revision that advances even after the
original wording is restored. The latest committed edit can be retried
with its exact request and payload. Existing draft content is migrated
in place. Active review still freezes the outgoing payload.

- [Offline draft recovery evidence](docs/company-offline-analogs.md#recover-a-draft-edit-after-restart).
  The torn SQLite commit recovered the previous draft and revision as a
  pair. Three actual local CLI process restarts per build recovered an
  unread edit and showed zero dispatch after the simulated link came
  online. Physical power interruption and carrier routes remain open.
  Owner disabled, $0.

## Active increment — let the operator mute outside Company mode

The priority command now accepts initialized, enabled local crew
profiles before the first Company conversation and after Company off.
It can commit the first mute with Company still off. The browser shows
the pause and requires a fresh resume before enabling media controls.

- [Fresh crew profile and operator evidence](docs/drycrew-contact-loss.md#use-priority-mute-before-company-is-on).
  Five packaged armed CLI runs with SQLite write-locked delivered the
  stop notice in 24 ms median and 36 ms p95. The late playback and
  resume requests contributed no history or effects. Each preserved
  only the acknowledged prefix. Physical audio remains open. Owner
  disabled, $0.

## Active increment — verify the signed-in Bandwidth account and protect interruption history

The signed-in Build dashboard shows 2,995 credits, no payment method,
and automatic recharge disabled. The trial's Quick Start lists the
expected number and verified handset. The exact number in inventory
shows Voice only, and the credential shows Basic access plus HTTP
application management. The preserved outbound 403 still needs a provider
trace. The local support draft asks about SMS enablement and minimum
credential scope on the existing free trial.

- [Signed-in Bandwidth evidence](docs/bandwidth-provider.md#november-21-signed-in-account-evidence).
  Account and messaging settings were inspected without a send or write.
- [Ambiguous interruption evidence](docs/recognition-interruption.md#ask-for-a-repeat-if-the-final-words-may-include-playback).
  The phone host waits for quiet and asks for a repeat when a capture
  matches playback after a clear or was marked as containing echo.
  The source and exact wheel each passed 62 checks. Owner disabled, $0.

## Active increment — test shorter decoder packets through full calls

The replay tools compare decoder packet size while keeping the decoder's
backchannel stability requirement at 100 ms. Both sizes, with the same
voice fixtures and six-frame model, kept the paused correction in one
turn. They retired Thursday's proposal and recorded exactly one approved
Friday fixture event with a matching text. Both also handled the paused
backchannel and spoke an update during Calendar verification.

- [Full call and jitter comparison](docs/streaming-recognizer-comparison.md#full-calendar-calls-and-jitter-at-reply-onset).
  Both sizes heard archived assistant speech injected before reply
  playback as caller input. The 40 ms replay split it into two turns.
  The existing 100 ms setting remains the default. Source and exact
  wheel each passed 55 checks. Physical call and listening evidence
  remain open. Owner disabled, $0.

## Active increment — correlate the carrier stream and the local socket

The Bandwidth stream offer requests authenticated lifecycle callbacks.
Started, rejected and stopped receipts can be matched to the local
socket closure by native stream and call IDs. An out-of-order callback
preserves its own observation. A duplicate preserves the original
receipt. These records carry no audio and cannot authorize work.

- [Carrier stream callback evidence](docs/bandwidth-provider.md#correlate-carrier-stream-events-with-the-local-socket).
  The signed rejection after app reopen and the signed socket mount
  each passed locally. The exact wheel passed 188 tests and two native
  Vosk/Windows synthesis replays. Live Voice still needs authorized
  ingress, trial entitlement and an actual conversation with handset evidence.
- [Decoder packet comparison](docs/streaming-recognizer-comparison.md#compare-40-ms-and-100-ms-host-packets-with-the-six-frame-model).
  Local clear submission measured 713 ms median at 40 ms and 768 ms
  at 100 ms across four interruptions each, with zero false clears in
  six negative cases per arm. Continue with the full call and onset
  replays before selecting the shorter setting. Owner disabled, $0.

## Active increment — check owner handset readiness without sending

The packaged `rcs-readiness` command distinguishes local configuration,
Google tester and launch state, and device reachability. The real owner
account has no configured RCS agent. Bandwidth read-back confirmed the
assigned app, location and number association and continued to deny SMS
settings. The saved owner SMS intake is authenticated and the most recent
saved reply was rejected with HTTP 403. Bandwidth Passport required
sign-in to inspect dashboard settings.

- [Handset readiness commands and evidence](docs/messaging-channels.md#check-the-iphone-rcs-test-route).
  Four source checks and 172 packaged regressions passed, with 156 runtime
  files matching the source. Next is to resolve the existing Build send
  entitlement and obtain approved RCS tester access for an eligible iPhone.
  No message was sent. Owner disabled, $0.

## Active increment — reject a guessed interruption during a backchannel

A partial “mm how” can resolve to “mmm.” The recognition gate now waits
when an unfinished filler has only one ordinary word after it. The
signed phone fixture preserved the entire reply and only the original
caller turn. Explicit controls and resolved corrections retain their
existing paths.

- [Vosk acoustic chunk and phone evidence](docs/streaming-recognizer-comparison.md#compare-the-vosk-acoustic-chunk-size).
  The six-frame lab profile completed the signed Calendar call and
  matching fixture text. Clear submission was 687 ms median over its two
  interruptions, compared with 839 ms on the default trace. The owner
  runtime remains disabled, spending was $0, and hardware evidence is open.

## Active increment — keep signed phone media moving during permission checks

The Bandwidth socket reuses read-only SQLite connections across media
checks. Context switches and grant revocations committed between reads
remain visible. Status snapshots still use the existing zero-wait reads.

- [Signed native Calendar call and timing](docs/current-work-status.md#reuse-read-connections-during-signed-phone-calls).
  The exact wheel completed four synthetic speech turns and one verified
  Friday fixture event with matching text. All 184 packaged regressions
  passed. Median submission was 915 ms after speech and 839 ms from
  interruption onset to clear. The next
  local gate is to reduce recognition time before the clear across a
  matched set of interruptions and backchannels. Physical carrier
  evidence remains open. Owner disabled, $0.

## Active increment — recover a call after local recognition overload

When fresh phone audio stalls inside recognition, VANCE can discard the
capture, wait for fresh quiet and ask for the full request again in the
current wording profile. Only a fresh utterance can continue as work.
Already stale media, a second overload before a fresh turn or a recovery
deadline ends the call. The original stale capture never enters history.

- [Recovery and timing evidence](docs/current-work-status.md#recover-from-a-local-decoder-stall).
  Thirteen focused checks passed from source and the exact wheel. The
  packaged Vosk/SAPI probe recovered from one injected stall and
  answered a fresh clock question. Another attempt hit stale socket
  media after the repeat prompt. Profile the socket's synchronous reads
  in the whole Calendar call next. Physical carrier evidence remains
  open. Owner disabled, $0.

## Active increment — distinguish late phone audio from recognition delay

The Bandwidth socket report now includes frame lag and recognition-worker
counters. A signed delayed stream was rejected before any transcript or
action. The media tick reuses the live check on its own packet. Incoming
packets, idle ticks, new turns and output retain live authorization.

- [Voice timing and safety checks](docs/current-work-status.md#diagnose-stale-phone-audio-at-the-socket).
  Twelve source checks and 79 packaged component checks passed.
  Eleven focused wheel cases passed on the first run. The remaining
  timed case passed on repeat. The native Vosk probe failed before
  intake after recognition queued a frame for 1,000 ms. Repeat that
  PCMU input in isolation and through the signed socket to locate the
  decoder stall. Physical call evidence remains open. Owner disabled, $0.

## Active increment — recover a changed status in streamed voice

The Bandwidth voice host can speak the latest saved result after its
final audio check withdraws an older status. It clears previously
submitted audio before the update, makes one additional render, and
yields if the caller starts a new turn. Signed loopback fixtures
exercised those paths and kept the earlier Calendar action verified.

- [Streamed status evidence](docs/current-work-status.md#recover-a-changed-status-at-final-phone-playback).
  Seven focused source and wheel cases passed. Wider timing, carrier
  and physical hearing proof remain open. Owner disabled, $0.

## Active increment — refresh Bandwidth status after authentication

The configured SMS transport checks the exact saved work status after
OAuth and before the message POST. A fixture sent only the refreshed
Gmail result when the action finished during OAuth. A multipart fixture
kept the issued prefix's evidence and retired the unsent suffix when
the receipt changed.

- [Status dispatch evidence](docs/current-work-status.md#refresh-again-after-bandwidth-authentication).
  Source 1,198 passed and two skipped. Exact wheel 299 passed.
  Owner disabled, $0. The live handset round trip still needs outbound authorization.

## Active increment — bind approvals to the exact queued action

VANCE checks an action's saved fingerprint before approval and compares
the live payload and approval deadline with the worker's copy before
dispatch. Signed RCS fixtures blocked an edited recipient and edited
message text. A migrated older review verified one exact fixture send
after duplicate approval. No live handsets or Google writes were used.

- [Approval evidence](docs/batch-a-evidence.md#bind-approvals-to-the-exact-queued-action).
  Source 1,196 passed and two skipped. Exact wheel 458 passed.
  Owner disabled, $0. Live SMS reply and physical call proof remain open.

## Active increment — show exact Google reviews in readable fields

New Gmail and Calendar reviews show labeled fields in all three wording
profiles. Quoted body and description lines stay distinct from the
approval command and Calendar offsets remain visible. The signed SMS,
RCS, iMessage and voice fixtures kept their exact payload and approval
behavior.

- [Readable review evidence](docs/batch-a-evidence.md#show-google-approval-details-in-readable-fields).
  Source 1,190 passed and two skipped. Exact wheel 498 passed.
  Owner disabled, $0. Live handset and physical call proof remain open.

## Active increment — preserve the owner's quoted Gmail wording

VANCE takes quoted subject and body fields from a direct new email
request, then checks permission on the outgoing payload. Approval and
dispatch recheck the saved source and payload. Signed RCS verified one
exact fixture send after restart and duplicate approval. An older
queued send with a rewritten body never reached the fixture mailbox.

- [Exact Gmail payload evidence](docs/model2b-draft-review.md#preserve-quoted-text-on-a-new-gmail-action).
  The final source passed 29 focused checks and the exact wheel
  passed 382. Owner disabled, $0. Live SMS reply and physical call
  proof remain open.

## Active increment — use a short AM or PM reply for the saved Calendar question

Local voice retains the day and duration of a booking when the answer
follows midnight. Signed RCS retains the original availability window
through a Store reopen and requires the fresh review even with a read
grant. A late reply, an expired question, incomplete playback or a
changed source produced no Calendar call.

- [Calendar question evidence](docs/calendar-intent-contract.md#link-a-short-am-or-pm-answer-to-its-calendar-request).
  Source and wheel passed 319 tests each. Six focused cases passed
  four more packaged runs. Owner disabled, $0. Live handset and
  physical call proof remain open.

## Active increment — check AM or PM against the owner request

The shared Calendar compiler holds ambiguous single-clause clocks and
proposals that disagree with an explicit clock. The approved 9 to 10 AM
fixture verified the exact Calendar read. An unqualified range with a
standing read grant produced zero actions. The voice fixture preserved
an afternoon start.

- [Clock grounding evidence](docs/calendar-intent-contract.md#confirm-am-or-pm-before-preparing-the-calendar-window).
  Source and exact wheel each passed 311 tests. Owner disabled, $0.
  Live handset and physical call proof remain open.

## Active increment — require a task link for new Calendar events

The shared planner holds a Calendar creation when the current turn
neither asks to schedule it nor names it in a follow-up. The mixed-topic
Qwen replay was held before review. A linked answer produced the exact
rehearsal and one verified fixture write after approval. Signed RCS
retains the date-only answer to a saved midnight conflict question.

- [Calendar request evidence](docs/calendar-intent-contract.md#confirm-the-event-before-preparing-a-calendar-write).
  Source and exact wheel each passed 305 tests. Owner disabled, $0.
  Live SMS outbound HTTP 403 and physical call proof remain open.

## Active increment — grade the distinction between updates and work requests

Matched Qwen3-4B runs found that both instruction versions turned a
separate group update into a Calendar proposal for an earlier rehearsal.
The proposals stayed unapproved. Both versions checked the exact requested
window after approval. The candidate reduced unsolicited follow-ups and
stayed out of the shipped runtime.

- [Conversation intent evidence](docs/batch-a-evidence.md#keep-conversational-updates-separate-from-requested-work).
  The new suite pairs ambiguous context with explicit clarification and
  distinguishes shared draft wording from a request to prepare exact mail.
  Source and the existing wheel each passed 137 tests. Owner disabled,
  $0. Live SMS outbound HTTP 403 remains open.

## Active increment — verify the Build number's messaging assignment

Live read-only checks confirmed that the configured Messaging-V2
application is linked to the exact dedicated number's location.
Bandwidth denied the account and location SMS settings reads. The
number's SMS flag and free trial send entitlement remain unverified.

- Source and the exact wheel passed 85 tests each. Sixteen focused tests
  passed four additional packaged runs. The owner runtime stayed disabled,
  protected hashes matched and spending was $0.
- [Number route and provider evidence](docs/bandwidth-provider.md#verify-the-dedicated-numbers-application-assignment).
  Bandwidth needs to explain the saved outbound 403 and confirm the minimum grant.

## Active increment — keep Gather calls open until handoff delivery

Twilio and Bandwidth Gather calls accept speech while the text handoff is
pending. The signed silence callback checks the exact text. Confirmed
delivery ends the call once. Unconfirmed delivery keeps the call available.
Later receipts still update activity. Bandwidth's documented speech timeout
produces no model turn. Twilio trial calls preserve a hop for ordinary speech.

- Source and the exact wheel each passed 271 tests. Six focused cases
  passed four additional packaged runs.
- [Signed Gather handoff evidence](docs/voice-text-handoff.md#phone-transition).
  Owner disabled, $0. Physical call and handset evidence remain open.

## Active increment — keep the call when a delivered native thread is unavailable

A streaming call waits for exact RCS delivery before moving to text.
The next signed RCS turn can use the earlier voice request. If the native
grant was revoked, VANCE keeps the delivered receipt and the call open,
then explains the thread is unavailable. No second send or SMS fallback.

- Source and the exact wheel each passed 224 tests. Both focused cases
  passed four additional packaged runs.
- [Signed handoff and revocation evidence](docs/voice-text-handoff.md#keep-talking-when-the-delivered-native-thread-is-unavailable).
  Owner disabled, $0. Physical call and native handset proof remain open.

## Active increment — review voice work in the authorized native thread

Voice now uses the bound RCS or iMessage route for exact action review
and results. Approval follows signed delivery and requires the same
grant. A revoked grant blocks dispatch. The streaming phone fixture
corrected Thursday to Friday and verified one Calendar effect and RCS
receipt. A separate iMessage fixture verified one Gmail send.

- Source and exact wheel each passed 331 tests. Five focused cases
  passed four more packaged runs.
- [Native voice review evidence](docs/voice-text-handoff.md#review-voice-proposed-work-on-the-bound-native-thread).
  Owner disabled, $0. Physical call and native handset proof remain open.

## Active increment — retire old queued text that crossed Company contexts

On reopen, the Store checks the selection that preceded each pending
timed conversation. Proven mismatches are cancelled before claim and
removed from automatic recall. Reopening twice preserved the original
audit items and left properly filed text available to the worker.

- Source and exact wheel each passed 319 tests. Five focused cases
  passed four more packaged runs.
- [Queue repair evidence](docs/company-preferences.md#retire-older-queued-text-proved-to-have-crossed-contexts).
  Owner disabled, $0. Live handset verification remains open.

## Active increment — keep delayed text out of the wrong Company context

Signed fixtures reproduced delayed private text entering ordinary work
and delayed ordinary text entering Company. Intake now keeps the receipt
digest and drops the older body before history or work queueing. Fresh
text and explicit protective controls retain their usual paths.

- Source and exact wheel each passed 318 tests. Four focused cases
  passed four more packaged runs.
- [Text scope evidence](docs/company-preferences.md#keep-delayed-messages-out-of-a-different-company-context).
  Owner disabled, $0. Live handset verification remains open.

## Active increment — honor reordered Company opt-outs

An exact Company opt-out with a verified fresh timestamp can stop
check-ins even when a newer message from the same carrier arrived first.
The signed fixtures kept the account active, refused mixed or untrusted
text, and blocked the configured RCS POST after reservation.

- Source and exact wheel each passed 316 tests. Three focused cases
  passed four more packaged runs.
- [Opt-out evidence](docs/company-preferences.md#honor-exact-opt-outs-when-messages-arrive-out-of-order).
  Owner disabled, $0. Live native check-in delivery remains open.

## Active increment — keep check-in consent in its Company context

A signed opt-in sent before the latest Company selection can no longer
attach to the new context. An older `Company on` cannot reselect the old
context. Both stay out of automatic recall. Fixtures verified a fresh
native opt-in, the shutdown case, and recovery from the earlier schema.

- Source and exact wheel each passed 325 tests. Three signed cases
  passed four more packaged runs.
- [Context evidence](docs/company-preferences.md#keep-check-in-consent-in-the-chosen-company-context).
  Owner disabled, $0. Live native check-in delivery remains open.

## Active increment — keep delayed texts from restarting check-ins

Signed SMS and RCS opt-ins must be newer than the latest check-in edit.
An opt-out applies at intake. A timestamp tie keeps the current choice.
Fixtures recovered a prior stop that predated a schedule and verified a
fresh opt-in after a local change. Reopen kept the newer native schedule.

- Source and exact wheel each passed 299 tests. Four signed cases
  passed four more packaged runs.
- [Ordering evidence](docs/company-preferences.md#keep-delayed-opt-ins-from-overriding-a-newer-choice).
  Owner disabled, $0. Live native check-in delivery remains open.

## Active increment — keep Company check-ins on their approved route

Authenticated RCS and iMessage opt-ins bind the exact route to the
check-in schedule. SMS and local opt-ins use the approved SMS pair.
A revoked native grant stops dispatch. Older schedules can recover
their route from the original opt-in and pause if provenance is lost.
An opt-out after reservation stopped the fixture SMS and RCS requests.

- Source and exact wheel each passed 296 tests. Eight focused cases
  passed four more packaged runs.
- [Check-in evidence](docs/company-preferences.md#deliver-check-ins-on-the-thread-that-enabled-them).
  Owner disabled, $0. Live check-in delivery remains open.

## Active increment — explain a failed or uncertain handoff on the call

An idle streaming phone turn gets a short, profile-aware update when
the exact text is known to have failed or delivery is unconfirmed.
Playback rechecks the receipt, yields to new speech, and keeps the
call available after submitting the fallback. No additional text is sent.

- Source and exact wheel each passed 193 tests. Four handoff cases
  passed four more packaged runs.
- [Handoff notice evidence](docs/voice-text-handoff.md#tell-the-caller-when-the-text-did-not-go-through).
  Owner disabled, $0. Physical playback and handset delivery remain open.

## Active increment — end a streaming call after its text arrives

The Bandwidth speech host keeps the call available until the exact
handoff text is marked delivered. It waits while the caller speaks.
A new voice turn clears the earlier handoff watch, and a failed text
keeps the call available. The next signed text in the loopback fixture
can use the earlier voice request.

- Source and exact wheel each passed 260 tests. Three handoff cases
  passed four more packaged runs.
- [Streaming handoff evidence](docs/voice-text-handoff.md#streaming-phone-transition).
  Owner disabled, $0. Physical playback and handset delivery remain open.

## Active increment — keep scheduled work on its approved native route

Reminders and briefings inherit the native binding of the scheduling
action. A due reply rechecks that grant. The legacy boundary recovers
an untouched reply on its original route or retires unsent parts if an
older part may already have reached a carrier.

- The signed RCS fixture delivered one reminder after reopening, and
  a changed grant stopped a reminder and prevented a Calendar read
  for a briefing. Source and wheel each passed 238 tests. Five cases
  passed four packaged repetitions.
- [Scheduled route evidence](docs/messaging-channels.md#keep-reminders-and-briefings-on-the-approved-native-route).
  Owner disabled, $0. Live native delivery remains open.

## Active increment — save local schedules with their receipts

Reminder and briefing creation now commit the schedule, task result
and confirmation together. A separate worker exit verified rollback.
The reopened fixture scheduled once and sent one reminder when due.
An older eligible reminder also reconciled after its due time.

- Status shows the current schedule in local time. A signed fixture
  cancelled an 8:30 a.m. briefing while its status reply was queued.
  The worker sent the updated state and made zero Calendar requests.
- Source and wheel each passed 233 tests. Three regressions passed
  four packaged repetitions.
- [Schedule evidence](docs/policy.md#commit-the-schedule-and-receipt-together).
  Owner disabled, $0. Live scheduled delivery remains open.

## Active increment — validate a startup cache for the configured model

The restart benchmark now reads only the selected model recipe and
public catalog from the configured pilot. It created a synthetic
cache for the exact pinned llama.cpp b12428 runtime. Direct launch
to validated readiness fell from 87.73 s cold to 10.40 and 11.14 s
on two restores. The normal supervisor restored it in 12.09 s.

- The first managed model reply reached the fixture thread in 8.39 s
  after intake. Exact Calendar work verified once after approval.
- Source and the exact runtime wheel passed 123 checks each.
- [Configured model evidence](docs/public-model-restart.md#match-the-cache-to-the-configured-local-runtime).
  Owner disabled, $0. The prepared cache stays in the isolated state.

## Active increment — order temporary contact controls across SMS and RCS

The signed fixtures reproduced an older RCS resume clearing a
newer SMS pause, and a pre-midnight pause muting the next day.
Provider send time now anchors the day and orders overlapping
temporary controls. Independent channels still apply. A tie can
keep or tighten a pause. Newer local edits also take precedence.

- Both regressions passed four times from the exact wheel. The
  paired journal retained five applied edits and five ignored ones.
- Source and wheel each passed 266 tests.
- [Timing evidence](docs/policy.md#keep-temporary-controls-in-order-across-providers).
  Owner disabled, $0. Live handset acceptance remains open.

## Active increment — keep contact pauses independent

Signed text controls can pause texts and calls separately. A
one-day urgent exception stays scoped to the selected pause.
The final Bandwidth submission gate also checks the latest
contact settings after OAuth. A late pause prevented the
fixture message POST that the old wheel reached.

- A reopened fixture held routine text and delivered one qualifying
  test update. An old confirmation expired without sending.
- Source and wheel each passed 267 tests. Four focused cases passed
  four packaged repetitions.
- [Contact policy evidence](docs/policy.md#verify-independent-pauses-through-the-outbound-boundary).
  Owner disabled, $0. The live handset route remains open.

## Active increment — scope the text work overview

Bare `STATUS` lists recent visible actions in the current account
epoch. Company status points to the exact home draft command.
`HELP` gives command guidance. The fixture reproduced private action
IDs in an older pending reply and model history. The updated worker
replaces stale overviews before carrier submission and projects the
archived text out of model history.

- A signed fixture callback verified the fresh reply after a target
  cancellation. Source and wheel each passed 203 tests. Both
  regressions passed four packaged repetitions.
- [Text overview evidence](docs/current-work-status.md#keep-private-tasks-out-of-the-text-overview).
  Owner disabled, $0. Live handset acceptance remains open.

## Active increment — ask for a repeat on unclear phone interruptions

The phone host now asks for a repeat when it confirms an interruption
but the recognition scores are weak, including when it detects no
returned echo. Two garbled clips no longer reach conversation history.
A clear Friday correction still passes and one exact fixture Calendar
event verifies after fresh SMS approval.

- The exact package matched all four expected interruptions and three
  negative controls per echo setting. Two of three synthetic overlap
  clips still produced blended wording at lower mix gains.
- The exact wheel passed 215 tests on rerun after a Windows SQLite
  cleanup lock. All 155 runtime paths matched source.
- [Loopback evidence](docs/recognition-interruption.md#ask-for-a-repeat-when-interruption-audio-has-no-returned-echo).
  Owner runtime disabled, $0. Live playback and handset acceptance
  remain open.

## Active increment — give the owner space on text

Standalone “hold on,” “give me a second” and “just listen” now
return a short acknowledgment in the active wording profile.
The fixture held the exact email draft through all nine
phrase/profile combinations. No extra model call or connector
effect occurred. Explicit approval produced one exact write.

- Source and wheel each passed 142 tests. The pause case passed
  four packaged repetitions and all 155 runtime paths matched.
- A local Qwen instruction candidate recalled both names and
  preserved exact work, but still asked for scheduling after
  casual updates. Keep v19. [Batch A evidence](docs/batch-a-evidence.md#give-the-owner-space-on-text).
- Owner disabled, $0. The live handset gate remains open.

## Active increment — run the authenticated text thread with local Qwen

Two full fixture threads used actual pinned Qwen3-4B decisions.
Both verified the exact Calendar window and sent the reviewed
Friday replacement once after approval. The extended thread
reported uncertainty after a separate verification failure.
Repeating that approval produced no duplicate fixture send.

- The first cold reply took 85.22 seconds after a deadline and retry.
  A startup probe with mismatched test catalog order also needed one
  retry. In the catalog-matched opening, the probe took 99.01 seconds
  and the first reply took 19.55 seconds on its first attempt.
- The exact wheel passed 78 targeted tests with 155 matching paths.
  All owned model wrappers exited and their ports closed.
  [Batch A model evidence](docs/batch-a-evidence.md#run-the-authenticated-text-thread-with-local-qwen).
- The owner runtime stayed disabled. Live handset delivery remains
  open. Provider requests and spending were zero.

## Active increment — rehearse the complete Bandwidth text thread

One authenticated fixture thread now covers dedicated number
verification, Butler style, remembered conversation, an exact
Calendar window, a corrected Gmail draft, fresh approval and a
separate uncertain result.

- A saved Thursday draft and an early approval of its Friday
  replacement produced zero sends. The fresh approved Friday body
  verified once. The distinct follow-up reached the fixture mailbox
  once and produced an uncertainty reply after verification failed.
- Four complete packaged rehearsals passed. One counted run
  reconciled all 28 text parts and their request IDs across 14
  accepted inbound events. [Batch A evidence](docs/batch-a-evidence.md#rehearse-the-complete-bandwidth-text-thread).
- Source and the exact wheel each passed 244 focused tests.
  All 155 package paths matched source.
- Owner disabled, $0. Native handset delivery still depends on live
  provider authorization and handset evidence.

## Active increment — repair retired replies when a journal opens

An older reply could survive upgrade after the account reconnected
or while its credential publication was pending. Startup now repairs
the retired copies using the main journal markers, without advancing
the account epoch. Pending publication remains fenced until the
usual credential match. A failed cleanup rolls back for the next open.

- The fixtures preserve and submit one exact fresh reply, recover the
  matching publication and retry cleanup after a SQLite write failure.
- Source and wheel each passed 310 tests. The three startup cases
  passed four packaged repetitions. All 155 package paths matched.
- [Startup evidence](docs/privacy-lifecycle.md#repair-retired-replies-when-the-journal-opens).
  Owner disabled, $0. Live handset acceptance stays open.

## Active increment — clear ordinary reply copies at Google disconnect

The previous wheel retained paraphrased Calendar content in normal
turn results and their outgoing text records after disconnect. The
cleanup now removes rendered copies from the retired account epoch
and keeps exact action and delivery records. The same marker upgrades
an already disconnected database without changing its epoch.

- A submitted SMS and RCS message still reconcile after their body is
  cleared. An old waiting reply stays cancelled. Fresh local replies
  and the fixture Company thread retain their contents.
- Source and wheel each passed 273 tests. All three boundary cases
  passed four packaged repetitions. All 155 package paths matched.
- [Local fixture evidence](docs/privacy-lifecycle.md#clear-ordinary-reply-copies-from-the-retired-google-context).
  Owner disabled, $0. Live handset acceptance remains open.

## Active increment — recheck RCS authority after credential refresh

A signed STOP, a signed launch update and a pending Google disconnect
each let a reserved reply reach the previous package's message POST
when they arrived during RCS OAuth. The configured worker now rechecks
the reservation, lease, tester grant and disconnect marker after
credentials refresh and before dispatch.

- Zero fixture POSTs followed those three changes. The healthy case
  submitted once, saved its request correlation and accepted one
  matching delivery despite a duplicate callback. HTTP 401 stayed final.
- Source and the exact wheel each passed 191 tests. The five SDK
  scenarios passed four repetitions, and all 155 paths matched source.
- [Transport evidence](docs/messaging-channels.md#recheck-rcs-authority-after-oauth).
  Owner disabled, $0. RCS partner, agent, handset and ingress access
  remain open. Bandwidth trial SMS send authorization is separate.

## Active increment — recheck queued text during Google disconnect

The prior package handed off old text in three isolated cases.
The transport started preparing an SMS or native reply before
cleanup, then received the payload after the token journal
recorded the disconnect. The fixed worker checks the saved
lease and marker at SMS handoff and in the native endpoint's
reservation. The configured Bandwidth client also checks
after OAuth and before sending the message request.

- Three old replies produced zero fixture submissions. Fresh
  local text submitted with its exact body once after cleanup.
  A busy marker read held the reply until the next check.
- Source passed 1,077 tests with two opt-in skips. The exact wheel
  passed 308 on rerun, and the four boundary cases passed four
  repetitions. All 155 package paths matched source.
- [Boundary and reproduction](docs/privacy-lifecycle.md#recheck-queued-text-at-transport-submission).
  Owner disabled, $0. The original SMS evidence remains
  intact. Actual handset delivery and the Bandwidth send
  entitlement still need provider evidence.

## Active increment — fence ordinary voice while Google disconnect cleanup is pending

The prior wheel leaked ordinary reply playback in three isolated
cases after a token-store revocation and before journal cleanup.
Streaming and cached phone replies now check the pending marker.
Browser acknowledgment uses the same local session guard before
saving a heard prefix. A fresh local session applies the cleanup
before establishing its epoch.

- Focused signed tests suppressed new audio, cleared already
  streaming audio and removed the stale Gather/Say cache before
  the account epoch changed. Earlier status fixtures still passed.
- The healthy signed Calendar fixture retained one exact Friday
  write and matching text in both wheels. Six source tests, 213
  packaged tests and five final boundary checks passed. All 155
  package paths matched.
- [Privacy boundary and evidence](docs/privacy-lifecycle.md#fence-ordinary-voice-replies-during-a-pending-google-disconnect).
  Owner disabled, $0. Live handset and Bandwidth trial access
  remain open.

## Active increment — exercise recovery with a torn offline or receipt commit

The offline fixture now removes bytes from the final SQLite commit frame in a
detached database copy. If the link-loss commit is lost, the worker restarts
with an unknown link and retires the previous approval before claim. Reconnect
sends nothing. Fresh exact review and approval produce one fixture message.

- If the completed receipt commit is lost instead, the durable issuing marker
  remains. Startup records uncertainty and repeat review preserves the
  original operation. Explicit reconciliation restores the connector
  journal's existing receipt with zero mailbox calls and one original send.
- Both torn cases passed four packaged repetitions. The socket-drop case
  still performs three read-only GETs when its connector receipt is missing.
  Three focused source tests and 186 focused wheel tests passed. All 155
  packaged paths matched source. Owner disabled and $0.
  [Fixture evidence](docs/home-link-recovery.md#recover-after-a-torn-journal-commit)
- Actual hardware outage, crew participant trials and live Bandwidth send
  access remain open.

## Active increment — retain aligned phone scores through an empty final flush

The local recognizer finalized the misheard code-switched
phrase before the capture ended. The phone host now retains
the aligned word scores until capture completion. A score
already below the repeat threshold now reaches the existing
repeat path. Unaligned segments cannot borrow scores from
neighboring words.

- The signed source replay requested a repeat on the code-switch
  and names-and-times clips and kept the clean Friday correction.
  The packaged mixed replay kept four intended clears and zero
  false clears. Its signed Calendar fixture made one exact
  verified Friday write after fresh approval and matched the text.
  Source passed 22, wheel passed 242, and 155 paths matched.
- [Trace and reproduction](docs/recognition-interruption.md#preserve-word-scores-across-finalized-phone-segments).
  Owner disabled, $0. The live SMS send dependency and human
  listening remain open.

## Active increment — verify dry-crew media mute with an independent channel

Native Chrome and a separate armed CLI exercised the exact Windows
crew-mute fix with an old read handle held open and SQLite locked.
The previous wheel rejected all three publications. The current
wheel stopped synthesis and fake microphone capture in all three
runs before the journal unlocked. Its last Windows digital audio
packet landed at 131.3 ms median and 143.2 ms p95 after Enter (n=3).

- A second Chrome process supplied an independent synthetic tone in
  three additional runs. It kept rendering through the mute. VANCE's
  last audio packet landed at 96.7 ms median and 107.1 ms p95 (n=3).
- Actual Chrome exited cleanly in each fixture. No external work or
  live provider calls. Owner disabled, $0. Real crew participants and
  physical audio remain open. Outbound Bandwidth trial access
  retains its earlier dependency.
  [Native rehearsal](docs/drycrew-contact-loss.md#chrome-media-and-a-separate-synthetic-channel)

## Active increment — publish dry-crew priority mute through Windows read contention

With three readers on the previous Windows signal, only 198 of
1,500 publications completed and the readers logged 974 access
errors. Windows readers now permit delete sharing and the writer
can replace the signal atomically while an existing reader is open.
Both source and wheel completed all 1,500 writes with zero read
errors.

- The packaged loopback delivered 80 of 80 priority notices with
  SQLite write-locked. Every second publication held the previous
  read handle open. Socket receipt was 30.5 ms median and 35.4 ms
  p95 (n=80). After the lock released, the latest mute persisted
  and stale resume input was discarded.
- Six crew source tests and 114 focused wheel tests passed. All
  155 package paths matched. Owner disabled and $0.
  [Reproduction](docs/drycrew-contact-loss.md#publish-priority-mute-while-another-process-reads-the-signal)
- Actual crew audio, physical stop timing, and Bandwidth trial SMS
  send access remain open.

## Active increment — clear playback sooner for a finalized hold on

The local phone host can use Vosk's finalized “hold on” segment
before closing the entire caller capture. It needs strong scores on
both words and still rejects echo first. A standalone pause avoids
the model and leaves action state alone. In the matched wheel
replay, the two short requests cleared 298 and 328 ms sooner.

- All five intended source and wheel clears were kept and three acknowledgment
  replies played through. Both one-second continuation cases joined
  “actually, Friday” into the same turn. Exact assistant pause echo
  left playback intact.
- The signed Calendar wheel run passed a pause, correction, tool wait,
  fresh approval, one verified Friday event and matching follow-up.
  All 241 focused wheel tests passed on rerun and 155 package paths
  matched source.
  [Replay evidence](docs/recognition-interruption.md#honor-a-finalized-hold-on-while-the-capture-stays-open).
- Owner disabled, $0. The 300 ms target, handset listening and
  Bandwidth trial SMS send access remain open.

## Active increment — ask for a repeat before revising work from doubtful speech

The phone host retains confirmed mixed playback across an interruption.
An accepted multiword transcript with a weak substantive word now
takes a context-bound repeat path. The wrong “ah make it writing”
transcript showed no owner message and no new action. The other
Friday clip continued, as did the existing signed Calendar fixture.
Wording follows the active profile. Scores and uncertain words stay
out of the model and durable history.

- Source passed 98 focused tests. A repeat left an already approved
  Thursday proposal ready for its existing dispatch policy. The
  caller's clear correction retired it and required fresh approval.
  The fixture verified one Friday event with the original attendee
  and exact times. A context change withdrew a pending repeat.
- The exact wheel passed 270 tests and matched all 155 paths. Its
  original mixed matrix kept four intended clears and three negative
  controls. The names-and-times case requested a repeat. The
  code-switch clip's incorrect opening still reached intake.
- [Signed replay evidence](docs/recognition-interruption.md#ask-for-a-repeat-before-using-a-doubtful-phone-transcript).
  The owner task is disabled. No live requests, $0. Human listening,
  faster interruption and the Bandwidth trial send dependency remain open.

## Active increment — let weak acknowledgments finish without a false interruption

In a matched signed phone replay, the previous wheel cleared two of
three acknowledgments and the candidate cleared none. All five
intentional interruptions cleared in both. A contraction counts as
one word. During mixed playback a short final phrase with aligned
local scores needs support from a non-filler word or explicit control.
Each candidate acknowledgment let the full original reply finish.

- The exact wheel repeated all eight inputs twice with zero false
  clears and ten genuine clears. All 203 focused wheel tests passed
  and 155 package paths matched source. The original mixed matrix
  retained all four clears and no false clears. Fresh review in the
  signed fixture led to one exact Friday Calendar write and matching
  text.
- Two short “hold on” cases took over two seconds to clear and one
  Friday clip was mistranscribed in both builds. The remaining
  questions are quicker intent evidence and critical transcript
  readback on actual calls.
- [Replay method and evidence](docs/recognition-interruption.md#weak-final-recognition-during-mixed-phone-playback).
  The owner task is disabled. No live requests, $0. Outbound
  Bandwidth trial access and its scoped credential grant remain open.

## Active increment — measure reversible pauses in ordinary phone playback

The signed local experiment measured first holds from 47 to 110 ms
on two intended inputs. The longer hold kept the quiet reply suspended
to clear. A correction resumed old packets before clear. Both hold caps
also paused on an acknowledgment and injected echo. A short cap reduced
those pauses to 250–266 ms. Ordinary playback keeps its prior path.

- Both arms cleared two genuine held-out phrases. Two of three additional
  acknowledgments caused false recognition clears in both arms. The
  trace reproduced a short wrong partial and a wrong final transcript
  with mixed playback. Separate intent evidence and carrier listening
  remain open, as does the 300 ms sustained stop target.
- The checked-in probe now verifies the received reply prefix. With
  `--finish-reply`, two exact wheel controls each received all 50,472
  samples and a genuine correction cleared once. The during-render
  acknowledgment and continuation cases still pass. Source audio tests
  passed 36, owner task disabled, no live requests, $0.
- [Replay comparison and reproduction](docs/recognition-interruption.md#ordinary-playback-pause-experiment).
  The handset and Bandwidth SMS send dependencies remain open.

## Active increment — match quieter returned phone playback across frames

The returned-noise trace found known alignments at 84–89% explained
energy without a qualifying sign anchor. The updated local filter
requires two weaker fits with consistent timing and gain before
subtracting. After a confirmed mixed return, a short non-control
partial can settle before recognition clears playback. The existing
NumPy pin is now part of the `voice-lab` extra. The base path still
works without it.

- The full dry and mixed source matrices each kept four genuine clears
  and zero false clears. The wheel repeated the two former false
  clears and a genuine Friday correction twice with no failures.
  Closing playback reached 844 ms median and 969 ms p95 in the mixed
  source run (n=4). Carrier hearing and the 300 ms target remain open.
- The signed wheel Calendar fixture kept one exact Friday event behind
  fresh approval and returned the matching text. Source passed 163,
  wheel passed 201 and 155 paths match. Owner disabled, zero live
  requests and $0.
- [Trace and reproduction](docs/recognition-interruption.md#match-mixed-phone-playback-across-successive-frames).
  Next measure whether cleaner residual audio can support a bounded
  pause during ordinary playback. Bandwidth SMS send access is open.

## Active increment — suppress a premature clear on distorted reply echo

A signed phone loopback exposed a false clear when Vosk heard two
temporary wrong words after filtering VANCE's reply. A short partial
starting like the reply now waits on longer or final evidence. Genuine
divergence and recognized leading controls still qualify. Source kept
all four genuine dry cases and removed the false caller turn. The
exact wheel repeated the correction and the echo twice with no misses
or false clears.

- Returned playback mixed with an acknowledgment or continuous noise
  still caused two false clears. Neither case had matched filter
  frames. The updated dry median was 750 ms and the p95 was 860 ms
  at clear reception (n=4). Carrier hearing and 300 ms remain open.
- The exact wheel signed Calendar fixture retired Thursday and required
  fresh review before the verified Friday event. The fixture text
  matched. Source passed 161 and wheel passed 199 with 155 matching
  paths. Owner disabled, zero live requests and $0.
- [Replays and reproduction](docs/recognition-interruption.md#wait-for-clearer-recognition-after-filtering-playback-echo).
  Next trace the filter's matched and unmatched return under staggered
  acknowledgment and noise. The Bandwidth SMS send dependency is open.

## Active increment — retrieve relevant facts when local context is oversized

The pinned Qwen now answered a general question after a dense prior
exchange, recovered a named saved fact among twenty unrelated records,
and used an older correction from the matching owner turn. The prior
build timed out twice and asked for a fact it already held. The first
recovery candidate routed saved-fact recall to task status. The final
recovery instruction separated those requests.

- Overlarge inputs can use compact context before inference. A typed
  model context rejection still permits one reduced attempt. The
  current user input, exact tool schema and trusted records stay
  intact. Stored history is kept. Lexical matching can miss paraphrases.
- A wheel ran the same model through signed fixture SMS with long
  history and twelve saved records. The one exact draft stayed
  unapproved despite a standing grant. A fresh exact approval produced
  one verified fixture effect. Replay added none. Owner disabled, $0.
- An omitted introduction could still be mistaken for status. If the
  reduced turn supplies no task ID and status resolves no task, VANCE
  asks for the missing reference. Six native decisions replayed in the
  final wheel. Source passed 207, wheel passed 198, and 155 paths match.
  [Model runs and reproduction](docs/inference-readiness.md#select-relevant-context-in-oversized-turns).
  The full live handset, voice, Hume and crew gates remain open.

## Active increment — recover a turn after the local model rejects long history

The owned Qwen rejected two long fixture turns at 17,450 and 17,451
prompt tokens against its 8,192-token limit. The same long voice
cases now answer with the corrected name and save the expected exact
Gmail draft for review. The shorter request keeps the latest exchange
and preserves the tool schema, trusted boundaries and original deadline.

- One local retry follows the exact typed error. Unrelated failures
  keep their existing paths. A second context rejection asks for the
  key details. Existing standing grants cannot dispatch a proposal
  inferred from the shorter context, even if an approval expires.
- The final source passed 195 tests, the exact wheel passed 194 and
  all 155 package paths match source. Targeted typing matches its
  pre-existing engine diagnostic.
- The final wheel and actual local model took a signed fixture SMS
  through exact draft review in 15.46 s. A standing grant produced
  zero effects before review. Fresh approval produced one verified
  fixture effect and replay produced none. Owner disabled, $0.
- [Native evidence and reproduction](docs/inference-readiness.md#recover-long-conversations-within-the-local-context-limit).
  Bandwidth send access and the real handset, voice, listening and
  other batch acceptance gates remain open.

## Active increment — compare pinned models and grade every new proposal

The local Qwen3-4B and Qwen3.5-4B completed the same eight grounded
dialogue cases under the same v19 instructions and first-only template
settings. The candidate's median was 8.43 s to reply text versus
10.90 s for Qwen3. Its 20.68 s sample maximum exceeded Qwen3's 18.52 s.
Qwen3.5 asked for the plant already identified as thyme and asked about
Friday instead of identifying Riley. Keep the current runtime.

- The prior benchmark accepted an unreported extra action both beside
  an exact Gmail draft and after an ordinary question. The corrected
  grader compares all new IDs with the expected proposal. Both injected
  cases fail the new check. The earlier valid corrections still grade
  each new action separately.
- All 16 archived model plans replayed through the corrected check.
  Two exact Gmail drafts stayed in review. Neither process remained
  listening. The focused suite passed 97 tests. External provider
  requests zero, owner disabled, $0.
- [Evidence and reproduction](docs/model35-4b-comparison.md#matched-premise-benchmark).
  Next local step is to reproduce how a long retained thread behaves
  at the pinned model's context limit before changing its selection
  of relevant history. Bandwidth trial send access and the live A/B/C
  acceptance gates remain open.

## Active increment — grade the model's use of earlier corrections

The existing Qwen3-4B completed 20 synthetic voice turns across v19
and two candidate instructions. A request-boundary check confirmed
the thyme correction reached the model verbatim. V19 answered about
human hydration. Both candidates retained the plant and still endorsed
the unsupported fixed dose. They correctly separated the Sent folder
from reading, after the v19 raw delivery claim was withheld by the guard.

- All 20 structural checks passed. The three email drafts had the
  expected recipient, subject and body and remained unapproved. Zero
  dispatches or live provider requests. Owner task Disabled and $0.
  All 175 focused source tests passed.
- On the four matched turns, v19 and the contrast took 11.01 s and
  11.10 s median to text, and the late reminder took 19.42 s. The first
  contrast warmup timed out during host standby. A separate fresh run
  completed. All three owned model processes closed cleanly.
- Keep the current instructions and runtime. The frozen cases and
  [comparison evidence](docs/wording-evaluation.md#referent-and-premise-verification)
  support a matched run of the installed Qwen3.5-4B before another
  wording change. Bandwidth trial send access and all three live batch
  acceptances remain open.

## Active increment — identify the Build SMS access boundary

The account diagnostic reads the exact Messaging-V2 application and
documented messaging settings under the saved scoped OAuth credential.
Its local database is read-only. The existing inbound proof, application
access and account messaging access are separate results.

- The live token lists the existing Build account and an
  application-management hint, with no SMS role hint. The exact
  application read returned 200 and the messaging settings read returned
  403. The saved inbound proof remains present. The product flag and
  required Build send grant are unresolved.
- The Build trial guide documents owner-only SMS. The published Bandwidth
  CLI still blocks the Build route locally and its general send path uses
  the full account endpoint. The private provider draft now includes the
  new request IDs alongside the earlier send rejection.
- The captured check confirmed identical local database and config
  hashes. SMS submissions and configuration writes were zero, spending
  was $0 and the owner runtime stayed disabled.
- Source passed 143 focused checks. The exact wheel passed 226 with
  155 matching paths. Lint, format, targeted typing, compilation and
  dependencies passed.

See [read-only commands and exact remaining dependency](docs/bandwidth-provider.md#inspect-build-sms-access-before-the-next-handset-trial).
Provider confirmation of existing trial access and the narrow credential
grant comes before a new authorized handset probe.

## Active increment — yield already-started playback when the caller continues

A reply that starts after a settled backchannel can briefly stop
submitting audio when residual activity resumes. A single short click
does not qualify. Quiet resumes the same remaining packets in order.
The 850 ms bound keeps a possible false activity detection temporary.
Recognition still owns clear and caller-turn admission.

- The last old packet arrived after 641 ms median in the prior signed
  loopback build and 32 ms in the updated package (n=4 each). The
  updated p95 was 46 ms. Clear itself remained 672 ms median in the
  new package. These measurements begin at the actual continuation
  send and end at receipt on the local client.
- Forty matched source, package and baseline calls checked the long
  correction, click, continuous noise and standalone backchannel.
  Three additional returned echo controls kept playing. No tested
  echo-only or click case paused or cleared playback.
- A packaged Calendar replay exercised this hold in the Thursday
  proposal, then used fresh SMS approval for one verified Friday
  fixture event and sent the matching text.
- Source passed 158 focused tests and the exact wheel passed 270 with
  155 matching paths. Lint, format, targeted typing, compilation and
  dependencies passed.
- Owner disabled, real provider requests zero, $0. The Bandwidth HTTP
  403 and the original uncertain SMS remain preserved.

See [packet timing and reproduction](docs/recognition-interruption.md#yield-already-started-playback-when-the-caller-continues).
The actual carrier buffer and heard stop still need a handset test.

## Active increment — remove clipped and mixed returned phone playback

The signed phone filter can match a clipped return against recent
submitted audio before decoding. When caller speech disrupts the sign
pattern, a strong match can carry its alignment for up to 100 ms, and
both halves of the new frame must support the predicted waveform.
The reply boundary clears the stored samples and alignment. The report
keeps only aggregate match counts and elapsed time.

- The earlier waveforms exposed a mangled “wait” in clipped overlap.
  Repeated baseline calls also had one echo-only false clear and a split
  ordinary correction. The clipping-only build repaired its clipped
  correction, with a split and a missed ordinary overlap still present.
- The updated source and package each kept all caller corrections in
  the complete six-case runs. Across both builds all nine echo-only
  inputs produced zero clears. In one package repetition the ordinary
  and clipped mixes began at “actually Friday” and omitted “wait.”
  The focused waveform checks preserve unrelated audio and a different
  stream binding. Match time was at most 2.47 ms in the held-call matrix.
- Four more package calls with playback already started produced zero
  echo clears and one clear per caller correction. Source passed 156
  focused tests and the exact wheel passed 268 with 155 matching paths.
  Lint, format, targeted typing, compilation and dependencies passed.
- The full signed Calendar fixture kept the fresh approval, one verified
  Friday event and a matching fixture text.
- Owner disabled, zero real provider requests and $0. The outbound 403
  and the original uncertain SMS are preserved.

See [echo timing evidence and commands](docs/recognition-interruption.md#remove-clipped-playback-when-the-caller-corrects-a-reply).
Live handset and the 300 ms playback-stop target remain open. Next
measure from the actual continued-input send time and replay the longer
backchannel gap with and without returned audio.

## Active increment — distinguish a backchannel from a continued correction

The phone host can release a ready reply after a stable nasal
acknowledgment and 480 ms of decoded quiet. If the caller resumes after a
pause before recognition has caught up, a narrow hold can last up to
1.85 seconds total. Noise without the recognized wording keeps the
existing 1.2-second limit. Recognition still owns playback clearing.

- Previously the explicit repair parser treated “mmm actually Friday”
  as a fresh request. The voice intake now recognizes the explicit
  correction while preserving the full saved transcript. The exact
  SMS review still owns authorization.
- In 32 matched local timing calls, the packaged stand-alone backchannel
  resumed at 1,109 ms, compared with 1,203–1,219 ms before. At all eight
  120–480 ms continued corrections, superseded reply packets fell from
  3–14 to zero after the resumed signal. At the 600 ms gap the new
  build still sent 14–15 packets after continuation, one more per trial.
  Each build kept all 12 intended interruptions with zero false clears.
- Two full signed local calls using real Vosk and Windows speech
  cancelled Thursday, required a replacement review and verified one
  Friday event. They each retained one spoken tool-wait update and
  the matching fixture SMS. The previous wheel failed the new signed
  fixture at the replacement review.
- Source passed 189 focused checks. The exact wheel passed 266 and
  matched 155 source paths. Lint, format, targeted typing, compilation
  and dependencies passed.
- Owner disabled, real provider requests zero, $0. The SMS 403 and the
  original uncertain SMS remain preserved.

See [continuation evidence and commands](docs/recognition-interruption.md#distinguish-a-backchannel-from-a-continued-correction).
Live hearing and the 300 ms already-playing interruption target remain
open. Next replay returned playback echo after an early release and
compare short and long continuations before tuning that boundary.

## Active increment — let the caller speak before the first packet

A ready Bandwidth reply waits for an already active caller capture, with
a 1.2-second deadline. The recognizer still resolves whether to clear
or continue. After the first packet the existing pacing and recognition
policy apply. Work progress uses its existing withdrawal rule. No part
of this hold grants authority or cancels external work.

- The prior packaged build sent 14–19 packets of its opening reply over
  the caller in all eight intended interruption trials. The new source
  and wheel each sent zero in all eight. The two backchannels and two
  noisy inputs in each build resumed playback after about 1.2 seconds
  with no new caller turn or clear. The unchanged ASR transcripts have
  known name and code-switch recognition errors.
- With audio already playing, the exact wheel accepted four of four
  interruptions and rejected all three backchannel, echo and noise
  controls. Clear submission was 762 ms median and 869 ms p95 (n=4).
- The full packaged phone fixture kept two clears, four caller turns,
  a spoken tool-wait update and exactly one verified Friday Calendar
  event. A fixture SMS reported the same saved event and time zone.
- Source passed 151 focused checks. The exact wheel passed 228 and
  matched 155 source paths. Lint, format, targeted typing, compilation
  and dependencies passed.
- Owner disabled, real provider requests zero, $0. The Bandwidth
  outbound rejection and original uncertain SMS are preserved.

See [phone overlap and reproduction](docs/recognition-interruption.md#let-an-active-caller-finish-before-starting-a-reply).
The already-playing interruption target, actual carrier audio and
independent listener verification remain open. Next measure whether
recognized backchannels can release the hold sooner without letting
the first packet overlap a continued caller turn.

## Active increment — fence reviewed work during Google consent publication

The owner OAuth command waits for a verified Google identity before
retiring old reviews. A durable journal marker holds Google actions,
grants and provider access at publication. Its copy in the new encrypted
record allows the runtime to finish publication after a process exit.
A process exit before the save leaves the Google route paused.

- The previous wheel sent three fixture emails under replacement
  credentials using reviews accepted while the consent page was open.
  The new source and wheel each sent zero. Fresh reviews still sent
  once from the replacement mailbox. Abandoned consent preserved the
  current epoch, credentials and existing review.
- Two actual child-process exits exercised the pause before the
  encrypted save and the recovery after it. A queued local reminder
  survived recovery. The old issuing action remained uncertain.
- The source passed 155 focused checks and the exact wheel passed 225.
  The wheel matched 155 source paths. Lint, format, targeted typing,
  compilation and dependencies passed. The broader typing comparison
  retained the same four existing diagnostics.
- Owner disabled, real provider requests zero, spending $0. The
  Bandwidth rejection and original uncertain SMS are preserved.

See [Google consent publication](docs/google-provider.md#publish-a-verified-connection).
Live handset verification still depends on resolving the Bandwidth 403.

## Active increment — bind Google attempts to a connection revision

The Gmail and Calendar connector binds each attempt to the revision it
opens. An OAuth refresh performed by that attempt advances the revision.
Replacement credentials stop further use of that attempt. Verified receipt
writes check the active revision in the same SQLite transaction. The
accepted send marker can still be saved and reconciled.

- In four matched dispatch fixtures, the prior wheel used replacement
  credentials for a Gmail or Calendar write. The updated source and
  wheel each made zero writes across the same four fixtures.
- In four later-change fixtures per build, each updated attempt kept
  its single effect uncertain. Explicit reconciliation on the original
  fixture connection verified it with one GET. Cached receipt reads and
  normal in-attempt refresh are also covered.
- The source passed 134 focused tests and the exact wheel passed 213
  with 155 matching paths. Six abrupt child exits preserved one exact
  fixture send each and recovered by GET. Lint, format, targeted typing,
  compilation and dependency checks passed.
- Owner disabled, real provider requests zero, $0. The saved Bandwidth
  rejection and the original uncertain SMS retain their previous state.

See [Google connection evidence](docs/google-provider.md#keep-one-connection-for-an-attempt).
The live handset continues to depend on account-specific diagnosis of
the saved Bandwidth 403.

## Active increment — phone playback echo

The signed Bandwidth host subtracts high-confidence matches to its own
recent submitted audio. The current reply's reference is bounded and
temporary. Echo changes go to recognition and optional analysis with the
same source positions. A contaminated recognition capture now waits for
an explicit leading control or a separate capture.

The local signed replay re-injects actual submitted PCMU. The previous
wheel turned “Weight matters” into a caller interruption. The expanded
check includes unchanged and quieter echo, mixed Friday corrections,
and caller-only speech. An earlier filter iteration also partially
damaged the preserved “we can talk” echo. The final gate accounts for
one changed interior word and an unstable trailing partial.

- The baseline wheel produced four echo cuts in four echo-only calls.
  The new source and wheel each had zero cuts and zero extra caller
  turns in four echo-only calls. Each retained all four Friday
  corrections with one clear. The wheel approved and verified a single
  Friday Calendar event and a matching fixture SMS.
- The archived echo passed three repeated source trials. All seven
  primary waveforms passed in the exact wheel. The source passed 148
  focused checks and the wheel passed 156 with 155 paths matched.
  Lint, format, targeted typing, dependencies and compilation passed.

See [echo measurements and reproduction](docs/recognition-interruption.md#filter-a-matching-phone-playback-waveform).
The 300 ms target, physical phone playback and listener feedback remain
open. The owner runtime remains disabled and the project used $0.

## Active increment — phone playback pacing and clear timing

The signed Bandwidth host carries the audio deadline across late polls.
The scheduler recovers up to 20 ms per chunk. The echo window follows the
estimated end of queued audio. The existing generation, exact receipt and
approval checks still run at their usual boundaries.

- Six matched local calls covered the prior wheel and current source and wheel.
  Every call had two clears, one approved Friday event and the same fixture
  follow-up text. Revised proposal submission fell from 13.14–13.25 s to
  11.53–11.88 s. The neutral final status packet span varied around baseline.
- In eight updated whole-call stops, local onset-to-clear was 835 ms median
  and 844 ms p95. The median source interval was 800 ms and decoder-result
  to clear took 16 ms. The seven preserved primary waveforms had four true
  clears and zero false clears. Their median was 770 ms (n=4).
- A fast “wait” grammar found all six explicit synthetic requests in
  280 ms and also found all eight lookalike phrases. A wider grammar
  missed all six requests. The existing recognition policy stays active.
- Final source passed 124 checks and the exact wheel passed 151 with
  154 matched source paths. Lint, format, targeted typing, compilation
  and dependencies passed. Owner disabled, $0, real provider requests zero.

See [pacing and reproduction](docs/bandwidth-provider.md#keep-packet-pacing-through-late-socket-polls)
and [recognizer comparison](docs/recognition-interruption.md#locate-delay-before-the-clear).
The 300 ms target, actual carrier playback, SMS authorization and Hume
and participant verification remain open.

## Active increment — shorten spoken Calendar confirmations

Saved Calendar create and update results use a spoken date and compact
time range. The opening identifies the last verified Google Calendar
result. The existing receipt validation, saved timestamps, precise
activity and SMS receipt stay in their current paths. Focused cases
preserve distinct daylight and standard times, dates across midnight,
and attendee and invitation-delivery evidence in all three profiles.

- The source and wheel each replayed both conditions from the last
  full Calendar conversation. The neutral reply fell from 18.23 to
  9.64 seconds of received audio. With the scripted cue it fell from
  19.91 to 10.48 seconds. The verified Friday event, tool wait, two
  clears and exact fixture follow-up passed in all four calls.
- Source and exact wheel each passed 208 focused tests. The wheel
  matched 154 source paths. Lint, format, targeted typing, compilation
  and dependencies passed.
- Owner disabled, $0, no real provider requests. Carrier hearing,
  SMS send authorization and real Hume/listener evaluation remain open.

See [comparison and commands](docs/current-work-status.md#short-spoken-calendar-confirmations).
Next, measure the earliest confident stop on “wait” while preserving
echo rejection, backchannel handling and the corrected review.

## Active increment — complete captured Calendar conversation

The signed local phone conversation now uses native Vosk and Windows SAPI
through a correction and an approved Calendar write to the existing fixture
service. Each replay preserves a paused “wait … actually Friday” as one turn,
cancels the Thursday proposal, delivers a new exact SMS review, and verifies
one Friday event for 3–4 p.m. Central. The stream speaks during the held
verification, clears playback for a separate time question, and reports the
saved receipt. The follow-up fixture SMS matches the verified event.

- A paired offline player reconstructs the caller and received assistant
  audio from local wire timestamps, truncating queued clips at each clear.
  It holds the actual reply text, voice, approval and verified fixture
  outcome equal. The private report retains per-turn timing and speed.
- Four calls passed (both conditions on source and wheel). Final status
  first submission was 951 ms median and 1,019 ms p95 (n=4). Clear
  submission took 824 ms median and 836 ms p95 (n=8). The deliberate
  connector hold was 8.09 s median (n=4). The neutral receipt render was
  18.23 seconds of audio.
- Source and exact wheel each passed 98 focused tests. The wheel matched
  154 paths. Ruff, format, targeted typing, compilation and dependencies
  passed. A mocked listener export graded as fixture only.
- This is fixture-provider evidence with real local recognition, synthesis,
  signed loopback transport and action execution. The production owner task
  remained disabled. Actual Hume, SMS and Calendar requests and spending
  were zero.

See [reproduction](docs/voice-listening-evaluation.md#a-full-calendar-correction-and-follow-up).
Next, shorten the long spoken Calendar result while preserving every material
fact and the saved-receipt boundary. Continue to track the actual carrier test,
SMS authorization, Hume and listener ratings separately.

## Active increment — blinded listening from phone loopback

The signed synthetic phone replay checks every emitted WebSocket audio chunk.
Its opt-in export uses the existing offline A/B player and accepts only the
pinned synthetic time question. The source and exact wheel each produced
six pairs with matching text and voice. Three cadence changes per run
lengthened the reply by 285 ms. Three controls per run were identical.

- Neutral first submission was 829 ms median and 861 ms p95 over 18 replays.
  Adjusted first submission was 836 ms median and 861 ms p95 over six.
  The listener file uses an authored gap and contains no timing or cue labels.
- Source and wheel each passed 70 focused checks. The wheel matched 154
  source paths. Ruff, targeted typing, compilation and dependency checks
  passed. The player passed nine DOM-mock checks with the captured payload.
  Its export graded as two fixture rows, zero human ratings.
- Owner runtime remained disabled. Provider requests and spending were zero.
  Hume account access and retention, real carrier hearing, the SMS send
  authorization and all batch acceptance gates remain open.

See [reproduction and interpretation](docs/voice-listening-evaluation.md#audio-captured-from-the-signed-phone-loopback).
Next, collect optional blinded listener ratings and extend the captured
comparison to whole turns with interruptions and work. Keep carrier and
Hume comparisons gated on approved free access and consent.

## Active increment — compare expression fixtures over phone audio

The explicit Bandwidth loopback phone host can feed decoded audio
to the same non-network Hume fixture adapter used in the browser.
Its optional cadence result changes only synthesis speed.
Current opt-in, explicit speed and capture identity fence delivery.

- Source and exact wheel each replayed ten conditions using real
  Vosk, Windows synthesis and a WebSocket. All 20 preserved the
  reply wording. Only the two fresh opted-in confusion fixtures
  selected 0.9 speed. The other 18 produced identical neutral audio,
  including the held settings reader.
- The phone frames observed by analysis matched the prefix from
  recognition. Neutral first submission was 822 ms median and
  955 ms p95. The two adapted trials submitted in 813 and 830 ms.
- Source passed 88 checks. The exact wheel passed 163 and matched
  154 paths. Owner runtime disabled, $0, actual
  handset playback, live Hume access and listener benefit remain open.

See [phone analysis evidence](docs/voice-analysis-lab.md#bandwidth-phone-audio-comparison).

## Active increment — keep a paused phone correction together

The real Vosk Bandwidth replay previously split “wait … actually
Friday” across two committed turns and two clears. A confirmed “wait”
now preserves the capture across the pause while the carrier clear
goes out immediately after recognition. Backchannel rejection also
applies between replies.

- Updated source and exact-wheel phone replays sent one clear for
  the correction. The signed Calendar fixture uses a deliberate
  one-second gap and still verifies exactly one revised event after
  fresh SMS approval.
- In one matched pass of seven primary telephone audio fixtures,
  100 ms and 40 ms recognition packets both passed four positives
  and three negatives. The shipped setting remains 100 ms.
  Its local estimated onset-to-clear median was 762 ms and p95
  was 838 ms across four positives. The 300 ms target and actual
  handset sound remain open.
- Source passed 114 checks. The exact wheel passed 163 and
  matched 154 files. Owner runtime disabled, $0, public Voice
  routing and eligible Build streaming credit still need proof.

See [paused correction and phone interruption evidence](docs/recognition-interruption.md#keep-a-paused-correction-in-one-bandwidth-turn).

## Active increment — recheck spoken status at submission

The Bandwidth host keeps the exact task or draft binding through
synthesis. A changed result can render once again without another
model call. Before each audio chunk it checks that the binding,
saved message and authority still match. A pending Google disconnect
marker can fence the reply before background cleanup reaches the journal.

- The previous wheel submitted stale audio in all three observed
  fixture cases. The updated source and wheel each replayed completion,
  disconnect during rendering and disconnect during playback twice.
- The completed result replaced proposal audio. Disconnect either
  withheld the clip or cleared remaining playback. No provider action
  or assistant playback acknowledgment was recorded.
- Source passed 122 checks. The exact wheel passed 173 and matched 154
  source paths.
- The Google type check reproduced two existing receipt-typing
  diagnostics on the baseline and current code. Owner runtime disabled,
  $0, external Voice routing and outbound SMS 403 remain open.

See [status submission evidence](docs/privacy-lifecycle.md#recheck-rendered-status-at-streaming-submission).

## Active increment — mount the signed Bandwidth streaming path

The optional managed configuration pairs separate loopback callback
and media ports. The exact signed owner PIN now selects the streaming
offer through the normal callback. The private web listener cannot
answer for the same Bandwidth account when this mode is active.

- Signed fixtures checked a wrong PIN, pending and claimed redelivery,
  separate callback and media credentials, one active call, Disconnect,
  and managed stop with a socket open. An occupied media port released
  the prepared speech engine and left the existing listener alone.
- Two source and two wheel runs carried the same synthetic question
  through Vosk and Windows synthesis. Each received 1,920 PCMU bytes
  and kept heard assistant history empty.
- The exact-wheel supervisor and actual `voice-pin` command sent
  six PCMU chunks. A management stop closed the live loopback socket
  and all three listeners in 626 ms, one sample. The first standalone
  probe's dummy SMS key was too short for adapter startup. The
  corrected fixture ran without an application change.
- Source passed 96 tests. The wheel passed 168 and matched 154
  source paths. The targeted type check reproduced the existing
  `VoiceServices._read_form` diagnostic on the baseline and current code.
- Owner runtime disabled. No public ingress, provider requests or
  spending. Actual handset playback, eligible Build streaming credits,
  approved TLS Voice routing and the outbound SMS 403 remain open.

See [paired streaming ingress](docs/bandwidth-provider.md#mount-the-streaming-callback-and-media-together).

## Active increment — keep voice available during Calendar verification

The streaming host now watches the current spoken action's exact
worker lease and offers one progress update when idle. Playback checks
that lease again, retries brief journal contention, and drops queued
speech if the result changes before it can go out.

- A signed loopback rehearses a Friday correction, exact approval,
  held Calendar verification, an interruption, a separate time
  question, a verified status answer, and matching follow-up SMS.
- A completion-during-synthesis fixture withdraws the stale update.
  Only the verified Friday event survives in each fixture.
- Across four interruption replays, verification held for 3.31 s
  median. The separate turn submitted in 776 ms median and the status
  turn in 871 ms. Four late-update replays submitted no stale audio.
- The source passed 121 checks. The exact wheel passed 150 and
  matched 153 paths.
  Three real local Vosk and Windows synthesis runs submitted in
  802–922 ms on the packaged simple time question.
- Actual carrier playback, tool-assisted latency and the owner's
  handset conversation remain open. Owner runtime disabled, $0,
  approved Voice ingress and outbound SMS 403 open.

See [streaming work evidence](docs/bandwidth-provider.md#keep-talking-while-a-calendar-action-verifies).

## Active increment — reuse local Windows phone synthesis

A prewarmed Windows SAPI worker renders 8 kHz mono μ-law on private
pipes. It applies saved speed, available installed voices and preview
pronunciations. A cancellation, timeout or invalid response retires only
that worker and does not replay the request.

- Across 12 cold and 12 warm Vosk/WebSocket runs in source and wheel,
  the same short reply produced identical μ-law bytes. Median first
  submission moved from 1,224 ms to 839 ms. Interpolated p95 moved from
  1,305 ms to 901 ms. Median synthesis moved from 381 ms to 6.5 ms.
- Fixtures cover warm reuse, one in-flight render, mismatched and
  oversized replies, and recovery after cancellation or timeout. Source
  passed 99 checks. The exact wheel passed 149 and matched 153 paths.
- These timings cover simple local submission. Heard phone latency,
  tool-assisted timing and interruption-to-silence still need evidence.
  The installed voices tested were en-US. Owner runtime disabled, $0,
  public Voice and Build streaming gates open, outgoing SMS 403 open.

See [warm synthesis evidence](docs/bandwidth-provider.md#reuse-windows-synthesis-between-replies).

## Active increment — recognize and respond through a Bandwidth loopback call

The signed owner PIN and one-time Bandwidth media offer now bind a
local speech host. Prewarmed recognition feeds the shared voice session,
while interruption clears queued audio and cancels the active generation.
The route keeps owner transcripts and leaves heard assistant history empty
because the provider protocol supplies no playback acknowledgment.

- A signed fixture suppressed playback echo, cancelled the unapproved
  Thursday proposal, and verified exactly one Friday event after the
  fresh exact SMS approval. The text matched the resulting fixture receipt.
- Call revocation during held synthesis discarded all late audio.
- Real local Vosk and Windows SAPI over WebSocket recognized and rendered
  the time-question turn using three packet layouts in source and wheel.
  Across six runs, local first submission was 1.53 s median and 1.68 s
  interpolated p95. The one-second target and human playback/stop
  timings remain open.
- Source passed 120 checks. The exact wheel matched 152 source files
  and passed 146 checks on rerun. The earlier wheel run recorded three
  timing-path failures in 11,431.989 s. The rerun took 40.904 s.
- The next carrier gate is eligible Build streaming balance and entitlement
  plus approved dedicated Voice HTTPS and WSS ingress. Owner runtime
  disabled, $0, no live calls or Hume media, and outbound SMS 403 open.

See [loopback streaming evidence](docs/bandwidth-provider.md#loopback-streaming-conversation).

## Active increment — verify the Bandwidth bidirectional audio candidate

After the signed owner PIN, a trusted host can reserve one call's
media lane and create a one-time authenticated WebSocket offer.
The offer binds the carrier account, call and PCMU track. The adapter
checks contiguous packet sequences, submits paced audio and sends a
clear event on interruption. Revocation and a new playback generation
fence further use of stale input and output.

- A real loopback WebSocket checked credentials, replay, frames,
  interruption and revoke. The signed call can reserve only one
  media lane, including after a process reopen.
- Six source and wheel replays yielded identical PCM and the exact
  synthetic transcript through real Vosk. Each decoded 27,920 samples.
- The wheel passed all 105 voice, transport, analysis and gateway
  checks and matched 151 source paths. The three changed runtime
  modules passed typing. Ruff and dependency checks passed.
- Owner runtime disabled, $0 and zero live provider requests. The
  carrier path needs a mounted speech host, approved Voice ingress
  and confirmed streaming entitlement and eligible trial balance.
  Physical playback and the separate outbound SMS 403 remain open.

See [Bandwidth bidirectional audio](docs/bandwidth-provider.md#bidirectional-audio-candidate).

## Active increment — complete the framed model request before rejecting its format

The local inference gateway reads an authenticated request with valid,
bounded framing before rejecting its media type. A header-first fixture
reproduced the prior early response. The updated gateway read the two
body bytes and returned HTTP 400 with zero native model requests.

- The exact wheel passed 24 gateway checks, including 20 repeats of
  the SSE and media-type test. All 150 source paths matched. Only the
  gateway module changed compared with the Google recovery wheel.
- The packaged gateway, managed runtime and supervision suites
  passed all 14 checks. The broad run on the preceding gateway
  recorded 990 passes, two scheduler skips and one Windows 10053
  error while reading the unsupported-media response. The rebuilt
  package passed the regression for that exact path.
- The CLI and gateway type checks, lint, compilation and dependency
  checks passed. Owner runtime disabled, $0.

See [local model request boundaries](docs/inference-readiness.md#complete-the-framed-read-before-rejecting-its-media-type).

## Active increment — verify an uncertain Google write after reconnect

The owner-local recovery command can inspect a previously reserved
Google write from an older permission epoch after the original Google
identity reconnects. It verifies the saved payload and current authority
before recording the result. Historical findings stay in local activity
with their original epoch.

- Two cases on the prior wheel refused recovery at the epoch check.
  Updated tests recover an exact Gmail send for scoped erasure and an
  exact Calendar event. A different Google identity, a changed event
  and an identity change during the read keep the task uncertain.
- In six updated source and wheel trials, the CLI reopened the Store,
  refreshed an expired fixture OAuth token once, and used two GETs to
  verify one exact email. Each trial recorded one total business effect
  and no queued recovery text. Three previous-wheel trials stayed uncertain.
- The exact wheel passed 107 checks and matched all 150 source paths.
  The CLI type check, lint, compilation and dependency checks passed.
- The first full run found three fixture failures. The home-message
  loopback now supplies its encrypted Google credential store after a
  database reopen. The two trial voice fixtures wait for a saved ready
  state before testing a ready reply. With an injected 300 ms worker
  delay, the original fixtures failed both cases and the updated
  fixtures passed both. The signed-call test still exercises its
  deliberately slow turn, verified Calendar write and matching reply.
  The packaged Presence and Voice Service suites passed 77 checks.
- Owner runtime disabled, $0, no live provider requests. Outbound Build
  authorization remains the next live handset gate.

See [Google recovery after reconnect](docs/google-provider.md#read-only-recovery-after-reconnect).

## Active increment — keep text responsive during connector actions

The managed worker runs up to two connector actions in separate
accounts while the foreground text loop continues. A pending action's
account cannot start its next action until the provider call returns,
even when its issuing lease has expired and the effect is uncertain.

- In three prior-wheel trials, a held Gmail POST blocked both the
  owner's ordinary text and a second account's approved Gmail action.
  All six updated trials answered the text and verified the other
  email before release. Each trial checked exactly one approved
  recipient, subject and body in each fixture mailbox.
- The median from signed intake to fixture text submission was 302 ms
  across six runs. The observed range was 133–345 ms. Actual carrier
  and handset timing remain open.
- The full pilot passed 989 tests with two scheduler skips in
  211.903 s. The exact wheel passed 130 and matched 150 source paths.
  Targeted typing reproduced one existing engine diagnostic.
- Owner runtime disabled, $0, no live provider requests. Outbound
  Build authorization remains the next live handset gate.

See [conversation during a connector wait](docs/messaging-channels.md#conversation-while-a-connector-is-waiting).

## Active increment — clear saved read replies at Google disconnect

Disconnect removes Google-backed Calendar and Gmail read results,
scheduled briefings, and tracked status and text renderings. The
worker checks the current local revocation marker before any text
dispatch. An older still-disconnected Store can clean cancelled
copies from older epochs without advancing the permission epoch.

- Three prior-code failures covered saved replies, a worker that
  missed the revoke notification, and an upgraded Store.
- A signed Bandwidth fixture posted a seven-part Calendar briefing.
  One part reached fixture submission before revocation. Updated
  source and wheel cleared all seven local bodies. The other six
  stayed cancelled and duplicate callbacks retained one delivery.
- The full pilot passed 986 tests with two scheduler skips in
  218.175 s. The wheel passed 161 and matched all 150 source paths.
  The targeted type comparison reproduced three existing diagnostics.
- Owner runtime disabled, $0, no live provider requests. The next
  live gate is outbound Build authorization for the existing account.

See [Google disconnect and cached reply evidence](docs/privacy-lifecycle.md#retire-cached-read-replies-at-disconnect).

## Active increment — recheck Calendar access before sending briefings

Scheduled briefings verify the Google receipt and exact grant when they
save a report. Before each text part enters dispatch, the worker checks
the saved source, the current grant and the 12-hour report window. Normal
reasoning receives a journal reference in place of saved briefing text.

- The prior wheel failed eight matched cases. In a scheduled six-part
  fixture, it submitted every text after one part went out before grant
  expiry. Updated source and wheel each retained that submission and
  retired the five remaining parts after expiry and reopen.
- The full pilot passed 983 tests with two scheduler skips in 213.457 s.
  Packaged tests passed 66 checks and matched all 150 source paths.
  The targeted type check reproduced one existing diagnostic on both
  the prior and current source.
- Owner runtime disabled, $0, no carrier or Google calls. The next live
  gate is the distinct authorized handset workflow after Bandwidth
  outbound authorization is resolved.

See [briefing receipt and dispatch evidence](docs/policy.md#calendar-freshness-at-retrieval-and-dispatch).

## Active increment — keep voice moving when the analysis reader stalls

The browser reuses the authenticated session's current analysis setting
for capture and cadence. Reply delivery uses the same preference read as
voice selection. The independent worker rechecks opt-in before opening
its transport or sending media.

- The prior wheel held all three initial capture acknowledgments and
  all three mid-capture replies until the stalled reader was released.
  Two mid-capture runs needed typed fallback. All 12 source and wheel
  trials completed the original audio turn while the reader was held.
- The updated replay used real Vosk, verified exact transcripts and
  saved replies, and closed every analysis queue empty. Fixture
  Finish-to-reply text medians were 76–111 ms across the four groups.
- The full pilot passed 981 tests with two scheduler skips. The wheel
  passed 144 checks and matched all 150 source paths.
- Owner runtime disabled, $0, no live Hume or provider writes. Human
  listening, live call acceptance and Bandwidth outbound 403 remain open.

See [analysis preference stall evidence](docs/voice-analysis-lab.md#hold-the-analysis-preference-reader-while-voice-continues).

## Active increment — check Bandwidth logs against known handset traffic

The owner-local SMS check compares one saved native message ID with the
provider account and route. It reports metadata independently of the
delivery callback used for approval.

- The exact native ID of the real authenticated number challenge
  returned HTTP 200 with zero rows. This positive control limits the
  earlier empty search for the uncertain outbound probe.
- The later welcome attempt still shows HTTP 403 with no message ID.
  The diagnostic read its older journal without opening a mutable
  Store or repeating the request.
- A matching fixture log marked delivered left the exact review
  locked until its signed callbacks arrived. Owner runtime disabled,
  $0 spent. The first probe remains uncertain and live outbound
  Build authorization is unresolved.
- The isolated full pilot passed 979 tests with two scheduler skips.
  The wheel passed 74 checks and matched all 150 package paths.

See [Bandwidth log evidence](docs/bandwidth-provider.md#read-a-saved-sms-in-the-provider-log).

## Active increment — carry turn timing through brief keyboard clicks

Automatic voice finish keeps the previous quiet window after an
isolated click. A fresh activity block invalidates a pending finish
decision immediately. Sustained speech starts a new quiet window.

- In native Chrome with generated input, five clicks lengthened the
  previous wheel's response to 2.818 seconds median to first digital
  render. The updated source took 1.388 seconds. Clean audio was 1.369
  and 1.360 seconds respectively. Each lane had three trials.
- All 12 native runs verified the input, the exact clock reply, the
  rendered opening and the saved playback acknowledgment. This is a
  digital stream measurement. The one-second automatic target, human
  listening and a complete phone call remain open.
- The separate Vosk replay held all 16 default turns and retained the
  pre-existing explicit 500 ms long-pause cutoff. Eight browser suites
  passed 98 checks. The full pilot passed 976 tests with two scheduler
  skips. The wheel passed 106 and matched all 150 paths.
- Owner runtime disabled, $0 spent, actual outbound HTTP 403 open.

See [click and turn-finish measurements](docs/speech-pipeline-timing.md#brief-clicks-during-automatic-turn-finish).

## Active increment — erase copies made by older home corrections

Company erasure now follows the saved correction links from a private
home review through older replacement payloads, review notices and
voice/text replies. Resuming an already completed job can remove copies
the old collector missed while preserving new data in the same named
context.

- Three CLI upgrade trials removed old fixture bytes from current
  SQLite files and kept each newer fact and home draft. Repeating the
  resume stayed complete.
- Authenticated text fenced a two-revision chain before worker pickup.
  The worker kept the uncertain Gmail recovery payload until GETs
  verified one existing fixture email. Resume then removed the local
  receipt and payload. The fixture mailbox count stayed one.
- The full pilot passed 976 tests with two scheduler skips. The wheel
  passed 112 checks and matched all 150 source paths. The 3,000-turn
  collection sample dropped from 19.59 seconds to 109 ms.
- The owner runtime stayed disabled. Spending was $0. The outbound
  Bandwidth HTTP 403 and human rehearsal remain open.

See [home correction erasure evidence](docs/privacy-lifecycle.md#erasure-of-older-home-correction-copies).

## Active increment — keep corrections inside their original context

An exact or implicit correction in normal conversation can no longer
reuse a private home review. The home draft keeps its original
operation, and reconnect leaves the usual fresh review and approval
in place.

- The previous wheel exposed the fixture payload to the normal model
  input and sent both replacement messages while offline. Updated
  source and wheel made zero sends across the four matched replays
  and kept the private payload out of the model input.
- A saved replacement and pending notice stay blocked after reopening
  the database. An ordinary Gmail action still reconciles read-only
  after a context switch. The legitimate home review still sends
  exactly once after fresh approval on a confirmed link.
- The full pilot passed 974 tests with two scheduler skips. The
  wheel passed 107 checks and matched all 150 package paths.
- Owner runtime disabled, $0 spent. The actual Bandwidth outbound
  403 and the participant link-loss rehearsal remain open.

See [home correction evidence](docs/home-link-recovery.md#corrections-stay-in-their-own-context).

## Active increment — wait for a transient reply-echo word to settle

One trailing word change in an otherwise matching partial no longer
causes an automatic interruption. Current reply and spoken work
updates use the same check. Explicit stop words and confirmed novel
speech still interrupt.

- The previous wheel falsely stopped all four synthetic echo trials.
  Updated source and wheel kept playback on in all eight matched PCM
  and phone-format cases. The genuine Friday correction still
  confirmed at 700 ms of source audio in both formats.
- The packaged Calendar flow reconciled the original effect with a
  GET, then applied one update after fresh approval. Voice and text
  shared the verified result.
- All 11 original primary cases kept the expected interruption
  decision. Two identical-waveform diagnostic failures remain open.
  The full pilot passed 972 tests with two scheduler skips. The wheel
  passed 118 checks and matched all 150 package paths.
- Owner runtime disabled, spending $0. Acoustic stop latency,
  listener comfort, actual phone voice and Bandwidth outbound 403
  remain open.

See [ordinary reply echo evidence](docs/recognition-interruption.md#a-temporary-word-change-in-ordinary-reply-echo).

## Active increment — resolve short status follow-ups from their conversation

The managed worker can answer a short owner follow-up such as “Any
update on that?” while the linked action waits. It binds the request
to the current conversation at authenticated intake. When several
actions are plausible, it asks which one the owner means.

- Tests cover an unambiguous request, an ambiguous request, duplicate
  input, a context switch and text that includes a second instruction.
  Asking for status does not modify the action or approval.
- The previous wheel queued all three follow-ups until after the
  fixture wait. Source and wheel posted all six replies while Gmail
  waited. The local median was 283 ms (262–312 ms). Each trial
  verified one approved fixture email.
- The full pilot passed 970 tests with two scheduler skips. The
  wheel passed 153 checks and matched all 150 packaged paths.
- Owner runtime disabled, $0 spent. The actual Bandwidth outbound 403
  and handset verification remain open.

See [short status follow-ups](docs/messaging-channels.md#short-status-follow-ups-without-a-task-id).

## Active increment — answer exact status texts while work is active

The managed worker can answer a signed `STATUS <id>` for the same
running action while its connector waits. The exact action lease and
current context gate the status reply. There is no additional model
call, provider read, action or approval.

- Three baseline wheel runs left the status request waiting. Three
  updated source and three wheel runs posted progress before Gmail
  was released. Median local request-to-POST time was 283 ms
  (261–343 ms). Each run verified one approved fixture email.
- The signed integration checks duplicate intake and leaves other
  action IDs and ordinary text in the main queue. A busy journal
  leaves the status queued. A result saved before outbox dispatch
  replaces stale progress with the verified receipt.
- The full pilot passed 968 tests with two scheduler skips. The
  wheel passed 132 checks and matched all 150 packaged paths.
- Owner runtime disabled, $0 spent. These runs used no live carrier
  or Gmail requests. The actual Bandwidth outbound 403 remains open.

See [status texts during an active action](docs/messaging-channels.md#status-texts-during-an-active-action).

## Active increment — acknowledge queued work before the connector starts

An eligible acknowledgment now gets one priority send attempt before
its own first action attempt. Automatic work acknowledges the operation
in the selected profile and keeps its exact arguments in activity.
Pending acknowledgments recheck the original context and current
grant or approval. A stale reply is withheld if work has started.

- Signed integration covers an approval before the connector, quiet
  contact policy, an expired grant and an intervening context switch.
  The signed voice repair still withholds the old acknowledgment and
  sends the replacement acknowledgment before the verified Friday write.
- In source loopback, an accepted acknowledgment needed no delivery
  callback before Gmail started. A simulated 403 did not block Gmail.
  During a temporary SMS restriction, Gmail verified its work first.
  The SMS path later sent the result and withheld the stale notice.
- Source and wheel each passed all three loopback cases. The full
  pilot passed 966 tests with two scheduler skips. The wheel passed
  188 checks and matched all 150 package paths.
- Owner runtime disabled, spending $0. The actual Bandwidth outbound
  403, signed-in account inspection and handset acceptance remain open.

See [queued action acknowledgments](docs/messaging-channels.md#queued-action-acknowledgments).

## Active increment — distinguish receipt expiry from failed delivery

Bandwidth's documented `9902` callback says the delivery receipt
timed out. VANCE now keeps delivery unknown with the native message
ID and numeric code. Callback descriptions stay out of the journal.

- An uncertain review part blocks approval and stays at one send.
  A matching delivery can settle it. A wrong message ID or repeated
  expiry cannot change the result. A receipt received after action
  expiry can update the SMS without reviving the proposed action.
- The source and wheel each used three loopback scenarios. A
  recovered review with fresh approval wrote one exact fixture email.
  Expired and definitively failed reviews made zero writes. The full
  pilot passed 961 tests with two scheduler skips.
- The dashboard read-only check redirected to Bandwidth Passport
  sign-in. The current account status could not be inspected. The
  next live check requires an authenticated session and should read
  the Build SMS status before considering a new probe. The saved
  outbound 403 remains unresolved.
- Owner runtime disabled, spending $0. The original uncertain
  probe and separate 403 are preserved.

See [receipt expiry and dashboard evidence](docs/bandwidth-provider.md#expired-delivery-receipts).

## Active increment — reconcile early SMS delivery with the provider response

An authenticated callback that arrives while a Bandwidth send is
issuing is now held by attempt. The worker checks submission evidence
before using that callback to mark delivery or unlock an exact review.

- The previous code let the first callback override HTTP 403, an
  accepted response with a different ID, and an HTTP 429. The updated
  worker keeps the rejection, waits for the accepted ID, or leaves the
  conflicting rate limit uncertain without retrying.
- The held receipt survives a reopen. A matching 202 can settle once.
  Missing or contradictory HTTP evidence stays uncertain in the
  worker-loss cases. The worker checks evidence from the current attempt
  when a previous, uncontested 429 allowed a retry.
- Source and wheel each passed three loopback cases. The rejected
  review produced zero fixture Gmail writes. The mismatched-ID and
  matching cases each produced one exact write after fresh approval.
  The full suite passed 957 tests with two scheduler skips. The
  focused suite passed 131 tests in source and in the wheel, which
  matched all 150 package paths. The engine's existing type diagnostic
  reproduced on the previous commit.
- The owner runtime remains disabled and spending was $0. The next
  live dependency is account-specific diagnosis of the previously
  recorded outbound Build HTTP 403 using its saved correlation ID.

See [early terminal callback evidence](docs/bandwidth-provider.md#terminal-callbacks-before-the-http-response).

## Active increment — carry an exact Calendar correction through reconciliation

The authenticated correction can supply the date and keep the original
time before the provider resolves the old operation. A read-only result
now produces a fresh unapproved review from the same turn. A verified
event yields an update with its event ID and ETag. A proved undispatched
create yields a new create proposal.

- The original receipt, new review and completed reconciliation share
  a database transaction. An injected crash rolled back the review.
  Retrying the read produced exactly one review. Stale context, newer
  details and unresolved conditions withheld automatic review.
- The source and wheel browser replays each accepted one full
  correction during transcript review. After a read-only GET and a
  fresh signed fixture approval, Calendar recorded one original create
  and one update to that event.
  The fixture SMS and saved voice outcome matched. The review needed
  no additional inference.
- The revision suite passed 35 tests. The full pilot passed 952 with
  two scheduler skips. The wheel passed 164 tests and matched all 150
  package paths. Lint, formatting, targeted typing, compilation and
  dependency checks passed.
- Owner runtime disabled, spending $0. An actual voice call, acoustic
  timing and Bandwidth outbound HTTP 403 remain open.

See [the exact Calendar correction workflow](docs/voice-turn-timing.md#exact-calendar-correction-survives-reconciliation).

## Active increment — bind an interrupted Calendar correction

The authenticated transcript “wait actually Friday” previously
missed the existing correction path. It now binds to the applicable
prior action. A standalone pause retains the action's independent
approval and execution state.

- Test cases cover proposed, queued, leased, already accepted and
  restarted work, plus the same construction in SMS.
- In the local audio probe, Vosk recognized the correction during a
  fixture Calendar wait. The playback stop left the old work running.
  Submitting the reviewed transcript queued read-only reconciliation.
- A resolved Friday date then required fresh exact approval. The
  fixture recorded one create, one update and one remaining event.
  Voice and fixture text both used the verified Friday receipt.
- The revision suite passed 31 tests and the full pilot passed 948
  with two scheduler skips. The wheel passed 150 tests and matched
  all 150 package paths. Source and wheel both passed the Vosk replay.
  Lint, formatting, targeted typing, compilation and dependencies passed.
- Owner disabled, spending $0. A physical owner call, acoustic timing
  and Bandwidth's outbound HTTP 403 remain open.

See [the interrupted Calendar workflow](docs/voice-turn-timing.md#interruption-followed-by-a-calendar-correction).

## Active increment — select home drafts by recipient or subject

Company could previously return a lone saved draft for an explicitly
different address. It now checks exact addresses, quoted subjects
and draft IDs together against the current account and context.
Ambiguous details prompt clarification.

- The regression also covers case-insensitive addresses, exact
  subject case and addresses inside quoted subjects. Typed status
  from a different account or Company context disclosed no receipt.
- After the socket drop, a held SMS used an address and held browser
  playback used a quoted subject. A second matching draft arrived
  later. Both replies reported the original verified Sent outcome.
  The mailbox recorded one send and recipient delivery stayed unknown.
- Local Qwen passed eight synthetic text and browser voice checks
  including conflicting references and two named recipients. With
  synthetic prefill, replies took 6.31 seconds median and 14.05
  seconds maximum. The owned model closed its port.
- Four focused tests and 948 full-suite tests passed, with two
  scheduler skips in the full run. The wheel passed 184 checks and
  matched all 150 package paths. Lint, formatting, targeted typing,
  compilation and dependency checks passed.
- Owner disabled, spending $0. Bandwidth outbound HTTP 403 and
  participant trials remain open.

See [draft selection evidence](docs/home-link-recovery.md#selecting-a-saved-draft-by-recipient-or-subject).

## Active increment — Company startup trials and draft-state safeguards

The established Company prompt reproduced its cold 60-second
deadline. A matched synthetic warm-up made the first reply take
17.99 to 18.85 seconds, following 77.99 to 83.57 seconds of warm-up.
Managed startup continues with its existing proof.

- The latest compact trial took 47.60 seconds for the first question
  and passed all 16 routing and saved-state checks. It missed an
  ordinary conversation with a false personal memory and an
  unrelated offer. The established prompt remains active.
- On the regular assistant warm-up path, the compact candidate took
  45.11 seconds for the first request versus the earlier 41.28-second
  run. Each setting had one observation.
- The host now withholds recognizable unsupported draft states.
  Seven archived model replies were replayed and withheld, including
  mistaken assertions that an already-sent draft was unsent.
- The Company outage reply offers HOME STATUS. Four focused checks
  passed, including text and browser voice without inference, plus
  verified receipt recovery. The full pilot passed 947 tests with two
  scheduler skips. The wheel passed 183 checks and matched all 150
  package paths. Lint, formatting, targeted typing, compilation and
  dependency checks passed.
- Owner runtime disabled, spending $0. Bandwidth outbound HTTP 403
  and participant trials remain open. Further prompt experiments
  need ordinary conversation and first-call timing on the same suite.

See [startup and guard evidence](docs/home-link-recovery.md#first-company-question-after-startup).

## Active increment — natural questions about saved home drafts

Company uses a read-only model capability for ordinary home-draft
status questions. The host resolves an owner-supplied ID or the only
draft in the active scope at intake. Several drafts prompt clarification.
Exact HOME STATUS still works through a model outage.

- Prior literal draft payloads stay in the private draft view. The
  model sees a short history reference. Saved status uses current
  journal evidence and cannot dispatch an action.
- After simulated socket loss, queued SMS and browser playback updated
  to the verified result for the original draft after a new draft arrived.
  The fixture mailbox contained one send. Delivery stayed unconfirmed.
- Local v4 Qwen passed 11 of 12 routing and saved-state checks. The
  first status request hit the deadline. The host caught a held-out
  send request that the model routed to status. The quoted-language
  question received a generic guarded reply. Subsequent turns took
  13.14 seconds median and 44.00 seconds maximum across 11 turns.
- The isolated full suite passed 946 tests with two scheduler skips.
  It reran after a Windows socket error in the concurrent run. The
  wheel passed 244 checks and matched all 150 package paths. Ruff,
  compilation and dependency checks passed. The engine typing
  diagnostic reproduced on the baseline.
- Owner runtime disabled and spending $0. Bandwidth outbound SMS still
  requires account-specific resolution of HTTP 403. Natural Company
  questions still need faster cold starts and participant trials.

See [natural status evidence](docs/home-link-recovery.md#natural-questions-about-home-drafts).

## Active increment — live Gmail marker and saved home status

A read-only Gmail probe found the previously approved owner test
message by its exact operation marker. The original submitted RFC ID
returned no match. Gmail returned one marker match on a complete page
with the same API ID as the saved Sent receipt.

- The probe used the existing grant in a disposable encrypted copy.
  Four Gmail GETs and one OAuth refresh all returned HTTP 200. The
  original grant store and private test manifest stayed byte identical.
- `HOME STATUS <draft-id>` reads the current Company draft and linked
  action state, with no approval, inference or provider operation.
  In the socket-drop fixture, the outbox replaced its stale uncertainty
  and held browser playback loaded the verified Sent result. The
  mailbox counted one send and recipient delivery stayed unconfirmed.
- The full run passed 942 tests with two scheduler skips. The additional
  signed phone status test passed separately. The wheel passed 191
  tests, including that case, and matched all 150 package paths.
  Lint, formatting, targeted source typing, compilation and dependency
  checks passed.
- Owner runtime disabled, spending $0. Live outbound SMS still needs
  Bandwidth account-specific resolution of HTTP 403. Native messaging,
  owner call, Hume and participant acceptance remain open.

See [live lookup and saved-status evidence](docs/home-link-recovery.md#live-gmail-search-and-saved-home-status).

## Active increment — recover Gmail receipts after a dropped send response

A real loopback HTTP fixture accepted an exact home message, rewrote
its RFC Message-ID and closed the response socket. The connector
retained uncertainty and the original operation ID. An explicit
read-only reconciliation now searches the exact operation marker
when the original RFC ID gives an empty result.

- After a simulated three-day delay and store reopen, repeated
  review produced no new operation. Reconciliation used three GETs
  to verify the exact original Sent message. The fixture counted one
  send and kept recipient delivery unknown.
- Two candidates, a partial page, a mismatched marker or a rewritten
  legacy message without a marker leave the outcome uncertain.
  The lookup requires a pre-existing recorded operation and exact
  verification of the raw message.
- The existing Gmail MIME parameter type diagnostics reproduce on
  the baseline. Lint, formatting, compilation and dependency checks
  passed. The custom-header search still needs a live approved check.
- The full pilot passed 941 tests with two scheduler skips. The wheel
  passed 94 focused checks and matched all 150 package paths.
- Owner runtime disabled, spending $0. Bandwidth outbound HTTP 403,
  physical outage and participant acceptance remain open.

See [socket-loss recovery evidence](docs/home-link-recovery.md#connection-drops-before-gmails-response).

## Active increment — require a fresh home review after worker restart

The baseline sent one fixture home message after the worker stopped
abruptly. It reused the saved online link and an unexpired approval.
The worker now marks that link unknown and retires unissued home
reviews before claiming work, under its exclusive runtime lock.

- The first worker committed approval while holding its lock and
  exited abruptly. The replacement sent nothing to the fixture mailbox and
  processed an ordinary pending turn. After a simulated three-day
  gap, reconnect created no work. Fresh review and approval then
  verified one send of the saved exact payload.
- A separate fixture persisted one acceptance before the worker
  could save its receipt. The replacement recorded the same operation
  as uncertain immediately. Reconnect and repeat review kept one
  operation and issued no additional attempts.
- A third fixture restarted after `HOME QUEUE` intake and before
  the first draft save. The worker saved the exact private payload
  and left it unreviewed while the link was unknown.
- The restart check applies to a fresh `worker --once` invocation.
  Use the continuous worker for a rehearsal that rechecks the link
  and approves a draft after startup. Physical outage and crew
  participant checks remain open.
- The full pilot passed 939 tests with two scheduler skips. The wheel
  passed 62 focused checks and matched all 150 package paths.
  Lint, formatting, targeted typing, compilation and dependencies passed.
- Owner runtime disabled, spending $0. Bandwidth outbound HTTP 403
  still blocks live handset verification. All acceptance batches remain open.

See [worker restart evidence](docs/home-link-recovery.md#worker-restart-with-a-saved-online-link).

## Active increment — answer exact duration questions locally

The existing fast-reply path uses rational arithmetic for complete
questions about hours, minutes and seconds. The observed 90-minute
failure now receives the correct confirmation with the calculation.
Mixed or ambiguous requests still reach the shared reasoning path.

- SMS and browser fixtures agreed on eight cases without hitting the
  model. Signed Twilio and Bandwidth callbacks returned exact speech
  markup. Mixed Gmail and Calendar fixtures preserved the exact
  proposed payloads with no approval or dispatch.
- Across all three profiles, 72 source and 72 packaged benchmark
  turns passed with zero inference and work. Source turn-to-text
  took 29.58 ms median and 38.12 ms p95 under the local fixture.
- The full pilot passed 936 tests with two scheduler skips. The wheel
  passed 80 focused checks and matched all 150 package paths.
  Lint, formatting, targeted typing, compilation and dependencies passed.
- The active [acceptance gates](docs/PILOT_ACCEPTANCE.md#active-acceptance-gates)
  now distinguish actual carrier evidence from the historical handoff.
  The separate SMS HTTP 403, live voice and native messaging, Hume
  and participant acceptance remain open. Owner disabled, spending $0.

See [exact duration replies](docs/wording-evaluation.md#exact-duration-replies).

## Active increment — keep managed phone replies in the assistant journal

Twilio and Bandwidth preserve ready and receipt state in their local
transport journals. Callback replies load text from the assistant
journal, and task statuses refresh from the bound task. Managed
restart clears the old secondary reply payloads and retains call state.

- Scoped company erasure also removes matching legacy reply payloads
  from the known local carrier paths. A real busy-reader fixture
  blocked cleanup and playback was fenced. Resume removed the
  selected copy after release and preserved an unrelated turn.
  A restart fixture loaded a current ready reply with one inference.
- The isolated Qwen trial warmed both prompts, completed 16 of 16
  structural checks and saved two exact unapproved drafts with no
  external effects. Both prompts endorsed the original watering claim
  and contradicted a true 90-minute claim. Keep v19. The next fast-path
  check can cover exact duration equivalences using local arithmetic.
- The full pilot passed 931 tests with two scheduler skips. The wheel
  passed 103 focused checks and matched all 150 package paths. Lint,
  formatting, targeted typing, compilation and dependencies passed.
- The isolated model closed its port. Owner disabled, spending $0.
  Live handset and call, Hume, native messaging and all batch
  acceptance gates remain open. The separate outbound HTTP 403 persists.

See [carrier reply storage](docs/privacy-lifecycle.md#managed-carrier-reply-storage)
and [exact premise scope results](docs/wording-evaluation.md#exact-premise-scope-trial).

## Active increment — warm both prompt versions and report deadlines

VANCE now uses the active wording profile when it runs out of time
preparing a reply. An exhausted text turn retains its failed task
record and exact error. A current voice turn can play a short timeout
reply and resume conversation. Browser playback saves only the heard
prefix, and an interrupted turn suppresses the late reply. The signed
phone fixture saves the reason and resumes its next turn. The
benchmark grades the fallback as a model failure.

- The pinned local Qwen reported 89.2%–99.6% prompt token reuse after
  prefill. Each instruction version passed six structural checks,
  saved one exact unapproved draft and dispatched zero actions.
  Observed median reply text was 14.85 seconds for v19 and 18.72
  seconds for the compact candidate, with six samples each.
- Both replies failed to challenge the fixed daily watering premise.
  The compact candidate agreed with a weaker version of the claim.
  Keep v19. In the next trial, test explicit comparison with the
  precise claim before agreeing and retain the exact action controls.
- The full pilot passed 929 tests with two scheduler skips. The wheel
  passed 92 focused checks and matched all 150 package paths. The
  engine's type diagnostic also occurs on the baseline.
- The owned wrapper exited with code zero and closed its port.
  Owner disabled, spending $0. The separate outbound SMS HTTP 403,
  live handset, phone and all milestone acceptance gates remain open.

See [warmed premise comparison and timeout reply evidence](docs/wording-evaluation.md#warmed-premise-comparison-and-timeout-replies).

## Active increment — measure managed startup and premise correction

Isolated managed Qwen on source revision `2a361c8` verified inference
and finished the first follow-up that timed out in the transport-only
run. Startup took 52.30 seconds. The first normal turn took 49.81
seconds and asked for contact or Calendar context with no action.

- A second isolated run matched the public tool catalog at startup and
  on the first turn. Readiness took 146.47 seconds and the follow-up
  took 28.33 seconds. Both runs ended
  with their supervised processes gone and ports closed.
- A six-case comparison alternated the existing v19 and an experimental
  premise instruction on the same model. Each arm passed three
  structural checks and hit three 60-second deadlines. The existing
  prompt still wrongly endorsed a fixed daily watering dose. The
  experimental prompt timed out on watering and the exact Gmail draft.
  The existing draft remained exact and unapproved. No action ran.
- Keep v19. For the next premise trial, establish a ready prompt prefix
  for each arm and repeat the original failure alongside exact drafts
  and true premises. Judge the resulting text and the saved action
  state before changing the prompt.
- All 61 focused reasoning, profile-thread and model-runtime tests
  passed. This checkpoint records the benchmark and adds its fixture.

See [managed startup and premise evidence](docs/wording-evaluation.md#managed-startup-and-premise-comparison).
The owner runtime stayed disabled and spending was $0. The separate
SMS 403, live handset and all batch acceptance gates remain open.

## Active increment — replay the v2 style prompts on local Qwen

The existing model ran the original wording suite and two new preview
follow-ups per profile. It passed 29 of 30 structural checks. It kept all
three exact email drafts unapproved and made zero external writes. The
first inference reached the 60-second deadline. Later model replies
took 20.75 seconds median and 28.70 seconds p95 across 20 turns. The nine
deterministic replies took 88 ms median.

- Four completed preview follow-ups invented matching contacts. The source
  and package reused the existing reply guard for scheduling offers.
  Replaying the actual model text suppressed all four counts and retained
  the model's question. SMS and voice fixture tests confirm zero actions.
- All three profiles still treated a fixed daily watering amount as safe
  before qualifying the advice. Repeat the premise correction experiment
  and measure the first normal turn after managed startup.
- The full pilot passed 924 tests with two scheduler skips. Source and
  package passed 132 focused checks each, and all 150 wheel paths matched
  source. Lint, formatting, targeted typing, compilation and dependencies
  passed.
- The isolated native wrapper exited successfully and closed its port.
  Owner disabled, spending $0. All batches remain open.

See [local wording replay evidence](docs/wording-evaluation.md#local-qwen-replay-of-the-v2-style-prompts).
The separate SMS 403 and live handset gates remain open.

## Active increment — keep illustrative previews out of work context

The exact Butler, Robotic and Friend examples stay visible to the owner.
When VANCE prepares context for reasoning, it recognizes a sample by its
original preview request and the displayed reply. It substitutes a short
account of the preview. The v2 style prompt uses examples about the level
of detail in an explanation. Real availability requires current Calendar
evidence and identifying the actual contact.

- The prior package wrote fixture transcripts for SMS, Bandwidth Voice
  and an interrupted browser preview. It carried all three sample replies
  into reasoning. Reopening the same records with updated source and the
  wheel produced identical owner-visible transcripts and removed all three
  samples from model context.
- The SMS fixture followed a preview with “Offer Joe both times.” It asked
  for the contact address and created zero action proposals or effects.
  Identical wording from an ordinary answer still reached context.
- The browser fixture preserved only the heard prefix in its transcript
  and omitted that prefix and a prior SMS preview from reasoning. The
  Bandwidth fixture retained the British English preview.
- The full pilot passed 923 tests with two scheduler skips. The 188
  focused source checks and 190 package checks passed, and all 150 wheel
  paths matched source. Lint, formatting, compilation, dependencies and
  targeted typing passed. A package fixture rejected the previous prompt's
  startup-cache binding.

See [wording preview evidence](docs/wording-evaluation.md#style-previews-in-model-context).
The owner runtime stayed disabled and spending was $0. The handset still
needs verified Build credits, approved Voice ingress and a carrier test.
The separate outbound SMS HTTP 403 and all batches remain open.

## Active increment — use saved speech settings on Bandwidth calls

Authenticated Bandwidth replies now use supported Standard speakers, language
and speed independently of wording style. The Butler preview uses British
English for one reply. Name previews and eligible ordinary dialogue can use
saved pronunciation guides. Exact action names and verified receipts retain
their original words.

- A seven-turn loopback fixture exercised the exact Butler preview, saved
  speaker, Spanish recognition, `Talk slower`, pronunciation preview and
  reset, and the Robotic wording override. It included punctuation added by
  a recognizer. The transcript retained the names.
- A revocation during speech setup suppressed the pending reply. The Calendar
  fixture kept the actual event name and verified one corrected write.
- Separate phone and SMS fixtures confirmed that the illustrative Butler
  reply still reaches later model history. Both recorded zero actions.
  Preserve the owner-visible transcript and exclude these samples from work
  context in the next local increment.
- The full pilot passed 921 tests with two scheduler skips. The 98 focused
  source checks and 100 packaged checks passed, including three repetitions
  of the seven-turn fixture from both source and wheel. All 150 wheel paths
  matched source. Lint, formatting, compilation, dependencies and targeted
  typing passed.
- The owner runtime stayed disabled and spending was $0. No public ingress or
  live call occurred. The real SpeakSentence output still needs listening.

See [Bandwidth call speech settings](docs/bandwidth-provider.md#speech-preferences-on-owner-calls).
Next, verify the current Build balance and Standard speech eligibility for the
existing account. Approved public Voice ingress and exact carrier callback
readback are still needed. The separate outbound SMS HTTP 403 remains open.
All batches remain open.

## Active increment — isolate Bandwidth Voice callbacks

An opt-in second loopback port serves the exact five BXML callback routes
for one configured Bandwidth account. It uses the managed web process's
assistant and durable call journal. Voice can use a different HTTPS
origin from SMS. The Voice port excludes health, model, SMS, management
and other accounts' callbacks.

- The temporary supervisor served working BXML and private health on
  separate ports. After restarting the web child, the terminal call
  stayed closed and both listeners recovered. Stopping the supervisor
  closed both ports.
- With both Voice workers held, the private listener returned health.
  Both accepted responses drained on shutdown. A conflicting Voice port
  released the partially bound private listener.
- The five-turn loopback fixture used the restricted Voice port, route
  credentials, separate SMS approvals and fixture Calendar. It recorded
  one corrected Friday write and a matching text.
- The full pilot passed 918 tests with two scheduler skips. Source and
  package each passed 124 focused checks, including real subprocesses.
  All 149 wheel paths matched source. Lint, formatting, compilation,
  dependencies and targeted typing passed.

See [dedicated Voice ingress evidence](docs/bandwidth-provider.md#dedicated-voice-callback-listener).
The real owner runtime stayed disabled. There was no public tunnel,
provider request, live call or expense. Next, verify the account's
available Build credits and speech access, then stage the exact Voice
callback readback after scoped public ingress is approved. The separate
SMS outbound HTTP 403 remains open. All batches remain open.

## Active increment — exercise the Bandwidth inbound call path

The normal web service can mount opt-in Bandwidth BXML for a registered
owner. It reuses the existing PIN, turn journal, model, approval queue and
activity records. Credentials bind the application and each call link.
Disconnect closes the call and fences late replies across restart.

- Three source and three package runs used a synthetic carrier for five
  turns over loopback HTTP with the production WSGI app. The fixture
  account shared SMS context with voice, corrected
  a Thursday Calendar action to Friday, approved the exact delivered text
  and asked for a status while provider verification was held. Fixture
  Calendar recorded one Friday write. The BXML and delivered fixture text
  named the same date and time.
- A relative-date callback spanning local midnight asked for the exact day
  before inference. Tests also covered wrong routes, PIN replay, duplicate
  callback effects, disconnect races and provider duration evidence.
- The full pilot passed 914 tests with two scheduler skips. The 107
  focused source checks and 109 package checks passed. All 149 package
  files matched source. Lint, formatting, compilation, dependencies and
  targeted typing passed. The shared service form-reader type diagnostic
  also occurs on the baseline. Owner disabled. There were no live calls,
  provider requests, public ingress changes or expenses.

See [Bandwidth BXML evidence](docs/bandwidth-provider.md#owner-call-bxml-path).
Next, prepare an isolated ingress path for the managed web process. A
handset call still needs verified trial credits and features, approval for
Voice ingress and callback configuration, and the separate SMS 403
resolved for an approved Calendar action and its matching handset text.
All batches remain open.

## Active increment — verify Bandwidth Voice provisioning

The read-only diagnostic confirmed that the registered number has active inbound
and national outbound Voice, an attached Voice-V2 application, and a configured
HTTPS callback. The exact-number read returned HTTP 404, and the account Voice
inventory and exact application reads each returned HTTP 200. The diagnostic
retains sanitized provider status and correlation IDs.

The full pilot passed 907 tests with two scheduler skips. The 42 focused source
checks and 42 wheel checks passed. All 148 package files matched source. This
was a live provisioning read with zero live calls. Owner runtime disabled,
spending $0. The SMS send HTTP 403 remains separate.

See [Voice provisioning evidence](docs/bandwidth-provider.md#read-only-voice-provisioning-check).
Next, verify usable trial credits and prepare a Bandwidth Voice callback using
the shared assistant and executor. An owner call needs approved Voice ingress
and handset evidence. All batches remain open.

## Active increment — fit Gather waits into the trial call budget

Opt-in trial calls share a durable budget across PIN, speech and result
callbacks. Duplicate signed requests reuse their existing reservations
and unissued polls are refused. Fast results can save a redirect. With
budget available, a slow turn checks at six and 32 seconds, with one
spoken update if still running at the first check.

- The matched local comparison ran the same three held-model times three
  times per build. The previous package hit the simulated cap at 18 and
  32 seconds. The new source and package returned all nine replies each.
  Six-second turns used four hops. The 18- and 32-second turns used five.
- A five-turn signed fixture used eight reserved links and one counted
  entry. It corrected a Calendar proposal, required fresh SMS approval,
  kept conversation available during verification and returned the exact
  receipt and a matching fixture text. The fixture Calendar recorded one
  corrected write. Revocation and call expiry cut off subsequent replies.
- A call closed during reservation of the next speech link caused the
  earlier candidate to return its ready reply. The final adapter checks
  current call and reply state after reservation and returns only Hangup.
- The full pilot passed 903 tests with two scheduler skips. The 75
  focused checks and 81 package checks passed. All 148 package files
  matched source. Voice adapter typing, lint, formatting, compilation
  and dependencies passed. The voice-service form-reader type diagnostic
  also occurs on the baseline.

See [Gather trial evidence](docs/voice-provider.md#gather-waits-for-trial-calls).
The configured owner runtime has no Twilio account or Voice account
entry. Live eligibility, signed voice HTTPS ingress and a verified
handset still need confirmation. Bandwidth Build also documents Voice
trial credits. Check the existing account's voice binding and balance.
Bandwidth's SMS 403 remains open.
Owner disabled, spending $0. All batches remain open.

## Active increment — verify phone stream playback evidence

The optional Twilio Media Streams boundary now reserves one stream after
the existing signed PIN handshake. The reservation binds the account,
call and epoch. An authenticated local socket decodes inbound μ-law,
accepts bounded outbound audio and reports which text prefix the
carrier has marked as played.

- A real loopback WebSocket with a synthetic carrier admitted the signed
  upgrade after PIN, refused an unsigned upgrade and fenced Gather on
  the reserved call. It credited a played prefix, discarded a mark
  returned after clear, credited the next generation, then refused
  another mark after permission revocation.
- The full pilot passed 898 tests with two scheduler skips. The 58
  focused source tests and 70 package checks passed, with 12 extra
  signed stream repeats in the package. All 148 package files matched
  source. Lint, formatting, typing, compilation and dependency checks
  passed.
- The current Twilio trial guide removes Stream and Conversation Relay
  and caps TwiML redirects at ten. Actual signed local Gather responses
  returned a six-second fixture reply. Simulated enforcement reached the
  cap before the 18- and 32-second fixture replies.

See [provider boundary](docs/voice-provider.md#bidirectional-media-streams-boundary).
Next, make Gather waits fit the trial redirect cap and verify account
eligibility before any handset attempt. The stream candidate needs a
mounted speech host and live timing. The owner runtime stayed disabled
and spending was $0. The Bandwidth outbound 403 and all batches remain open.

## Active increment — let the browser speak a current work update

The private browser lab offers an opt-in spoken update using the chosen
installed voice. It requests a fresh check while the conversation is quiet.
The notice stays outside history, and stopping speech leaves the action
under its existing approval and execution policy.

- Signed fixture SMS and authenticated loopback replay verified two current
  grants per updated build. Each build rejected six wrong, duplicate or
  retired requests. Each run verified one exact Calendar read and a matching
  fixture text.
- Chrome at volume zero started two updates each from source and the wheel.
  Both builds also suppressed a deferred request after Calendar finished.
  Across four starts, the synthesis request to browser start event was
  101 ms median and 111 ms nearest-rank p95. Stop muted the local speech
  before sending the interrupt. Each time, a second typed turn completed
  while Calendar still waited. These are browser events from synthetic trials.
- A local Vosk replay exposed a false interrupt on a provisional word.
  Source and package each dropped the same rendered echo, stopped on
  recognized “wait” and retained “wait actually Friday” for review.
  Both verified the unaffected Calendar action exactly once.
- The full pilot passed 889 tests with two scheduler skips. The wheel
  passed 118 checks and matched all 147 source paths. Eight browser VM
  suites plus lint, formatting, compilation and targeted typing passed.
  The RCS dispatch test now advances a shared fixture clock past the
  recovered grant before sending new input. Under the previous fixture,
  Windows could assign both events the same tick and correctly reject
  the message. The same failure reproduced on the previous package.

See [spoken work evidence](docs/voice-turn-timing.md#spoken-work-updates).
Next, check a physical microphone interruption during a tool wait and obtain a
complete approved owner call. Bandwidth's outbound HTTP 403 still gates
the live SMS path. All batches remain open. Owner disabled, spending $0.

## Active increment — show work status during a voice turn

The authenticated browser lab now shows one inline notice when the exact
action proposed in the current turn has stayed active under the same
worker lease for two seconds. The notice clears when the work stops being
current or the conversation moves on. It stays outside playback and history.

- Three baseline package runs showed no automatic notice while fixture
  Calendar was held for four seconds. Three source and three new package
  runs showed one notice each. Combined median was 2.58 s and nearest-rank
  p95 was 2.61 s from fixture Calendar ingress. Four updated runs answered a
  separate typed question while the Calendar connector still waited.
- Each run accepted a signed fixture review and approval, then verified one
  exact Calendar read and a matching fixture text. Approval replay left the
  Calendar read count at one. The probe uses typed input, a fixture model
  and no live provider calls.
- The full pilot passed 888 tests with two existing scheduler skips.
  The 114 focused source tests, 117 package tests and eight browser VM
  suites passed. All 147 wheel paths matched source. Lint, formatting,
  compilation, dependencies and targeted typing passed.

See [Calendar wait evidence](docs/voice-turn-timing.md#work-status-during-a-calendar-wait).
Next, test an interruptible audible update during a real tool wait without
adding a misleading claim to conversation history. The owner runtime stayed
disabled, SMS allowance zero and spending $0. All batches remain open.
Bandwidth's Build outbound HTTP 403 still gates the live SMS path.

## Active increment — require fresh RCS input after tester recovery

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- Recovered grants record the first verified time. Messages sent or
  observed before it cannot start work. A signed message observed during a
  known outage gets a hashed receipt so clock skew cannot revive it on retry.
  Initial tester verification, STOP and earlier delivery receipts retain
  their existing paths.
- Legacy cache timestamps and previous RCS activity preserve the recovery
  decision on reopen, including when the previous build deleted the grant.
- The previous wheel made nine fixture Gmail writes after delayed or
  retried approvals. Updated source and wheel each made zero until a fresh
  approval, then verified one exact write per trial. Three separate process
  recoveries per build compared history after replay. The updated builds
  each submitted one reply to fresh input and reconciled its delivery.
- The full pilot passed 887 tests with two existing scheduler skips.
  The wheel passed 66 checks and matched 147 source paths. Lint,
  formatting, compilation, dependency and targeted typing checks passed.

See [RCS recovery checks](docs/messaging-channels.md#require-fresh-input-after-rcs-access-recovers).
Live RCS needs an approved agent and compatible accepted tester. The
dedicated SMS path still needs account-specific diagnosis of Bandwidth's
Build outbound HTTP 403.

## Active increment — retire RCS tester access on launch changes

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- A verified launch event retires cached tester access on the matching agent
  and brand. Older or duplicate events in the same carrier region leave fresh
  evidence in place. A worker management read already in flight cannot restore
  the previous authority.
- The previous wheel admitted fresh text after the launch callback in three
  loopback runs. Updated source and wheel each passed three repeats with
  intake held until verified recovery. Each sent one fixture reply and
  recorded its matching signed delivery.
- The independent Gmail comparison used exact delivered RCS reviews.
  The prior wheel wrote after the launch event in all three cases. Updated
  source and wheel held those approvals. Three runs each then verified one
  exact fixture Gmail write after fresh authorization.
- Final source regression passed 885 tests with two existing scheduler skips.
  The wheel passed 60 checks and matched 147 source paths. The initial full
  run overlapped the callback wiring edit and failed the two new tests. Both
  tests passed when isolated against each built version.

See [RCS launch and approval evidence](docs/messaging-channels.md#retire-tester-access-on-a-signed-launch-change).
The owner has no configured RCS agent. The next live RCS gate is an approved
partner and agent with an accepted compatible handset tester. Bandwidth's
Build outbound HTTP 403 still awaits account-specific diagnosis.

## Active increment — measure native interruption recovery

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- The optional local model batch limit keeps the existing default when
  omitted. A smaller batch binds to its own synthetic startup seed.
- Native slot release after interruption fell from 28.04 s to 6.50 s
  median with 128 tokens across two trials per setting. Client cancellation
  stayed near 0.8 s. Subsequent Calendar fixture reviews took longer with
  the smaller batch. Each of five direct comparison runs verified one exact
  action with no additional effects on approval replay.
- The 128-token seed passed a cold startup and two sealed restores. A managed
  run retained a second request sent during the interrupted one. It finished
  24.57 s after cancellation, followed by one exact Calendar fixture write.
  The seed hash matched and the supervisor closed all three ports.
- The full pilot passed 883 tests with two existing scheduler skips. The
  isolated wheel passed 154 checks and matched 147 source paths. Lint,
  formatting, compilation, dependency and targeted typing checks passed.

See [measurements and commands](docs/public-model-restart.md#logical-decode-batches-and-interrupted-work).
Production use still needs broader responsiveness measurements. Physical
voice and live handset verification remain open. The immediate handset
dependency is Bandwidth's Build outbound HTTP 403.

## Active increment — restore the synthetic cache through the managed runtime

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- The optional cache path pins the synthetic seed and its public prompt,
  schemas, model, native binary and template. The wrapper stages a bounded
  copy and removes the staging directory before serving assistant traffic.
  The existing full inference proof still gates readiness.
- The assistant key can reach chat, health, model identity and projected slot
  idle state. The native startup key stays in the owning wrapper and model.
  An authenticated application client cannot save, restore or erase slots.
  The loopback test proves that disconnect propagates before response headers.
- Two fresh managed Windows startups with the sealed benchmark seed reached
  validated readiness in 17.34 s and 17.77 s. Each verified one exact Calendar
  fixture action after delivery and fresh approval. Replays had no duplicate
  effect and the seeded bytes stayed unchanged.
- A hash-matched invalid fixture triggered native restore failure. The
  wrapper retired that process and the clean startup passed in 120.82 s with
  zero cached tokens. Its approved Calendar fixture passed as well.
- The packaged managed path passed the same gates in 19.83 s. All 153
  package checks passed and the wheel matched 147 source paths.
- The full pilot passed 882 tests with two existing scheduler skips.
  Formatting, lint, compilation, dependency and focused typing checks passed.
- Real Qwen client interruption returned in about one second. A long prompt
  kept the native slot busy for 31.58 s through the relay and 26.41 s with a
  direct native connection. The relay's next approved Calendar fixture
  succeeded. Native slot release remains a separate latency gate.

See [managed cache setup and evidence](docs/public-model-restart.md#managed-startup-with-a-verified-synthetic-cache).
The cache was enabled in isolated configurations. Live handset acceptance still
depends on diagnosis of Bandwidth's Build HTTP 403.

## Active increment — restore a synthetic model cache after restart

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- The existing validated full-catalog startup request took 79.3 s with zero
  cached tokens. Fresh native processes reused 3,729 tokens after restoring
  the synthetic startup slot and completed the same check in 6.6–7.6 s.
  Ten prefill threads took 101.5 s in a single cold comparison.
- The 570.6 MB snapshot was created before any account fixture existed. The
  sealed Windows directory allowed authenticated restore and denied overwrite
  and file creation through the native save route. Unauthenticated restore
  returned 401. Each trial verified one exact fixture Calendar write after
  approval, with no duplicate on replay.
- The committed command reproduced the result from process launch through
  validated readiness. One cold start took 89.85 s and two sealed restarts
  took 11.04 s and 10.75 s. Their review and receipt checks passed.
  Production restore routing, cache compatibility and cold fallback remain
  separate managed runtime work.
- All 134 focused model runtime, readiness, reasoning, Calendar and RCS
  tests passed. Formatting, lint, compilation and dependency checks passed.

See [restart timings and reproduction](docs/public-model-restart.md).
The live handset path still needs Bandwidth diagnosis of the Build HTTP 403.

## Active increment — ask for an exact Calendar date during model startup

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- An authenticated direct Calendar lookup or booking can get a date question
  during model startup. The same two-clock check still runs at proposal,
  approval and dispatch. Non-Calendar requests and compound instructions stay
  with the shared model. The new path generates no action or grant.
- During one managed cold start, all three updated RCS fixtures asked for the
  exact date with the model unready. Median local callback-to-outbox time was
  155.5 ms, range 79.7–200.6 ms. All three prior-wheel fixtures during the
  same startup returned the loading acknowledgment and stayed queued.
- The full-catalog startup proof took 99.4 s. Qwen carried the original
  request into the short date follow-up and prepared an exact review in
  23.0 s. After fixture delivery and approval the Google connector verified
  one exact Calendar write. Approval replay had zero further effects.
  The supervisor exited cleanly and both loopback ports closed.
- The final pilot run passed 878 tests with two existing scheduler skips.
  The isolated package passed 165 checks and matched 145 source paths.
  Targeted typing retained the existing engine diagnostic. The isolated
  wheel build succeeded after the local build lacked the wheel command.
- The first full run exposed a loopback voice test assuming a new turn could
  never receive the protocol's matching waiting event first. The test now
  checks the optional waiting event and still checks exact turn, playback
  and revocation behavior. The corrected test passed ten packaged reruns.

See [managed evidence and replay commands](docs/calendar-intent-contract.md#date-clarification-while-the-local-model-starts).
The live handset path remains gated by the existing Bandwidth Build HTTP 403.
The next independent latency gate is general cold work that needs inference.

## Active increment — clarify Calendar dates across messaging midnight

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- Authenticated Bandwidth and RCS fixtures reproduced a message sent shortly
  before midnight proposing a Calendar window one day later than the earlier
  timestamp implied. The planner now asks for the exact date when the two
  clocks produce different days in the proposed timezone. Absolute dates and
  relative windows that agree continue through review.
- The signed RCS fixture recovered with a short date reply and kept the earlier
  request in context. Delivery proof and a fresh approval preceded one exact
  fixture Calendar write. A clock-only reply could not complete an ambiguous
  window.
- Three prior-wheel trials each wrote a shifted fixture Calendar event after
  exact approval. Updated source and wheel each reopened six snapshots and
  blocked the ambiguous operation before Calendar. Original receipts and
  exact reviewed arguments survived reopening.
- The full pilot passed 877 tests with two existing scheduler skips. The
  focused source checks passed 155 tests. The isolated package passed 161
  checks and matched 145 source paths. Targeted typing retained the existing
  engine diagnostic.
- The pinned local Qwen passed one of two signed RCS threads. Its cold
  request hit 60 seconds. The warm run asked for the date in 21.9 seconds
  and prepared the exact follow-up review in 23.6 seconds. Both threads
  made zero Calendar calls. The isolated model port closed after the run.

See [date handling and replay commands](docs/calendar-intent-contract.md#messages-that-arrive-across-midnight).
The next live step remains Bandwidth diagnosis of the existing free Build
HTTP 403, followed by one authorized handset conversation. RCS approval and
Calendar state here are fixtures. The next independent model gate is
time-to-clarification from managed cold startup with the full tool catalog.

## Active increment — save and preview pronunciations across channels

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- An authenticated owner can save, preview or reset a pronunciation from text
  or the local browser lab. A concurrent change from another channel survives
  because the command is reapplied to the current preferences in the transaction.
  Approved payloads, work status and corrections retain their exact wording.
- Three native Chrome trials from source and three from the wheel used saved
  guides on fixture conversation. Stopping inside a guide kept only the original
  text before the name. Each completed preview kept its original spelling.
- The full pilot had 873 passes and two existing scheduler skips. All eight
  browser suites and 134 isolated package checks passed. All 145 wheel paths
  matched source. Targeted typing reported the same existing engine diagnostic.

See [commands and digital playback evidence](docs/local-voice-lab.md#saved-pronunciations-in-local-playback).
Next voice gate is a listening and spoken-input rehearsal with accented names
and critical times. The baseline phone renderer lacks saved-guide playback.
Bandwidth access, native handset, carrier, Hume and crew gates remain open.

## Active increment — order native messages and approvals against delivery

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- RCS intake journals the signed send time under the existing tester
  checks. Older inputs within the freshness window cannot change newer
  work. Reopen and receipt replay preserve that decision.
- RCS approval requires both signed send time and local arrival after
  every recorded review delivery. The native iMessage contract applies
  the local-arrival check. Older queued RCS approvals without signed
  time need a new approval. Migration retained the frozen payload.
- Matched signed HTTP loopback runs exposed six premature fixture writes
  and three stale cancellations on the previous wheel. Updated source
  and wheel each required fresh approval in nine runs, with one exact
  verified fixture Gmail write per review and no SMS fallback.
- The full pilot had 870 passes and two skips. All 108 package checks
  passed and 145 wheel paths matched source.
  Targeted typing retained the existing engine diagnostic. The older
  desktop Messages suite requires POSIX APIs and could not run here.

See [native message timing evidence](docs/messaging-channels.md#approvals-follow-complete-native-delivery-proof).
The next live RCS step requires an approved RBM partner and agent, an
accepted compatible handset and authorized HTTPS ingress. A trusted Mac
for iMessage and the Bandwidth 403 diagnosis remain open.

## Active increment — fence delayed Bandwidth text and approvals

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- Bandwidth intake now uses the authenticated message creation timestamp.
  Old, undated and superseded text leaves a deduplicated receipt instead
  of changing work. STOP and terminal delivery reconciliation still apply.
- The Bandwidth worker requires a fresh approval whose provider creation
  and local arrival both follow proof of delivery for every review part.
  A queued approval from the previous package without a timestamp is
  refused. Legacy receipts and exact payloads survive migration.
- In matched HTTP loopback trials the previous wheel sent six fixture
  emails before fresh approval and cancelled three other reviews. Updated
  source and wheel each kept all nine reviews pending, then sent exactly
  one verified fixture email per newly approved review.
- The full pilot collected 870 tests, with 868 passed and two skipped.
  All 112 wheel checks passed and 145 source paths matched the wheel.
  Targeted mypy retained the existing engine diagnostic.

See [timestamp policy and replay evidence](docs/bandwidth-provider.md#delayed-text-and-approval-timing).
The next live step is Bandwidth diagnosis of the existing free Build 403
using its saved request ID, then a distinct authorized handset run.
This increment used synthetic SMS and fixture Gmail state.

## Active increment — preserve typed turns during microphone startup

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- Submitting text retires unfinished microphone setup before sending
  the typed request. Late capture grants, module completion and module
  errors cannot change that request. An explicitly restarted microphone
  uses new resources.
- The previous wheel displayed three of nine typed replies in the native
  Chrome comparison. Late permission and worklet successes cancelled six
  requests. The updated source displayed all nine replies, retained each
  pending status and sent no audio packets during the fallback.
- Three native crew priority replays stopped existing playback and synthetic
  capture under a writer lock. The last digital signal arrived at 144.0 ms
  median and 145.4 ms p95 after Enter.
- All 256 focused source tests, 104 package checks and eight browser suites
  passed. The wheel matched 144 source paths.

See [typed fallback and native replay](docs/voice-capture-faults.md#keep-a-typed-turn-when-microphone-setup-is-delayed).
The comparison used a fake microphone, controlled startup delays and a
fixture reasoner. The next voice acceptance gate is a participant rehearsal
with physical audio, a correction, a tool wait and a matching verified reply.
Live handset, carrier and Hume gates remain open.

## Active increment — stop crew media while the journal is busy

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- A private file relays the armed console stop to the browser before
  SQLite can write. The lab blocks buffered input until the matching
  journal notice arrives. Explicit resume and media activation are separate.
- Three actual Chrome trials stopped speech and a synthetic capture track
  during a 562–564 ms journal lock. The last digital render signal arrived
  at 134.8 ms median and 135.1 ms p95 after Enter. Three authenticated
  loopback stop events arrived at 19.9 ms median and 21.9 ms p95.
- The lab recovered the pending mute after the operator exited in two
  different rehearsals. The Windows relaunch test preserved the draft and
  verified the signal file's access rules. The previous wheel's database
  retained its mute through migration.
- All 256 focused source tests, 104 wheel checks and eight browser suites
  passed. The wheel matched 144 source paths. An early native attempt sent
  text before capture initialized. Three later simultaneous trials passed.

See [lock, browser and restart evidence](docs/drycrew-contact-loss.md#stop-media-while-the-journal-is-busy).
The next crew acceptance gate is a participant rehearsal with physical
audio, separate Windows sign-ins and a working independent human channel.
Live handset, phone and Hume gates remain open.

## Active increment — mute a local crew profile from a separate console

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- An operator can prearm the local crew CLI and press Enter to mute the
  profile. The browser retires playback and capture and stays muted on
  reconnect. Repeated requests keep the same mute scope. A saved private
  draft survives. The CLI creates no external work or conversation entry.
- Three armed Chrome trials measured 134 ms median and 137 ms p95 from
  Enter to the last digital render signal. Three cold launches took 1,227 ms
  median. Later render reruns failed their signal checks and are retained.
- A controlled 563 ms database write lock delayed the socket mute event
  until 659 ms after Enter. A local media stop independent of the database
  write is the next crew reliability gate.
- All 227 focused source tests, 104 wheel checks and eight browser suites
  passed. The wheel matched 143 source paths. An earlier source run had two
  timing failures. Both passed in isolation and in the repeated suite.

See [operator command and evidence](docs/drycrew-contact-loss.md#separate-operator-console).
The lab used one Windows sign-in and synthetic speech. Separate sign-ins,
physical audio, crew listening and live channel gates remain open.

## Active increment — resolve the same voice end check after decoding

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- One capture can hold one end check for up to 350 ms while Vosk reaches
  the admitted cursor. The result keeps its original request ID. Changes
  to recognized speech fence the old check, and manual Finish retires it.
- Matched native Chrome replays completed all 12 synthetic clock turns.
  Default decisions dropped from three per capture to one, two and one.
  Median first verified word end moved from 2,235 to 1,733 ms after the
  input signal end. The explicit 500 ms lane kept one decision per turn.
- All 254 voice regression tests and 112 package checks passed. Five browser
  source suites and the delayed original-ID replay passed.

See [end-check and render timing](docs/speech-pipeline-timing.md#answer-the-same-end-check-after-decode).
Both automatic lanes remain above the one-second target in the measured sample.
Real microphone, speaker, listening, handset and carrier tests remain open.

## Active increment — verify the opening words in local render audio

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- A local render scorer matches the exact opening words and checks their
  sample timing. Probe audio stays in memory and the report omits decoded text.
  The native Chrome trial captured only its own Windows render stream.
- All nine warm synthetic clock requests had exact transcripts and journaled
  replies. Offline recognition verified the opening in each captured reply.
  Median input signal end to first verified word end was 645 ms with scripted
  Finish, 1,127 ms with explicit 500 ms patience and 2,135 ms at default.
- A follow-up traced the default delay to pending recognition and settling
  checks. An earlier unprimed whole-file trial and invalid packet-position
  assumptions are preserved with the report.
- All 54 focused tests passed. The actual recognizer accepted the expected
  opening and rejected the later phrase, silence and tone controls.

See [native render and clock evidence](docs/speech-pipeline-timing.md#independently-recognized-words-in-the-local-render-stream).
The next local check targets repeated end checks without weakening recognition
settling. Physical audio, actual listening, live Hume and carrier acceptance
remain open.

## Active increment — recover reviewable speech after brief decoder stalls

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- Ordinary partials can reach the host in bounded batches without PCM.
  Interruption-watch ordering and the eight-frame input limit still apply.
  Finish queues behind accepted frames. End checks wait on genuine queued
  samples and reject positions beyond received audio.
- Four real Vosk loopback replays at 480 and 720 ms produced exact transcripts
  with analysis off and on. The prior wheel retired all four. Two 1,250 ms
  stalls still retired capture and kept text available. The no-model native
  launcher passed with the exact synthetic transcript and three previews.
- The full pilot passed 848 tests with two scheduler skips. Five browser
  source suites and a replay of the deferred end check also passed. The
  isolated wheel passed 122 checks, with 143 matching package paths. Two
  cue-timing assertions failed in the concurrent wheel run and passed in
  isolation.

See [decoder-delay evidence](docs/voice-capture-faults.md#recovering-from-decoder-delay).
Actual microphone and playback timing, human listening, live Hume and
handset/carrier acceptance remain open.

## Active increment — separate recognition and expression queue work

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- Recognition queues audio first. The expression producer has no preference
  read. Its worker makes a fresh session and settings check before audio dispatch.
  Closed analysis workers keep their retirement reason and report queue timing.
- Eight 13.8-second synthetic replays returned exact transcripts on updated
  source. Three quiet analysis runs sent 135–137 of 138 frames. Added preference
  delays saturated analysis while recognition decoded all 138 frames and kept
  maximum queue wait at about 55 ms in both instrumented contended trials.
- Two additional contended replays preserved the backpressure reason after
  cleanup and produced exact transcripts. Three account-epoch rotations
  stopped analysis and prevented late audio from dispatching.
- The full pilot passed 844 tests with two scheduler skips. The wheel passed
  122 checks, with 143 matching package paths.
- The native no-model launcher probe still hit recognition backlog with both
  revisions. Both runs exited cleanly.

See [recognition and expression evidence](docs/voice-analysis-lab.md#separate-recognition-and-expression-queue-timing).
Stress from a slow native decode, live Hume access and consent, human listening,
physical call and handset acceptance remain open.

## Active increment — stabilize local expression pacing

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- The sidecar includes transport time in each media deadline. It absorbs small
  wakeup delays and resets its schedule after longer stalls. An expected
  permit revocation during shutdown no longer creates a failure receipt.
- Matched synthetic Vosk replays completed five of five transcripts on current
  source and three of five on the previous wheel. Long overlap still retired
  analysis early. The native no-model launcher and updated CLI probe verified
  a complete synthetic transcript and three exact profile previews.
- Two prior failures reproduced and passed after the fix. Full pilot 842 passed
  with two scheduler skips. The 61 focused and 108 packaged checks passed;
  143 wheel paths matched the source.

See [timing evidence](docs/voice-analysis-lab.md#pacing-under-transport-delay).
The next local gate is isolated long-capture and contention timing. Live Hume
access, consent, retention/deletion and $0 eligibility remain open, as do human
listening, physical call and handset acceptance.

## Active increment — keep voice cadence neutral for ambiguous audio

All batches and the full goal remain open. The owner runtime stayed disabled.
Spending and live provider requests were zero.

- High scripted recording-quality scores for overlapping voices, crowd noise,
  background noise or unintelligibility keep cadence at the user's settings.
  The parser drops measurements wider than ten seconds. Audio and cues that
  race analysis retirement cannot enter the pending frame queue or publish
  for playback after retirement.
- Four regression checks captured failures on the prior code. Full pilot 840
  passed with two scheduler skips. The 59 focused checks and 100 packaged checks
  passed. All 143 package paths matched the source.
- A paced synthetic clip yielded the same real Vosk transcript with analysis
  off, hesitation and overlap. The overlap condition kept neutral cadence.
  A stale frame ended that analysis early without queued audio or external work.

See [local expression evidence](docs/voice-analysis-lab.md#evidence-and-limitations).
Live Hume still requires product access, verified $0 eligibility, consent and
retention/deletion details. Physical call and handset acceptance remain open.

## Active increment — edit private drafts in the Company browser

All batches and the full goal remain open. Owner runtime stayed
disabled. Spending and live provider requests were zero.

- Active Company sessions can save, reopen and correct local
  drafts in the browser without putting the payload into chat
  history. The editor is bound to the session and Company context.
  The exact review path still owns approvals and dispatch.
- Three native Chrome runs, including one mobile viewport,
  verified literal fields, in-place updates and private display
  cleanup. A loopback fixture blocked stale context changes.
  A review freezes the draft and a stale version cannot overwrite it.
- Full pilot 835 passed with two scheduler skips. Eight browser
  source suites and 105 packaged checks passed.

See [private browser draft evidence](docs/company-offline-analogs.md#private-browser-draft-editor).
The next crew check uses separate Windows sign-ins, participant
audio and the independent human channel. Live phone delivery
still needs provider access.

## Active increment — private local Windows crew profiles

All batches and the full goal remain open. Owner runtime stayed
disabled. Spending and live provider requests were zero.

- The voice launcher can open an actual local profile under the
  crew member's Windows sign-in without a phone, provider account
  or paid model. Its database and one-use links live under that
  Windows user's local application data.
- Three switch/reopen sequences across nine actual launcher
  processes verified 36 protected filesystem paths. An inherited
  directory ACL was refused. Drafts, private facts and priority
  mute persisted across restart. Simulated reconnect created no
  send task or grant.
- Full pilot 833 passed with two scheduler skips. The package
  matched 143 paths and passed 141 checks. The old fixture
  launcher still starts and exits.

See [crew profile evidence](docs/company-offline-analogs.md#private-windows-crew-profiles).
The next crew check requires distinct Windows sign-ins, participant
audio and use of the independent human channel. The current ACL
proof used one Windows sign-in. Physical power loss, live handset
and carrier acceptance remain open.

## Active increment — keep Company usable through model loss

All batches and the full goal remain open. Owner runtime stayed
disabled. Spending and live provider requests were zero.

- The local launcher can start with `-NoModel`. Company still has
  status, routines, games, local drafts and priority mute. A model
  outage gives the same fallback on a current Company turn.
  Interrupted or stale turns cannot publish that response.
- Three loopback model-fixture runs each received an HTTP 503 and
  a dropped socket. Each recovered on a new user turn and kept its
  saved home draft local. The no-model PowerShell launch reached
  ready in 1.297 seconds with zero inference or outbound work.
- Full pilot 831 passed with two scheduler skips. The wheel
  matched 143 paths and passed 171 checks.

See [local fallback evidence](docs/company-offline-analogs.md#local-fallback-during-model-loss).
The next offline rehearsal needs separate crew authentication,
participant device audio and the independent human channel.
Physical network/power and live handset/call acceptance remain open.

## Active increment — retire private voice links after one session

All batches and the full goal remain open. The owner runtime stayed
disabled. Spending and live provider requests were zero.

- An admission consumes its private link under the connection lock.
  After disconnect and complete worker cleanup, the CLI removes its
  launch file and closes the listener. A fresh local launch is required
  when switching accounts or reconnecting.
- Three crew sequences across nine local CLI processes refused a
  previous account's link, scoped private facts and a home-draft
  lookup to the selected account, and kept priority mute across a
  fresh reconnect. Restoring the analog link queued no external work.
  The model endpoint was a local fixture.
- Full pilot 828 passed with two scheduler skips. The built wheel
  passed 111 checks. The rehearsal used operator-selected accounts
  under the same local OS and database. Separate crew credentials,
  disk isolation, and participant audio remain open.

See [private crew session evidence](docs/drycrew-contact-loss.md#single-use-private-launch-links).
The next crew acceptance step is a shared-device test with agreed
participants, separately authenticated accounts and the independent
human channel. Live handset and carrier call gates remain open.

## Active increment — keep Build trial replies to one segment per part

All batches and the full goal remain open. Owner runtime stayed
disabled. Spending and live provider requests were zero.

- The Bandwidth splitter budgets the provider prefix and GSM-7
  extension characters. Reversible escaping keeps exact review text
  intact. An incompatible saved part fails before reserving quota
  or dispatching.
- A delivered review part requires a matching one-segment callback.
  Three loopback fixtures verified seven bounded parts per review.
  Early approval and invalid receipts caused no Gmail writes.
  Fresh approval after valid receipts wrote one exact message to
  the fixture mailbox after reopening the database.
- Full pilot 828 passed with two scheduler skips. The wheel passed
  187 checks with 143 matching package paths.

See [trial segment evidence](docs/bandwidth-provider.md#trial-segment-sizing-and-exact-reviews).
The 403 still needs provider diagnosis against the existing free
Build credential and correlation ID. The original uncertain SMS,
approved RCS tester access, trusted Mac and physical call stay open.

## Active increment — handle delayed RCS callbacks and receipts

All batches and the full goal remain open. The owner runtime stayed
disabled. Spending and live provider requests were zero.

- Ordinary owner text requires a fresh signed provider timestamp.
  Messages older than five minutes are acknowledged without work.
  Signed Stop and unsubscribe still take effect during a delay or
  tester cache gap. New replies request a five-minute delivery window.
- Three prior-wheel mailbox fixtures each sent on a stale approval.
  The updated exact review rejected the stale approval and sent one
  matching email after a fresh approval. Three loopback CLI runs
  had one new submission each after duplicate fresh callbacks.
- A signed delivery receipt confirms arrival when it follows provider
  revocation. Both callback orders converged on delivered while
  preserving any earlier revocation timestamp. Full pilot 825 passed
  with two scheduler skips. The wheel passed 161 checks.

See [RCS reconnect evidence](docs/messaging-channels.md#rcs-reconnect-and-receipt-ordering).
The next live check is a read-only verification of an approved agent
and owner tester before enabling a scoped callback and attempting
handset delivery. Bandwidth outbound 403, trusted Mac and the physical
call remain open.

## Active increment — run the configured RCS tester path

The full goal and all batches remain open. The owner runtime stayed
disabled. Spending and live provider requests were zero.

- The worker refreshes accepted tester and explicit unlaunched-agent
  evidence. It rechecks both before dispatch. Stale or negative evidence
  retires the cached grant. The callback process uses the protected
  webhook token and reads the same SQLite state.
- Three actual loopback CLI runs verified the challenge, retried after
  503 before the tester was primed, and submitted one message each after
  duplicate inbound callbacks. Exact signed receipts reconciled once.
- The worker journals provider status and sanitized correlation IDs.
  The fixture OAuth transport used separate scopes and issued no replay
  on HTTP 401. An observed 403 held through recovery. Full pilot 824
  passed with two scheduler skips. The built wheel passed 111 checks.

See [configured RCS evidence](docs/messaging-channels.md#configured-rcs-worker-and-callback-ingress).
The next live test needs approved partner and unlaunched agent access,
accepted handset status and scoped HTTPS ingress. Bandwidth outbound
403, trusted Mac transport and the physical call remain open.

## Active increment — bind the Google RCS tester route

The full goal and all batches remain open. The owner service is
disabled. Spending and live provider traffic were zero.

- The shared pilot can use a Google RCS adapter for a bound agent and
  accepted owner tester. Signed callbacks and the current tester grant
  fence intake and dispatch. A durable native UUID links a submission
  and receipt to its exact route even across a restart.
- Signed fixture delivery unlocks the exact Gmail review. After the
  owner approves, the fixture mailbox receives one reviewed message.
  Local voice continues the conversation and hands off over the same
  RCS binding. Six actual loopback HTTP cases check serialized requests.
- Timeout and early callbacks reconcile without another send. The
  route honors signed unsubscribe, and erasure clears native receipt
  correlation after reconciliation. Full pilot 815 passed with two
  scheduler skips. The wheel passed 130 checks.

See [Google RCS tester evidence](docs/messaging-channels.md#google-rcs-tester-route).
Next verify existing partner and compatible tester access before a
live uncharged RCS test. Bandwidth outbound HTTP 403, trusted Mac
transport and the physical call remain open.

## Active increment — keep listening after a text-only reply

All batches and the full goal remain open. The owner service is
disabled and spending and live provider requests were zero.

- The browser declares whether the current reply is shown as text or
  scheduled for speech. A text-only reply stays out of the echo match
  and cannot receive later heard credit. A stale generation, wrong
  request or repeated choice cannot weaken protection for spoken replies.
- Identical synthetic words reached transcript review in three out of
  three updated text-only Chrome runs. The two baseline runs both
  suppressed them. All three updated speech-mode runs ignored the
  same injected echo. No synthetic transcript became a user turn or task.
- Restricted Vosk decoding found more pause words earlier but also
  triggered on backchannels, echo and “weight.” The unrestricted
  prefix test moved the source position to a median 600 ms and added
  substantial decode time. All candidates stayed outside playback.
- Full pilot 806 passed with two scheduler skips. Seven browser
  source suites and 119 packaged checks passed.

See [browser presentation evidence](docs/recognition-interruption.md#text-only-replies-and-echo)
and [shorter control windows](docs/streaming-recognizer-comparison.md#shorter-vosk-control-windows).
Next evaluate overlapping audio with isolated audible output and
held-out voices. Physical call, Bandwidth outbound 403, trusted Mac
and RCS remain open.

## Active increment — save the played prefix when voice stops

The full goal and all batches remain open. The owner service stayed
disabled. Spending and live provider traffic were zero.

- The browser stops local playback first, then sends its latest prefix
  before cancelling the request. The corrected path saved the exact
  prefix in three Chrome trials after a blocked write. Both baseline
  trials lost the prefix. A busy request-cancellation response now
  reports persistence failure.
- In four spoken replays, the browser called cancel at a median 863 ms
  from fixture start.
  Muted Chrome reported a terminal engine event within 0.8 ms of
  cancellation in all four. Six negative trials caused no stop.
  Two utterances after playback entered the next capture without
  rewriting the previous turn's interruption metrics.
- Cutting Vosk feed size to 20 ms saved 40 ms at the median source
  position in offline replay. The current 100 ms browser PCM path
  stays in place. Windows blocked the process-only audio recorder
  before capture, leaving speaker output and intelligibility unmeasured.
- Full pilot 804 passed with two scheduler skips. Seven browser source
  suites and 113 packaged checks passed.

See [browser interruption evidence](docs/speech-pipeline-timing.md#recognized-interruptions-in-chrome).
Next evaluate recognition with a shorter acoustic window and measure
audible output using an allowed isolated capture route. Physical
call, Bandwidth outbound 403, trusted Mac and RCS remain open.

## Active increment — open a focused Calendar question without inference

All batches remain open. The owner service is disabled. Spending and
live provider requests were zero. The original uncertain SMS is preserved.

- An explicit primary-calendar check with a clear corrected date and
  incomplete time window opens a focused question before inference.
  Five synthetic phone-audio replays opened it with the model absent.
  Three complete answers each verified the exact fixture read and
  matching text after approval. Two unclear answers queued nothing.
- The question reached text in a median 85 ms across five replays. In
  three muted Chrome runs, the first named word event arrived in a
  median 417 ms for the question and 399 ms for the review. Acoustic
  output and listener experience still need measurement.
- Full pilot 803 passed with two scheduler skips. The wheel passed
  228 checks, including six extra signed continuation repetitions.

See [focused Calendar question evidence](docs/signed-call-correction.md#open-the-focused-calendar-question-from-the-owner-turn).
Next measure acoustic output and intentional interruption. Physical
call, Bandwidth outbound 403, trusted Mac and RCS remain open.

## Active increment — review a spoken Calendar answer without a second inference

Full goal active and all batches open. Owner service disabled, $0, zero
real provider calls and original uncertain SMS preserved.

- An explicit clock answer to the saved primary-calendar question goes
  directly to the existing exact review. Text and voice recheck the
  bound source and require approval even under a standing grant.
- Two matched jittered speech pairs took 116–153 ms to review text on
  the direct path and 25.441–25.691 s on the model path. Each verified
  one fixture read and matching text after approval.
- A broader first model question left one shorthand trial unbound.
  The same spoken clip verified its Friday review in 96 ms when replayed
  after the recorded valid opening. A damaged range and a partial
  answer caused no job in either native or recorded-opening runs.
- Full pilot 802 passed with two scheduler skips and 227 packaged
  checks passed, including six extra signed continuation repeats.

See [spoken clock answer evidence](docs/signed-call-correction.md#spoken-clock-answers-without-a-second-inference).
Next verify a more reliable initial clarification and measure device
playback. Physical call, Bandwidth outbound 403, trusted Mac and RCS
remain open.

## Active increment — continue a Calendar check after a clock question

Full goal active and all batches open. Owner service disabled, $0, zero
real provider calls and original uncertain SMS preserved.

- A clock-only answer can continue the current primary-calendar check
  after the host's saved question. The compiler freezes the corrected
  day and binds both owner turns to a fresh exact review. Incomplete
  playback and repeated answers cannot start a second proposal.
- On `c0f44b1`, three time-only answers produced wrong-day reviews.
  All three updated local-model trials verified the exact Friday
  window after fixture approval. The full-date control passed as well.
  Final-source replay matched all four captured reviews and dispatch
  proofs after the source gates were tightened.
- Signed Gather and authenticated text fixtures check the exact review.
  A standing Calendar grant still requires fresh approval. No real
  Calendar read or handset reply was attempted.
- Full pilot 800 passed with two scheduler skips and all 225 packaged
  checks passed, including six extra signed continuation repeats.

See [Calendar clock answer evidence](docs/signed-call-correction.md#answering-a-calendar-clock-question).
Next exercise spoken answers and measure a faster path once timing and
operation are fixed by the saved question. Physical call, Bandwidth
outbound 403, trusted Mac and RCS remain open.

## Active increment — share the corrected Calendar window with the model

Full goal active and all batches open. Owner service disabled, $0, zero
real provider calls and original uncertain SMS preserved.

- Text and voice provide timing from the current stored owner turn
  before the normal model call. The executor still computes the
  proposal and checks the exact approval at dispatch. Quoted data, old
  turns and disconnected Calendar accounts supply no planning reference.
- In six paired local-model trials, exact raw timing improved from
  zero of four clear trials to three of four. Both variants yielded
  four correct and verified fixture reads. All had zero preapproval
  Calendar calls and no duplicate effects after replayed approval.
- Both damaged-audio trials with the reference got focused questions
  through the compiler and queued nothing. Model guesses persisted.
  Median inference moved from 17.344 s to 18.563 s, six samples each.
- Full pilot 796 passed with two scheduler skips. All 221 packaged
  checks passed, including six extra signed correction repeats.

See [paired timing-reference evidence](docs/signed-call-correction.md#calendar-correction-evidence-before-planning).
Next verify a follow-up after the assistant asks for a corrected clock
window. The physical call and handset replies need compatible voice ingress
and outbound transport. Bandwidth 403, trusted Mac and RCS remain open.

## Active increment — spoken Calendar correction with a shared AM or PM

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- The compiler now resolves “two to two thirty PM” when the same-hour
  range is explicit. Requests with incomplete or damaged clock ranges
  still receive clarification. The reviewed payload remains bound to
  the authenticated source and normal exact approval.
- Real Vosk and managed local Qwen passed the exact review, one fixture
  Calendar read and matching text on a warm jittered audio replay.
  Four exact reviews across two audio and two typed trials led to four
  verified reads with no preapproval or duplicate effects.
- Two of five audio trials and three of three typed trials passed the
  strict grader in the updated replay with a smaller startup catalog.
  First full-catalog inference timed out in both smaller-catalog runs.
  A damaged clock phrase got a focused clarification, and “at for”
  got a broader question. Neither queued an action.
- An isolated matched-catalog startup took 112.812 s. Its first shared-PM
  audio reached exact review in 19.910 s and verified one fixture read.
  The model asked an unnecessary question on an identical later transcript.
- Full pilot 793 passed with two scheduler skips, and all 172 packaged
  checks passed.

See [held-out replay evidence](docs/signed-call-correction.md#held-out-speech-and-shared-am-or-pm).
Next evaluate model proposal consistency and time read-back on damaged
audio. A physical call and actual phone
delivery still require authorized voice ingress and working outbound
transport. Bandwidth 403, trusted Mac and RCS remain open.

## Active increment — correct the date within one Calendar request

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- The shared Calendar compiler uses the final explicit date and clock
  window in a clear single-turn correction before exact review. A partial
  time change gets a focused clarification. The raw model proposal and
  the reviewed payload have separate records.
- The signed call fixture now offers Thursday at 2:00 PM despite a
  Wednesday model proposal. A subsequent Friday correction retires the
  old approval. A new signed approval leads to one verified fixture
  Calendar effect and a matching fixture text with delivery evidence.
- Two regressions reproduce on `1ea72d0`. New version 3 proof validates
  the corrected window at dispatch. Existing version 2 proof retains
  the previously reviewed payload.
- Full pilot 792 passed with two scheduler skips. All 171 wheel checks
  passed, including six extra repeats of the signed call and text scenario.

See [single-turn correction evidence](docs/signed-call-correction.md#correction-within-one-finalized-turn).
Next test held-out local recognition and model interpretation against the
same reviewed timestamps. The physical call still needs a compatible
voice-capable number, authorized HTTPS voice ingress and observation on
the approved handset. Bandwidth outbound 403, trusted Mac and RCS remain open.

## Active increment — refresh saved status at local playback

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- The browser holds a one-use playback offer with no prepared status
  wording. A current request refreshes the exact saved task before
  display or speech. An early acknowledgment, duplicate, stale generation
  or revoked session cannot release an older status.
- Muted Chrome started local synthesis for three refreshed Calendar
  results and saved exactly the acknowledged prefixes. A pending Stop
  produced zero speech and acknowledgments. The server refresh median
  was 4.775 ms over the three starts.
- The optional analysis preference fixture waits for previous cleanup
  between captures. The browser and runtime continue to bound cue
  freshness independently.
- Full pilot 787 passed with two scheduler skips. All 147 packaged
  checks and eight browser suites passed.

See [status playback evidence](docs/current-work-status.md#refresh-before-local-playback).
The physical call, acoustic timing, Bandwidth outbound 403, trusted
Mac transport and RCS remain open.

## Active increment — refresh delayed status texts at dispatch

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- A status text reads the exact previously selected task again before
  dispatch. It keeps its original deadline and transport. A change
  before the first submit retires the old batch and queues a fresh one.
- Once a multipart send has begun, a stale suffix is retired and the
  issued prefix keeps its delivery record. A missing native binding
  prevents fallback. A late Google disconnect blocked the queued text.
- Signed Twilio, Bandwidth and bound iMessage fixtures reproduced
  stale behavior at `64c4fe5` and verified current dispatch.
- Final pilot 786 passed with two scheduler skips. All 152 packaged
  checks passed. An intermittent optional voice-analysis fixture depends
  on previous sidecar cleanup, with the fallback reproduced under an
  injected delay on the unchanged baseline.

See [text dispatch evidence](docs/current-work-status.md#refresh-before-text-dispatch).
The local playback gate is recorded above. Bandwidth outbound 403,
trusted Mac, RCS and the physical call remain open.

## Active increment — refresh saved status at signed phone result

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- The signed phone result re-reads the host-selected task before building
  speech. It rechecks call and context afterward. It uses the existing
  journal receipt with no additional inference or provider request.
- The baseline repeated progress after verification or lease expiry and
  replayed a removed receipt. Signed tests now read Friday after
  verification, report uncertainty after lease or receipt loss and withhold
  stale content when the prepared record disappears or Google is revoked.
- Full pilot 782 passed with two scheduler skips. All 137 packaged checks
  passed, including 15 callback repeats. Local status reply median rose
  from 10.056 to 13.946 ms across 32 samples in each condition.

See the [phone status evidence](docs/signed-call-correction.md#status-refreshed-at-phone-result).
The text dispatch refresh is recorded above. The physical call and
handset still need approved voice transport. Delayed local audio, Bandwidth
outbound 403, trusted Mac transport, and RCS remain open.

## Active increment — signed Calendar correction and verified text follow-up

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- A signed call and SMS fixture approved a Thursday Calendar proposal,
  corrected it before dispatch, and approved the exact Friday replacement.
  The old approval and both new and legacy queued acknowledgment wording
  were fenced. Only Friday's exact payload reached the fixture Calendar.
- During post-write verification, the caller heard current progress and
  could continue talking. A lost lease reports uncertainty. The signed
  follow-up SMS matched the verified Friday event. Replays caused no
  second Calendar effect.
- Both defects reproduced on `815cdbe`. Full pilot 781 passed with two
  scheduler skips. The focused 191 tests and 197 wheel checks passed,
  including six additional combined scenarios.

See [signed call and Calendar evidence](docs/signed-call-correction.md).
The signed result refresh is recorded above. A physical call with a
mid-sentence correction remains open. Compatible live voice ingress, Bandwidth
outbound 403, trusted Mac transport and RCS remain open.

## Active increment — end phone listening at an accepted text handoff

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- A signed phone call claims one terminal acknowledgment and returns
  `Say` followed by `Hangup` when the text can continue. Duplicate result
  and Gather callbacks cannot reopen the call. A delayed context check
  cannot overwrite the terminal turn. A missing, expired or restricted
  text route lets the owner keep talking.
- The signed combined fixture uses a PIN, holds an ordinary voice turn,
  then races results for the handoff. One fixture SMS reaches the exact
  owner pair, a separately signed callback verifies fixture delivery and
  the follow-up signed text uses the previous voice context.
- Full pilot 779 passed with two existing scheduler skips. All 106 packaged
  checks passed, including 16 concurrency repeats. The protected config and
  original SMS journal match the prior checkpoint.

See the [phone transition record](docs/voice-text-handoff.md#phone-transition).
Next combine spoken correction, tool wait, approved action and matching
follow-up in one fixture and an authorized physical call when available.
Bandwidth outbound 403, the trusted Mac route, RCS and live voice remain open.

## Active increment — authenticated voice-to-text handoff

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- “Text me instead” queues one neutral note through the active iMessage
  binding or configured SMS route. Delivery stays separate from submission.
  The next signed text sees relevant voice context and acknowledged playback.
  A private company turn stays private and unrelated work retains its state.
- The queue expires after two minutes and rechecks route and policy at
  dispatch. Replay queues one note. Wrong signatures, quiet hours, expiry,
  a scope change and a revoked native grant produced no new external effect.
- Full pilot 775 passed with two existing scheduler skips. All 54 packaged
  integration checks passed. Ruff, formatting, build and dependency checks
  passed. The targeted typing diagnostic matches the baseline.

See [voice-to-text handoff](docs/voice-text-handoff.md) for commands and
evidence. The phone transition is recorded above. The Bandwidth outbound
403, trusted Mac transport and RCS gates remain open.

## Active increment — match the managed startup and turn catalogs

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- The startup probe warms the configured public reference. A local-only
  configuration warms the local tools. Managed Google configurations keep
  the prepared reference across disconnection, while the response schema
  and executor stay restricted to the account's active scope.
- The isolated supervised stack reached readiness in 86.015 s. The first
  signed named-contact text made one exact verified Gmail fixture submission
  after 14.39 s of model time. Paired disconnected text replies took
  20.01 s with the stable reference and 24.59 s with the previous layout.
  Both excluded Google actions. All owned processes stopped and ports closed.
- Full pilot 771 passed with two existing scheduler skips. All 66 packaged
  readiness and reasoning checks passed. The three configuration typing
  diagnostics match the baseline.

See [managed startup evidence](docs/catalog-stability.md#managed-startup-and-provider-disconnect)
for scope, timings and commands. Next reproduce this path through actual
handset and voice capture where the required access clears, and keep working
on cold startup. The real outbound SMS 403 remains unresolved.

## Active increment — owner-confirmed contact aliases

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- The local owner can confirm, inspect, replace, expire or remove a
  per-account contact. Direct named requests on text and voice receive
  only the matching entry from that registry. The separate grant or exact
  approval still authorizes the work.
- The action records the contact revision. Model recipient mismatches
  and changes during inference block the proposal. Updates, removal and
  expiry block pending delivery under the old revision, including after
  restart or approval. Google disconnect leaves local contacts available
  and cancels pending provider work.
- Full pilot 770 passed with two existing scheduler skips. All 51 packaged
  draft, Messages and lead checks passed. Actual local voice generated the
  exact reviewed proposal. An instrumented signed-text attempt hit the
  existing 60-second inference deadline before producing any proposal.
  A warm retry on a separate fixture produced one exact verified Gmail
  fixture submission. Cold model performance remains open.

See [owner-confirmed contacts](docs/mail-recipient-review.md#owner-confirmed-contacts)
for commands, runtime evidence and remaining gates. Real handset delivery,
native routing, physical calls, human listening and crew acceptance remain
open. The Bandwidth outbound 403 still gates the handset.

## Active increment — recipient evidence for standing mail grants

Full goal active and all batches open. Owner service disabled, $0, zero
real provider writes and original uncertain SMS preserved.

- A conversational send can use a standing Gmail grant when the saved
  current owner turn names the proposed exact recipient in a supported
  direct-send form. Missing or conflicting evidence requires exact review.
  Conversational replies require exact review of their source and payload.
- The dispatch check also catches legacy queued model work and a removed
  source turn. The real Google connector against fixture HTTP state verifies
  the exact outgoing recipient, subject and body after authorization. The
  signed request and approval replay tests observe one fixture mail each.
  Existing lead workflow checks pass.
- Full pilot 763 passed with two scheduler skips. All 98 focused checks
  and 16 packaged checks passed. Lint, targeted typing and build passed.

See [mail recipient review](docs/mail-recipient-review.md) for commands,
baseline behavior and contract limits. Next bind name resolution to current,
verifiable contact records. The live handset, trusted Mac route, RCS, call,
Hume, listening and crew gates remain open.

## Active increment — clarify without invented contact matches

Full goal active and all batches open. Owner service disabled, $0, zero
provider writes and original uncertain SMS preserved.

- The shared text and voice reply boundary now catches recognizable
  unsupported contact-result claims in actionless work replies. It keeps an
  isolated model question verbatim and leaves permissions and execution
  untouched. Across 18 archived presentations, eight such claims were removed.
- The separate core-prompt trial completed 20 neural turns, three host farewells
  and one warmup. All contract checks passed, including exact drafts. Text review
  still found an invented contact count and agreeable openings on a faulty
  premise. Keep core v19. The owned process exited and closed the test port.
- The full pilot passed 757 tests with two scheduler skips. All 33 reply
  evidence tests passed from the wheel. Ruff and targeted typing passed.

See [grounding follow-up](docs/wording-evaluation.md#grounding-follow-up).
Next bind recipient claims to verifiable evidence and test premises with
additional phrasings. Bandwidth outbound 403, native handset, voice, Hume,
listening and crew acceptance remain open.

## Active increment — channel wording and quiet endings

Full goal active and all batches open. Owner service disabled, $0, zero
provider writes and original uncertain SMS preserved.

- `style here` can set or clear a wording override independently for text
  or voice. Farewells stop without a follow-up or inference. Spoken proposal
  notices honor the profile and leave the exact action and approval intact.
- Actual Qwen3-4B A/B covered 36 held-out turns across the three profiles.
  Both arms passed structural checks, while direct text review exposed
  unsupported agreement, invented contact counts and invitations after a
  closing. The candidate stays experimental. The final host handled all
  three farewells with inference disabled.
- Full pilot 755 passed with two existing scheduler skips. All 21 packaged
  preference and quick-reply tests passed. The isolated inference process
  exited cleanly and its local test port closed.

See [wording evaluation](docs/wording-evaluation.md) for commands, timings
and evidence scope. Next test explicit grounding for missing contacts and
mistaken premises against the same threads. The live Bandwidth 403, trusted
Mac transport, RCS, call, listening and crew gates remain open.

## Active increment — iMessage binding for the shared pilot

Full goal active and all batches open. Owner service disabled, $0, zero real
provider writes and original uncertain SMS preserved.

- An explicitly configured local iMessage binding uses the existing verifier,
  shared text worker, context, approvals and verified receipt rendering. Native
  reply dispatch is durable, checks the route grant again, and refuses a route
  that can fall back. The native route requires matched delivery before approval.
- Eight native fixture cases pass from the built wheel. They demonstrate
  authenticated local voice continuity, exact Calendar read, one authorized
  Gmail write, correction with fresh review, honest uncertainty, and safe
  replay or binding loss. Fixture sends never reach the SMS adapter.
- The full pilot suite passed 752 tests with two existing scheduler skips.
  Ruff, compilation, dependencies and wheel checks passed. Targeted mypy
  passes for the transport, Store, presence and revisions.
  The existing engine type diagnostic remains. The historical Mac worker
  suite hits POSIX ownership setup on Windows. Its sources stayed intact.

See [shared pilot messaging](docs/messaging-channels.md#shared-pilot-wiring).
The next native gate is an approved Mac transport with authenticated native
delivery on an actual handset. Bandwidth outbound HTTP 403 still gates the
separate live SMS path. RCS, phone voice, Hume, listening, crew and production
scale remain open.

## Active increment — preserve terminal SMS evidence

Full goal active and all batches open. Owner service disabled, $0, zero real
provider writes and original uncertain SMS preserved.

- The baseline accepted a delivery callback for a rejected exact-review SMS,
  including after an interrupted worker and database reopen. It also accepted
  both sides of a concurrent conflict. The callback now applies the task and
  saved HTTP evidence checks in the same transaction as the receipt update.
- Fixture rejection stays failed after the normal worker finishes, or retains
  its recorded 403 and refuses delivery if the worker stopped first. The
  exact review remains proposed and its unsent suffix stays blocked. An early
  authenticated terminal callback and an ambiguous fixture HTTP 500 can still
  reconcile. A duplicate leaves the original terminal receipt intact.
- The full pilot suite passed 744 tests with two existing scheduler skips.
  All 84 focused tests and seven packaged integration tests passed. Ruff,
  targeted typing, compilation, dependencies and the wheel build passed.

See the [Bandwidth callback record](docs/bandwidth-provider.md#conflicting-terminal-callbacks)
for reproduction and evidence. Automatic command policy rejected an attempted
protected-credential metadata check before execution. The live blocker is still
the provider's outbound HTTP 403. The next provider step is diagnosis from the
original request ID on the existing free account, then a distinct handset
probe if authorized. The original uncertain send remains in its own journal.

## Active increment — review shared dry-crew speech before submission

Full goal active and all batches open. Owner service disabled, $0, zero real
provider writes and original uncertain SMS preserved.

- The active dry-crew profile enforces manual transcript review at the host
  and disables auto submission in the browser. The host also rejects capture
  during saved priority mute while typed status and resume remain available.
- All six real Vosk 8 kHz μ-law fixture captures wait for explicit review,
  even with client auto enabled. Standalone room speech says `company offline`,
  and two levels of overlap cause repeatable mistranscriptions. No raw capture
  creates a turn, changes the link or invalidates the approved draft. An
  explicit typed offline command retires it with zero fixture sends.
- All 126 focused tests and eight browser suites passed. Ruff, mypy,
  compilation, dependencies and package checks passed.

See the [dry-crew speech review record](docs/drycrew-speech-review.md) for
the raw results and commands. Next exercise real shared-room device audio
with approved participants and verify the independent human channel. Live
handset/call, Hume and human listening, power loss and crew deployment remain
open. Bandwidth outbound HTTP 403 continues to gate handset acceptance.

## Active increment — dry-crew private reconnect and priority mute

Full goal active, all batches open. Owner task disabled, $0, zero provider
writes and the original uncertain SMS journal preserved.

- The browser clears private conversation, draft input, partial transcript and
  session timing when the connection ends. Late events cannot repopulate the
  retired page. Authenticated reconnect honors saved company priority mute.
  Resume enables explicit media controls while leaving speech off.
- Three isolated Chrome/Vosk runs pass all 42 behavior checks. The noisy
  narrowband request is misheard in all three and remains at manual transcript
  review. Typed human-contact guidance stays independent. Priority mute's last
  digital render packet is at 42.1 ms median and 45.9 ms p95, n3. Actual socket
  close clears the pane, and the simulated three-day outage fences the home
  approval. Reconnect sends nothing. Fresh exact review stays unapproved.
- All 118 focused tests and eight browser suites passed. The package builds.

See the [dry-crew contact-loss record](docs/drycrew-contact-loss.md). Next
exercise shared speech with approved device audio and verify the independent
human channel. Live handset/call, Hume and human listening, physical power loss
and crew deployment remain open. Bandwidth outbound HTTP 403 gates the handset.

## Active increment — retire home approvals on link loss

The baseline `3f8e66c` sent one fixture mailbox message after the workspace
had committed simulated link loss. Full goal active, all batches open. The
owner service remains disabled, spending and real provider writes zero and
the original uncertain SMS journal intact.

- The offline intake transaction retires unissued home reviews and their
  approvals. A claimed stale lease cannot dispatch. Reconnection retires
  legacy pending reviews, preserves the local draft and creates no new work.
  Explicit re-review retains exact payload, creates a distinct ID and requires
  fresh approval. Repeat review resolves to that same new task.
- A child process commits link loss and exits before its reply worker runs.
  After a simulated three days and SQLite reopen, the test observes zero
  attempts until fresh review and approval, then exactly one fixture send.
  The issuing test preserves one fixture acceptance and its uncertain operation
  after voice intake, lease expiry and reconnect. Legacy expiry remains visible.
- Full pilot suite ran 741 cases, 739 passed with two existing scheduler skips.
  All three new cases pass against the packaged wheel, and both edited module
  bytes match. Ruff, targeted mypy, compilation and dependency checks pass.

See the [messages-home recovery record](docs/home-link-recovery.md). Next
exercise the queue in a noisy dry-crew analog with contact loss and priority
mute. Actual crew privacy, physical audio and power loss, Hume evaluation,
native messaging, live handset/call and production scale remain open. Bandwidth
outbound HTTP 403 still gates the handset path.

## Active increment — reversible volume and echo comparison

The 20 local browser runs on `28a8634` compare a one-shot, automatically restored
volume change against buffered playback with full gain. Full goal active and all
batches open. Owner task disabled, provider writes zero, $0, original SMS intact.

- Genuine input scheduled attenuation at 127.0 ms median and 139.0 ms p95 across
  four observations. The audio graph observed 55% gain and then full restoration
  on all eight volume changes. Four changes were unwanted responses to
  backchannel or echo. No unwanted full stop, duplicate work, late output start
  or late marker occurred. All eight genuine stops saved their reported prefix.
- The tracked synthetic overlap probe scores when a cue happens, including
  cues before genuine speech. Fitting a delayed output reference improved the
  result from 3/11 to 5/11. It removed clean direct echo but failed reflected,
  clipped and late echo, mixed backchannel, and a correction over reflections.
- All 96 focused checks passed. The gain prototype stays in the lab, and normal
  interruption still uses the existing Vosk gate. Digital render and graph
  measurements leave listening and physical stop timing open.

See the [reversible attenuation record](docs/reversible-voice-attenuation.md)
for timings and commands. Next test echo alignment with approved device audio
and compare listener response to reversible gain before using it with the owner.
The 300 ms spoken Stop target, Bandwidth outbound, native messaging, the live
call, Hume evaluation, offline crew and production-scale acceptance remain open.

## Active increment — local streaming recognition comparison

The tracked synthetic benchmark replays Vosk and two quantized Zipformer
transducers through the same interruption gate. The owner service stays
disabled, with zero provider writes, $0 spending and the original uncertain
SMS journal intact. The full goal remains active and all batches stay open.

- Vosk matches all 42 primary decisions, with 900 ms p95 source position across
  27 intentional stops. Zipformer 20M matches 27/42, with nine false stops and
  six misses. Its correct stop p95 is 3,000 ms across 21 trials. Chunk 16
  matches 36/42 and misreads six backchannels across PCM and phone analogs.
  Its correct stop p95 is 2,100 ms across 27 trials. Both use less decoder
  compute in the measured replay and deliver decisions later than Vosk.
- A separate GigaSpeech keyword spotter hears one `wait` 100 ms earlier than
  Vosk. It also triggers on `weight` and on a command spoken in assistant echo.
  Smaller frames preserve those failures. Tighter settings still trigger on
  echo and miss more intended controls. All three settings match 21/28 clips.
- The checked-in runner reproduces the initial decision counts. All 67 focused
  tests and runner lint, formatting and compilation checks pass. The candidate
  assets and wheels remain in an isolated lab directory.

See the [streaming recognition record](docs/streaming-recognizer-comparison.md)
for commands, fixture conditions, scope and failures. Keep Vosk in use and
compare a shorter acoustic window or reversible audio attenuation. The 300 ms
spoken target, device listening, Hume evaluation, native messaging, live call,
offline crew and production-scale acceptance remain open. Bandwidth outbound
HTTP 403 still gates the handset path.

## Active increment — buffered local playback comparison

Measured on main source `4f57e6b31ff20aa2e2cb4ab9e53bb3854d01eeb3`. Full goal
active, all batches open. Owner disabled, $0, zero real provider writes, and the
original uncertain SMS preserved.

- Thirty matched trials compare Chrome synthesis with decoded Windows speech
  buffers over the same voice lab and Vosk gate. The median/p95 after recognized
  speech calls Stop was 242.4/396.8 ms for Chrome and 88.5/95.5 ms for buffering.
  The buffered path still takes 725.1/837.3 ms from estimated input onset.
  Early button presses had 43.5 ms p95 with Chrome and 93.3 ms with buffering.
  Setup and synthesis are measured separately from predecoded playback.
- A second run made 24 button presses at four render positions. Buffered audio
  stays below 100 ms of tail for all nine buffered presses at the three positions
  with active audio. At the fourth position both arms are already in a speech
  gap. Across both runs all 42 stopped trials saved the reported prefix and had
  no late starts.
  All 12 backchannel/echo cases kept playing. All 76 focused tests passed.

See the [buffered local playback record](docs/buffered-local-playback.md) for
comparison details and commands. Keep the buffered path in the lab and compare
an independent faster offline recognizer against the same positive and negative
fixtures. Device listening, Hume evaluation, native messaging, the live owner
call, offline crew scenarios and production scale still need acceptance.
Bandwidth outbound HTTP 403 continues to gate the handset path.

## Active increment — Windows render timing during interruptions

Measured on main source `c83c60fb572865059dcdca39af3c8a9a05b09c94`. The full
goal stays active and all batches are open. Owner task disabled, $0, zero real
provider writes and original uncertain SMS preserved.

- An owned Chrome process loopback measured the render signal. Manual Stop
  reached the last above-threshold render packet in 46.7 ms median and 56.1 ms
  p95 across eight synthetic trials. Fixture text to first render measured
  270.8 ms median and 323.7 ms p95. All eight journal prefixes matched.
- Across twelve Vosk and browser trials, six intentional spoken interruptions
  stopped and six repeated backchannel or injected-echo cases kept playing.
  Intentional input to final render packet had median 932.1 ms and p95 946.8 ms
  across six repeats using estimated clip onset. Physical audio, actual speech
  overlap and first intelligible audio remain separate measurements.
- A shadow grammar detects one correction earlier but misreads backchannel
  and echo as stop commands. Requiring a stable partial or smaller frames did
  not make it safe for playback control. Retain the current recognition gate.
  All 41 focused tests passed, both browser and capture runs closed normally.

See the [process audio record](docs/process-audio-stop.md) for stage timing,
commands, failed candidate and exact scope. Next compare a buffered local-audio
output path against browser synthesis and keep control tuning in the lab until
it passes the same sound cases. Bandwidth outbound authorization still gates the
handset. Native messaging, the actual call, Hume and human evaluation, offline
crew scenarios and production-scale acceptance remain open.

## Active increment — spoken date repair and local playback Stop

Implementation `296f0cfdcd3f891598bc85f8eaf1da2d324d42af` pushed and verified on
main. Full goal active, all batches open. Owner task disabled, with $0 spending,
zero real provider writes and the original uncertain SMS journal preserved.

- The managed jittered 8 kHz μ-law replay passes all 20 checks. Voice Stop
  preserves the proposed Thursday lookup until the separate Friday correction.
  The correction retires Thursday without a provider effect, rejects its stale
  approval and requires exact Friday review. A fixture approval yields one
  Calendar read and a matching fixture SMS. The three model calls took
  20.516–40.484 s. The replay used synthetic audio and a simulated played prefix.
- Chrome Stop now cancels local playback before it sends cancellation frames.
  Ten muted Chrome trials saved only the reported prefix and started no late
  chunks. The browser speaking flag cleared in 0.2 ms median and 0.5 ms p95.
  Those measurements are software events. Physical audio and carrier delivery
  remain unmeasured in these runs.
- All 172 focused Python tests and eight browser contract suites passed. The
  package builds and all three browser assets match the built wheel. All 55
  managed archive hashes match. The model runtime and browser exited cleanly.

The [spoken repair and playback record](docs/phone-correction-playback.md)
contains commands, timing boundaries and the failed pre-fix browser trace.
Next measure speech-to-device audio, with separate cases for manual Stop,
intentional spoken interruption and brief backchannels. Existing Bandwidth
outbound authorization, native iPhone messaging, the actual owner call, human
and Hume evaluation, offline crew scenarios and production scale remain open.

## Active increment — managed spoken Calendar and capture timing

Implementation `9482725f5ffebe529a83c0878ffa209fc5ee8ee0` pushed and verified on
main. Full 33-requirement goal active. All batches remain open. Owner task
disabled, original uncertain SMS preserved, $0 and zero real provider writes.

- Local recognition snapshots distinguish media age at queue admission, feed
  queue wait and host acknowledgment wait from native decode. The lab retains
  one content-free in-memory snapshot at failure before cancelling. One-second
  freshness, queue size, capture identity and action authority are unchanged.
  A controlled 1,100 ms host wait reproduces a stale queued frame. The
  WebSocket regression verifies queue metrics with no model call or history.
- First traced managed run reaches the greeting and Calendar proposal. Its
  fixture comparison rejects `am` versus `A M` before approval. The second
  reuses the same audio hashes and normalizes only that spacing for grading.
  It passes 16/16 checks through three spoken turns and typed pending status.
  One exact fixture approval, one Calendar read and a matching fixture SMS
  are verified. The result uses `task.status`. Duplicate approval causes no
  second read. No unplayed voice reply is retained.
- Final spoken turns take 10.556, 19.771 and 26.508 s from Finish to reply text;
  typed pending status takes 198.012 ms. Output WAV is synthesized without
  playback. Across 80 feeds, peak queue wait is 687 ms and peak media age at
  decode is 794 ms. No stale dequeue occurs in either native trace. The cause
  of the earlier intermittent managed stale capture remains unproven.
- Both managed stacks close cleanly. All 53 baseline and 55 final source hashes
  match. The focused 118 tests pass in 21.060 s. Ruff, formatting, targeted
  typing, compilation and dependency checks pass. Three Vault notes saved and
  read back.

Commands and measurements are in [managed spoken Calendar](docs/managed-spoken-calendar.md).
Private `managed-capture-timed-*` and `managed-capture-calendar-spoken-*` files
preserve both attempts, stage traces and fixture journals.

Next run a spoken correction under phone-quality jitter and measure local
playback interruption separately. Actual handset delivery, native messaging,
phone calls, Hume/human evaluation, offline crew and production scale remain
open. Bandwidth's outbound 403 is still unresolved.

## Active increment — managed startup proof and prepared speech

Implementation `66e49cea0f0553ea3b44f4b1f42819d3441a3368` pushed and verified on
main. Full 33-requirement goal active. All batches remain open. $0 and zero
real provider writes. Owner task disabled and original uncertain SMS preserved.

- Managed startup uses one full no-action proof per generation with a 170 s
  authenticated loopback-only deadline. User turns retain a 60 s maximum.
  Same-process recovery waits for an authenticated idle slot and preserves
  cancellation, identity, proof expiry and independent worker behavior.
- The isolated single cold check completed in 114.962 s, of which 111.844 s
  was reported prompt evaluation. All eight prepared synthetic speech turns
  completed with exact transcripts and local WAVs. Two greetings used the
  actual model and six clock requests used the local fast path. No tasks,
  playback evidence or unplayed replies. The 58 source hashes match.
- Four actual managed launches each validated one no-action proof. The first
  ready observations were 164.453, 151.547, 151.547 and 162.750 s. First two
  attached voice workflows stopped at recognizer preparation and a stale
  capture. A subset-catalog typed retry hit the 60 s greeting deadline.
  The full-catalog typed greeting completed in 14.154 s with 3,716 cached
  tokens. One successful sample does not establish general latency.
- The final typed Calendar workflow passed 13/13 checks. One exact approval,
  one fixture availability read, responsive pending status, verified receipt
  and matching fixture SMS were observed. The verified status took 31.046 s;
  pending status took 388.149 ms without model use. Four turns over an actual
  authenticated voice WebSocket, with synthesized WAV output, no audio input
  in this workflow. Each managed archive verifies 53 source hashes and all
  children exited zero with the model port released.
- 81 focused regressions passed in 140.418 s. Lint, format, compile and
  dependency checks passed. Three target modules type-check. The supervisor's
  50 existing diagnostics match baseline. Three Vault notes saved and read back.

Commands, timings and failures are in [startup proof and prepared speech](docs/startup-canary-speech.md).
Private `long-canary-asr-*` and `managed-full-canary-*` files preserve exact
prepared media, readiness transitions, fixture state and failed attempts.

Next reproduce the managed capture freshness error with queue and decoder
timings, then run the approved Calendar fixture with synthetic speech. Keep
actual microphone/playback, handset/native/call, Hume/human, offline crew and
scale gates separate. The observed Bandwidth outbound 403 remains unresolved.

## Active increment — Calendar paraphrases and startup timing

Fixture and evidence commit `f827e1ffaa68e01f59a16cb1b9d05e02b8e4586e` pushed and
verified on main. Full 33-requirement goal active. All batches remain open. $0,
no provider writes, owner task disabled and original uncertain SMS preserved.

- Three unseen Calendar phrasings passed all six actual local Qwen checks with
  the default runtime. SMS and voice text input both followed the same task
  through verified, uncertain and restored receipt states with zero dispatch
  attempts. A checked-in regression repeats this with injected decisions.
- Ten prompt-processing threads, with six generation threads in both arms,
  passed 5/6 Calendar checks. Both cold greetings timed out at 60 s. First
  observed idle slot after the greeting deadline was 36.111 s and 1.985 s,
  respectively. The ten-thread run also timed out on its first Calendar turn.
  The audit verifies five identical request bodies and 71 source hashes per
  arm. Both owned wrappers exited zero and released their port. The application
  uses its existing thread settings.
- Managed candidates tried authenticated idle-slot gating, then an initial
  smaller prompt before the full readiness probe. Two unprimed runs reached the
  end of their retry wait with one attempt. The diagnostic run showed the native
  slot still busy 124.172 s after launch. The primed run observed idle before
  the second attempt, but the full probe then timed out. All three managed
  candidates shut down cleanly and remain in the private archives. Existing
  managed behavior remains in use.
- Final 28 tests passed in 25.962 s on the published fixture and runtime. An
  earlier 93-case result is scoped to the experimental slot guard. Three Vault
  continuity notes saved and read back.

Commands and results are in [model slot recovery](docs/model-slot-recovery.md).
Private `cold-catalog-batch-v2-*` and `readiness-slot-*` files preserve all native
requests, sampled slot state, stage transitions, test logs and source snapshots.

Next measure one full no-action startup probe with a distinct bounded lab budget
and the unchanged 60-second user-turn deadline. Keep warm startup and user
response latency separate. Repeat prepared audio after passing readiness.
Bandwidth outbound 403, native handset/phone, live Hume and human comfort,
offline crew and scale gates remain open.

## Active increment — current work status across SMS and voice

Implementation `ff4567aa6dcb426f27cb19c4119a342c35c70584` pushed and verified on
main. Full 33-requirement goal active. All batches remain open. Owner task
disabled, original uncertain SMS journal preserved, no provider writes and $0.

- A controlled full-catalog comparison passed 4/6 with the original layout and
  3/6 with an experimental Calendar layout. The smaller layout proposed a fresh
  Calendar read on a saved-status turn. The original layout repeated a stale
  busy interval through reply guard v3. Store and model observations captured
  the actual result. The experimental layout stays in the lab.
- SMS and voice model history now replace host-rendered outcomes with journal
  references. Transcript and activity retain their original contents. New
  result replies are marked at SMS/phone commit or on browser playback ack.
  A pre-marker schema migration and legacy reference lookup were checked on
  fixtures. Both channels withhold the exact captured split-sentence claim.
- A matched Qwen3-4B run with the current revision passes 5/6, including the
  exact draft, correction, fresh Calendar proposal and both saved-status turns.
  The verified and uncertain replies resolve the same record in 20.899 s and
  14.096 s. Both histories contained a journal reference and no busy interval;
  the stored result was still visible in the fixture transcript. The cold
  greeting timed out again. One text-input run with fixture receipts, no provider
  execution or listening. All six response schemas and 69 archived source hashes
  matched. Clean model shutdown, port released.
- The expanded regression passed 292 tests in 284.218 s. Ruff, format, compile,
  dependency and SQLite migration checks passed. Targeted mypy passed seven
  edited sources, and the remaining `engine.py` diagnostic matches the baseline.
  Three continuity notes saved and read back.
- The observed Bandwidth 403 still blocks the handset reply. A private unsent
  support draft records the verified inbound route, rejection and next evidence
  needed. No resends or account changes.

Commands and evidence are in [current work status](docs/current-work-status.md)
and [catalog comparison](docs/catalog-layout-comparison.md). Private
`journal-history-projection-*` files preserve model requests, fixture transcripts,
source snapshots and tests. `catalog-layout-*` retains both prior arms.

Next repeat the current-status test with unseen phrasings and repeated state
changes, reduce cold inference latency and retest prepared audio. Keep native
messaging, live handset and phone, Hume/human comparison, offline crew and scale
as separate gates within the full goal.

## Active increment — compact planning and authenticated Calendar status selection

Implementation `861595a262b1bc75f1a87eec7b396a775501b0c2` pushed and verified on main.
Full 33-requirement goal active, all batches open. Owner disabled, $0, SMS allowance
zero and public origin empty. Original uncertain SMS journal and provider 403 retained.

- The new Calendar benchmark leaves a verified busy interval in model history,
  then clears the saved receipt and marks the task uncertain. It grades model
  choice, resolved ID, current state, rendered reply and unchanged actions.
- Same pinned Qwen, one process, matched six-turn arms. Existing prompt 7,846
  bytes, 2/6 passed. Compact lab prompt 2,491 bytes, 3/6 passed. Both timed out on
  first greeting and first full-catalog read. All four exact email drafts and
  corrections passed. The compact arm kept both Calendar follow-ups on the
  status tool. It resolved the first and invented an ID on the uncertain turn.
  Host medians 30.893/22.474 s across all six turns, including failures and some
  reconciliation. The differing success sets, order and cache limit comparison.
- The shared resolver now binds IDs to the authenticated persisted user turn.
  One ID selects that task. Several ask for clarification. With no ID, it
  resolves recent host-linked work by family and retains ambiguity and privacy
  checks. An explicit absent ID never falls through to recent work. The model
  can still choose the read-only tool, while its guessed ID cannot pick a record.
- Exact replay of the two captured compact plans passes 2/2 on the new host
  versus 1/2 archived. No model request or provider operation in replay. Natural
  selection reliability on the deployed prompt remains unverified for this case.
  Candidate remains lab-only. 12 actual comparison requests, 66 archived source
  hashes verified, wrapper exit zero and model port released.
- Final 106 targeted tests pass in 177.934 s across reply evidence, benchmark,
  context handoff, intake and reasoning. Lint, format, targeted typing, compile,
  and dependency checks pass. Three Vault notes saved and read back.

Commands and evidence: [compact planning comparison](docs/compact-planning-comparison.md).
Private `planner-compact-*` reports preserve both prompts, the exact model plans,
fixture state, timeouts, slot observations, replay, source archive and tests.

Next isolate tool catalog size from instruction size. Compare again with exact
fresh action, correction and saved-status checks, then retest prepared audio.
Native handset, actual audio/call, live Hume/human comparison, offline crew and
production-scale gates remain open.

## Active increment — timing and grounding around a voice Calendar read

Implementation `768c1181a8510369f7e2ecd0a2037baf8c7b3f3b` pushed and verified on main.
Full 33-requirement goal active, all batches open. Owner disabled, $0, SMS allowance
zero and public origin empty. Original uncertain SMS journal and provider 403 retained.

- Voice now records saved-status lookup duration and the `saved-status-read` stage
  for explicit and model-selected lookups. Proposal, model and worker timings stay
  distinct. Browser exports bounded numeric timings through the existing field.
- Real WebSocket/Vosk with the fixture planner passed 14 workflow checks on five
  turns. Exact proposal, fixture SMS approval, status while the read was held,
  one verified read, matching fixture SMS, duplicate approval and voice history
  boundaries checked. Two later audio replays stopped at the greeting backlog.
  Final text fixture passed 14/14 with the revised guard and timer. WAVs were
  generated without playback. All provider boundaries were fixtures.
- Pinned Qwen actual speech trials stopped at a 60-second cold inference timeout
  and at recognizer preparation unavailable, respectively. First separate text
  trial exposed a harness disconnect during the following inference, after 41 s
  of slot reconciliation. The corrected driver waits before submitting again.
- Corrected model text run retains cold timeout, then warm greeting 52.519 s and
  exact Calendar proposal 25.628 s from submission to reply. During the fixture
  read, work status replied in 387.984 ms, with 25.833 ms for the local lookup.
  One verified read, 688 ms at worker connector boundary including deliberate
  hold. Natural result replied in 34.756 s without `task.status` and failed its
  grounding check. No native results are counted as live carrier or Google proof.
- The raw model result claim from history passed the archived guard. Updated
  guard v3 withholds it in SMS and voice. An uncertain-task regression covers the
  same words. Ordinary dialogue remains model-generated. Reliable model routing
  to the current journal remains unverified for this natural status request.
- Final 57 targeted tests pass, 367.074 s. Lint, format, targeted typing, compile
  and dependency checks pass. Four model driver archives have 61 verified files
  each. Every wrapper exits zero and releases its port. Three Vault notes saved
  and read back. Prior full and browser suites remain scoped to their revisions.

Commands and evidence: [voice Calendar timing](docs/voice-calendar-timing.md).
Private `voice-calendar-*` reports preserve raw outcomes, per-stage timings,
fixture audio, exact payloads, journals, initial harness failures and final tests.

Next compare a compact model prompt with this baseline under the same exact
action, correction and current-receipt tests. Keep cold deadlines, recognizer
startup/capture failures, actual listening and carrier evidence separate. Preserve
the native handset, Hume evaluation, offline crew and production-scale gates.

## Active increment — local model startup and prepared speech replay

Implementation `c0eddef2c69fea0b7315f51a3c8e846c08d29292` pushed and verified on main.
Full 33-requirement goal active, all batches open. Owner disabled, $0, SMS allowance
zero and public origin empty. Original uncertain SMS journal and provider 403 retained.

- Instrumented model-run verified the executable and weights, observed native
  start and HTTP 503 during loading, and passed the transport check at 13.125 s.
  The earlier failed startup was not reproduced and its cause remains unknown.
- Same eight hashed inputs complete with eight exact transcripts through actual
  Vosk and two real Qwen model replies. The other six answers use the exact clock
  fast path. WAV artifacts generated, zero tasks and zero unplayed assistant
  history. Greeting Finish-to-reply 45.954 s cold and 11.467 s warm. First
  intelligible audio and acoustic Stop remain unmeasured. 58 source hashes match
  the archive. Model wrapper exits zero and releases its port.
- Current supervisor publishes fixed `model_transport_state` categories using
  the existing model probe. Actual isolated runtime-run transitions from timeout
  to HTTP 503 to transport ready at 7.562 s. Stack ready at 120.875 s after the
  initial canary timed out and a second one succeeded at 53.219 s. One unresponsive
  status sample recovered. All child/supervisor exits zero and locks released.
- Five targeted suites pass 40 checks in 57.046 s. Lint, format, changed model
  runtime typing, compile and dependency checks pass. Whole typing has the same
  57 pre-existing diagnostics. Test selection errors for a missing module and a
  POSIX-only desktop suite are retained. Browser and full Python acceptance
  remain scoped to the preceding checkpoint.

Commands and results: [model startup and prepared replay](docs/model-startup-speech-replay.md).
Private evidence includes instrumented wrapper startup, raw per-turn pipeline
reports and WAVs, the pinned source archive, managed state transitions and logs,
and passing and failed test selections. No owner data entered the fixture runs.

Next measure model prompt latency on ordinary and tool-assisted voice turns,
using the structured proposal and receipt checks from the existing benchmark.
Keep handset delivery, native iPhone/carrier voice, actual hearing, Hume and human
comparison, offline crew, and production scale within the full acceptance scope.

## Active increment — asynchronous recognition preparation

Implementation `7a2e2f0ddb9e39d27ac29f725f8b7f25e60f935a` pushed/remotely verified on main.
Three Vault notes saved/read back with every prior byte preserved.
Reference `d2c6197` preserved; final component verification complete.
Full33-requirement goal active/all A/B/C open. $0/owner Disabled/SMS0/public origin
empty/d36b563/original uncertain SMS/provider403 unchanged; no owner promotion.

- One second of zero PCM prepares the local decoder once per worker. Flush/reset
  discard output and reset capture timing; startup timing remains separate. Work
  budget five seconds checked between native calls/after flush; no forced native
  interruption. Authentication/construction precede text-ready; preparation runs
  off the handler. Mic enables only on readiness and requires an explicit click.
  Early media cannot queue, failure leaves text usable, late/unknown readiness
  cannot re-enable a closed mic or overwrite pending reply status. Same queue/
  media freshness/context/permission/dispatch controls and model-generated dialogue.
- Before edits, matched actual Vosk/loopback comparison reuses exact earlier PCM/
  mu-law inputs and alternates three sessions per mode. No preparation10/12 complete,
 8/12 exact: two first-greeting backlog failures followed by extra-word clocks.
  Largest failing calls1,297.231/1,235.718ms. One-second silence12/12 exact, setup
 1,436.810/p951,498.225ms,n3; connection-ready2,225.928/2,322.644ms,n3. Fixed English
  synthetic corpus/uncontrolled host/cache; not universal or causal acceptance.
- Integrated worker/readiness actual recognition across three sessions12/12 exact:
  clean greeting/clock,8k mu-law and paused/noisy clock. Text-ready195.373/210.180ms,
  mic-ready670.618/680.232ms, preparation444.543/484.712ms,n3 each; feeds2.155/113.894ms,
  n261. No language model; manual transcript review. All threads terminal; fixture
  tasks/messages/usage0. Earlier comparison source/inputs/failures remain preserved.
- Three actual Vosk preparation sessions verify Stop ACK and quick clock text reply
  inside preparation interval3/3 each, without artificial delay. Stop1.824/2.374ms,
  text54.727/70.897ms,n3. Preparation~291–386ms in this separate host/cache state;
  no isolated optimization inferred.0tasks/model usage/unplayed assistant rows.
  Software evidence only, no acoustic stop, native browser/mic, playback or hearing.
- Final frozen724:722pass/two existing skips441.646s. New8 methods3runs24/24,1.744s,
  HTTP/native inference forbidden0. Held synthetic preparation Stop1.205/1.815ms,n3.
  Initial focused27/27,1.569s. Eight browser VM suites73 groups; seven new readiness
  groups3fresh kernels21 observations. Original lab fixture clicked disabled mic;
  now sends explicit readiness before capture. Initial collector mishandles timing
  suite console report; corrected capture records it. Both harness failures kept.
- Ruff/format/two runtime modules' typing/compile/dependencies pass; same57 prior
  whole-mypy diagnostics/six files/39 modules.108 frozen source files match. Actual
  isolated wheel47/47,4.766s,44 packaged byte matches, HTTP/native0. Wheel SHA
 9372af7d79a455ddb1bb3b38c920e76ee48923074a1393763610384b10372e8e.
- Owned same-Qwen pipeline replay fails transport readiness before inference or
  capture. Driver1, wrapper0, portclosed, model requests0,57 source/archive hashes
  match. Private report/config/state/log retained; root cause unproved. Native
  stdout is suppressed by existing supervisor, so empty wrapper log does not prove
  which startup stage failed. This is not a successful model-resident speech run;
  prior checkpoint's successful old-source runs do not replace missing evidence.

Record: docs/recognition-readiness.md, private asr-preparation*, asr-prepared-capture*,
asr-ready-controls*, asr-prepared-native*, probe-asr-*.py, profile-asr-prepared-native.py,
repeat-asr-preparation.py, verify-asr-preparation-package.py; forthcoming sealed
evidence index. Includes comparison failures, per-call timing, original input
hashes, actual capture state/SQL, full/focused/repeated/browser/type/package evidence
and failed model startup. No generated audio/state/config/secrets enter Git.
Commands: unittest test_pilot*.py and preparation/control/worker/timing; new8 repeats
with HTTP/native forbidden; eight Node source VM suites/fresh-kernel readiness
repeats; Ruff/format/mypy/compile/pip/wheel/actual python -I package imports; owned
Vosk comparison/startup/capture probes and same-model native wrapper.

Next add bounded sanitized health/startup observations to the owned model experiment,
diagnose transport readiness without weakening pins/deadlines, then repeat the same
eight-input prepared speech pipeline with model resident. Keep model latency and
native/heard/owner handset/iPhone/carrier/Hume/human/offline crew/scale acceptance
separate. Older watch/stale-media causes remain unproved. No provider writes,
consent/ingress/role expansion/spending or owner promotion; full goal remains active.

## Active increment — decoder worker and retained phone/noise failures

Implementation `1f596353723e327e9d85fe577b3a223cbdf9283e` pushed/remotely verified on main.
Three Vault notes saved/read back with every prior byte preserved.
Reference `8253fdd` preserved; final source and artifact verification complete.
Full33-requirement goal active/all A/B/C open. $0/owner Disabled/SMS0/public origin
empty/d36b563/original uncertain SMS/provider403 unchanged; no owner promotion.

- One bounded recognition thread owns reset/feed/flush; host acknowledgment orders
  watch segment resets before the next frame. The authenticated handler receives
  Stop/settings/text during decoding. Capture/serial/binding/context/expiry fences
  reject cancelled results; typed replacement also invalidates pending audio.
  New sessions cannot claim idle until the prior native decoder thread is terminal.
  A busy/rejected connection cannot close another session's resources.
- Eight queued operations/one in-flight result; PCM frames<=3,200bytes. Existing
  one-second ingress/feed-start freshness remains. Already-running computation is
  not mistaken for cancellation; flush is not newly arrived audio. Trusted Finish
  receipt anchors relative dates before slow queued work, while model time remains
  current. No parser/dispatch permissions or ordinary conversation templates added.
- Actual archived-source loopback test blocks Stop while feed is held. Separate
  archived midnight test proposes November20 instead of19 after delayed flush;
  current keeps the correct intake date/fresh review/zero attempts. These defects
  do not establish the cause of older native experiment/watch failures.
- First full715:712pass/one flush-age failure/two existing skips494.360s. Original
  failure/direct delayed-Finish reproduction retained; incorrect flush media-age
  check removed and new silence-before-Finish regression added. Final frozen716:
 714pass/two skips282.281s. New17 methods plus original analysis case3runs54/54,
 11.892s, forbidden HTTP/native inference0. Final focused32/32,18.288s.
- Held synthetic feed Stop ACK13.848/p9518.505ms,n3; held flush9.487/11.044ms,n3.
  Actual Vosk three independent authenticated sessions verify Stop ACK inside
  real feed interval3/3,2.726/10.272ms,n3, with typed fallback and terminal cleanup.
  No artificial decoder delay in that probe; neither measurement is acoustic stop.
- Ruff/format/three runtime modules' typing/compile/pip pass; same57 prior whole
  mypy diagnostics/six files,39 modules checked. Frozen99 runtime/tests and54 native
  archive hashes match. Actual isolated wheel37/37,3.843s,44 packaged byte matches,
  HTTP/native0. SHA2245e94d5354c2f03b21f4741838a4b526527cffcdbd8ff7ee1dbdd581ef8962.
  First no-build-isolation attempt lacks bdist_wheel; retained, established isolated
  build succeeds without runtime upgrades. No JS edit; prior66 groups remain prior.
- Actual same-connection native pipeline attempts clean greeting/clock,8k mu-law
  clock and paused/seeded-noise clock twice each.7/8 complete,6/8 exact transcripts.
  First greeting backlog: ingress age~103ms, decoder1,106.918ms, bounded queue fills.
  Next clock transcript 'look what time is it' invokes model; cause of extra word
  unproved. Later captures usable. Source54 matches, wrapper0/portclosed;0tasks/
  unplayed assistant rows/provider writes/spend. Failures preserved, not accepted.
- Two actual Qwen calls41.577s/6.497s. Successful greeting Finish→reply7.238s,n1;
  clean clock inexact/model42.511s versus exact/fast687.636ms. Mu-law clock958.647/
 1124.526ms,n2; paused/noise328.579/368.534ms,n2. Host/cache uncontrolled; small p95
  nearest rank, no causal comparison. Phone fixture averaging+mu-law is not carrier
  acoustics; noise annotation is not semantic speech end. WAV files never played/
  acknowledged; first-intelligible/acoustic-stop remain unverified. No native mic/
  human/call/Hume/full-catalog/tool-assisted performance claim.

Record: docs/recognition-worker.md and private asr-control-*, asr-real-controls*,
asr-native*, profile-asr-native.py, verify-asr-control-final.py. Includes all raw
failures/harness errors, old/final source archives/wheels, full/focused/repeated/
type/package results, actual native input/output WAVs/trace/SQL, forthcoming sealed
evidence index. No private audio/config/SQL/tokens are committed.
Commands: unittest test_pilot*.py and recognition/control/capture; repeated17+1
with HTTP/native forbidden; Ruff/format/mypy/compile/pip; isolated pip wheel and
actual python -I wheel tests; actual Vosk controls and owned Qwen pipeline wrapper.

Next isolate first-capture decoder initialization versus steady-state work on the
same pinned inputs, with per-frame timings and failures. Evaluate preparation only
against capture quality, Stop/text responsiveness and unchanged freshness/queue
limits. Keep model delay and whole speech-path performance visible. Native/heard/
owner handset/iPhone/carrier/Hume/human/offline crew/scale and older watch/stale-media
acceptance remain open; full goal active. No new provider consent/ingress/spend or
runtime promotion.

## Active increment — speech stages and actual synthetic software pipeline

Implementation `cc3807ab87519f4b569a81710a31831e1d688929` pushed/remotely verified on main.
Three Vault notes saved/read back with prior bodies preserved.
Reference `5d3b0b9` preserved.
Full33-requirement goal active/all A/B/C open. $0/owner Disabled/SMS0/public origin
empty/d36b563/original uncertain SMS/provider403 unchanged; no owner promotion.

- Decoder feed/flush/counts are capture-local, copied before final export/reset,
  without audio/text. Browser sample origins pinned per turn, capture/transcript/
  submission/turn/reply/synthesis-event stages separated. Export v2 copies bounded
  numeric host fields, not raw work receipts/model text. Manual reviewed input
  remains a typed submission. First-intelligible/acoustic-stop stay null; callbacks
  and WAV files cannot prove hearing. No new inference/action authority or parser/
  approval/dispatch changes. Ordinary conversation remains model-generated.
- Archived prior source reproduces first cancellation callback20ms overwritten
  as120ms by duplicate callback. Current first Stop/callback remain stable20ms in
  synthetic VM tests, not acoustic latency. Repeated Stop, chunk completion,
  stale-capture metadata and text-only no-playback behavior covered.
- Final idle699:697pass/two existing scheduler skips,339.554s. Focused decoder/
  capture22/22,4.248s; two decoder methods3runs6/6 with real HTTP/native forbidden0.
  Seven browser suites66 groups; four new groups repeat3fresh kernels12 observations.
  Early unavailable-node/unsupported-process/query-cache harness attempts retained;
  explicit archived-source injection proves the real baseline defect separately.
- Ruff/format/changed runtime typing/compile/dependency checks pass; same57 whole
  mypy diagnostics.43 packaged file byte matches; actual isolated ZIP22/22 pass
 3.895s without HTTP/native calls. Wheel SHA
  e0265c0cb5ccfb2ac8b8e2cc44ab9f5b7e6d0b486a77ec87b211d4e721c13c5d.
  Final source snapshot47; runtime/browser/test stayed frozen. Renderer guard added while
  Python regression ran and independently exercised before native run. Invalid
  WAV target and existing metrics rejected; local nonzero mono16k WAV verified.
- First owned native experiment stalls pre-model, then temp DB cleanup fails.
  Original log/source/state retained; read-only failed state copy has no turns/
  messages/tasks. Wrapper0/portclosed, model POSTs0. Separate real-ASR/injected-
  reply diagnostic completes greeting but next capture fails after4 accepted
  frames; probe ignores capture-error and waits. Exact causes remain unproved.
  Neither is attributed to older watch/stale-media failures or permission gates.
- Corrected private probe keeps durable fixture DB/metadata trace, handles capture
  failure immediately and uses one authenticated conversation connection. Distinct
  native run8/8 completed/exact transcripts: four greetings/four clock questions.
  Four actual Qwen3-4B POSTs all parsed; first inference51.234s, first Finish→reply
 51.348s. Warm greeting Finish→reply7.344/p958.291s,n3; clock67.323/74.224ms,n4 and
  no model call. Actual decoder feed109.887/641.685ms and flush12.465/18.595ms,n8.
- Monotonic shared-process loopback Finish→server4.109/12.274ms, server→final send
 13.796/20.705ms, final send→client0.636/0.706ms, reply send→client0.915/1.431ms,n8.
  Warm greeting synthesis-to-WAV13.999/15.242ms,n3; subprocess631.505/652.629ms,n3.
  Annotated signal-end→WAV8.681/9.648s,n3; clock1.183/1.235s,n4. About703ms input
  tail precedes explicit Finish; not endpoint-policy/bare synthesis/audio timing.
  Vosk model load451.787ms/setup183.636ms before samples; no clean under1s audio
  acceptance. Small nearest-rank p95s, not population/scale results. Different
  lifecycle and uncontrolled host/cache prevent causal attribution of recovery.
- Native source50 hashes match, wrapper0/portclosed,0tasks/provider writes/unplayed
  assistant history. WAV files rendered, never played/acknowledged. Only reasoning
  usage4+4token rows. Same configured model, three fixture connector contracts,
  no owner account/secrets, full-catalog/tool-assisted/phone/native/heard/Hume claim.

Record: docs/speech-pipeline-timing.md; private speech-path-* initial/final source,
negative/JS/focused/full/repeated/type/package evidence, source50 native archives,
all failed native/diagnostic attempts, successful v2 input/output WAVs, actual
transport traces and SQL state. Original uncertain SMS journal unchanged.
Commands: unittest decoder/capture and full test_pilot*.py; seven actual-source
browser VM suites/fresh-kernel repeats; Ruff/format/mypy/compile/pip/wheel/-I ZIP;
actual PowerShell renderer guard; owned profile-speech-path.py, diagnostic and
profile-speech-path-v2.py. No private audio/tokens/DB/config committed.

Next reproduce capture failures with per-frame decoder/capture/control diagnostics,
then extend retained-session tests to phone-quality/noisy/paused inputs. Keep all
media freshness fences; do not infer a general fix from8 successful samples. Model
inference remains the main observed ordinary-turn delay; alternatives need quality
and latency evidence before routing changes. First-audio/acoustic interruption,
actual native/microphone/owner handset/iPhone/carrier/Hume/human/offline crew/scale
and older watch/stale-media gates remain open. No new consent/ingress/spend/owner
runtime promotion; full goal remains active.

## Active increment — Qwen3.5-4B comparison and benchmark contract

Implementation `0e6f95e8acb529f544d7d7907e952c83e59a6080` pushed/remotely verified on main.
Three Vault notes saved/read back with prior bodies preserved.
Reference `1b9a186` preserved.
Full33-requirement goal active/all A/B/C remain open. $0/owner Disabled/SMS0/public
origin empty/d36b563/original uncertain SMS/provider403 unchanged.

- Public pinned Qwen3.5-4B community Q4_K_M weights,3,013,027,808bytes,45 exact206
  ranges/whole SHA verified259.187s. Existing signed CPU runtime hashes unchanged;
  no new executable/driver/policy/power/paid access or owner model/config change.
  Same selected suite/settings as prior comparisons, first-only/thinking-off private.
- Twelve turns11 basic passes, eight actual model POSTs/seven parsed. First cold
  greeting hits unchanged60s deadline before first fragment. Server slot observed
  processing then idle before next POST, no blind retry/deadline increase. All four
  exact mail draft/correction payloads pass; saved action attempts0/fresh review/
  no provider effects. Candidate not selected/promoted: no demonstrated latency
  benefit and incomplete broader quality coverage. Default Qwen3-4B remains.
- Successful input-to-reply-text17.493/p9528.272s,n7; all model attempts20.451/
 60.477s,n8. Provider prompt12.023/18.801s, output5.335/7.286s,n7. Deterministic
  controls735.693/850.844ms,n4. Uncontrolled host/cache and differing model/template
  mean no isolated speed/regression conclusion. First following model-assisted
  turn includes prior-slot reconciliation. Residual remains unattributed, not SQL/
  queue proof. No ASR/synthesis/first intelligible audio/acoustic/human claim.
- Native source ZIP43 recorded hashes match, wrapper terminal0/portclosed. Ordinary
  answers model-generated. Provisional science-wording concern not counted as a
  verified factual failure after checking NASA/NOAA's blue-versus-violet explanation;
  original note/follow-up retained. Basic checks still not full semantic evaluation.
- Old benchmark grader falsely rejects runtime-valid empty action commentary.
  Original new regression fails; four actual native correct proposals replay old0/4,
  current4/4. Empty commentary now allowed only with non-null valid/exact action.
  Wrong recipient/body, whitespace-only, empty actionless and authority fields
  remain failures. Existing nonempty action commentary compatibility unchanged.
  No runtime parser/permissions/provider payload/fixture expectation changes.
- Focused benchmark/reply/status/reasoning73/73,103.928s. Six benchmark methods
  repeated3times18/18,0.089s with HTTP/native calls forbidden/zero. Ruff/format,
  compile/CLI help pass; two tool mypy diagnostics independently match prior source.
  All43 packaged Python/JS/HTML files byte-identical to preceding verified wheel.
  No repeat of unchanged runtime build/broad suite/JS; last full696:694pass/two
  skips remains prior evidence. Original failed regression/initial format output
  and all native timeout data retained; no retrospective benchmark overwrite.

Record: docs/model35-4b-comparison.md and private model35-4b-* metadata/range ledger,
request/results/slots/source ZIP, prior source/type checks, actual proposal replay,
semantic follow-up,73 focused/18 repeated tests and forthcoming sealed evidence index.
Commands: download-model35-4b.py; profile-model35-4b-voice.py/unchanged selected shared
voice-text benchmark; unittest benchmark/reply/status/reasoning; six repeated methods
with HTTP/native forbidden; Ruff/format/mypy current+prior/compile/CLI help.

Next measure existing whole speech path using approved synthetic fixtures and
separate ASR, inference, synthesis, transport and playback. Do not count model
fragments/simulated acknowledgments as heard audio. Further candidate evaluation
needs repeatable quality and latency advantage before routing changes. Candidate
broader calendar/status/profile/companion gates incomplete. First-audio/interruption,
old watch/stale-media causes, actual owner handset/native iPhone/phone/Hume/human,
offline crew and production scale remain open. No provider writes/real audio/Hume/
new credentials/consent/ingress/spending or owner runtime promotion.

## Active increment — 2B candidate and explicit owner draft review

Implementation `cd3d97f43766d80225a5e781c91ad3ebd7248625` pushed/remotely verified on main.
Three Vault notes saved/read back with prior bodies preserved.
Reference `e2f83d3` preserved.
Full updated goal active/all33 requirements and A/B/C remain open. $0/owner task
Disabled/SMS0/public origin empty/d36b563/original uncertain SMS/provider403 intact.

- Pinned free Qwen3.5-2B research weights downloaded/whole hash verified; existing
  signed CPU runtime reused. No executable/driver/power/security policy changes.
  Same effective selected suite as4B/0.8B,12 turns8 basic passes,8 native POSTs all
  parsed. All four mail draft/correction steps fail: omission/invented contacts,
  then owner approval instruction copied into body and retained by correction.
  Saved actions require review/attempt0/no provider effects. Candidate rejected;
  default Qwen3-4B/config/routes unchanged. No broader candidate sweep after failure.
- Model input-to-reply text median5.933/p9523.063s,n8 includes failed tasks. Prompt
  4.111/21.731s, output1.818/2.428s,n8. Deterministic controls43.869/84.299ms,n4.
  Small nearest-rank p95s, not population tails or audio. Source ZIP41 hashes match;
  wrapper terminal0/portclosed. Different model/template settings, no isolated
  performance attribution, no human listening/first-audio/carrier evidence.
- Separate signed SMS synthetic baseline dispatches one fake connector write for
  an explicit owner draft under a standing send grant, without fresh approval.
  Original failing test/SQL payload evidence retained. Host now adds fresh review
  for clear owner draft/review intent from persisted authenticated conversation,
  with outer approval metadata separate from provider payload. Dispatch checks
  legacy queued parent intent too; approval expiry cannot fall back to standing
  permission. Unknown text restricts known Google mutation; independent workflow
  parents keep contracts. No journal rewrite/uncertain retry/undo or auto-migration.
- Narrow English restriction only, quoted payload stays data, no universal semantic
  or multilingual guarantee. Clear draft-and-send still needs a valid grant.
  No conversation lookup tables, extra inference or model execution authority;
  candidate's bad message-body boundaries remain unfixed/unaccepted.
- Frozen final696:694 pass/two existing scheduler skips,369.660s. Ten new cases
  repeated3times30/30,45.806s, actual HTTP/native calls forbidden/zero. Focused10
  pass2.835s; earlier65 pass28.016s. Exact approval/replay, expiry, standing sends,
  quote/data boundary, calendar mutation and legacy restart exercised. Model,
  connector and SMS fixtures; no real Google/inbox/delivery acceptance claim.
- Four-file Ruff/format, compile/dependency checks pass; whole mypy same57 previous
  diagnostics.44 frozen source hashes match. Fresh wheel43 byte matches and actual
  isolated ZIP10/10 pass2.489s, no provider/native calls. Early missing-wheel smoke
  failed before build finished; original log retained separately from final success.
  Wheel SHA5c1e366b3c3ab9360b2b639892fd7ac4737c91c500a3d816e47fcb9b14a980e9.
  JavaScript unchanged; no repeat of unchanged VM suites.

Record: docs/model2b-draft-review.md, model2b-* private metadata/download receipts,
native report/results/source ZIP, original negative/SQL probe, final source archive,
targeted/full/repeated runs, mypy comparison and actual wheel evidence.
Commands: bounded profile-model2b-voice.py; unchanged reply benchmark selected suite;
unittest test_pilot_draft_review and discover test_pilot*.py; repeated fixtures with
HTTP/native forbidden; Ruff/format, compile/pip, isolated pip wheel/-I ZIP tests.

Next test a more capable free candidate on the same exact task gates before broader
calendar/status/companion quality evaluation or routing changes; keep outgoing body
and owner instructions separate. Under-one-second first audio/interruption, actual
ASR/synthesis, old watch/stale-media causes, owner handset/native iPhone/carrier,
live Hume/human comfort, offline crew and production scale remain open. No new
credentials/consent/ingress/paid access/provider writes/owner runtime promotion.

## Active increment — model timing, template options and voice poll race

Implementation `034ece94a50846669898c619594c908660bcce63` pushed/remotely verified on confirmed main.
Three Vault notes saved/read back with prior bodies preserved.

Full updated goal active/all A/B/C open. $0/owner Disabled/SMS0/public origin empty,
d36b563/original uncertain SMS/provider403 remain. Reference f106ed3 preserved.

- Actual owned Qwen3-4B shared-voice baseline: selected unchanged five cases/two
  cycles,12 turns11 basic passes,8 model POST attempts/seven parsed replies. First
  cold-process request times out60s; later slot observed idle before next request.
  Parsed model reply text median14.235/p9528.884s,n7; prompt processing5.243/19.094s,
  output7.825/9.970s,n7. Most routine delay is inference; under-one-second first
  audio is unproved. No ASR/synthesis/playback/carrier/human result here.
- A pinned free Qwen3.5-0.8B community Q4_K_M artifact is isolated research only.
  Initial download breaks; exact206 resume and complete SHA pin pass. Initial role
  template rejects8 requests; one diagnostic identifies first-system-only policy.
  First-only format then generates reasoning-only until output budget; one raw
  synthetic diagnostic verifies length finish/no final content. Truncation rejected.
- Explicit first-only+thinking-off parses8/8, median2.860/p9510.365s,n8, but only8/12
  basic cases pass: all four mail actions/corrections omitted. Candidate also invents
  a contact and refuses a science question which the structural grader misses.
  Actual candidate actions0; no acceptance/promotion/router/default change. Faster
  failed-task latencies cannot establish a usable speed improvement. Same source
  suite; model+template options differ, not a single-variable model experiment.
- Closed optional system_message_mode separate(default)/first-only combines only
  host instructions, never history/memory roles. local_thinking null(default)
  emits nothing; explicit bool is local-only chat-template option. Config build and
  readiness probe agree. Schemas/source/approval/dispatch/deadline checks unchanged.
  Benchmark --stage-metrics filters bounded numeric data, separates failures from
  completions and labels residual as unattributed, not queue proof. No extra model
  call, raw-reasoning logging or execution authority. Example defaults stay current.
- First685:682 pass/one context-notification failure/two skips,186.435s, retained.
  Coordinated archived f106ed3 replay reproduces stale pending poll snapshot
  interrupting a newly published Company control reply. Snapshot published starts
  under worker lock; Store reads outside it; recheck item/event identity before
  fencing. Genuine context invalidation persists. Early fixture barrier timing
  failure kept; corrected baseline fails1/1, affected59 pass34.218s.
- Final frozen686:684 pass/two existing scheduler skips,220.891s. Eleven new methods
  plus original context test repeat3times:36/36,7.138s; live provider HTTP/native
  model calls forbidden/zero. Earlier focused74 pass3.911s/30 repeats2.234s.
  Nine-file Ruff/format/four target mypy/compile/pip/build pass; whole same57 old
  diagnostics. Final49 source hashes match through broad completion.43 package
  matches and actual -I ZIP template/config/default-contract/poll-race smoke pass.
  Final wheel SHAc9b1a6d60ff245f0563a6cada430a960a24d42cc93895e56920364815fb6eed4.
  JavaScript unchanged/no rerun of unchanged VM groups.
- Six distinct native phases:34 model POST attempts, including9 template-rejected
  requests, two single-request diagnostics and all failed runs. Source ZIPs audited;
  all six wrappers terminal0/ports closed. No paid API, provider write, actual owner
  data/audio/Hume, new credentials/consent/ingress, driver/security/power change or
  owner runtime promotion. Original uncertain SMS receipt hash stays unchanged.

Record: docs/voice-model-timing.md; private voice-latency-* reports/configs/sources,
pinned candidate metadata/download/resume receipt, comparison/semantic audit,
first/final full runs, original failures, repeats and actual wheel evidence.
Commands: six bounded owned model-run helpers/current reply benchmark selected
suite; --deterministic-only --stage-metrics CLI; targeted/full test_pilot*.py unittest;
repeated settings/poll/context cases with outbound model HTTP forbidden; Ruff/format,
targeted/whole mypy, compile/pip check/isolated wheel/actual -I ZIP smoke.

Next inspect a more capable free candidate's official license/pin, then run this
same suite and broader calendar/status/companion controls before changing routes.
Carry only a quality-passing model into ASR/synthesis first-audio measurements.
Keep0.8B rejected; under-one-second/audio interruption, cold startup/slow model,
original watch/stale-media causes, actual mic/native/handset/carrier/Hume/human/
offline crew/production scale remain open. Full33-requirement goal stays active.

## Active increment — queued timezone and task references

Implementation `14559359dec7e2c40dd47c06d155f19d65420f95` pushed/remotely verified on confirmed main.
Three Vault notes saved/read back with prior bodies preserved.

Full updated goal active/all A/B/C open. Keep $0/Disabled owner/SMS0/public origin
empty/d36b563/original uncertain SMS/provider403. Reference be86d5a preserved.

- Archived prior-runtime ZIP reproduces both wrong interpretation cases. Independent
  SQL probe proves the queued correction leaves original work proposed and cancels
  a later unrelated proposal. Corrected-clock baseline2/2 fail; original stale-clock
  fixture log and missing-module focused-command error retained separately.
- New user-message intake_timezone/prior_message_id metadata binds host timezone
  and account message order before browser/phone worker delay. SMS saves it inside
  intake; phone duplicate provenance never changes. Additive message/phone migrations
  leave old metadata NULL. Unknown unstarted phone input requires fresh utterance;
  cached completed replies and exact approved payloads/reviews remain unchanged.
- Turn-specific history excludes later input and its replies, appending the actual
  current input. Late replies tied to earlier input stay available through persisted
  source events, conversation-task input IDs or owned action links. Implicit corrections/status identify earlier work from
  the captured message boundary, including equal-clock intakes. Status then renders
  current state/receipts; no execution. Later replacements cannot inherit an older
  correction; newer focus cannot be overwritten/cleared by older queued input.
- Default-zone change asks which timezone to use, with no new calendar payload.
  Explicit owner zones still work; model-supplied/quoted payload zones cannot hide
  the change. Unknown legacy default requires fresh source. No broad language/zone
  semantics guarantee. Existing source/hash/proposal/approval/dispatch/time/context/
  privacy fences stay. Ordinary dialogue remains model-generated, weights unchanged.
- Intermediate quoted-zone and newer-focus failures retained, then corrected.
  Eleven new methods repeated3times:33/33,17.541s, actual ChatReasoner calls forbidden/
  zero. Earlier affected91 pass88.095s before final focus/history strengthening.
  First broad675:672 pass/one continuity failure/two skips,407.498s, retained.
  Initial history guard loses earlier SMS answer; first direct-ID repair still fails.
  Final source-correlated fix passes24 intake/adversarial tests, existing continuity
  test unchanged. Strengthened later-assistant fixtures plus existing continuity
  case repeated3times:36/36,18.847s, actual ChatReasoner calls forbidden/zero.
  Final frozen675:673 passed/two existing scheduler skips,370.987s; all runtime
  sources match the final v3 archive through completion.
- Seven-file Ruff/format/five changed-module mypy/compile/pip checks pass. Whole mypy
  same57 old diagnostics. All43 package files match built wheel; actual isolated ZIP
  smoke checks nullable legacy-message migration, zone clarification, history/task
  order and prior intake/context/control/source/review/expiry. First harness reused
  unfinished session; preserved, v2 opens fresh session without runtime changes.
  Final wheel SHAfdede528d9ffd865236719ddb7da0f4b37c5d78ddf4225c7b87a70545ecfb7a8.
  First39 archive captures38 runtime Python+new test; v2 adds five unchanged nested
  browser resources; final v3 captures repaired history/strengthened test,44 byte
  matches. No JS change/rerun or unchanged neural sweep.
- No real model/provider/audio/Hume, new consent/ingress, owner runtime upgrade,
  promotion or spend. Fixture transport/SQL/package evidence does not prove a heard
  call, native/handset reply, live booking, subjective comfort or production scale.

Record: docs/intake-settings.md and private .vance/intake-settings-* original
negative/SQL/baseline ZIP, focused/repeat/broad/static/source and wheel artifacts.
Commands: focused/full test_pilot*.py discovery; new module3times with ChatReasoner
forbidden; Ruff/format/targeted and whole mypy/compile/pip check/isolated pip wheel/
actual -I ZIP smoke. Original uncertain SMS receipt SHA verified unchanged.

Next return to measured whole-turn voice/ASR timing on this shared executor. Keep
original watch/stale-media causes unresolved; cold startup/slow model, actual mic/
handset/native/carrier conversation, Hume access/consent/retention/budget, human
comfort/offline crew/scale gates stay separately open. No owner runtime promotion.

## Active increment — voice intake time and signed phone provenance

Implementation `6c40b63256b132a143aeb3934b5b2a79bfc5c6a4` pushed/remotely verified on confirmed main.
Three Vault notes saved/read back with prior bodies preserved.

Full updated goal active/all A/B/C open. Preserve d36b563, the original uncertain
SMS journal and provider403. Owner task Disabled/SMS0/public origin empty/$0.

- Actual browser queue and signed/PIN phone fixtures reproduce tomorrow becoming
  January2 instead of January1 across Chicago New Year midnight. The phone delay
  also reproduces private context rebinding. All negative logs retained; earlier
  misplaced test-class errors are separate harness failures, not product evidence.
- Browser bounded pending input carries host intake time and context generation.
  Begin rechecks time inside its write transaction; messages.created uses intake,
  processing journals/current model clock remain current. Missing, nonfinite,
  future or pre-session explicit time never falls back to the processing date.
  Clock rollback asks for a new private session without storing queued text.
- Signed phone routing captures host time/context before worker delay. Additive
  migration leaves legacy context NULL; unknown unstarted events need fresh input.
  Duplicate callbacks preserve original provenance. New turns reject changed
  contexts before text/inference. Completed legacy replies remain frozen and keep
  existing context replay checks. Signature/PIN/epoch/permissions stay unchanged.
- Canonical SQL/payload/source/review tests cover New Year/month/week/DST, invalid
  clocks, transaction-time changes, reopen/expiry, migration and duplicates.
  Saved approved payloads never shift; stale plans require fresh review. No schema
  migration backfill, provider dispatch, automatic retry or mixed-version hot swap.
- First broad664:661 passed/one error/two skips,363.249s, retained. Its old DST test
  rewinds16days while reusing a session; independent samples now create fresh
  sessions, with production rollback rejection intact. Final664:662 passed/two
  existing scheduler skips,489.174s, on archived unchanged runtime sources. Final
  affected73 pass29.468s; initial78 pass33.711s. Eleven new methods repeated3times:
  33/33,40.253s, foundation calls explicitly forbidden/zero observed.
- Four-file Ruff/format, two runtime-module mypy, compile/dependency checks pass.
  Whole mypy same57 old diagnostics. Final source archive matches45 files (43
  package files/two test modules). Actual isolated wheel ZIP imports pass queued
  midnight anchor, phone migration/context rejection and prior control/source/
  review/expiry checks. Wheel SHA
  0a033d1e088084a5447bbd7ad8939d8b181b5a26bb7b508b1a1f35bcadc2dd7e.
  JavaScript unchanged; prior62 VM groups are not rerun in this increment.
- These are synthetic accounts/model responses and actual local transports/SQL,
  not foundation quality, a heard call, a live booking or native carrier evidence.
  No real model/provider/audio/Hume/consent/ingress/owner upgrade/spend/promotion.

Record: docs/voice-intake-time.md, private .vance/voice-intake-* original negatives,
source archives, full/focused/repeat logs, static checks and actual wheel evidence.
Commands: focused unittest/full test_pilot*.py discovery/repeated new module with
ChatReasoner forbidden; Ruff/format, targeted/whole mypy, compile/pip check, isolated
pip wheel and actual -I ZIP smoke. Original SMS receipt hash verified unchanged.

Next: grade queued requests when default owner timezone or a referenced task
changes before processing. Time pinning alone does not prove those cases. Then
continue whole-turn/ASR timing. Original watch and older stale-media causes stay
unresolved, alongside cold startup/slow model, physical mic/handset/native/carrier,
Hume access/consent/retention/budget, human comfort/offline crew/scale gates.

## Active increment — queued voice context and durable worker starts

Implementation `ff959466c074dca40d1b88bad0fb9250bc7544ba` pushed/remotely verified on confirmed main.
Three Vault notes saved/read back, prior content preserved. Full updated goal active/all A/B/C open. Owner Disabled/SMS0/origin
empty/$0/d36b563/original uncertain SMS/provider403 preserved.

- Original negative2 cases: silent blocked start and missing queued-context notice.
  Separate SQL race puts queued synthetic private text in personal generation1
  before the old poll catches the change; that baseline path fails acceptance.
  Reference43703b1 and all negative logs retained. No actual owner data involved.
- A bounded pending message now carries host-read intake context generation.
  Poll drops stale pending input; begin rechecks inside the write transaction,
  before storing user text or reserving inference. Away→back also rejects old
  generation; genuinely new-context input still runs once without old history.
- Start/ready writes and failure cleanup use50ms local SQLite busy waits; source
  epoch/current/approval/dispatch checks stay unchanged. Failed starts report a
  request-correlated error without an unpublished generation; no delayed replay.
  Failure cleanup pending/failed status cannot mask the original reply error.
- Durable usage accounting remains unchanged and can wait without the control
  lock. Final test waits for accounting entry before Stop and verifies one reserved
  request/exact11-token receipt. No quota bypass, dropped charge or extra model.
  Late proposals after Stop create no task. Already-committed proposals survive
  voice-publication failure/Stop as exact proposed payloads, fresh review waiting,
  approval required and zero attempts; speech stop never claims external cancel.
- Browser ignores stale request errors. Real context changes clear old thread,
  draft/partial text and stop speech/capture. Final six VM suites62 groups pass.
  Runtime Python unchanged throughout653 discovery:651 pass/two scheduler skips,
 354.792s. Final test-only strengthening/expanded publication case then repeats
  eight methods3times:24/24,23.188s, including four-transition subcases; actual
  ChatReasoner calls0. Earlier affected57 pass20.705s/first8 pass2.547s retained.
- Two-file Ruff/format/local_voice typing pass; whole mypy same57 old diagnostics.
  Compile/pip/build/43 package matches and actual -I wheel ZIP context-pin/busy/
  close/scope/source/review/expiry smoke pass. Wheel SHA
 01f855ccac6a59a6c86b3fe59a02b032ddcc7a8097d1c761fc669e85f523cca3.
  Broad-start/final resource/strengthened test archives distinct; final v3 exact.
  No actual foundation-model inference/provider writes/audio/Hume/consent/ingress,
  owner config/upgrade, runtime promotion or spend. All owned helpers terminal.

Record: docs/voice-queued-context.md; private .vance/voice-worker-storage-* logs,
source archives, repeated SQL-graded cases, JS, mypy, wheel smoke/evidence. Commands:
focused unittest; full test_pilot*.py discovery; repeated TestSuite with ChatReasoner
forbidden; six VM imports via existing Node REPL; Ruff/format, targeted/whole mypy,
compile/pip check, isolated pip wheel and actual -I ZIP smoke. Baseline synthetic
leak remains documented; tested current queues show no cross-context marker.

Next: test queued calendar intake-time anchoring across local midnight against the
actual canonical payload. Context is pinned, but begin timestamps at dequeue;
verify rather than assume the date. Preserve the original sporadic watch and old
analysis stale-media failures as unexplained. Continue whole-turn/ASR timing after
that. Cold start/slow model turns, mic/handset/native/carrier/Hume/human comfort/
offline crew/scale gates stay separately open. No unchanged-code neural sweep.

## Active increment — voice control contention and cleanup

Implementation `6bec910e651745777767c9856741b5d9a3f6ddbc` pushed/remotely verified on confirmed main.
Three Vault notes saved/read back with prior content preserved. Full goal active/all A/B/C open. $0/owner Disabled/SMS0/origin empty,
d36b563, original uncertain SMS and provider403 remain unchanged.

- A controlled SQLite writer reproduces a distinct control-loop stall: no voice
  choice or following Stop acknowledgment within500ms, both arrive after release.
  This is not proof of the original sporadic watch timeout's cause. Pre-fix tests
  also reproduce cleanup skipping analysis/slot release after session-close error.
- Local preference/played-prefix/interrupt/close writes use50ms SQLite busy waits;
  ordinary Store operations retain10s. Live generation/token/reply RAM fence first.
  Busy local persistence is reported separately, never as external cancellation.
  Cumulative played prefixes save once on later acknowledgment; completed duplicate
  acks require no writer. Voice-save failure restores confirmed choice without
  clearing a pending reply. Revoked sessions remain rejected in the same write txn.
- Each cleanup stage is attempted independently; bounded RAM flags distinguish
  closed/pending/failed, including unpersisted session cleanup. Connection setup
  failures close SQLite handles. No external write/retry/permission/durability or
  media freshness fence is relaxed. Actual provider deletion remains unverified.
- Native fixture control acknowledgments under a held writer: final active-reply
  median209.410/p95218.513ms,n3; failed-choice→Stop109.601/115.189ms,n3. Initial100ms
  cap gives342.213/344.123ms; initial50ms212.334/213.534ms retained. Backend loopback,
  not acoustic playback or carrier timing. No actual neural/provider calls or spend.
- Stage CLI adds --scenario watch, preserves default analysis, bounded numeric
  DB/control/client/session traces only. Idle3/3 and bounded three-thread hash-load
  3/3 pass;363 waits each, median5.627/p957.783ms idle,5.254/6.540ms loaded. Load
  independently observed live throughout2.453s/capped20s/exits0. Synthetic sample
  clock; real perf_counter stage times. No causal speed or original-root-cause claim.
- Broad645:643 pass/two scheduler skips,415.577s on archived50ms candidate before
  the final duplicate-ack shortcut. Final affected103 tests pass44.211s on final
  sources, eight new regressions. Six browser VM modules/61 groups pass. Four-file
  Ruff/format, local_voice/stage typing, compile/pip/build pass; whole mypy same57.
 43 package matches/actual ZIP controls/source/review/expiry smoke pass. Wheel SHA
 0ce18cfbf7df64ad4af74efaff9cb515a87404c2c6ed06d4619c56c9d925843e.
- Original negative, first incomplete fix, source collector errors and two wheel
  harness failures are preserved. v2 archive has final source plus hash-verified
  broad-run module; original malformed reconstruction is not evidence. Final
  probe/archive match current sources. No owner config/consent/ingress/real audio/
  Hume/model/provider/spend or runtime promotion.

Record: docs/voice-control-contention.md; .vance/voice-contention-* evidence,
probe-voice-control* and probe-voice-watch-load.py. Commands: focused unittest,
full test_pilot*.py discovery, stage CLI watch idle/load/default-analysis smoke,
private held-writer probes; six VM modules via existing Node REPL (node binary not
on current PATH; no install); four-file Ruff/format, targeted/whole mypy, compile,
pip check, isolated pip wheel and actual -I ZIP smoke. All owned helpers terminal.

Next: exercise model-worker cancellation and context-change races while the local
Store is busy; keep live fences independent from pending local journal cleanup.
Retain the original watch timeout and older analysis stale-media case as unresolved,
with exact traces. Then continue measured whole-turn/ASR timing. No unchanged-code
broad neural sweep is needed. Cold startup/40s repairs, actual mic/handset/native/
carrier/Hume/human comfort/offline crew and scale gates stay separately open.

## Active increment — eliminate discarded proposal commentary

Implementation `7094adb915bf18b1caae695c064c815f6aca020c` pushed/remotely verified on confirmed main.
Three Vault notes saved/read back, prior content preserved. Native experiments are terminal.
Full updated goal remains active, all A/B/C open. Preserve $0, owner Disabled,
SMS0/public origin empty, d36b563 and original uncertain SMS/provider403.

- SYSTEM v18 asks for empty internal reply only with non-null actions. Ordinary
  chat and focused clarifications stay model-generated/nonempty. Parser permits
  empty commentary only for valid listed actions; whitespace/invalid text and
  unknown/malformed actions still fail. Nonempty legacy commentary stays compatible.
  Same envelope/action grammar/executor; no extra model call, permission or retry.
- Archived v17/current-host calendar reference2/2; candidate4/4 over two runs.
  Raw actions and wire tool/variant lists exactly match. Output initial89→81 and
  correction115→70 tokens; reference correction51.210s vs41.068/40.345s. Candidate
  whole-turn median34.379/p9541.567,n4, reference40.514/51.667,n2. Small sequential
  sample and changed instruction/schema; no general speed or voice acceptance.
- Existing ordinary question/contact ambiguity/current uncertainty/exact mail
  repair controls5/5. Weather honestly lacks access but adds irrelevant scheduling;
  cadence/human acceptance remains open. No scripted ordinary conversation added.
- Initial driver exits1 before status due missing required suite argument; its
  wrapper exits0/closes port. Original driver/report/error retained. Corrected
  explicit-suite status holdout6/6 over two cycles; two fixture seed calls separate.
  Both wrappers exit0/close ports without forced stops.23 actual model requests:
  six warmup/17 evaluated. Three startup deadlines preserved; no promotion.
- Focused53 pass before the added both-channel fixture test. Four added regressions
  cover empty proposal parsing, action/text boundaries, fresh voice review and
  SMS/voice journal/review rendering. Four-file Ruff/format and reasoning mypy pass;
  whole-pilot mypy same57 old diagnostics. The full run was interrupted after601
  completed IDs; its tool handle/process were absent on continuation. Exact36
  remaining IDs ran on unchanged sources:33 pass,2 skips, one voice-watch failure
  plus its cleanup error. Combined637 covered:634 pass,1 fail,2 skips; NOT a green
  full run. Isolated failed case3/3 with ChatReasoner patched to fail if called,
  zero calls; failure remains unresolved. Original logs and manifest preserved.
- Compile/pip/isolated wheel build pass,43 package byte matches and actual ZIP
  parser/source/review/expiry smoke pass. Initial no-isolation packaging lacked
  bdist_wheel; first missing-wheel smoke and proper isolated rebuild recorded.
  Wheel SHA2b344587c2200b2096efa47603135febec767b7eadaa13f3ccb4b8ba7e77eafd.
  No runtime source changed after the native snapshot or package verification.

Record: docs/proposal-output.md; private proposal-empty/proposal-status-followup
reports/source ZIPs/driver and raw-action audits. Original control fixture and
changed effective full-Google envelope recorded separately. No provider writes,
real audio/Hume, consent, ingress, owner configuration change or spending.

Next: trace test_ignored_watch_is_bounded_and_has_no_transcript across its120
voice-select round trips, Store calls and handler cleanup; retain the original
voice-analysis stale-media case as a separate failure. Use bounded stage traces,
controlled local load and no model calls for watch isolation. Keep media freshness,
60s model budget, execution/approval/source/privacy fences. Do not spend another
broad model sweep on unchanged code; cold startup and40s repairs remain open.
Physical/carrier/native/Hume/human/crew/offline/scale gates stay separate.

## Active increment — stable catalog and compact proposal constraints

Implementation `152be44c786795f1f179c630a290198bfce55a2f` pushed/remotely verified on confirmed main.
Three Vault continuity notes saved/read back with prior content preserved. Full updated goal remains active/all A/B/C open. Owner Disabled,
SMS0/origin empty/$0/d36b563/original uncertain SMS/provider403 remain unchanged.

- SYSTEM v17 separates optional public catalog from scoped capabilities. Only
  proposal schemas govern wire/output-name validation; execution/canonical
  replacement/approval/dispatch checks are unchanged. SMS/voice derive maps from
  one connected-registry snapshot. Late host constraints follow untrusted history,
  precede fresh clock/latest owner turn and grant no permission. Company stays
  tool-free; unknown/changed/empty/invented scopes fail before HTTP.
- Type-aware JSON comparison rejects True vs1. Unique required constant tags
  permit small intersection filters; ambiguous tags retain complete constraints.
  Expanded wire schemas remain exact. Valid full/mail/equal/Company requests are
  byte-identical after hardening; calendar retains public prefix/wire and reduces
  late scope2041→264 bytes. No ordinary-chat reply table or model/provider switch.
- First14-request comparison had three-vs-eight-tool fixture-envelope mismatch;
  assertion/inputs/results preserved as diagnostic, not causal acceptance. Coherent
  same-registry reference reproduces mail2/2/status2/3 (first60s deadline).
  Candidate two cycles:mail4/4/status6/6, identical actual public prefix and
  gmail.send-only correction wire. First status requests13.729/14.038s versus
  reference60s; cached3697/evaluated230 tokens. Small sequential sample, no general
  speed/production claim. Sessions are distinct fixtures, not handset continuity.
- Coherent candidate calendar canary3/3, repeated calendar24/24, profiles4/4/date
  holdouts4/4. Verbose calendar parameter scope then2/4 (two correction deadlines);
  compact filter4/4/two runs, final-source native gate, create-only correction
  variants and fresh review. Scoped requests52.138/49.001s; whole-turn median
 43.144/p9553.089,n4. Near-budget latency is not voice acceptance.
- 78 managed model requests across four research processes:12 warmup/66 evaluated.
  Five native benchmark fixture seeds/two deterministic date repairs separate;
  injected request-construction checks are not neural calls. Four model wrappers
  exit0/ports closed/no forced stops. All errors, source ZIPs and audits retained.
- Final633 collected:631 pass/two existing scheduler skips,671.681s; ten new tests.
  Focused113 pass; final selector-focused50 pass. Six-file Ruff/format, changed
  reasoning/voice typing, compile/pip/build pass; whole mypy same57 old diagnostics
  in six files/38 modules (engine's existing diagnostic is unchanged).43 package
  matches/actual isolated ZIP scope/wire/source/review/expiry smoke pass. Wheel SHA
 64d440ec8b22602fa25812b1d841132ac07ee2638f4c10e4ef968572c5871eeb.
- No provider write, new consent, public ingress, real audio/Hume or runtime
  promotion/spend. Windows reports Intel UHD/no nvidia-smi on PATH; no Vulkan or
  usable-acceleration claim, driver change or purchase. Work spans Nov17/18; no
  power-policy change or attribution of measured timing to sleep. Prior concurrent
  voice stale-media case remains open, along with human/native/carrier/scale gates.

Record: docs/catalog-stability.md and new calendar_scope_threads_v1 fixture. Private
.vance/catalog-* artifacts include source archives, actual prefix/wire traces,
rejected comparison audit, valid-request equivalence, final tests/types/wheel.
Commands: focused unittest; full test_pilot*.py discovery; six-file Ruff/format;
reasoning/voice targeted mypy; whole-pilot mypy/normalized comparison; compileall,
pip check, pip wheel and actual -I wheel smoke. Owned signed CPU runtime/same
pinned Qwen only; no owner connector/worker in native proposal experiments.

Next: inspect measured output/prompt costs for the slow scoped calendar repair;
reduce discarded proposal prose without changing generated ordinary chat or
receipt-based replies, then run short output/scope controls before broad model
sweeps. Keep60s deadline and execution/approval/privacy fences. Continue bounded
voice timing/under-load diagnosis; no first-audio or human comfort acceptance.

## Active increment — operation schemas and voice-stage diagnosis

Implementation `102812c17f059b65831cd4cb9e355e28feb87bd8` pushed/remotely verified on main.
Three Vault continuity notes saved/read back with prior content preserved. Full updated goal stays active/all A/B/C open; $0, d36b563 baseline,
original uncertain SMS/provider403 and owner runtime restrictions remain.

- SYSTEM v16/same local Qwen: closed per-operation calendar.plan branches keep
  create free of update IDs, preserve exact update identifiers/requirements and
  reuse provider descriptions. Compact prompt day definitions expand to the
  exact wire contract; response_format remains fully expanded. No new execution
  authority, ordinary-chat reply tables or silent argument sanitization.
- Source checking separates date-bearing negation from unrelated negative event
  settings/non-temporal labels. Wrong raw day remains inspectable; host computes
  the reviewed date before approval. Prior approved payloads are never moved.
- Rejected v15 Friend16/24/profiles0/4/holdout4/4 preserved. Retained v16 canary3/3,
  Friend24/24 (two runs), selected profiles4/4, date holdouts4/4, mail controls3/3.
  Status2/3: first full-catalog read after scoped mail correction reaches60s;
  next two pass. That transition remains UNACCEPTED. Catalog/cache explanation
  is an inference, not a proved cause. No budget/permission/deadline relaxation.
- 74 actual neural requests across v15/v16: five startup/69 evaluated; four
  deterministic calendar repairs and one injected status seed separate. Two
  owned wrappers exit0/port closed/no forced stop. V16 startup prompt3819 vs
  v15 5064 tokens (-24.6%); text construction16704 vs21485 bytes (-22.3%). V16
  Friend text median23.161/p9527.127s,n22; one short concurrent synthetic trace.
  No clean-load speed, first-audio, human or scale acceptance. Startup still slow.
- Reproducible ops/benchmark_voice_stages.py traces synthetic capture/analysis/
  account/session/client stages, bounded numeric rows and source hashes, never
  real audio/scores. Three loaded tests pass (24 frames,max entry age440ms);
  three idle pass (24,max110ms). Original full-suite stale-media failure remains
  unreproduced/unresolved. CLI output is exclusive; skipped fixtures cannot pass.
- Final623 collected:621 pass/two scheduler skips,531.304s; eight new tests;
  focused97 pass. Six-file Ruff/format, targeted three-file typing, compile/pip/
  build pass. Whole mypy same57 old diagnostics in six files/38 modules.43 package
  byte matches/actual ZIP schema/source/review/expiry smoke pass. Wheel SHA256
  802093f93253200cd33632a3f755c996e201b10bdc741f2a11fb251477f14546.
- Native source ZIPs/at-start hashes verified; current pilot matches v16. Owner
  Disabled/SMS0/origin empty, original uncertain SMS/403 preserved. No provider
  write, new consent, live audio/Hume/ingress, runtime promotion or spend.

Record: docs/calendar-operation-schemas.md. Private .vance/calendar-schema-* and
voice-stage-* artifacts hold rejected results, actual neural requests, source
archives, stage traces, final tests and wheel evidence. Commands: focused unittest,
full test_pilot*.py discovery, six-file Ruff/format, targeted mypy; whole-pilot
mypy with normalized baseline comparison; compileall/pip check/pip wheel;
-I wheel smoke and public benchmark_voice_stages.py (fixture only).

Exact next step: controlled mail-correction→status catalog-switch experiment.
Keep stable public catalog text separate from scoped proposal grammar/late host
constraints, preserving canonical-replacement/dispatch/permission checks and the
60-second budget. Run short transition controls before a full sweep. Continue
voice-stage timing diagnosis without weakening media freshness or claiming a
human/carrier result. Handset/native/Hume/human/offline/scale acceptance stays open.

## Active increment — calendar intent and dispatch proof

Implementation `14e14cc9d809fd9c24243163daf8fd6cac0602c2` pushed/remotely verified on confirmed main.
Three Vault continuity notes saved/read back; original content preserved. Full updated goal remains active; Batches A/B/C stay
open. Research baseline d36b563, original uncertain SMS and HTTP403 are preserved.

- Shared SMS/voice model registry now offers calendar.plan for supported temporal
  calendar operations. SYSTEM v14 asks the same local Qwen for symbolic days;
  host compiles local dates/offsets and DST folds/gaps from the authenticated owner
  source. No model execution authority, extra confirmation inference or new
  ordinary-conversation reply table. New module is packaged in the existing app.
- Raw intent, source anchor/hash, conservative reference, exact outgoing payload,
  approval/review digest and provider result remain separate. Save/approval and
  each dispatch boundary check provenance/freshness. Midnight/restart does not
  move a saved date. Source mutation/deletion/default-zone change/24-hour age
  blocks the new contract. Legacy frozen journals remain untouched. Exact SMS
  approval still gates voice; existing text standing grants remain scoped.
- Cancellation after durable issuing now persists an account/task fence, blocks
  later writes/retries and reports uncertainty rather than claiming undo.
  Tests cancel before HTTP (zero effects), and after provider acceptance (one
  event, uncertain, explicit GET-only reconciliation, no duplicate create).
- Actual signed CPU/Qwen v13 baseline Friend15/24, selected profiles4/4. V14
  Friend22/24, selected profiles3/4. Remaining three failures: create proposals
  include update-only empty event_id/etag, rejected before an executable action.
  That path is NOT accepted. Hardened source holdout4/4 over two runs.63 actual
  neural requests total (six startup/57 evaluated); first startup in each run
  reaches its deadline. All three wrappers exit0/port closed/no forced stops.
  Friend v14 text median24.874s/p9535.405s,n22; holdout24.070/25.314s,n4. These
  are not first-audio/human/clean-load speed results. Source ZIPs/hashes preserve
  evaluated versions. Recorded-plan replay28 turns preserves22/24 and3/4 with
  zero new neural/provider calls; replay timing is not inference performance.
- Conservative source cross-check does not infer through negation, competing
  dates or unquoted labeled payloads. Owner quotations/addresses are data; model
  fields cannot mask instructions. Initial five failing negative assertions and
  the correction-default regression are preserved. A source parser is not a
  universal semantic guarantee; absolute dates, zones, contacts and multilingual
  interpretation still need measured coverage and exact review.
- Final idle615 collected:613 passed/two existing scheduler skips,407.868s.
  New25 calendar tests plus two grader tests. Earlier concurrent run has one
  stale-media voice failure/778.145s; affected idle15/15 in16.312s. Keep the
  failure and load limitation; production media guards unchanged. Initial
  fixture/schema failures and v13 full607 pass are preserved separately.
- 13 changed Python files pass Ruff/format; compile/pip/three-module mypy pass.
  Whole mypy retains the same57 normalized diagnostics in six files (38 modules).
  Wheel builds; all43 pilot Python/HTML/JS sources byte-match; actual isolated
  ZIP import verifies source/review/expiry. Wheel SHA256
  0c1c932ddf7818c368c196c051191cfaec541019fc7007ad7f8cd24fc46fba4c.
- Owner Scheduled Task Disabled/root config SMS0/public origin empty; no runtime
  promotion, provider write, new consent, ingress, live audio/Hume or spend.
  Full handset/native messaging, voice comfort/latency, Hume and scale gates stay
  open. No relevant power event was returned in the bounded trial-window query;
  sleep is not an established cause of the concurrent QA failure.

Commands/evidence: docs/calendar-intent-contract.md; fixtures/calendar_plans_v1.json
and calendar_plan_holdouts_v1.json; private .vance/calendar-plan-* reports/source
ZIPs, wheel and regression logs. Actual inference uses the existing pinned signed
runtime/weights with isolated local config, no owner connector. Commands:
`python -m unittest discover -s prototype/tests -p 'test_pilot*.py' -v`, changed-file
Ruff/format, three-module mypy, whole-pilot mypy/normalized comparison,
compileall/pip check, pip wheel --no-deps and actual -I wheel smoke.

Exact next step: make calendar planning schemas operation-specific so create
cannot emit update identifiers; rerun the same frozen cases and compare exact
saved payloads, then continue voice/load integration. Do not accept/discard
unknown fields to make model scores green. Preserve every live/provider gate.

## Active increment — history reuse and host calendar facts

Implementation `d0241492fc27d5c71cc6859ce51a384c3ee08a2d` pushed/remotely verified; three Vault notes
updated/read back. Private clock index verifies source/report/artifact hashes.
All owned trial processes stopped; owner runtime/config unchanged.
Full expanded goal remains active: all33 requirements and Batches A/B/C open/$0.

Revalidated clean main/origin, working agreement, actual stopped runtime and completed
historical agents after the status-only turn. SYSTEM v12 retains explicit history/
memory, puts fresh host clock after retained history/before the latest owner turn,
and supplies local date/weekday/time/offset plus host-computed tomorrow and UTC.
Invalid/naive/overflowed clocks fail before inference. No dialogue phrase table,
new model call, fine-tuning, provider switch or execution authority. Optional bounded
numeric provider metrics separate prompt/cache/output from host transport timing.

Controlled v10 experiment: three reference long-history completions median50.453s;
five warmed candidate completions6.750s, prompt evaluation927→41 tokens. This is
historical v10 component evidence, not final v12/general/first-audio speed. Standard
SMS13/13 on both layouts: medians11.555/11.210s, p9551.395/56.985s (candidate worse).
Three-profile voice23/24 includes one real standby-rejected science turn/no action;
all9 independently changed task states pass. Seven dialogue/correction cases7/7.
V10 then failed both local-date/tomorrow probes, including a one-day-late proposal.
V11 fixed Chicago but repeated a wrong New Year proposal twice (12/14). Preserve
all failures; none dispatched. V12 supplies tomorrow explicitly:14/14 clock cases
over two runs, changing-state3/3 and exact recipient correction2/2. Public frozen
calendar_clock_v1 fixture matches both recorded repeats.115 counted neural calls,
eight startup requests and24 separate injected setup decisions;0 provider writes.

Final588 collected:586 passed/two existing skips,151.603s/no ResourceWarning. Initial
full run had3 failures/1 error in voice-analysis fixtures; isolation reproduced the
round-trip-paced synthetic capture problem. Test source now schedules100-ms frames
independently; production stale/consent/expiry guards remain unchanged. A paced run
crossed another real standby and failed; preserved. Healthy focused15/15, then full
verified pass. Four-file lint/format/compile/pip and changed-module mypy pass; whole
mypy same57 diagnostics/six files/37 modules.42 package byte matches/actual isolated
ZIP local-date/readiness/control checks pass; wheel SHA
b1d68c917749ea3fb9f5c5bfaddab0a64ac96dab4f18511e90800c760136f374.

All four trial wrappers exited0/ports closed, no forced wrapper stops. Owner task
Disabled/root pilot.local.json SMS0/public origin empty; original uncertain SMS hash
and distinct403 preserved. No runtime promotion, power-policy change, owner work,
live mic/Hume/carrier/native messaging/public ingress or spend. Details/commands/
evidence limits: docs/prompt-cache-latency.md and private clock evidence index.
Next: host-resolved relative-calendar arguments and dispatch-time freshness checks,
without silently changing approved absolute payloads. Broader temporal expressions,
cold startup, audio targets and all live/native/human/scale gates remain open.

## Active increment — inference readiness, lifetime and independent work

Implementation `2ef90abac931433c72f2d6d34aa135737ddeedf6` pushed/remotely verified;
three Vault notes updated/read back. Private readiness index verifies82 source/
report/artifact hashes; both managed trial databases have0 accounts/tasks/usage.
All owned trial services stopped, owner task remains Disabled/config unchanged.

Prior turn was progress at926f0c5/checkpointe68f73e. Clean main/origin, full scope,
applicable instructions and stopped owner runtime revalidated. All33 requirements
and A/B/C remain open; goal active/$0.

Managed startup now distinguishes transport from validated inference. One bounded
synthetic probe worker (no owner history/tools executed) publishes instance/key-bound
fresh proof; generation/identity/transport/poll-gap checks discard old success.
Supervised reasoning checks proof before/after a request. Worker and independent
authorized work remain available; only model-dependent SMS waits, without consuming
retry/inference quota, with one parent/context-fenced acknowledgment. Voice/controls/
offline routines remain usable. Absolute mono/wall request lifetime spans headers,
body and validation; owned SMS/voice share bounded incremental SSE and close handles.
Actual UTC/stage metadata separates host suspend from model time. SYSTEM v9 moves
the shared catalog before profile settings; no new execution authority or training.

Actual signed/Qwen empty-account runtime: final readiness107.422s after one expired
probe/one27.797s success; worker alive before proof. Guarded synthetic mail-state
conversation3/3. Prior prototype's three-profile23/24 includes an eight-minute real
standby gap rejected without accepting a partial plan. Its worker-held startup policy
is superseded, raw evidence/source retained. Independent local-reminder executor
works with injected approval/model unavailable, no provider call. Exact evaluated
neural requests27; total requests at least32 because reset probes lack a cumulative
counter. No speed/first-audio/human/carrier/Google/scale acceptance claim.

Final580 collected:578 passed/two existing scheduler skips,500.096s;19 new tests.
Initial579 had one stale coordination fixture failure/socket warnings, preserved;
final has no ResourceWarning. Lint/format/compile/pip/PowerShell parse and targeted
mypy pass; whole mypy same57 diagnostics/six files/37 modules.42 pilot package byte
matches and actual isolated ZIP readiness/control smoke pass; wheel SHA
93ee331d2707228b4c69ea94bcbac38381937aa0263ffd85869d97f519c1bd51.

Both owned trial stacks stopped cleanly; root owner task/config/SMS0/public origin,
uncertain SMS journal and distinct403 preserved. No power setting or provider change,
owner work, live mic/Hume/public ingress or spend. Details/commands/evidence limits:
docs/inference-readiness.md. Next controlled latency/voice continuation against the
same whole turns; startup and audio targets and all live/native-channel gates remain.

## Active increment — real model status and deadline classification

Implementation `926f0c5d6b79ca46efc908ccf8530843e4ef4cd5` pushed/remotely verified;
three Vault notes updated/read back. Private status-threads evidence index verifies
78 source/report/artifact hashes and83 actual model requests. Root ignored
`pilot.local.json` rechecked: SMS0/public origin empty; task Disabled/no owned ports.

Previous turn was progress at114193a/checkpointce81e42. Clean main/origin and stopped
owner runtime revalidated; historical collaboration agents are completed. Full
goal active/all33 requirements and Batches A/B/C open.

Actual Qwen evaluation now runs through shared SMS/voice against independent
synthetic task/receipt fixtures. Versioned SYSTEM v8 addresses observed status
denials and positive/negative outcomes inferred from old replies, without adding
phrase routing or executable authority. v7 baseline20/26; v8 same suite23/26, all
completed responses pass. Three v8 transport errors overlap Windows standby/
hibernate/resume; preserve them rather than claiming measured startup latency.
Unseen wording across three voice profiles23/24; all9 pending→uncertain→verified
observations use the correct current record. The failing first Robotic stream
reproduces once in3 diagnostics, partially emits the right tool but never finishes;
the next two pass. No partial reply or work effect is accepted.

An actual failing regression shows valid SSE after an expired deadline mislabeled
as malformed output. Fixed category only; retry policy and strict plan boundary
unchanged. New benchmark preserves raw context/plans, SQL, safe error categories,
source/fixture hashes and deliberate grader mutations.83 actual model requests,
41 fixture seed calls; provider writes0/$0. All owned wrappers stopped, health
false after cleanup; owner task/config/SMS0 and uncertain SMS/403 preserved.

Final561 collected:559 passed/two existing scheduler skips,420.336s; six new tests.
Benchmark5/5/reasoning22/22, lint/format/compile/pip/two-module mypy pass; whole mypy
same57 old diagnostics. Final wheel41 byte matches/actual isolated ZIP smoke pass;
SHA5cbf72362f36a7cccba4b169d4204df621fb99198d4ec1cd9f8fce5f962cb9a4.
Raw failures, v7 source map/v8 evaluation ZIP and final package remain distinct.

Architecture assessment for the owner: the shared one-person pilot core is largely
implemented. Logic reliability and the full live path remain unaccepted; native
iPhone channels, actual calls/Hume/human evaluation and production scale need
additional integration/engineering. No completion percentage or scale proof is
claimed. Next: actual UTC timing, model readiness and deadline/stale-work behavior
across host sleep/resume. Detailed commands/results/limits: docs/status-model-evaluation.md.

## Active increment — model-selected status and trusted runtime trial

Implementation `114193a65646424eb57335dc3bac0f1f75cdfa42` pushed to main and
verified against `git ls-remote`. Three Vault continuity notes updated/read back;
private status-tool evidence index binds source, reports, runtime signatures and
wheel hashes. Previous raw journals/reports remain intact.

The previous owner-architecture clarification turn made no source changes. This
continuation revalidated clean main/origin, applicable instructions, full goal and
disabled owner worker, then implemented the next independent model-layer step.
All33 requirements and Batches A/B/C remain open; the full goal stays active.

Natural status questions now reach the foundation model and can select the closed
internal task.status capability. Removed the natural-language phrase table. The
host resolves owned/current-epoch/context-safe saved tasks and correction lineage,
asks on ambiguity, validates selector arguments and renders receipt/state facts.
Model prose cannot assert the outcome. No action/approval/provider request is
created; executor rejects a persisted internal read. Literal STATUS <id> remains
available without inference. Company mode remains work-isolated. Versioned SYSTEM
v7 explains saved status versus a fresh provider read.

Ten new tests; final555 collected:553 passed/two existing scheduler skips,161.986s.
Focused status27/27, reasoning21/21. Ruff lint/format, compile, pip check and targeted
mypy on three modules pass; full mypy same57 existing diagnostics/six files/36
modules, compared after normalizing line numbers. Engine's old typing diagnostic
remains. New wheel41 source byte matches and actual isolated ZIP shared-voice/tool
smoke pass; SHAe2a76ecc4a83fde6d822bc0d038675e12e64977d80a6c6993ffaa044743fe7e5.
Both failed focused fixture runs are preserved, not described as live-model tests.

The official Ollama v0.40.16 portable archive matched its published SHA;32 CPU
files extracted,all28 executables/DLL signatures Valid/Ollama Inc. The signed
bundled llama-server runs version/help and the existing run_model wrapper with the
same Qwen GGUF/auth/offline/no-agent/no-webui/no-MCP/no-autoload flags. Isolated
readiness12.328s, unauthenticated models401. This avoids changing Windows policy or
altering/retrying the blocked original DLL. No Ollama server, installer, startup
service, owner configuration, connected provider, microphone or paid service is
activated. Actual frozen dialogue benchmark uses synthetic accounts and saves raw
plans/state separately from injected status tests:25/28 automated checks,24 model
requests. First observed greeting ProviderError at60.534s (category not captured);
two identity failures are the preserved VANCE-versus-Vance case-sensitive fixture.
Exact proposals/corrections/recipients, ambiguity and thread checks pass both runs.
Successful model reply-text n23 median8.581s/p9525.026s; not audio or cold/warm proof.
Wrapper exited0/readiness false; no owned service listeners after cleanup. No live
provider/owner writes; full details in docs/model-selected-status.md/private reports.

Next: real model-selected status threads with independently seeded work/receipts,
then measured interpretation/first-turn failures and runtime promotion gates. The
owner task stays Disabled/SMS0; original uncertain SMS and distinct403 remain.
Handset/native/call/Hume/human/scale acceptance is still open. No money spent.

## Active increment — model-backed dialogue, context handoff and abrupt recovery

Implementation `5753de71b72d0359bd93b73ee410d5d9533630ac` pushed to main and
verified against `git ls-remote`; private `dialogue-evidence-index.json` binds
source/artifact hashes and preserved failures. Full
goal active/all A/B/C open. Previous goal turn was progress: receipt/status guards
were pushed at f86d6cd/checkpoint c8f1398 with explicit normal→company ordering gate.
This turn verified clean checkout/origin and disabled runtime before editing.

Owner clarified VANCE must wrap a general model, not scripted dialogue. Updated
authoritative goal accordingly. Existing configured base remains local Qwen; no
foundation training/fine-tuning or new API/provider is claimed. Removed social
greeting/named-thanks/identity shortcuts from ordinary runtime; reasoner/profile/
history now produce their wording. Explicit endings/controls, arithmetic/clock and
critical receipts remain deterministic. Guard v2 and correction presentation now
preserve full model clarifications, names/time/address punctuation and multiple
question scripts, removing the English question-opening whitelist/extraction.
Exact reference SMS remain examples/previews/evals. The bounded prose guard is not
a semantic guarantee; actual model quality remains unverified while DLL is blocked.

Five initial context tests exposed4 failures: normal status could survive company
activation, late ack could save an unheard tail after on/off, and old normal input
could be rebound into private company. A separate signed phone fixture exposed
cached old text emitted in TwiML. New normal_turns metadata binds generation once,
aliases conversation-derived output and fences legacy unbound conversational replay
across recorded transitions. Returning to normal never revives an old generation.
SMS proposal transaction checks context before saving a late plan. Phone runtime
supplies read-only reply_authorized(sid,sequence) to the adapter before caching and
emission; stale/read-failed cache clears and a fresh turn remains usable. External
already-approved actions/journals/independent notifications are not cancelled.

Actual authenticated loopback WS: simulated3-character played prefix, cross-channel
switch, context notice/RAM cleanup, late full ack rejected and company game resumes.
SQL retains only the heard prefix,0 action tasks. Initial new test omitted required
complete field; protocol correctly rejected it, fixture fixed without weakening it.
No acoustic/native/human/carrier acceptance. The phone guard cannot retract audio
already submitted to a carrier.

New public probe performs6 actual os._exit(23) child crashes (3profiles×2runs/3
correction phrases) after accepted API ID journal and before verification. Independent
file-backed synthetic mailbox and real GoogleConnector/encrypted journals/shared
worker recover through existing correction-initiated read-only reconciliation.
All recovery requests GET; exactly1 To/Subject/body-matched send/1 original action,
no replacement recipient/effect, original task verified from saved receipt. Context
switch rejects stale ack while work survives. Callback-before-local-acceptance,
duplicate/contradictory/wrong-ID ordering stable; late acceptance cannot overwrite
delivery. Notification delivery never establishes Gmail recipient delivery. No
actual provider/network/model/SMS adapter is attached; synthetic fixture only.

Fourteen new tests; final545 collected:543 passed/two existing scheduler skips,
156.441s. Initial540 run had2 failures/28 errors from fixtures relying on the removed
social shortcuts. Harness now uses an explicit conversational fixture reasoner;
cancellation recovery uses factual controls to avoid its deliberately action-producing
reasoner on a new unrelated greeting. V3 synthetic claim/dialogue156/156 preserves
model questions; old V1/V2 reports unchanged. Current factual-only18/18 median44.838/
p9575.495ms,n18 during tests,0 model calls; no conversational/first-audio latency claim.
Nine changed modules pass mypy; full same57 normalized existing diagnostics/six files/
36 modules. Lint/format/compile/pip/build pass;41 package byte matches and actual
isolated ZIP model-routing/context/phone/assets smoke. Wheel SHA256:
`9609afe462301a5d5742ea3c7d68e93ee56b96ed04e7585d69d9da77017967f9`.

Reproduction/contracts/limits: docs/model-backed-continuity.md. Private handoff
baseline/phone/regression/type/build/package logs, recovery-matrix-initial.json,
dialogue-claims-v3.json and dialogue-facts-only.json are source/artifact indexed.
No JS changes, signing-policy bypass/model retry/replacement/provider switch, owner
provider write, microphone/live Hume/call, public ingress or spending. Owner task
Disabled/SMS0/public origin empty/original uncertain SMS hash/recorded403 preserved.
All live/model/semantic/native/human/scale acceptance gates stay open. Exact next:
model-selected internal task.status with account/context/receipt checks, then
legitimate trusted-runtime feasibility and same-suite real-model evaluation when
permitted; do not grow ordinary phrase tables or claim current fixtures are the AI.

## Active increment — receipt-grounded status and actionless reply boundaries

Implementation `f86d6cd605c18680cfdffdbf8b25f51a530157ff` pushed to main and
verified against `git ls-remote`; private `claims-evidence-index.json` binds final
source/artifact hashes and preserved failures. Full
goal active/all A/B/C open. Previous goal turn was progress: shared exact replies
were pushed at b66ace2/checkpoint e0a617b, with actual model startup blocked by
current host signing policy. This turn reused the environment/receipts/tests and
verified clean main/origin and disabled owner runtime before editing.

New `work_status.py` reads only owned/current-epoch/unblocked normal-context action
records, with bounded recent host links/correction lineage or explicit task ID.
Natural ambiguity asks for an ID rather than choosing a recipient. SMS/local voice/
signed phone baseline distinguish proposal/queue/issuing/uncertain/failure/cancel;
verified labels alone cannot supply outcome facts. Existing receipt validation
checks provider/scope/recipient/time, and saved proofs disclose no fresh provider
check. Google Sent-folder evidence never establishes recipient delivery. Exact
timestamps/IDs stay structured. No model/provider call, approval, dispatch, retry,
reconciliation or external cancellation is caused by a status lookup.

New `reply_guard.py` shares actionless prose presentation across SMS/local/phone/
company. Recognized work requests retain focused clarification only, or truthful
host fallback scoped to this reply; generic conversation retains a lexical defense
against common unsupported results/progress/promises/delivery/JSON/Unicode claims.
Quoted language examples and ordinary replies remain usable; profile/channel
settings stay independent. No raw rejected prose in conversation or routine logs,
no second model call/authority. This bounded intent/lexical layer is not a semantic
proof; broader model/intent/language/creative/human evaluation remains unverified.

An epoch-after-status-lookup test exposed a stale SMS reply persistence gap. Moving
the check only into Store.current did not close it; preserved failed test proves
that. Store.finish's existing conversation transaction now rechecks enabled/current
epoch/live lease before saving reply/queuing SMS. Stale work cancels; external action
journals/completion are unchanged. Corresponding voice result is generation fenced.

Original V1 synthetic20×3profiles×2channels baseline48/120 exposed72 unsupported
replies/history entries; initial guard120/120. Original files/reports preserved.
V2 adds2 implicit-success cases and useful-question extraction; final132/132 with
0 actual inference/provider writes/action tasks/dispatch. Stronger grader rejects
even a warning-prefixed raw leak and checks substring absence in full SQL history.
These are synthetic injections, not owner handset exposures. Seventeen new reply/
evidence tests plus one signed/PIN phone test; actual GoogleConnector/in-memory
mailbox fixture requires exact approval, sends once, grades To/Subject/body and
then status across SMS/voice without extra provider/model calls. No live write.

Final531 collected:529 passed/two existing scheduler skips,131.362s. Initial530
passed528/two skips before work-contract strengthening; subsequent531 run exposed
one obsolete expectation for mixed-work arbitrary prose. Updated test now checks
the reasoner was called, no proposal and host fallback. Final green rerun preserved.
Six changed modules pass targeted mypy; whole package same57 normalized existing
diagnostics in six files,36 modules. Lint/format/compile/pip/build pass;41 packaged
Python/HTML/JS byte matches and actual isolated ZIP imports/assets smoke. Wheel SHA:
`9119943eebabe66d853b644a8b2b70e5df68fd3713e431f43d08f71384272102`.
Post-regression leak-grader assertions pass in the17-test focused suite.

Reproduction/contracts/limits: `docs/receipt-grounded-replies.md`. Private
`claims-{baseline,initial,frozen,verified}.json`, targeted/regression logs, mypy/
package/build reports and evidence index bind sources/artifacts/pushed commit.
No JS changes; previous ASR/acoustic/human/provider evidence is not relabeled.
Owner task Disabled/SMS0/public origin empty; original uncertain SMS hash/recorded
403 preserved. No local-model retry/security bypass/replacement/model switch,
owner/provider action, real mic/Hume/live call/public ingress or spending. Existing
trusted-runtime dependency still blocks actual Qwen evaluation. All handset/native
messaging/call/Hume/human/semantic/scale gates stay open. Exact next independent
step: acceptance→crash→read-only reconciliation→status with independently graded
inbox state, duplicate/out-of-order callbacks and interrupted/late reply ordering;
include normal→company handoff during a status reply as an unverified context-
transition case rather than inferring it from the account-epoch race test;
rerun actual-model suites only when the trusted-runtime dependency clears.

## Active increment — exact local replies and real model startup evidence

Implementation `b66ace24e44ce0b2bf3b5b7b36954b987bcc563e` pushed to main and
verified against `git ls-remote`; private `reply-evidence-index.json` binds final
source/artifact hashes and preserved failed startup/earlier timing runs. Full
goal active/all A/B/C open. The previous conversational scale explanation changed
no implementation state; this turn revalidated the checkout/origin and progressed
the requirement12 shared reply path. Existing Mac access is available later for
a personal test; no production native-channel or load acceptance is implied.

`quick_replies.py` answers whole greetings/name/identity/local-clock/bounded binary
arithmetic across SMS/local browser voice/phone baseline. Exact fractions avoid
floating point; ambiguous compact dates/ranges and mixed actions fall through.
Correction preflight and company controls/mute precede local answers. Profiles and
channel overrides retain identical facts/authority, independent voice settings and
exact reference SMS fixtures. Clock source/timezone/UTC/local offset stay in
structured evidence. No personal facts, execution authority or extra model calls.

Public `ops/benchmark_voice_replies.py` runs real LocalVoiceSession and complete
SQL state in temporary synthetic accounts with no connector/worker. Same suite
supports actual loopback inference when the runtime works; it preserves raw plans,
failed attempts/state, exact recipient/payload/approval and old-proposal cancellation.
Full acknowledgments are simulated; no acoustic/browser/ASR transport timing here.
Wrong-recipient/timeout/invented-completion grader tests remain synthetic models.

Final actual deterministic54/54 (6cases ×3profiles ×3runs): input→reply-text
median32.991/p9536.533ms,n54,0 model calls/tasks/usage. Initial32.551/38.082ms and
concurrent-test52.822/69.710ms runs are preserved, not a model speedup claim.
The prior verified32.617/38.369ms run also remains; release reporter separates
failed attempt time from successful reply time, with four focused tests passing.
No first intelligible audio, human hearing or scale proof. Fifteen new tests;
final513 collected:511 passed/two existing scheduler skips,118.696s. Initial508
regression had2 obsolete model-greeting test assumptions; tests now exercise fast
replay history and an actual model-required retry question. After compact-date
review, final regression reran. Five changed modules pass targeted mypy, whole
package same57 normalized existing diagnostics in six files,34 modules. Lint/
format/compile/pip/build pass;39 package byte matches and actual isolated ZIP
import/assets smoke. Wheel SHA256:
`593ff0fe7ec1c61769c95bc14a35d0a4f3d0b0648ceceedd0fc7a3169badc1ba`.

Actual pinned Qwen/llama baseline did not start. Two model-only wrappers terminal;
native --version exits0xC0E90002 and Windows Code Integrity3033/3077 identifies
Smart App Control rejecting llama-server-impl.dll under current signing policy.
Executable/GGUF hashes match existing pins. No successful model HTTP request,
warm/cold result, security setting change/bypass, replacement, model switch or
paid dependency. Exact dependency: a runtime/DLL trusted under current host policy
with provenance and the same approved model/configuration. Historical5–32s probes
are not relabeled. Preserve private failed startup directories and policy events.

Reproduction/results/limits: `docs/quick-reply-latency.md`. Private evidence:
`reply-deterministic-{initial,frozen,verified,release}.json`, `reply-model-policy-evidence.json`,
`reply-baseline*`, `reply-regression-{initial,frozen,verified}.txt`,
`reply-mypy-frozen.txt`, `reply-wheel-verified`, `reply-package-verified.json`;
the private evidence index binds source/artifact hashes and pushed implementation.
No JS change; prior source-VM/phone-audio/listening results remain distinct.

Owner task Disabled; SMS0/public origin empty/owned model ports idle. Original
uncertain SMS SHA0748d056… preserved, outbound403 unresolved; no owner/provider
write, mic/live Hume/account activation or spending. Next independent work:
receipt-based actionless-model completion/work-promise handling across SMS/voice;
rerun actual shared model suite only once the trusted-runtime dependency clears.
All handset/native messaging/live call/Hume/human comfort/scale gates stay open.

## Active increment — whole-turn timing and patience

Implementation `f7e59ef9d49980574ec9d344d8ffb2c4fad784e2` pushed to main and
verified against `git ls-remote`; private `.vance/turns-evidence-index.json` binds
final source/artifact hashes, full-state checks and timing failures. Full goal active/all A/B/C
open. Previous turn was progress: local speech timing and its false-intent limits
were pushed at db2468b/checkpoint c415047, not accepted voice.

New `voice_endpoint.py` provides bounded ASR-based end suggestions. Experimental
automatic finish asks the server before flushing; matching capture/check/cursor
and speech-revision fences reject stale decisions after resumed words. Recognizer
settling/unfinished English phrases can add bounded waiting; explicit patience
and manual Finish override it. Quiet recognized speech gets a lower activity floor.
There is no transcript rewriting, permission grant or external-task cancellation.
The activity detector remains shadow-only. The status-only “I'm still working on
your reply” is tied to a real generating request/generation after2 seconds, and
replacement/Stop rejects obsolete output. It is not an external-tool update.

A new reproducible Node source-VM browser/worklet connects to actual authenticated
loopback WebSocket/Vosk/optional activity, with a temporary account/Store and
injected reply. Frozen c415047 client source supplies baseline. Eighteen audio
cases/19 sessions include repeated clean/quiet/1.4-second-pause cases, ordinary
hesitation, keyboard noise, explicit500/2000-ms settings and a2.2-second reply delay
with progress/replacement. The complete38-row SQL history verifies all18 simulated
two-character prefixes and no unplayed tail,0 tasks/LLM-usage rows. Initial
24-row history exports were inadequate; grader/tests were fixed and the full run
repeated. All earlier reports remain preserved. The raw timing label was also
corrected to capture_start_to_reply_ms, with older files unchanged.

Current/default8 runs have0 false cutoffs/manual fallbacks. Baseline long-pause
cutoffs2/2 and quiet manual fallbacks2/2 are preserved. Source end→finish: clean
959→1395 ms (n2/mode), quiet manual→1159 ms (n2), long pause cut1239 ms early→1261 ms
after end (n2), original hesitation1057→1325 ms(n1), keyboard2611→2695 ms(n1). The
clean436-ms cost is a regression, not a speed win. Removing a redundant timer
reset improves quiet1459→1159 ms versus the preceding intermediate run. Explicit
500 ms still cuts the long pause1739 ms early; explicit2000 preserves it with
2061-ms end delay. A complete question ending in a preposition also gets an
unnecessary hold. All these limits remain; automatic modes stay off/unaccepted.

Actual finish-send→fixture-reply median53.95/p9577.05 ms,n8 is ASR flush/local
transport/fixture work, not model/synthesis or first intelligible audio. Playback
callbacks/acknowledgements are simulated. No actual Qwen response, tool wait,
connector action, carrier call, follow-up text, human comfort or native UI proof;
the prior CUA final recheck remains unverified after its URL-confidence safety
stop. Defaults already spend/exceed the one-second first-audio budget before
synthesis. Existing700–900-ms interruption and speaker/echo ambiguities persist.

Frozen498 collected:496 passed/two existing scheduler skips,113.320 s. Eighteen
new Python tests/50 source-VM groups (13 capture,15 voice,eight recognition,five
activity,nine new endpoint) pass. Ten-module mypy/lint/format/compile/pip/build
pass; full mypy retains57 normalized existing diagnostics in six files,33 modules.
All38 packaged Python/HTML/JS files byte-match; actual isolated ZIP import verifies
endpoint/explicit settings and three assets. Wheel SHA256:
`8bd937caeacb866aeffd83c868e39e175830c07b752f6377bd815cb4605a71d2`.
The final run's18 activity workers clean up with0 stale inputs and2,788 local VAD
windows. Research-only ws8.23.0 is registry-integrity checked/pinned; no Node or
owner environment upgrade. The private ready token is not printed/committed.

Commands/evidence/limits/next: `docs/voice-turn-timing.md`. Private definitive run
`.vance/turns-frozen` holds client/server/cases/frozen-baseline source; earlier
initial/verified/final runs stay preserved. Additional logs: `turns-regression-verified.txt`,
`turns-mypy-frozen.txt`, `turns-js-frozen.json`, `turns-wheel-frozen` and
`turns-wheel-smoke-frozen.json`. Evidence index binds hashes to remote commit.

Task Disabled, SMS0/public origin empty, owned helpers/listeners stopped. Original
uncertain SMS SHA and recorded403 untouched. No real owner changes/deletions,
connected-service/language-model calls or spending. Next: compare actual existing
local-model and deterministic response timing using these same boundaries and
permissions; preserve latency costs/cutoffs and live/Hume/native/human gates.

## Active increment — local speech timing beside recognition

Implementation `db2468b4be9d91dc916d432d94cc86b5423d7a5e` is pushed to main and
verified against `git ls-remote`. Private `.vance/activity-evidence-index.json`
binds the final source/artifact hashes and semantic failures. Full goal active; all
A/B/C remain open. The previous turn was progress: recognition-confirmed capture
and explicit counterexample failures were pushed at e9a7e47/checkpoint643cc5f.

New optional `voice_activity.py` verifies a pinned local Silero ONNX graph before
loading on CPU, with independent recurrent state per capture. Model/notice bytes
and original Git blob hashes were checked. Runtime has no downloader/remote
fallback. Explicit setup and `--activity-model` enable shadow timing; default off.
Optional packages are isolated in `.vance/activity-env`; owner `.venv` still has
neither NumPy nor ONNX Runtime and no owner config/preference was changed.

The bounded worker holds3 frames/8 observations, checks binding/sample/time
continuity and source freshness before inference, after inference and at delivery.
Old/blocked workers prevent replacement rather than accumulating threads. Failure,
backlog or expiry disables timing only; ASR/text/priority mute remain available.
Raw audio/scores/state never enter durable memory/default logs. The browser
accepts only current-capture shadow timing, bounds export to100 records without
audio/scores and clears these on private-context erase/exit. Shadow metadata has
no playback/generation/action authority. Recognition still decides interruption.

On the same seven synthetic waveform hashes, four fixed settings (.5/.8 probability
threshold crossed with96/160-ms sustain) all flag backchannel/assistant echo as
interruption intent:2/7 failed outcomes each. The96-ms policy detects intended
speech at256/224/192/256 ms (median240/p95256,n4), ignores seeded noise, and retains
both unwanted speech detections. These are source windows, not acoustic stopping
time or proof of the roughly300-ms interruption target. The recognition gate
still takes700–900 ms; previous identical-waveform speaker/repeated-reply failures
remain. Automatic voice modes remain off and **unaccepted**.

Final real graph benchmark: constructor/import217.91 ms and first inference0.838 ms
(n1 each), warm window median0.168/p950.208 ms,n700. Independent state, short-window
rejection/no padding and zeroed close state are verified. Actual loopback adds real
Vosk + shadow activity to10 PCM/four phone cases; all retain exact heard prefixes,
reject late full acks and create0 tasks/language-model usage. The reply is an
injected fixture. All workers cleaned up with0 stale inputs in this run. Source
boundaries and client receipt since first replay packet are separate measurements.
Final benchmark uses2,214 local detector inferences; actual wheel smoke uses4 more.
Earlier initial/verified runs remain preserved; no language-model/connected-service
calls, human ratings, actual mic, carrier, live Hume or listening acceptance.
Prior native CUA final recheck stays unverified after its URL-confidence safety stop.

Frozen480 collected:478 passed/two existing scheduler skips,116.388 s. Twenty new
Python tests and41 source-VM groups (13 capture,15 voice,eight recognition,five new
activity) pass. Nine-module mypy/lint/format/compile/pip/build pass; full mypy
retains57 normalized old diagnostics in six files,32 modules checked. All37
packaged Python/HTML/JS files byte-match. Isolated wheel ZIP import runs the real
graph/worker and checks cleanup/current assets. Wheel SHA256:
`20a7c960869f06296f328977776ef0069b5f40a8b0ce349682afe24541cb559f`.
Initial binary-only research install failed on source-distributed srt; normal
isolated install succeeded, with both logs preserved and owner environment intact.

Commands/sources/limits/next: `docs/local-speech-activity.md`. Private artifacts:
`.vance/activity-loopback-final.json`, earlier initial/verified reports,
`activity-regression-frozen.txt`, `activity-mypy-frozen.txt`, `activity-js-frozen.json`,
`activity-wheel-frozen`, `activity-wheel-smoke-frozen.json` and pinned asset manifest.
The evidence index binds final source/artifact hashes to the remote commit.

No owner settings/deletions, paid access or spending. Task Disabled, SMS0/public
origin empty, owned helpers/listeners stopped; original uncertain SMS SHA and
recorded403 preserved. Next independent gate: whole-turn timing/patience using
these separate activity observations and existing recognition/action guards.
Real overlap/speaker/echo/listening, carrier/action/follow-up, Hume account/retention/
consent/$0 and native-channel acceptance remain separate missing evidence.

## Active increment — recognition-confirmed interruption

Implementation `e9a7e477b339415fe77b9a81a885d498c5eff010` is pushed to main and
verified against `git ls-remote`; private `.vance/interruption-evidence-index.json`
binds final source/test/artifact hashes and both deliberate failures. Full goal remains active;
all A/B/C stay open. The previous turn was progress: sequenced capture and its
failures were committed/pushed at1d7de3e with checkpoint d827fab, not accepted voice.

Current local server advertises `vance-recognition-interruption-v1`. An explicit
Keep mic open selection starts bounded local ASR watch capture, using the same
nonce/sample clock and PCM/phone decoder. Loudness alone no longer stops playback
on this path. Filler and current-generation matching echo are ignored; arbitrary
word/date substitutions are not discarded. Mixed echo/new words require full
transcript review, with automatic submission disabled. No words are silently
removed. Old references cannot suppress input in another generation.

Confirmation preserves the same recognizer/capture when playback and generation
stop, so opening correction words survive. The handler atomically fences reply
work, acknowledges only heard prefixes and leaves external tasks unchanged. A
controlled transport/workflow test keeps Thursday proposed at Stop, then cancels
it only on the actual correction and creates Friday proposed/unapproved with
fresh review; no connector/executor runs. Stale/unconfirmed capture preservation
is rejected. Watch renewal, expiry, disable, private-context change, priority mute
and microphone-promise cleanup are fenced. Source transcripts remain outside
shared history/analysis/model/tasks while unconfirmed. Actual one-sample tails
work without padding; overlong final ASR reaches the host rejection boundary.

Seven original synthetic PCM waveforms now have retained hashes/media and a
reproduced RMS baseline (8 failures/14 configurations). Through actual WebSocket
and real Vosk, all7 match fixture intent: four intended detections, backchannel/
echo/noise ignored. Four phone-transformed runs also match. Intended PCM source
positions700,900,700,900 ms give median800/p95900,n4, including leading silence.
This is not acoustic stopping time and misses the initial roughly300-ms target.
Names/time recognition errors remain preserved, not normalized into exact facts.

Two deliberate identical-waveform counterexamples fail: another speaker's words
trigger a stop; a user repeating the reply is ignored as echo. These relabeled
synthetic signals do not prove real speaker separation or AEC. A one-sample-tail
diagnostic passes. All14 real-loopback runs retain exact five-character heard
prefixes/reject late full acknowledgements, create0 tasks/model-usage rows and
never submit ASR user history. The reply is an injected fixture, not model output.
Automatic modes stay off and **unaccepted**. No physical mic, actual carrier call,
human comfort, first intelligible audio, live Hume or handset acceptance. Prior
native CUA final recheck remains unverified after its URL-confidence safety stop;
no bypass/retry. Hume-independent/manual/text operation remains available.

Frozen460 collected:458 passed/two existing scheduler skips,113.794 s. Twenty new
Python tests and36 JS source-VM groups (13 capture,15 existing voice,eight new
interruption) pass. Eight-module mypy/lint/format/compile/dependencies/build pass;
full mypy retains the same57 normalized existing diagnostics in six files,31
modules checked. All36 packaged Python/HTML/JS files byte-match source; actual
isolated wheel ZIP import verifies gate/changed-date behavior, phone boundary and
three assets. Wheel SHA256:
`5bd394972ab0e3d7a1fd56127f48a0964de719427e2111afea47ee60195e9519`.
An initial no-isolation build failed for missing bdist_wheel; its log is preserved,
and the established isolated build succeeds without upgrading the runtime.

Commands/evidence/limits/next: `docs/recognition-interruption.md`. Private artifacts
under `.vance`: `interruption-baseline-waveforms.json`, `interruption-recognition-verified.json`,
`interruption-phone-verified.json`, `interruption-regression-verified.txt`,
`interruption-mypy-verified.txt`, `interruption-js-frozen.json`,
`interruption-wheel-final` and `interruption-wheel-smoke-final.json`. The evidence
index binds final hashes to the remotely verified implementation commit.

No new model inference/provider calls, human ratings, owner settings/deletions or
spending. Task Disabled, SMS0/public origin empty, owned helpers/listeners stopped;
original uncertain SMS SHA and recorded403 intact. Next independent gate: evaluate
a faster local speech/activity boundary on these same hashed inputs while retaining
lexical confirmation, review and false-stop checks. Real overlap/speaker/physical
listening and live provider/consent/retention/$0 gates remain explicitly separate.

## Active increment — sequenced capture and streaming fault evidence

Implementation `1d7de3e77208887871e69877096203aa9930f9ac` is pushed to main and
verified against `git ls-remote`. Private `.vance/voice-capture-evidence-index.json`
binds the final source/test/artifact hashes, including unresolved failures and
the unchanged original SMS journal. Full goal remains active; all
A/B/C milestones stay open. This increment continues actual streaming work from
the prior offline listening checkpoint and preserves its original evidence.

The local voice lab now uses `vance-capture-v2`: capture nonces, contiguous source
sample offsets, bounded duplicate receipts and explicit partial tails. Actual
8-kHz μ-law decoding/resampling feeds the same16-kHz recognizer/analysis boundary.
Missing/reordered/conflicting media aborts capture into text fallback, without
cancelling existing proposals or inventing missing audio. Browser worklet flush
precedes finish; stale transcripts, late permission/worklet promises and page-exit
microphone races are fenced. A request nonce also binds typed/automatic replies:
Stop before turn acknowledgement or while queued fences that reply generation.
Stopping speech remains separate from cancelling external work.

Frozen regression440 collected:438 passed/two existing scheduler skips,109.701 s.
Twenty new Python tests and28 source-VM groups (13 new,15 existing) pass. Seven
module mypy/lint/format/compile/dependencies/build pass; whole-package mypy retains
the same57 normalized existing diagnostics in six files,30 modules checked.
All35 packaged Python/HTML/JS files byte-match source; real wheel ZIP import
verifies phone decoding and three current assets. Wheel SHA256:
`783ce4bc0291326d2f2a9488468f90c79c524e436221cda9b1513ec4aff940d0`.

Eight actual loopback WebSocket runs use real Vosk with synthetic PCM/phone audio,
bounded jitter, noise, clipping, internal silence, missing/reordered packets. The
clean/clipped/silence phrase matches; phone/jitter recognize Vance as "badge" and
noise as "beds" (WER0.10), preserved without normalization. Packet failures never
submit final text. Every case records0 tasks/model usage, checks an acknowledged
five-character reply prefix and rejects a late full acknowledgement. Controlled
plan/ASR tests separately verify a Thursday→Friday repair and early cancellation;
these are not Google writes or real model interpretations of the audio.

Automatic interruption is **unaccepted**: waveform replay fails8/14 configurations.
At240-ms sustain:1/4 intended interruptions missed,3/3 unwanted interruptions;
at600 ms:2/4 missed,2/3 unwanted. Echo/noise/backchannels remain problematic and
quiet speech is missed. The passing pure-tone control is not acoustic proof.
Automatic modes stay experimental/off by default; manual Stop/text remain usable.
No physical microphone, actual carrier conversation, human comfort or live Hume
acceptance is claimed. The earlier native CUA recheck remains unverified after
its URL-confidence safety stop; no bypass or retry was used.

Commands, ASR timing table, evidence types and exact next gate are recorded in
`docs/voice-capture-faults.md`. Private final logs: `voice-capture-regression-frozen`,
`voice-capture-mypy-frozen`, `voice-capture-js-frozen`, `voice-capture-streaming-final`,
`voice-capture-detection-final`, `voice-capture-wheel-package` and
`voice-capture-wheel-smoke-frozen`, under ignored `.vance`. The evidence index
binds these artifacts to the remote implementation commit.

Owner clarified Mac access is available later, not now. Production native
messaging remains proposed, not capacity-proven. Current official Apple FAQ
requires business registration, an approved MSP and live-human escalation;
assistant/companion eligibility is unresolved. Bandwidth RCS requires its own
contract/launch process. RCS is distinct from consumer iMessage. See updated
`docs/messaging-channels.md`; no registration, contact, paid access or deployment.

No new inference/provider calls, human ratings, owner settings/deletions or actual
spending. Task Disabled, SMS0/public origin empty, owned helpers stopped; original
uncertain SMS SHA and recorded403 preserved. Next independent gate: compare local
speech/activity confirmation against the same waveform cases, preserving both
missed and false interruptions. Physical listening/call/action/follow-up, Hume
access/retention/consent/$0 eligibility and handset evidence remain separate gates.

## Active increment — offline blinded voice evaluation

Implementation `7782ccf912ed69dffb7a5e6430186d6442711b80` is pushed to `main`;
`git ls-remote` matched. Private `.vance/voice-evaluation-evidence-index.json`
records the commit/artifact hashes,28 embedded-audio matches and original SMS SHA.
All A/B/C
milestones remain open and the full goal stays active. Previous interrupted turn
made progress: source, actual synthetic audio and targeted/VM evidence existed;
this turn reviewed/hardened it and completed independent regression/build gates.

`pilot/voice_evaluation.py` plus the installed-Windows-voice renderer now build14
balanced randomized A/B pairs/28 WAVs and one offline listener HTML file. Input
PCM, exact reply text, fixture action state and assistant voice match within every
pair. Only bounded scripted delivery changes; six controls are byte-identical.
CaptureAnalysis/the real parser/sidecar supply synthetic fixture adjustments, with
explicit speed and priority-silence precedence. No owner Store, executor, model,
provider key/live permit or network service is constructed. This is a synthetic
listening experiment, not real external work or a live Hume comparison.

The player uses embedded audio/hashed local JS, blank ratings, per-clip playback
events, explicit self-report and complete-pair downloads. It has no recording,
upload, browser persistence or personal identity field. Stop/navigation/page exit
pause/reset playback; multiple clips cannot play together. Grading requires an
explicit human/fixture source, rejects replay/duplicate/partial/invalid data, and
keeps human ratings unproven/self-reported. Actual PCM prefixes, silent segments,
sample counts, files/player hashes and paired metadata are checked. Template text
cannot be reinterpreted as substitution instructions. Reports only descriptive
scores/differences and explicitly leave acceptance unestablished.

The original neutral SAPI rate0% caused inverted durations and remains preserved
as invalid corpus v1. Neutral now omits rate markup; bounds reject wrong rendered
rates. Verified run `.vance/voice-evaluation-verified` has6,803,312 audio bytes:
five slowed replies are9.34–9.55% longer, three pairs add200 ms and six are identical.
All28 embedded audio payloads match WAV hashes, and current JS/CSP match. These
are authored offline timing/sample observations, not microphone/model/tool latency.

Native Chrome v2 actually completed both first-pair clips and enabled blank
ratings; unchecked export was refused. No comfort scores or self-reported listening
claim were entered. The final grid layout/native v3 recheck remains **unverified**:
Computer Use stopped navigation because its safety layer could not confidently
determine the browser URL on Windows. No bypass/retry of that restriction was used.
Final source VM/artifact checks are separate evidence; no human comfort claim.

Frozen420 collected:418 passed/two existing scheduler skips,114.316 s. Twenty new
Python tests and nine new JS VM groups pass. A source-VM export graded against the
real verified corpus contains two automated fixture rows/one pair and0 human
ratings. Six-module mypy/lint/format/compile/dependencies/isolated wheel pass;
whole-package mypy is the same57 normalized old diagnostics in six files (29
modules checked). All34 packaged Python/HTML/JS files byte-match source. Actual
wheel ZIP import verified28 clips and both new template assets. Wheel SHA256:
`f18bd5301ce29fa9a642b64b34bf9e6841510becbfd49d25705d14527a37c22f`.

Commands, evidence types, coverage and next gates: `docs/voice-listening-evaluation.md`.
Private logs include `.vance/voice-evaluation-regression-verified.txt`,
`voice-evaluation-mypy-verified.txt`, `voice-evaluation-js-verified.json`,
`voice-evaluation-wheel-verified.txt`, `voice-evaluation-wheel-smoke.json`, the
verified corpus/key and automated fixture grade. No new inference/provider calls,
owner settings/deletions or actual spending. Task Disabled, SMS0/public origin
empty, owned helpers stopped; original uncertain SMS SHA and recorded403 preserved.

Next independent engineering: synthetic phone-quality, jitter/noise and genuine
interruption scenarios through actual streaming, grading transcript/heard-prefix/
exact proposal state. Final native recheck, actual human ratings, authentic accents/
multilingual delivery, physical microphone/carrier call, live Hume access/retention/
consent/$0 eligibility and handset action/follow-up acceptance remain separate.

## Active increment — expression fixtures beside browser voice

Implementation committed/pushed at `f8a1525073a63c9599e5490311b604f0357c8fff`
on `main`; `git ls-remote` matched. The private evidence index records this commit,
artifact hashes, preserved failed cases, package bytes and unchanged SMS journal.
All Batches A/B/C remain open and the full goal stays active.

The actual local browser capture WebSocket now feeds the existing expression
parser/sidecar through `CaptureAnalysis`. Explicit local fixture selection plus
analysis preference opt-in are both required. Only a non-network fixture transport
and fixture permit can be constructed by the lab; live Hume audio remains off.
Source/capture binding, freshness and cancellation fence cues; raw PCM/scores stay
transient. The `unverified-input` source label does not identify or separate people.
Fresh delivery cues can only extend silence200 ms or apply a temporary0.9 rate to
the same local voice. Text, facts, payload, permissions and action state stay shared
and unchanged. Explicit speed (including1.0) and browser patience win. Additive
`voice.speed_explicit` preserves chosen/legacy speeds; `voice speed adaptive`
resets the override. No new inference pass or provider credential is needed.

ASR segment boundaries now join until browser patience/Finish ends a turn. Worker
pacing absorbs bounded packet bunching from local recognition without sleeping in
the voice producer. Lag/loss/throttle/expiry/overflow drop analysis, never block
conversation or reconnect/replay. Edited transcripts lose their audio binding.
Disconnect cancels the shared session before any sidecar cleanup wait, preventing
a late model plan from persisting a proposal during shutdown.

Frozen400 collected:398 passed/two existing scheduler skips,107.032 s;15 new tests
use real loopback voice WebSockets/Store/proposal checks and the real Hume parser
against synthetic local data. Fifteen JS VM groups pass, including actual capture
callbacks and speed/patience precedence. Lint/format, five-module mypy, compile,
pip check and isolated wheel pass. All31 packaged Python/HTML/JS files match source
bytes. Whole-package mypy remains the same57 normalized diagnostics in six files
(28 modules checked). Verified wheel SHA256:
`0c003630a56feaffe7f9f364468a6103aef0b8f172006cb3bec0dc74a9a4c32a`.

The existing46-frame synthetic speech clip passed real Vosk/actual WebSocket in
off/hesitation/loss modes with identical transcription. After pacing, hesitation
offered46/sent41 frames with41 measurements and45 reused-fresh-cue silence updates;
five unsent tail frames were dropped at the typed marker, never replayed. All
workers cleaned up, tasks/model usage0. Typed greeting protocol n5 per condition:
off median29.2/p9544.0 ms; hesitation39.2/47.2; loss40.6/48.8. These separate runs
do not establish causal performance, speech/audio latency or human comfort.
Earlier unpaced partial report and one failed regression remain preserved.

Commands, contracts, evidence type and exact limits: `docs/voice-analysis-lab.md`.
Private artifacts: `.vance/voice-analysis-regression-verified.txt`,
`voice-analysis-js-final.json`, `voice-analysis-asr-paced-evidence.json`,
`voice-analysis-mypy-final.txt`, `voice-analysis-wheel-verified.txt` and the wheel.
No real owner setting/deletion, inference, new provider call, live audio or actual
spending. Original uncertain SMS journal hash unchanged; recorded403 and native
iPhone route dependencies unchanged. Owner task remains Disabled, SMS allowance0,
public origin empty and isolated helpers stopped.

Next independent gate: same-voice blinded local evaluation clips/tasks covering
noise, quiet speakers, accents, code-switching, hesitation and interruptions, then
actual owner-microphone listening/timing when available. Live Hume still needs
verified product access, retention/deletion, session consent and $0 eligibility;
phone/action/follow-up acceptance remains separate. Do not mark a batch complete
from fixture, protocol or synthetic ASR evidence alone.

## Active increment — optional company check-ins and recall

Implementation committed/pushed at `f3f7759fe54e85ec5687b087ef987c04053f87ce`
on `main`; `git ls-remote` matched. Only source/docs/public synthetic tests were
staged. Private reports/config/provider journals and vault remain outside Git.

Explicit company preferences now select thread+saved facts, saved-facts-only or
current-message-only recall. Restriction changes fence old reasoning/playback at
authenticated intake. Turns entered under facts/off keep per-turn exclusions, so
turning recall on cannot silently retrieve those restricted conversation turns.
Explicit facts remain inspectable and deletable; audit/task copies are separate
from retrieval and Company erase still supplies scoped local cleanup. Browser
controls display authoritative settings and route the same host commands.

Check-ins default off. Authenticated owner text/local controls can select a daily
time or a weekly weekday/time with resolved IANA timezone. Voice can pause but
cannot enable recurring contact. Existing scheduler/dispatch recheck account epoch,
setting revision, active context, pause/offline state, ordinary contact rules,
provider access and budget. Slots expire after five minutes; quiet/missed/outage
slots skip instead of accumulating. STOP/Company off/explicit check-ins off stop
the relevant pending invitations. Permission revisions need fresh opt-in and are
reported as suspended. In-flight messages may still arrive; no cancellation claim
overstates that boundary. Generic profile-specific ASCII messages contain no facts,
name or context label and need no inference. Existing work/proposals remain separate.

Frozen385 tests:383 passed/two existing scheduler skips,275.416 s;23 new controls
tests. Actual adapter zero-allowance path never invoked provider create. Coverage
includes exact owner routing, duplicate ticks/intake, expiry, quiet/rule changes,
outage/restart, DST gap/fold, uncertainty, cross-context/account data, real CLI,
late voice/model results, erasure/re-opt-in and a briefing over erased actions.
Twelve JS VM groups pass. Lint/format, five-module mypy, compile/dependency/wheel
checks pass; same57 normalized whole-package mypy diagnostics remain. All30 source/
asset files are byte-compared to the wheel. Test wall time is not speech latency.

Native Chrome rendered the separate fixture's Saved facts only/Check-ins off
panel and exact Friend preview with installed local speech. One62-character
played preview was acknowledged; zero outbound SMS tasks or model usage. No ASR,
mic, reasoner, provider or account worker in that helper. It exited0 cooperatively
and removed its private URL. This is local UI/transport evidence, not owner listening
or human comfort/agency acceptance. Wording/knowledge company contract is v2; prior
v1 Qwen reports/failures remain preserved and are not new v2 model evidence.

No real owner preferences were changed or check-ins enabled; no inference, live
provider action/access, Hume upload or spending. Original uncertain SMS journal
unchanged and provider403 remains. Owner task Disabled, public origin absent and
SMS allowance0. All Batches A–C/full goal remain open/active. Separate private crew
authentication, broader retention UX, real mic/phone/comfort cohorts, native iPhone
transport and independent Hume access/retention/consent/budget gates remain open.
Next independent work: Hume sidecar fixtures in the actual streaming harness and
controlled voice timing/noisy/dry-crew evaluations, then owner listening and the
full handset/action/receipt/call once the exact provider authorization gate clears.
Commands/limits/evidence: [Company preferences](docs/company-preferences.md).

## Active increment — local erasure and Google disconnect

Implementation committed/pushed to `main` at
`e0d510f86bb6ad8cfbcba9f06932cc908f38f0cd`; `git ls-remote` matched. Working
tree was clean after push. Only source/docs/public synthetic fixtures were staged;
private journals, credentials, test/build reports and vault remain outside Git.

`Company erase` now fences scoped dispatch/old approvals in the authenticated SMS
intake transaction, before worker waiting. It removes company facts/messages,
home drafts, task/outbox content, selected activity/schedule copies, voice reply
caches and context labels; opaque item/operation fences prevent late restoration
or replay. Local Google mutation payloads are purged without provider requests.
SQLite checkpoint/compaction handles current freed-page/WAL copies, without forcing
readers off. An uncertain external effect retains its recovery payload and blocks
full erasure until read-only reconciliation or a matching delivery callback. No
automatic resend/reconcile. Cross-database cleanup is resumable by an opaque job ID.
The context stays closed until erasure completes; completed-job resume preserves
freshly entered data. Voice provides authenticated text/local-control instructions,
following its existing exact-text review boundary, and never erases from ASR alone.

Google revoke/actual401 now invalidate the Store through a persistent local
connection-revision callback; subsequent turns repair a missed notification.
Disconnect clears normal work history, provider-sourced facts, cached read results
and imported Gmail lead records, fences old responses/work/voice sessions and
removes Google operations from the disconnected model's available contracts.
Explicit owner facts/company contexts/owner-intake leads remain user-selected data.
Disconnect retains audit/mutation identity and is distinct from erasure.
See [scope, commands, copies and evidence](docs/privacy-lifecycle.md).

Frozen regression **362 collected,360 passed,two existing scheduler skips** in
104.147 s, including23 new privacy tests. Actual Google connector/HTTP fixture
accepted one exact synthetic email, lost the response, reconciled with GET only,
then erased local content with send count still one. Reusing the erased operation
ID is refused before a business request, including after reconnect. Real SQLite
row/file checks, pending approval/dispatch, crash before worker, resumed provider/
storage cleanup, stale model/voice/task/token writes, cross-account jobs, imported
versus owner records and post-erasure SMS callbacks pass.11 JS VM groups include
clearing the pane/playback for erasure. No new live provider/microphone/human result.
Lint/format, five-module mypy, compile, dependencies, isolated wheel and13 packaged
file byte comparisons pass. Whole mypy retains the same57 normalized old diagnostics
in six files. Private test/build/evidence records remain outside Git.

This is scoped current-local-store erasure, not account-wide deletion, provider
message/event deletion, independent backup/OS snapshot destruction or separate
crew authentication. Broader audit retention, check-in/recall UX, owner mic/listening,
noisy dry-crew trials, native iPhone transport and independent Hume gates remain
open. All Batches A–C and the full goal remain open/active. No model inference,
new provider access/write, real owner deletion or spending during development.
Owner task stays Disabled, ingress absent and SMS allowance0. Original uncertain
SMS matches its prior hash; outbound403 and the exact live dependency are preserved.
Next: optional check-in/recall UX and private session controls, Hume fixtures/
evaluation, owner acoustic/listening cohorts, and actual handset/action/call after
provider authorization clears within approved resources. Preserve $0/narrow approvals.

## Active increment — opt-in company and offline analogs

Implementation committed/pushed at `47190362fe1605ec488145323044cda66d7ab4e9`
on `main`; `git ls-remote` matched. Only source, docs and public synthetic fixtures
were staged. The working tree was clean after push. Private reports/configuration,
provider journals/credentials and vault remain outside Git.

Company now runs through the current SMS, phone voice and browser voice core,
with its own account/context history and explicit, sourced/freshness-stamped facts.
Normal assistant memory/history is excluded in company, and company turns/receipts
are excluded in normal work. No implicit memory extraction or check-ins. Profiles
and voice settings remain independent. Explicit opt-in/off, quiet/ending, routines,
game, human-contact options and priority mute are available. Browser human mute
stops synthesis/microphone locally; text-side context switches notify the active
browser and reject late replies/playback. External work is separate from muting.

Home drafts persist exact JSON recipient/subject/body locally. Restart, delayed
link and reconnect cannot create a send. HOME REVIEW revalidates account/context,
permission epoch and payload and creates one fresh exact Gmail/SMS review, even
with a standing grant. Duplicate review returns the same task; existing dispatcher
and receipts handle any separately approved write. A fixture mailbox received
one exact approved message, no duplicate. No real Google/phone/provider writes.
Offline settings are analog declarations, not carrier checks. Actual local Qwen
is reused; remote-only configurations keep deterministic fallback activities.
See [commands, boundaries and evidence](docs/company-offline-analogs.md).

Frozen regression **339 collected,337 passed,two existing scheduler skips** in
96.847 s. Twenty new presence tests plus one reasoning-contract test include real
SQLite transactions, abrupt child-process exit after durable queueing, simulated
one/three-day delay and reconnection, wrong account/context, permission revision,
quoted body boundaries, exact recipients, stale output and erasure. Actual loopback
WebSocket notifies a cross-channel context switch. Ten JS VM groups pass; these
are not actual new mic, acoustic or human listening evidence. Lint/format, targeted
four-module mypy, compile, dependencies and wheel/source verification pass.
Full-package mypy remains the same normalized57 existing diagnostics in six files.

Existing Qwen six company threads repeated twice:12/12 basic contracts, both
keepsake/literal observations present, median6.775 s/p9533.823 s,n12. First33.823 s;
subsequent median6.671 s/p958.880 s,n11; no cache-temperature/acoustic claim. Reading
the raw replies exposed two unsupported human-contact offers that the simple
grader missed. Raw failures remain preserved, production now uses a deterministic
explicit human-contact response and rejects observed capability promises. Final
host replay12/12 used two deterministic routes/ten recorded plans, no new inference
or provider call. This is not semantic or human comfort acceptance.

Retrieval isolation is not local disk secrecy or independently authenticated crew
profiles. Clear/Forget invalidate retrieval and late responses, while task/outbox/
business/phone journals and backups can retain audit copies. Complete erasure,
check-in/recall UX, actual private crew sessions, comfort/agency ratings, noisy/
bandwidth-limited audio and owner mic/call remain open. All Batches A–C remain open.

Benchmark supervisor/children exited0 with no forced stops. Stop command briefly
reported runtime-replaced/stop_complete:false; authoritative follow-up status was
stopped/inactive with children exit0 and no Python/model/tunnel/listeners. Owner
Scheduled Task Disabled, no public origin, SMS allowance0; no spending/access/role
changes or Hume audio. Original uncertain SMS journal and outbound403 unchanged.
Next: owner mic/listening and dry-crew trials, full copy erasure/optional check-ins,
Hume fixtures/evaluation, then live handset/action/call after exact provider access
and consent gates clear. Native iPhone transport still unverified. Goal active.

## Active increment — state-aware owner corrections

SMS intake, phone voice and browser voice now share host-bound correction state.
Before issuing, an old proposal/review is cancelled and its approval invalidated.
After issuing/uncertain acceptance, retries are held and a read-only reconciliation
is queued. Exact Google write-journal absence plus a fenced lease can prove
non-dispatch; provider404 alone cannot. A verified event gets a conditional update
to its same ID/calendar/etag, never a duplicate create. Sent email remains immutable;
a follow-up requires its own request/review. Every connected write, including Calendar
create, now crosses the durable issuing marker. Google reads crossing a correction
or disconnect cannot restore fresh verified receipts.

The host preserves unchanged fields, exact quoted payloads and fresh approval.
Known explicit full-date/same-time edits and ambiguity questions use deterministic
paths; multi-field repairs still use Qwen behind the applicable operation schema.
Speech controls remain separate from work cancellation. Ordinary chat can continue
beside an uncertain action. See [contract, commands and evidence](docs/action-corrections.md).

Frozen portable regression: **318 collected; 316 passed, two scheduler skips**.
31 new revision tests grade exact simulated inbox/calendar state, approval,
recipients, crash/lease recovery, stale replies/reviews, deletion/revocation,
ambiguous targets, quoted data, DST and profiles. Actual Google connector code
against its HTTP fixture performed one create, GET-only reconciliation and one
conditional update to the same event. No new live Google/phone/provider writes.
Lint/format, four-module mypy, compile, dependencies and wheel/source checks pass.
Whole mypy retains the same57 normalized existing errors in six files.

Preserved Qwen results: raw revision v1 0/8; original thread regression12/12;
host v2 7/8 with a first-request timeout; host v3 10/10 final-path checks across
two runs (six deterministic, four actual model calls, raw plans3/4). One raw
literal was shortened and restored by the host before review. Model-assisted
planning remains slow: median39.094 s/p9556.045 s, n=4. These are not microphone,
tool or acoustic timings. Final-source deterministic replay10/10; no new model
calls. Reports preserve source/final hashes and earlier failures. Whole-thread
style, comfort and live corrected-action acceptance remain open.

All isolated benchmark supervisors exited0 cooperatively without forced child
stops; no remaining Python/model/tunnel process was observed. Owner Scheduled Task
remains Disabled, public ingress absent and SMS allowance0. No spending, new
credentials/roles, Hume audio or native messaging activation. Original uncertain
SMS and outbound403 are untouched. Goal stays active; all batches remain open.
Next: owner mic/listening/acoustic scenarios, actual correction/approval/receipt
on the handset when the provider dependency clears, plus independent Hume
fixtures, companion/offline analogs and continued model delivery work.

Implementation committed/pushed to `main` at
`917671a6e85b632f75774d9ea7fcfd5a41682efc`; `git ls-remote` matched. Source,
documentation and public synthetic fixtures only were staged. Model reports,
private configuration, credentials, original SMS journal and vault remain outside
Git. Frozen test run completed in90.337 s; model supervisor handles all returned0.

## Active increment — local browser voice path exercised

Implemented the offline mic/browser lab with Vosk partial transcription,
16 kHz capture, shared Store/profile/model/proposal handling, cancellable local
SSE and installed local speech. There is no provider connector/worker in the lab.
Actions remain exact proposals requiring the existing SMS approval path. Hume is
off. User-selected voice/language and speed remain separate from wording.

Native Chrome exercised actual local speech, real Qwen reasoning, an interrupted
generation, the exact Butler preview and mid-sentence playback stop, then private
session closure. Only the acknowledged 75-character preview prefix entered shared
history. Unplayed generated replies now stay in RAM, including before any crash;
the durable journal holds state/counts/action references. Late events are fenced;
forget/revoke/expiry invalidate sessions. Actual local WebSocket ASR correctly
recognized a synthetic Windows SAPI clip (46 PCM frames). No owner mic, carrier
call, Hume session, Google action or outbound SMS was run.

Typed deterministic synthesis-start proxies: n=3, median510.7 ms/p951185.4 ms;
the first missed the initial one-second target. Actual Qwen arithmetic: n=1,
19.55 s to synthesis start. Final loopback greeting protocol: n=5,
median29.9 ms/p9539.3 ms. These are explicitly separated from acoustic first audio,
actual stop sound, phone audio, tool-assisted turns and human comfort, all still
unmeasured. See [lab instructions/evidence and remaining gates](docs/local-voice-lab.md).

Final regression: 286 collected, **284 passed, two opt-in scheduler skips**.
Twelve new Python tests include actual WebSocket/SSE transports, one-step
in-flight correction, stale capture/playback, proposal-only effects, deletion,
revocation and prefix history. Nine JS contract groups pass. Lint/format,
three-module mypy, compile, dependencies and isolated wheel build pass; wheel
static assets/modules match source. Full mypy retains the same57 existing errors
in six files and is not green. The no-isolation wheel attempt failed because the
environment lacks bdist_wheel; normal isolated build succeeded.

The bounded lab and isolated supervisor exited0 cooperatively with no forced
child stop. Final smoke lab also closed cleanly. Owner Scheduled Task stays
Disabled/stopped, ingress absent, SMS allowance0; original uncertain SMS and
outbound403 unchanged. No spending or new cloud access. Goal stays active; no
batch is complete. Next independent gates: owner mic/acoustic/listening scenarios,
state-aware repair after persisted proposals/dispatch, tool waits while talking,
richer delivery, Hume fixture attachment/comparisons and offline companion analogs.

Implementation committed/pushed on `main` at
`cf7b2d0c53006239f12ad39ace99cbc717dbbfcd`; `git ls-remote` matched. Only source,
synthetic tests and documentation were staged. Private clips/reports/configuration,
tokens, credentials and the separate vault remain outside Git. The final source
also passed a fresh actual WebSocket smoke for persisted voice selection,
RAM-only unplayed reply, acknowledged prefix history and split timing fields.

## Active increment — expression boundary verified locally

The goal remains active. The optional Hume Expression Measurement protocol/sidecar
and 8 kHz μ-law → 16 kHz PCM boundary are implemented. They are off by default,
separate from wording/voice, and require independent access, consent, retention
and verified $0 authorization before any network media. A one-use bounded permit
cannot be renewed from conversation or a vocal cue. No Hume key, account, audio
upload, paid plan or provider connection was created for this work.

Seventeen component tests pass, including actual loopback WebSocket protocol,
an independent native-codec check of all 256 μ-law values on this Python host,
chunk/time alignment, stale/reconnected/cross-speaker results, rate-limit retirement,
live opt-out, queue overflow and worker capacity. Full portable regression collected
274 tests: 272 passed and two scheduler skips. After the provider-contract typing
cleanup, the 17 adapter tests and three-module mypy check passed again. Lint/format,
compile, dependency and wheel checks pass. No live voice or Hume benefit is claimed.
See [expression adapter evidence](docs/expression-adapter.md).

The owner clarified that a Mac is available later, but not currently. It is a
possible personal iMessage relay test resource, not a production dependency for
hundreds of thousands of users. Proposed production direction is shared backend
infrastructure with account-isolated identity/context/permissions and provider
messaging connections. Apple business messaging eligibility/human-handoff fit,
RCS access and production economics remain unverified. See [channel record](docs/messaging-channels.md).

Next independent gate: the real local mic/browser streaming harness using the
shared assistant/executor, cancellation/late-playback fences, heard-history and
stage latency instrumentation. Then listening comparisons and offline companion
analogs. Batch A still needs stronger profile consistency and a complete handset
flow; the provider's free Build messaging 403 remains unresolved. Keep the original
uncertain SMS untouched and the $0/narrow-permission rules. Runtime remains stopped,
public ingress absent, outbound SMS allowance zero. No new live provider probes.

## Active checkpoint — owner SMS intake verified; replies gated

Implementation/evidence committed and pushed to `origin/main` at
`4a1e14159c03d73e03d6d9b032661de6d494f94f`; `git ls-remote` matched after push.
The checkout was clean at that verification. No private configuration, credentials,
runtime state, personal identifiers or vault files were staged.

The owner resumed the full expanded goal and added native iPhone messaging
(iMessage/RCS research, SMS fallback) as a requirement. See
[updated goal](docs/VANCE_UPDATED_GOAL.md), [Batch A evidence](docs/batch-a-evidence.md)
and [channel record](docs/messaging-channels.md). Older pause/worktree descriptions
below are historical. No batch is accepted as complete.

Implemented and verified the preserved nonce/profile/receipt work. Full regression:
256 collected, 254 passed and two skipped. Lint/format/compile/dependency/wheel
checks pass; four changed/new modules pass mypy. Full mypy has 57 existing errors
versus 61 in the detached HEAD baseline, with no new normalized error categories.
The existing Qwen passed 72 contract cases across all three profiles with v5
instructions; text review still found weak style separation/generic phrasing.
Earlier benchmark failures and raw private reports are preserved.

Real owner nonce SMS reached the authenticated provider callback and persisted
route/phone proof. The distinct queued welcome was submitted once, rejected HTTP
403, and safely journaled with the available request correlation ID. No outbound
delivery or full conversation is verified. No SMS-triggered Google write was run.
Earlier uncertain setup SMS remains unchanged/unresolved; late read-only search
returned 200 with zero matches. Do not resend uncertain operations.

Callback configuration initially failed because the generated password exceeded
Bandwidth's actual 63-character maximum. Correcting the protected value produced
200 and matching readback. After the bounded phone run, original provider callbacks
and absent callback credentials were restored/read back, ingress exited 0, actual
tunnel child stopped, public origin cleared and SMS allowance reset to zero.
Owner runtime remains Disabled/stopped; isolated benchmark stack stopped cleanly.
Saved route verification remains valid. No money, paid activation or role expansion.

Exact next live dependency: diagnose/authorize the existing free Build messaging
endpoint for the limited account credential (POST and read-only GET returned 403).
No send-specific role appeared in the actual catalogue; do not broaden access as
a guess. Independently improve personality threads, native-channel feasibility,
streaming/Hume fixtures and offline scenarios. The preliminary official-source
[Hume record](docs/hume-integration.md) leaves actual account entitlement, price/free
eligibility and retention/deletion unresolved; no Hume media was transmitted.

## Current pause checkpoint — expanded direction preserved

The owner requests saving the expanded goal and pausing until they resume.
`docs/VANCE_UPDATED_GOAL.md` remains authoritative, including all 33 requirements,
the exact style fixtures, $0 budget and acceptance Batches A–C. The attachment
referenced by the thread goal points to that document. This checkpoint supersedes
older descriptions of the worktree and does not accept any implementation batch.

Preserved uncommitted work now includes nonce verification, wording profiles,
independent voice preferences, natural receipt rendering, engine/voice integration,
and a local-model benchmark with fixtures. Do not discard it or assume it is ready
to ship. The completed default regression command
`.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q`
reported 251 tests, 249 passed and two skipped. The isolated local Qwen benchmark
recorded 24 requests, with only 16 passing its critical checks (exit 1); human
review remains required. Its private results are in
`.vance/benchmarks/batch-a-qwen-v1.json`. Inspect the eight failures before accepting
the model-dependent path; passing synthetic tests does not establish handset use.

The isolated benchmark runtime stopped cooperatively with all child exits 0.
The remaining verified temporary SMS tunnel was stopped during this pause save.
No listeners were found on ports 8089, 8790 or 8795; private configuration has no
public origin and outbound SMS allowance is zero. No live SMS acceptance or saved
provider callback is established. Preserve the original uncertain SMS journal.

On resume: inspect remote main, worktree, runtime and benchmark failures; finish
Batch A verification without repeating uncertain writes. Reuse the existing Google
grant and limited Bandwidth credentials/approvals. Continue independent work when
live dependencies are gated, then proceed to Batches B and C under their own gates.

## Updated goal saved — owner requests pause until resume

The authoritative expanded direction is [VANCE updated goal](docs/VANCE_UPDATED_GOAL.md).
It retains the full personal-assistant vision, all 33 requirements, exact style
fixtures, three acceptance batches and research directions. The thread goal's
referenced attachment now points to this document; its original handoff is archived
and preserved below the pointer. No implementation batch is marked complete by
this planning update.

Next on resume: inspect remote main, local edits and runtime; finish/retest the
interrupted Bandwidth nonce verification, then pursue Batch A handset/personality.
Proceed with independent profile/receipt fixtures while live access is gated.
Keep the current local model until measured gaps justify comparison. Preserve the
specific credential/tunnel approvals and $0 cap; an old uncertain SMS is never a
license to resend. Batch B covers streaming voice/Hume, then Batch C companion
and offline/dry-crew analogs. See the full goal for every gate and acceptance case.

The interrupted worktree contains cli.py/store.py and a new number-verification
test. It is preserved uncommitted; the worker's WSGI check reported missing
`number-route-proved`/`number-verification-ignored` webhook outcome integration.
No code changes/tests were performed during this goal-save turn. Temporary tunnel
execution is terminal; bounded ingress exited 0. Public origin is cleared and
SMS allowance reset to zero. Do not infer callback configuration from interrupted
navigation; no callback save was observed. Revalidate current runtime on resume.

## Goal and order

Build one continuously available assistant for Aarav across personal life, business and school. First deliver real SMS → authenticated owner/account → persistent context/reasoning → authorized Gmail/Calendar action → provider evidence → useful SMS. Then durable background work, contact policy, briefings and shared-state voice. Preserve the longer-term local/lunar interface ambition without claiming flight readiness or offline cloud access.

1. Establish checkout, branch, dependencies and baseline.
2. Implement portable SMS service, identity, context and durable execution.
3. Connect Gmail and Calendar with execution-time permissions and verification.
4. Add schedules, reminders, contact policy and grounded briefings.
5. Progress voice boundaries and operations; run acceptance.
6. Commit/push each verified logical change and maintain vault continuity.

## Current checkpoint — 2026-11-16: free resources only

- The owner explicitly approved the pending Bandwidth credential creation. `Vance Pilot SMS` now exists with only Basic access and HTTP application management, secret expiry December 16, 2026 at 18:00 UTC. The unrelated default roles were removed before save; saved record showed exactly the two approved roles. Client ID/secret were captured through provider copy controls, immediately DPAPI-protected outside Git and cleared from the clipboard. Separate random callback values are also DPAPI-protected. Ignored configuration references four protected files; `doctor` confirms secret presence without printing values. No callback has been changed or public route exposed.
- Actual OAuth succeeded. Authenticated GET of the exact Messaging-V2 application returned 200; account voice-number inventory returned 200 with the included number. Generic number detail returned 403. The non-mutating serviceActivationChecker returned 200 and messaging READY_TO_ACTIVATE, while voice is IN_SERVICE. This does not prove Build trial SMS readiness, so no general serviceActivation or permission expansion was attempted. The actual Build Quick Start states its trial application is pre-attached to the Platform Free Trial campaign and displays a messaging expiry of February 14, 2027, differing from the generic 30-day documentation; retain both provenance and use the stricter bound until resolved.
- One authorized owner-only setup SMS probe was durably marked issuing before its single API call. The adapter could not verify the result; the private receipt remains **uncertain**, with no resubmission. The probe harness retained only exception category, so it cannot distinguish a provider rejection from an ambiguous accepted response after the fact. A read-only message search initially rejected ISO date formatting; correcting to UTC milliseconds/Z returned 200 and zero records in the exact route/time window. Empty search is not rejection evidence. Owner handset observation is pending. Do not repeat this probe.
- Official Cloudflare 2026.11.0 Windows executable was downloaded and verified against the release SHA-256; not executed. Specific approval is pending for a temporary $0 tunnel to SMS-only loopback port 8790 and authenticated Bandwidth callback configuration. No public exposure or paid activation. Model/web/worker were restored healthy with the private protected-file configuration; SMS allowance remains zero and no pilot phone-account row has been fabricated. See [live access notes](docs/bandwidth-provider.md#live-access-checkpoint).
- SMS-only loopback ingress is now available through `ingress --port 8790`, with a separate role lock and no inference client. It allows only exact registered SMS POST callbacks with no query/mount prefix; health, voice, management and model routes return 404. Two new tests include real loopback HTTP/authentication dispatch and clean stop. Affected management and Bandwidth suites pass (26 tests total for this follow-up), plus lint/format/compilation. No public tunnel or provider request occurred. Official CLI source review found general lookups but no established Build SMS binding response; credentials remain required for that next proof.
- Bandwidth implementation now includes a native OAuth Build transport, authenticated bounded JSON callbacks, explicit provider account identity, durable reversible ASCII message parts, per-part policy/cancellation, ordered dispatch, and six/minute plus 200/day outbound attempt reservations across accounts sharing a provider account. Exact approval waits for all review parts to be delivered. Terminal callbacks recover uncertain sends without replay; billing remains explicitly unavailable. Protected provider values load from CurrentUser DPAPI into scheduled child environments only. No provider credentials, callback configuration, public ingress or real SMS has been activated. See [implementation and activation gates](docs/bandwidth-provider.md).
- A specific action-time request is pending to create a 30-day `Vance Pilot SMS` provider credential with Basic access and HTTP application management only. The actual form defaults to unrelated roles including billing and credential administration; exclude those before saving. No credential has been created. Native Build API number/application verification remains unresolved; the Twilio-only `verify-number` command refuses Bandwidth rather than fabricate verification. The prior authenticated UI evidence is retained privately.
- Final regression: 218 collected, **216 passed and two opt-in scheduler tests skipped**, including 11 Bandwidth transport tests, four WSGI/config integration tests, seven durable output tests and four actual Windows provider-secret tests. Existing seven Windows Google-launcher tests pass. Ruff, formatting, compilation, dependency checks and wheel build pass. An initial concurrent-development run loaded the webhook before its accepted-outcome handling was finished; its only failing integration was fixed and the stable full run passed. A separate integration assertion expected multiple welcome parts, but the exact welcome fits one segment; corrected the assertion, with long-message splitting separately verified. No provider test result is represented as live delivery.
- Bandwidth signup is now complete. Actual authenticated UI inspection verified 3,000 credits, the included in-service number, the confirmed owner phone on the SMS card, an existing Messaging Application and username/password callback controls. Billing shows no payment method and auto-recharge disabled; API credential inventory is empty. The displayed November 16, 2027 credit expiration does not establish a year-long SMS trial. Detailed identifiers/evidence stay ignored in `.vance/bandwidth-resource-evidence.json`. No SMS/call, key creation, callback change, purchase or public tunnel occurred. Provider API binding and delivery remain unverified. Cloudflare Quick Tunnels are a free temporary ingress candidate, not launched. See [resource decision and concrete acceptance sequence](docs/sms-resource-decision.md).
- Review caught and fixed an actual management regression: `grant`, reconciliation and lead/voice management eagerly constructed the model client and required its private supervisor key. They now explicitly build without inference and with zero model allowance; normal runtime startup still requires the key. Three new regressions cover persisted constrained grants, required Google credentials and unchanged inference authentication. Affected management/voice and model-supervision coordination tests pass: 47 in total. No live provider actions were repeated.
- Current Sol batch integrates the existing pinned local model into Windows background supervision. The owner configuration now launches model/web/worker together; full readiness requires authenticated model health with the expected alias, matching web instance and a current worker heartbeat. Model requests use a child-only per-run key; native inference receives no Google/Twilio credentials. Hashes are checked before launch, resource limits are explicit, and wrapper death kills its native descendant through a Windows job. Normal stop drains web/worker before cancelling inference. Provider configuration and live verification remain separately labeled.
- An actual temporary empty-account stack passed seven checks: full-stack readiness, unauthenticated model rejection, real arithmetic inference (`84`), ownership verification, model-wrapper crash/recovery without restarting web/worker, clean complete stop, and supervisor exit 0. No provider effects occurred. The owner's actual Scheduled Task then reached ready with all three roles. Detailed sanitized results remain ignored in `.vance/model-stack-evidence.json`. This adds operational evidence without repeating Gmail/Calendar writes or claiming real SMS acceptance.
- Final default regression run: **187 tests passed, two opt-in scheduler tests skipped** (189 collected). The two opt-in actual scheduler tests also passed separately after integration. Seven new model tests cover strict configuration/hashes, sanitized environments, actual Windows descendant cleanup and supervisor key/readiness behavior, including shutdown order. Existing readiness assertions were updated to recognize explicitly unmanaged model status. Ruff, formatting, compilation, dependency checks and the wheel build pass. Mypy remains host-policy blocked; no bypass attempted.
- Windows background supervision is implemented and verified with real processes. A current-user Scheduled Task runs the DPAPI launcher, loopback web server and durable worker outside the editor's process tree. Thirteen process/socket tests cover crash/restart/stop, ownership and exclusive Windows binding; two opt-in Windows tests verify actual scheduler/DPAPI operation, survival after the launcher's kill-on-close job ends, duplicate start and early stop. Clean test shutdown produced task result 0, child exits 0 and no forced termination. The last full default run passed 179 tests and skipped the two opt-in scheduler tests; after the final port-ownership correction, the affected thirteen-test runtime suite passed and the scheduler tests were rerun separately. Ruff, formatting, compilation, dependency checks and wheel build pass. Disposable test registrations were removed. See [Windows operation](docs/windows-runtime.md).
- The owner configuration is now installed and running locally on `127.0.0.1:8787`, with matching web instance and a heartbeat from the current worker. Initial startup found an old example-config Vance listener on that port and correctly stayed unready. Its live process handle, command, executable, owner and start time were checked before stopping that exact leftover test server. Exclusive binding now prevents shared-port ambiguity. The local model was separate at this earlier installation checkpoint; the new Sol checkpoint above adds model supervision. No task runs at logon, and the PC must be awake with the owner signed in. Account/task/schedule tables remain empty until genuine SMS provisioning; no provider action is triggered by background startup.
- The owner now requests substantial model-based batches: use deeper reasoning for uncertain integration/architecture work and faster models for clearly scoped implementation. Finish, verify, commit/push and document each coherent batch before pausing for a recommended model switch. Avoid small switches, unnecessary repeated checks or weakened verification. Current Astra Max batch covers Windows runtime and Google workflow verification.
- Aarav's latest instruction authorizes autonomous project work and requires approval before actual spending. The currently approved budget is still $0: no upgrade, payment method, billing activation, auto-recharge, number purchase or paid hosting/model service is approved. Use existing local resources and verified free allowances. This clarifies the earlier no-spending restriction without authorizing any charge.
- Twilio sign-in succeeded. The account home and free-units tracker showed an active trial with 100/100 SMS units and 75/75 voice minutes remaining. The number inventory showed no owned number; obtaining one was gated behind Upgrade. An upgrade details screen was viewed, but no details, payment or upgrade were submitted. Browser control was stopped with Escape and later resumed after the owner explicitly reactivated the goal. The resumed inspection showed the Numbers & Senders page; no upgrade was performed.
- Current Twilio trials use shared numbers rather than dedicated account numbers. Preset outbound SMS and restricted inbound webhook support cannot satisfy the required dedicated, conversational SMS acceptance path. Do not register a shared trial number as an owned Vance number or count a template exchange as completion. [Trial rules](https://www.twilio.com/docs/usage/trials), [SMS trial API limits](https://www.twilio.com/docs/usage/trials/try-out-sms)
- Free voice trials support restricted custom TwiML, including Gather/Say, with a five-second fetch timeout and ten action/redirect hops. This is a possible component test, not verified compatibility with Vance's signed routes, polling, account mapping or SMS approvals. No call has occurred. [Voice trial reference](https://www.twilio.com/docs/usage/trials/try-out-voice)
- Free Google console setup is complete in the separate **Vance Pilot** project (`vance-pilot`). Gmail API was enabled earlier; Calendar now explicitly shows **Enabled**. The OAuth app remains External/Testing with exactly one owner test user. The console confirmed **Data access changes saved** for the six identity/Gmail/Calendar scopes. The **Vance Pilot Local** Desktop client, marked for an AI-powered agent, was downloaded from its existing details page, validated for the expected project/client/endpoints and moved to the private LocalApplicationData/Vance/secrets directory outside Git. The ignored configuration references that file. Billing was reverified: **This project has no billing account**. The existing Apex project was not changed. Standard API use is documented as free within quotas; no paid quota increases are authorized. See [Google setup and limits](docs/google-provider.md).
- The repeated browser URL/input failures were recovered using the supported fresh session and a coordinate click to close a stale Find overlay. Fresh screenshots then supported the download and approved submissions. No duplicate OAuth client was created. The previous missing-download/manual-download request is superseded. The remaining Google prerequisite is actual owner account consent, followed by provider workflow verification.
- `ops/vance-local.ps1` protects the Google token key with Windows CurrentUser DPAPI outside the checkout/state and supplies it only to a child CLI. Both key and Desktop client are configured privately. The owner completed a fresh consent session at 2026-11-16 17:03:36 UTC; a fresh process at 17:04:43 UTC independently verified the saved connection, expected owner identity and all six granted scopes. This supersedes the earlier failed/user-stopped attempt. No placeholder phone account was created; the pilot account/task/schedule tables remain empty pending a genuine dedicated number.
- Live Calendar connector verification succeeded: primary-calendar availability, a one-minute past test event with no attendees, exact create/update readback, event listing, then deletion and provider confirmation that the event was cancelled/absent. The private acceptance script initially supplied a UTC offset with America/Chicago; validation rejected that input before any write, and using the matching local offset fixed the harness.
- Gmail's observed RFC Message-ID rewrite is repaired without weakening operation identity: the connector persists the accepted API ID before verification and requires a unique account/operation header plus existing content/recipient/MIME/thread checks. At 17:21:05–17:21:07 UTC, a distinct corrected owner-only send/read/reply/replay passed against real Gmail, and independent search confirmed exactly two messages for its unique subject. The earlier diagnostic self-send was not resent and remains an explicitly uncertain legacy journal entry. All 38 Google tests pass, including eight added identity/recovery regressions. See [sanitized live Google evidence](docs/google-live-evidence.md); these are connector-level live checks, not live SMS-triggered execution.
- No SMS, call, purchase, public tunnel or external deployment has occurred. SMS/call allowances remain zero and billing is unlinked. Google tokens, provider IDs, the owner email/phone and detailed test receipts stay in ignored private storage. Three failed-test temporary folders remain because automatic approval review rejected their cleanup; successful tests cleaned their own resources.

### Model-batch handoff

The Sol implementation now supplies the native provider boundary, durable parts,
pacing and protected credentials. Keep the current model while the specific
credential request is pending and activation continues. No extra model switch is
needed for this missing access step. API ownership/application binding, approved
webhook ingress and real phone delivery remain to be verified. Do not claim a
working phone route from dashboard presence or synthetic tests. No repeated
Google consent or diagnostic sends; spending remains $0.

### Alternative free SMS resource check

Official documentation was checked on November 16 while browser control remained stopped. These findings do not establish an alternative working provider or justify creating an account, changing the transport, or making a purchase:

| Provider | Evidence | Consequence for this pilot |
| --- | --- | --- |
| Vonage | Trial credit cannot buy a virtual phone number. [Trial limitations](https://api.support.vonage.com/hc/en-us/articles/212554438-What-are-the-limitations-of-a-trial-account) | The documented trial does not establish the required dedicated number. |
| Telnyx | Its no-card pretrial includes a number for AI products but excludes Messaging; access to other products requires an account upgrade. [Pretrial capabilities](https://support.telnyx.com/en/articles/14327893-telnyx-pretrial-accounts) | This pretrial does not provide the SMS route; no paid upgrade is approved. |
| Plivo | The quickstart describes trial credits, work-email/phone verification and number rental for US messaging. It does not establish that this owner's complete number and messaging setup is available without payment or an upgrade. [Python SMS quickstart](https://docs.plivo.com/docs/messaging/quickstart/python-quickstart) | Eligibility and full free coverage remain unverified; no signup, rental or adapter change performed. |

This was a bounded check of alternatives, not proof that every possible free resource is unavailable. The completed free Google setup and pending account consent are recorded above; no repeated console-setup approval or credential download is needed.

## Initial checkpoint — 2026-11-15

- Cloned existing private team repository into `C:/Users/Aarav/V.A.N.C.E/imperium`; initial clean head `a660393f3e1d1709ef9c8f1405efae73975eff96` (newer than handoff).
- Aarav explicitly confirmed existing `main`. Fetch/push target is `Saket0626/imperium`; upstream `origin/main`. Terminal clone/fetch authentication works. Git author recovered from the connected authenticated GitHub profile, Aarav Potdar.
- Read current repository guides, checklist and required implementation files; read Vance/shared/NASA vault context and lunar handoff. No prior project-state file or repository AGENTS existed.
- Existing local model transport: 6 focused tests pass on Python 3.11.9. Broader voice/lead/model baseline: 61 tests, 9 pass, 52 errors (missing tzdata and Unix-only filesystem APIs). SMS/Gmail/Calendar collection requires unavailable `fcntl`. macOS UI/build checks are not runnable here. These are baseline failures, not new-pilot results.
- Reuse existing `TwilioTextAdapter` for exact signed route and delivery checks. Desktop runtime, approval UI and local Mac asset launcher are not suitable always-on Windows service dependencies. Add a small Python/SQLite pilot package alongside them.
- At initial inspection, no provider credentials, model assets or hosted endpoint were found. Aarav does not know which provider resources already exist. Provider credentials/host remain absent. The pinned historical model and a Windows llama.cpp runtime have since been downloaded/hash-verified under ignored `.vance/assets`; actual local reasoning probes passed as described below. No live sends, purchases, public tunnels, or deployment have occurred.
- Live SMS, Gmail, Calendar, calling and deployed restart acceptance remain **blocked/unverified**, not complete.

## Shared voice and lead checkpoint

Implementation committed and pushed to confirmed `origin/main`: `f40b067c12b851d0d3475ad1d61c10b65f5764b7`. `git ls-remote origin refs/heads/main` matched the local commit after push. This documentation checkpoint records that verified implementation; the preceding SMS/model milestone is `07fae07768c398403611707bbd2344eef41ed26f`.

- **152 portable tests pass**. This includes 36 voice adapter/service tests, 20 configurable lead tests and 6 management/executor integration tests, alongside the SMS, Google, policy and reasoning suites. All provider transports in this suite are synthetic.
- Voice now shares account identity, conversation/memory, model allowance and action queue. Optional signed WSGI routes require the fixed owner and a one-use PIN. Tool proposals require an unexpired exact SMS approval even if standing permission exists. Revocation, interruption and memory deletion fence stale speech/proposals. Separate read-only audit permission retrieves a recorded call's provider duration/price after the session ends; repeated audits do not count a second charge.
- Configurable lead intake/discovery, qualification, exact follow-up and fresh-availability meeting proposals persist source evidence and configuration revisions. Recipient/calendar allowlists and scoped grants are rechecked at dispatch; source content cannot change permissions. Queued/replayed work cannot refresh an expired approval or reuse changed configuration. Stages advance only from matching provider evidence; estimates are never revenue.
- Local CLI commands configure these paths, while public HTTP remains limited to signed callbacks and health. Status exposes structured action/activity evidence and bounded cost/latency observations. Read-only Google reconciliation records verified activity and rejects revocation that arrives with a response.
- Ruff, formatting, compilation and dependency checks pass. A fresh loopback HTTP probe verified worker startup, health, mounted voice routing and absent public management routes; its process was stopped. The normal isolated wheel build succeeds. An attempted `--no-build-isolation` wheel build failed because the base venv lacked `bdist_wheel`; the supported isolated build installed declared build dependencies. Mypy remains blocked by host Application Control; no bypass attempted.
- The first combined management test run exposed mixed real/test clocks in its new harness; sharing the injected Store clock fixed those two scheduling failures. The final full suite passed. Independent review also fixed stale qualification after refreshed source coverage and configuration changes during provider reads/proposals.
- See `docs/voice-service.md` and `docs/lead-workflows.md` for configuration and verification boundaries. Actual calling, expressive streaming, live contacts, provider authentication and hosted deployment remain open.

## Integrated service and local-model checkpoint

Committed and pushed to confirmed `origin/main`: `07fae07768c398403611707bbd2344eef41ed26f`; remote head matched immediately after push. No credentials, private phone configuration, model assets or vault files were staged.

- Portable suite: **111 tests passed** across service, adversarial recovery/authorization, Google, policy, voice boundary and reasoning. Ruff, format, compilation and dependency checks pass; Mypy remains blocked by host Application Control.
- Actual pinned local Qwen inference works on the Windows CPU runtime. The first unconstrained output run failed; strict JSON Schema and action semantics fixed the observed omissions/false work promise. Five real-model probes passed. A signed synthetic-transport + real-model service probe passed 13 assertions, including context after Store/Pilot restart and exact SMS approval before one synthetic connector execution. Final observed model-call latencies: 32.234 s, 5.141 s, 19.906 s. See `docs/local-model-evidence.md` for hashes, failed baseline, scope and reproduction.
- Actual owner/test phone has been explicitly supplied and saved only in ignored `pilot.local.json`; no phone number is in shared documentation. America/Chicago is recorded from available context and was stated to the owner, not separately confirmed. No dedicated Vance number has been provisioned or mapped yet.
- Opened the existing Chrome profile to Twilio. It showed the sign-in screen; the owner has been asked to complete authentication. No password/token requested in chat; no purchase or external message. Browser connector unavailable; native browser inspection worked.
- No model probe process/listener remains running. The permanent configured reasoning endpoint is loopback-only; a foreground reproduction command and future service templates are documented, not installed/deployed.

## Next executable action

Resolve the existing setup probe through owner handset observation or read-only
provider evidence; do not resend it. Credentials and protected loading are ready.
Obtain the pending explicit temporary-ingress approval, configure authenticated
callbacks, and establish the actual phone/application route with provider
evidence before claiming provisioning. Preserve the READY_TO_ACTIVATE discrepancy;
do not call general serviceActivation under assumed free coverage. Keep the
current model. Reuse local account ID `aarav` for the saved Google connection;
renewed consent is unnecessary. The full pilot remains incomplete.

## Portable adapters checkpoint

Committed and pushed to confirmed `origin/main`: `9fb225a9ef17954d3e0501f58fe39c0dbf58ece3`; `git ls-remote origin refs/heads/main` matched. Setup checkpoint remains `72ecc6e703fa0d9e89331b5cd6f6d59a12ab39e5`.

- Google provider workflows, scoped encrypted tokens, exact sent-message/event verification, read-only uncertain-operation reconciliation, revocation and idempotency are implemented and independently reviewed. 30 automated Google tests pass.
- Contact policy and briefing helpers: 15 automated tests pass. Voice provider boundary: 21 automated tests pass. Both are synthetic-provider verification, not live SMS/calls.
- The integrated account/conversation/task/outbox/scheduler service is implemented locally. Reviewed fixes cover exact proposal transactions, future-message isolation, immediate cancellation/contact restrictions, dispatch-time policy, revocation fences and memory deletion. Actual loopback webhook HTTP startup and worker pass succeeded; wheel build succeeded.
- Mypy execution is blocked by Windows Application Control. Lint, formatting, compile checks and relevant automated tests run without bypassing that policy. Existing Mac-only checks remain unverified.
- Personal vault overview and implementation notes were written and read back successfully. No vault content is part of this repository.
