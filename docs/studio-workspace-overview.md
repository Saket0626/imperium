# Studio workspace overview

The normal workspace previously opened with the account details and a large
connection directory above local planning and work controls. **At a glance**
is a compact first sidebar card: the current owner can see what is available,
what has actually been saved or inspected, and navigate directly to the
existing feature. It keeps the existing conversation layout, workspace rail
and original artwork. Quick actions can also jump directly to the overview.

The card distinguishes three current-scope views:

- **Today, locally** uses the existing visible one-time due-notice projection.
  The count is the currently visible bounded notice page (25+ at its cap),
  not all saved reminders, recurrence count, delivered notification or work
  performed. Quiet hours and snooze can hold other notices. The checklist
  shows open/locally marked-complete counts and the exact as-of UTC minute
  only while its already validated, current inspected list is open; closing,
  entering an editor, retiring a turn or losing the binding removes the count.
  No item title is duplicated. **Prepare today’s plan** copies the existing
  exact deterministic local-plan question into an empty composer. Review or
  edit it; only the normal separate Send runs the local plan. It includes
  checklist and available saved reminders, but not connected Calendar. The
  buttons **Checklist** and **Reminders** navigate to the existing controls;
  they do not click them or reset forms.
- **Recent work** presents counts of the current recent journal rows for exact
  verified, proposed-review, and failed/uncertain states, not all historical
  work, not completed/delivered/accepted treated as verified, and not a fresh
  provider outcome. Activity remains the place to inspect receipts and review
  state. A missing snapshot is explicitly unavailable, not zero.
- **Connections** reuses the authenticated directory's existing classification
  for saved authorizations, needs setup, setup unavailable and verification
  unavailable. Saved is not a live reachability check. The existing Connections
  button focuses its directory search without making a request. Offline
  explicitly says provider credentials are not loaded and omits the button.

The overview uses only metadata from views the authenticated owner session has
already received. It makes no fetch, socket request, provider read, model
call, database query, new approval, schedule or write itself. Nothing is
persisted or copied from private task or provider contents. All actionable
buttons reuse the Quick actions exact current idle gate and existing controls;
an already occupied composer blocks the plan draft. During ongoing work the
admitted read-only snapshot can remain visible, but the controls cannot start
anything. Stale scopes, hidden page, mute, End and unavailable owner projection
clear the aggregate display. Private personal/habitat Company shows only the
private Company card and its existing memory controls; prior normal work,
reminder, checklist and connection summaries are erased from its DOM. Dry-crew,
independent crew and other ineligible Company contexts get no overview.

## Verification (2026-11-29)

14 deterministic isolated controller checks passed (exact-source V8): bounded
counts, unavailable vs zero, no raw content, correct saved-work state labels,
mode filtering, active-work button disablement, stale selection, hidden and
pagehide retirement. Portable runner: `node ops/test_workspace_overview.mjs`.

Actual disposable authenticated local Chrome fixture:

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe ops/test_voice_studio_workspace_overview.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/workspace-overview-20261129-e'
.\.venv\Scripts\python.exe ops/test_voice_studio_quick_actions.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/quick-actions-overview-regression-20261129'
.\.venv\Scripts\ruff.exe check ops/test_voice_studio_workspace_overview.py
```

All six stages passed on E. The real synthetic owner stores used existing
verified local reminder and checklist review paths to seed two open checklist
items, one completed item and one due one-time notice; a separate normal
provider fixture supplied a saved connection authorization and one verified
journal record. No real account or provider call occurred. Overview counts
matched the existing host/Activity/directory projections and did not copy
synthetic checklist/reminder titles. Selecting navigation controls caused
**zero additional WebSocket frames** and an unchanged saved-work/journal
snapshot. Only manually opening the existing checklist read its list; the
overview then showed the validated 2/1 counts and inspected UTC minute;
closing the list removed those counts. Preparing a plan only filled the
editable composer, preserved existing unsent text, and the separate explicit
Send produced the actual local plan with the correct seeded records and no
new work, provider or model calls. Both normal and Offline owner were checked.
Offline's Activity projection was empty rather than assuming a normal record
should appear. Private Company displayed no prior work/checklist/reminder or
connection aggregate; stale disabled plan click was inert. Priority mute,
dry-crew and separate crew/End correctly retired the display.

320×568 mobile: 273px card width, all shown buttons ≥44px, no horizontal
overflow. Desktop, mobile and private mode screenshots manually inspected.
The main composer/Stop/priority controls remain independent of this sidebar.
Strict owned-browser closure verified; spend $0. Evidence:
`.vance/evidence/workspace-overview-20261129-e/report.json` and screenshots.

Prior attempts preserved: A failed before browser launch on a stale fixture
session after clock advance (rejoin repaired it). B passed normal stage but
assumed Offline should report at least one verified journal record despite its
actual protected Activity projection being empty. C passed normal, Offline and
private/mute behaviors but attempted Resume before mute acknowledged Send
availability; added the normal wait. D passed all substantive stages, but
owned Windows browser cleanup remained unverified (job zero active, root exit
not signaled); E repeated with no product changes and verified full closure.

The existing Quick actions regression also passed all eight stages after the
two new shortcuts (15 eligible normal shortcuts), native keyboard, current
pending review, unsent editor preservation, private/Offline/crew and 320px
mobile, zero launcher wire and strict owned-browser closure. Evidence
`.vance/evidence/quick-actions-overview-regression-20261129/report.json`.
No live account, owner data, carrier, human hearing or model inference was
exercised. All fixture output was bounded and local.
