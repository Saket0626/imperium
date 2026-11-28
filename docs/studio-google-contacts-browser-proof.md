# Google Contacts Studio: actual reviewed fixture and scope-retirement fix

## Acceptance evidence — 2026-11-28 local time

One owned, muted, disposable Chromium process ran the full corrected path in `.vance/studio-google-contacts-scope-fixed-20261128/report.json` and seven ignored screenshots. All grants, accounts, contact content and HTTP responses were synthetic; no real Google account, provider credential, carrier, new consent or expenditure was used.

- Eight independent fixture read grants appeared in the normal directory. The Contacts setup guide contained the owner-local `vance-google-contacts-setup.ps1` command and exact `ContactBinding <resource=source-id>` parameter, and did not provide a recipient-selection or send control.
- Wrong unadmitted resource failed before a model call, proposed action or provider request. Exact resource was displayed for review, with zero provider GETs before approval.
- Approved action made exactly three real disposable loopback GETs mapped to the official UserInfo / exact People contact / UserInfo endpoints; the People field/source mask, bearer fixture, and response identity were checked. Natural receipt reported bounded field counts only, with no contact name/address/phone in routine reply or model/history context.
- Activity displayed the exact saved name, two email values and phone as literal text. The synthetic HTML-looking name and label did not create markup, links or recipient controls. Verified receipt explicitly kept `contact_verified`, `recipient_bound`, `recipient_authorized`, and `auto_import` false. The separate durable `mail_contacts` table did not change.
- Company private transition removed all contact name/address content, old Activity and directory from the DOM. Provider-free offline rejoin hid prior connected content and answered the exact request without any model or provider call. The grant remained intact through private/offline transitions.
- Exact local removal review canceled safely, then confirmed the intended Contacts removal. Saved result retired, other provider grants and admission epochs remained identical, and the normal rejoin showed Contacts disconnected with the peer directory still saved. No external effects were replayed.
- Strict owned Chromium shutdown succeeded: `browser-ownership-vance-contacts-chrome-ofiew8kn.json` records Browser.close acknowledged, no forced termination, 44 process associations over its lifetime, zero active final processes, root wait 0, root exit 0, and `body_state: completed`. No unrelated browser was selected or killed.

## Critical privacy defect discovered and fixed

The first actual browser run (preserved `.vance/studio-google-contacts-fixture-20261128/partial-report.json`) passed exact review, three GETs, counts-only receipt and inert Contact Activity. It timed out on the Company private-hide predicate. Its owned job did close normally (zero active, root wait 0), so this was not a teardown failure.

Production source analysis showed why: an accepted Company control can arrive as a reply with a new `company.scope`, before the next Studio snapshot. The renderer previously cleared proposed review on a turn and dropped old Activity detail on a new summary, but kept terminal `currentReview` and its collapsed structured result. The exact stored contact payload could therefore remain in the DOM after a private scope change. The deterministic test of the old actual `onMessage` implementation fails with `private reply retained prior raw review or Activity`; this was not merely a missing screenshot or a relaxed fixture assertion.

The narrowed `studio.js` fix retires all old review/result and Activity presentation, memory/connection guide controls, and pending detail state immediately on a newer authenticated scope in either a reply or snapshot. Stale lower-scope summaries/replies and previously offered result/detail/prepare frames cannot resurrect the old content. Mute and unavailable context also clear old review. Ordinary same-scope valid review and terminal status remain available; a newly requested valid review in the new normal scope is shown. **UI retirement is not cancellation of authorized external work.** This change is generic across provider review surfaces.

After the corrected real browser passed, the prepare renderer was further tightened to require the actual wire's safe integer generation, exactly matching the latest turn and above the retired scope/mute floor. Synthetic UI fixtures were aligned with the production frame shape. This strict generation follow-up passed the deterministic source test without relaunching Chromium; the full browser result precedes that narrow additional rejection of malformed stale prepares.

## Reproducible contracts

Source and disposable host contract:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe ops/test_voice_studio_google_contacts.py --host-only --output .vance/contacts-host-new
```

The local actual host contract passed in `.vance/studio-google-contacts-host-contract-20261128/host-report.json`: private `Company on habitat` summary and Activity/remove controls hidden; offline provider-free exact request; exact digest mismatch rejected before mutating; confirmed Contacts removal retired result without changing seven peer grants/epochs or `mail_contacts`. It used three fixture GETs and no browser.

Deterministic production JS, minimal DOM (not Chromium evidence):

```powershell
node ops/test_studio_google_contacts_ui.mjs
```

Node was not on the current shell PATH; the same test function executed in the available local V8 isolate with exact source blocks and no installation. The baseline failed the raw-review retention gate; the candidate passed all checks, including twelve malformed/forged recipient flag cases, old/missing/noninteger prepare generations, actual scope-bearing reply and snapshot handling, private/mute/normal transition, stale detail and result rejection, no raw markup or recipient control, same-scope continuity, and no UI cancellation request. Ignored evidence: `.vance/studio-google-contacts-host-contract-20261128/ui-contract.json`.

Actual complete Chromium run, with no credentials and a new disposable output directory:

```powershell
.vance/activity-env/Scripts/python.exe ops/test_voice_studio_google_contacts.py --output .vance/contacts-browser-new
```

The actual owner connection remains unadmitted: distinct Google People desktop client, protected independent key, explicit owner consent to the narrow read scope and exact resource/source binding, and a real admitted synthetic contact read under the $0 constraint are separate requirements.
