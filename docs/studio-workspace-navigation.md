# Studio workspace navigation

A compact, persistent jump rail makes the actual Studio panels discoverable
without manually scrolling through the growing connection directory. It
integrates with the existing warm-neutral editorial layout and onboarding
assets rather than replacing the workspace or creating another interface.

- Five real keyboard/touch buttons—Chat, Connections, Activity, Voice,
  Privacy—jump directly to the existing panel and transfer focus to its
  heading/summary (or the conversation log). At desktop widths the sticky
  rail stays over the right settings column, preserving the left live
  conversation in its established tall-desktop sticky layout. At narrow
  widths it spans the workspace, and Chat returns to the composer controls.
- Navigation never fetches, sends, approves, schedules, changes settings,
  inspects memory or creates work. It does not duplicate/reparent the
  existing DOM or clear/change any existing privacy state. Only an explicitly
  selected **visible** details panel can be opened. Private/offline
  Connections goes to the generic account card instead of reopening the
  hidden provider directory.
- Generic Chat remains reachable; other jumps are immediately unavailable on
  mute/end or before authenticated ready. The existing renderer remains
  responsible for clearing stale private data. Real native keyboard activation
  and focus transfer are retained; each navigation button is at least
  44 pixels tall. No automatic animation or smooth-scroll delay.
- Document scrolling, due reminder notices, pending exact review, and the
  previous terminal receipt layout remain unchanged. This deliberately
  avoids adding a nested sidebar scroll area that would invalidate existing
  accepted receipt/keyboard behavior. On mobile the main conversation controls
  are offscreen while inspecting lower panels, but the persistent Chat jump
  returns directly to them; they are not duplicated into the navigation.

## Actual presentation evidence

The isolated Chromium controller fixture serves actual production HTML,
CSS and Studio.js, synthetic account/directory/state frames only, no owner
session, model, provider, microphone or work. It exercises actual pointer
input, keyboard Enter activation, focus, native details opening, desktop and
mobile layout, and scope/mute/end transitions. New browser-owned profiles
are created only for the fixture and closed.

Initial browser attempt reached desktop Voice/Activity with visible chat
controls, then timed out at keyboard activation due to an incomplete CDP
Enter event. Its original screenshot/ownership evidence remains unchanged at
`.vance/studio-workspace-navigation-20261128` (owned job active after=0,
body failed, closure verified). The retry added the same text/native-key
fields used by the earlier accepted keyboard fixture, plus true pointer
dispatch and failure diagnostics; no runtime access or timing rule was
weakened.

Retry `.vance/studio-workspace-navigation-retry-20261128/report.json`
SHA-256 `c1661150ca4f9b06db2d4f4184f0d935c614737451fb7c484374126f4578e908`
passed:

| Actual viewport | Direct navigation | Document travel | Visible controls |
| --- | --- | ---: | --- |
| Desktop 1440 × 1100 | Voice | 2308 px immediately | Composer, Stop, priority mute |
| Desktop 1440 × 1100 | Activity | 1741 px immediately | Composer, Stop, priority mute |
| Desktop 1440 × 1100 | Connections (Enter) | 532 px immediately | Composer, Stop, priority mute |
| Mobile 390 × 844 | Voice | 2936 px immediately | Sticky navigation, Voice panel |
| Mobile 390 × 844 | Chat return | back to 254 px | Composer, Stop, priority mute |

The five-button rail measured 54 px tall, remained visible at each destination,
and had no horizontal document overflow. Actual screenshot review confirmed
the desktop panel alignment, readable mobile rail, and direct Voice and Chat
return views. Both private and offline connection jumps landed on the safe
account heading with no provider rows. Priority mute/end disabled sensitive
jumps, and no text send, review or pace callback was invoked. The owned browser
marker confirms body completed, root exited 0, and Windows child job active
after=0.

The previously accepted actual Activity terminal receipt layout comparison
also passed unchanged at
`.vance/studio-workspace-nav-activity-regression-20261128`, preserving
sticky conversation, focus access to receipt status, pending review normal
flow, and exact owned-browser closure. Ten existing V8 production-source
DOM/wire regressions (including provider previews, chooser, first-turn and
reminder controls) passed; the test runner supplies ordinary JSON-only clone
and assert shims for this V8 host, not changes to application code.

Reproduce from the repo:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_workspace_navigation.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-navigation-run>
.\.venv\Scripts\python.exe ops/test_voice_studio_activity_layout.py --output .vance/<new-activity-run>
```

This is actual isolated browser presentation evidence, not a live owner
handset or human listening/voice quality result. Existing onboarding imagery,
user settings, provider authority and $0 budget are unaffected.
