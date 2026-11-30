# Studio quick actions

The workspace jump rail discovers five broad panels, while editable starter
prompts disappear after the first ordinary turn. The growing workspace also
has many distinct controls inside those panels. **Quick actions** makes the
eligible ones discoverable throughout an idle authenticated owner session,
without adding another execution or permission path.

The button beside Revisit setup opens a compact, nonmodal region. Ctrl+K
(or Cmd+K) opens/closes it from elsewhere in the workspace. Type to filter the
fixed action labels/descriptions; Arrow Down/Up moves focus, Enter on the
search field opens the first matching shortcut, and Escape or Close dismisses
the region. No focus trap blocks the original Human channel mute control.
The region uses the existing editorial palette and typography, with a compact
two-column desktop layout and a narrow single-column scrollable list.

Each shortcut either focuses an existing currently visible/enabled control,
using the same workspace jump function, or opens an existing details panel.
For example, New local reminder focuses the actual New reminder button; it
does not click it or reset an editor. Local checklist focuses its saved list
control; the user must explicitly open it. Connections opens the current
directory and focuses its search. No provider authorization or data is added.
Activity changes no journal state. Voice/style do not change settings.
Editable wording examples are literal prewritten user prompts, not purported
assistant messages or execution. The prompt may be edited/discarded, and only
the normal explicit Send submits it.

The launcher depends on the authenticated current owner summary and Company
projection, same exact scope, owner enabled, current open/idle session,
visible room, no speech/transcript/pending reply/work/review or human-priority
mute. The normal projection includes only existing admitted controls; offline
omits connected work, and private personal/habitat Company omits normal work,
connections, local planning and Activity. Connected Calendar/Tasks/To Do
forms appear only if those existing controls are currently visible and enabled.
Eligible temporary offline writing/game controls can be discovered once the
Company panel has exposed them. Crew profiles, dry-crew, other Company contexts,
muted/ended sessions and stale projections are unavailable. The launcher
cannot revive them through a stale click.

All target labels and search are local presentation only; no personal memory,
provider content, recipient, task payload, tool call, schedule or approval is
copied into the results. Search is not sent to the model, provider or socket,
and is cleared on dismissal/retirement. An already nonempty composer suppresses
editable prompts; both its text and selection survive shortcut dismissal, and
existing unsubmitted forms remain intact. Navigation does not cancel work.

## Verification (2026-11-29)

The exact isolated launcher controller passed 15 deterministic V8 checks:
unavailable and current binding, Ctrl/Cmd shortcuts, keyboard focus,
filtering without action, no-match, exact one-choice dispatch, focus restoration,
retired filtered/foreign/stale targets, revoked eligibility, hidden view and
pagehide. The portable test is `node ops/test_quick_action_launcher.mjs`.

Actual disposable authenticated local Chromium proof:

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe ops/test_voice_studio_quick_actions.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/quick-actions-20261129-c'
.\.venv\Scripts\python.exe ops/test_voice_studio_workspace_navigation.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/workspace-nav-quick-actions-regression-20261129'
.\.venv\Scripts\ruff.exe check ops/test_voice_studio_quick_actions.py
```

Eight stages passed in the normal owner, offline owner, private personal
Company, dry-crew and independent crew fixtures. Thirteen currently eligible
normal shortcuts were visible. Native Ctrl+K, Enter, Escape and Arrow keys
selected/focused existing controls only. The exact normal navigation window
produced zero outbound WebSocket frames and an unchanged SQL snapshot
(messages, work, facts, reminders, checklist, usage, schedules and activity).
The unsent composer text and its selection survived dismissal; an existing
unsubmitted reminder form also survived navigation. Selecting a draft filled
only the editable composer, never the conversation log. After a real
deterministic clock turn the launcher remained available even though starter
prompts had retired, while an actual in-progress turn excluded it. A real
explicitly requested local reminder proposal excluded the launcher; separate
Cancel left no scheduled reminder. No external action was approved or issued.

Desktop and mobile 320×568 screenshots inspected. 44px trigger, ≥50.6px
result heights, no horizontal overflow and actual mobile CDP pointer
activation to an existing Voice summary passed. Offline and private Company
projections excluded connected work/Activity as appropriate; actual Company
panel expansion revealed the eligible temporary note/game controls. The
launcher navigated without starting either. Priority mute retired the open
tray and rejected the old private prompt button. Dry-crew and a distinct
crew profile stayed unavailable; End closed everything. Zero model and
provider calls, $0, strict owned browser closure (11 active to 0; root exit 0,
no fallback). Evidence `.vance/evidence/quick-actions-20261129-c/report.json`
and accompanying screenshots/ownership marker.

Attempt A passed normal behavior but exposed a 42px mobile trigger; fixed
mobile CSS specificity. Attempt B subsequently passed normal, mobile,
offline/private and dry-crew stages, stopped only on invalid synthetic crew
account prefix. Visual inspection also found the overly tall right-side tray
and truncated mobile placeholder. The final C proof uses the corrected
fixture and compact full-width desktop tray/short search placeholder, adds
native mobile pointer and real proposed-review checks, and passes all stages.
Earlier evidence remains preserved.

Existing actual workspace navigation regression passed after the change:
desktop and mobile jump/focus, sticky rail geometry, reachable desktop
composer/Stop/priority, mobile Chat return, private/offline fallback, mute/end
and no text/review/work. Strict owned browser closure again verified 11 to 0
with root exit 0. See
`.vance/evidence/workspace-nav-quick-actions-regression-20261129/report.json`.
No new model/provider, real user credentials, audio or carrier operation.
