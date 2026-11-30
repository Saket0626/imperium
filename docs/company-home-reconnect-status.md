# Company Home drafts: reconnect status

## What changed

In a regular authenticated Studio session, open Company, then Home drafts. Select and open an exact saved draft (including a frozen linked draft). **Inspect reconnect status** reads the local journal only; Refresh repeats that same read on explicit request. The card distinguishes:

- local-only draft (no linked review/send recorded);
- old review retired and fresh review needed, or current queued/pending work;
- uncertain issuing/interrupted work, unconfirmed or malformed linked outcome;
- exact saved Gmail Sent-folder receipt, with recipient delivery expressly unconfirmed.

The as-of time is the local trusted journal clock in UTC. The recorded analog-link marker is distinct from actual network reachability; prior-session marks are not fresh. Configured route labels do not check a connection. The separate crew profile has no send route. No provider API, action review, approval, schedule, dispatch, draft mutation, model request, or new durable storage is involved. Existing typed HOME STATUS and independent review/reconciliation contracts remain unchanged.

Inspection is exact owner/crew account, current context and generation, active unmuted Company, authenticated local non-Offline home-draft session and selected draft revision. It cannot display linked old-epoch work, other contexts, or a retired draft. A dirty editor, changed context, priority mute, stale response, competing media session, active capture, or hidden browser retires/gates the view. A read-only status result is not authorization to send or retry; human-channel priority remains separate. The standalone **Offline Studio** (a deliberate local-only session with separate handoff notes) still does not expose the Home drafts sending workflow.

## Reproducible controlled proof

- Direct tests: PowerShell `$env:PYTHONPATH='prototype;prototype/tests;ops'`, then `.\.venv\Scripts\python.exe -m unittest test_pilot_studio_home_reconnect test_pilot_studio_home_discard -v` (6/6 passed).
- Authenticated Chrome and SQLite: `.\.venv\Scripts\python.exe ops/test_voice_studio_home_reconnect.py --chrome "C:/Program Files/Google/Chrome/Application/chrome.exe" --output .vance/evidence/home-reconnect-20261130-a`.
- The disposable synthetic owner store contains four deliberately seeded saved task rows, including a well-formed synthetic Sent-folder receipt and a mismatched receipt. These are **not** live sends, provider checks or deliveries.
- Browser-only abrupt restart at a synthetic +259,200 seconds retains an old online marker, correctly labeled prior-session. The actual worker-startup `presence.recover_home_link` function (invoked without worker, credentials, or provider) sets the analog link unknown, cancels a ready review, marks an interrupted issuing task uncertain and preserves saved verified task rows.
- On a fresh authenticated browser, all four outcome paths were checked against actual journal state. Every inspection left the entire SQLite dump unchanged. An explicit Company online command updated only the analog marker; task states were unchanged and no replay occurred. Dirty editor/private-context transitions hid the card. At 320px, controls had at least 44px height and no horizontal viewport overflow.
- A separate synthetic dry-crew store restarted through its real local profile startup recovery after the same simulated duration: unknown analog marker, local-only draft/no route, and an independent operator priority signal hid the status card.
- Browser closure and three intentional owned process interruptions were recorded. Report: `.vance/evidence/home-reconnect-20261130-a/report.json` (SHA-256 `dbb540f206762fcf15c7ded31faec273532c2a18a3a8ef4129d05ccbc1a50034`). It records the actual source hashes, five completed stages, zero provider requests, zero model calls, zero external dispatches, spend $0.
- No actual owner data, live network impairment, power interruption, flight/diving hardware, delivery or operational reliability certification was exercised. Deployment-specific engineering and human mission channel requirements remain independent.

Next external acceptance remains the real authorized delivery/reconciliation path when its independently gated provider and owner test resources are available; this change does not clear that dependency.

The unchanged-source screenshot-scroll rerun `.vance/evidence/home-reconnect-20261130-b/report.json` also passed all five stages and strict Chrome closure (SHA-256 `dcc6cc16f3a35638d92e1f1d1b56a00bc4a6c6cf6c8fdee2e9166b04b13c06de`). It preserves the original run above and adds the actual selected saved-verification card in `saved-reconnect-status.png` and the 320px uncertain-outcome card in `saved-reconnect-mobile.png`. The mobile screenshot is a viewport slice below the sticky workspace navigation, not a claim that the entire card fits without vertical scrolling.
