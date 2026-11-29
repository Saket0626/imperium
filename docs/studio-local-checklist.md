# Local checklist — normal and Offline Studio

Open **Activity → Local checklist → Open local checklist**. Create an exact
title and optional planning date, preview it, and separately confirm the
review. Open the saved list to edit an open item, mark it complete locally,
reopen a completed item, or delete the selected item. Each change has a
separate exact before/after review. Cancel leaves the list unchanged; a late
confirmation after a new turn, context change, expiry, or intervening edit
cannot apply. Completed is explicitly the owner's checklist marking, not
evidence that VANCE completed any external action.

The optional date is a calendar planning label only; no notification,
reminder, provider task or external schedule is created. Title limit 240
UTF-8 bytes, exact valid YYYY-MM-DD or none, at most 32 active saved items
including completed ones. Open items sorted by date (undated last), then
updated time; completed follow. The source is `owner-entered-local`, with
created/updated/completed timestamps and exact revision/digest. The separate
account-scoped table is installed by Store initialization. Changes require
positive authenticated marked normal/Offline owner session, current scope,
generation and epoch, idle context and no conflicting other owner context;
90s one-use RAM review and atomic comparison with current exact digest.
Company/private and crew are excluded. No automatic model/history/saved-fact
import, action, notification, provider, carrier or external work. Deletion
removes the exact active local checklist record, not backups or external
copies. This is local data, not a Google Tasks/Microsoft To Do connection.

## Actual verification

Five focused host tests and 14 related checklist/reference/focus tests
passed (30.244s), including production Store migration, literal bounds,
capacity, exact reviewed create/edit/complete/reopen/delete, stale/replay/
peer/epoch/private/Offline fences and no model/work mutation. Seven V8
actual production-panel groups passed, plus existing reference shelf 11,
recent dialogue seven, conversation focus six, schedule controls seven
and voice range groups. Shared Studio/voice JS parsed successfully.

Actual authenticated Chromium disposable owner `.vance/studio-local-checklist-20261130/report.json`
passed six stages: canceled initial creation plus rejected stale replay;
exact reviewed literal create and unchanged unsent composer, edit before/
after and revision 2, mark complete revision 3, reopen revision 4, mobile
390px with no overflow; stale deletion after entering Company refused;
Offline rejoin same saved item and explicit reviewed exact deletion;
independent saved fact, task, peer checklist, local reminders and schedules
unchanged. Zero model/provider requests and $0. Strict owned Chrome closure
and seven runtime source hashes unchanged. No actual owner data was touched.

Exact source-only combined checklist/voice release `32499dd83f81f833170e8b459acae05a72b2387d`:
368 runtime byte matches, 73 related tests 143.816s, exact wheel import;
SHA256 `5b9892fc82a0dc2ef03b34d2cf2681b639475bfcea24e81c205e4e6651d09dcb`.
Report `.vance/archive-checklist-voice-20261130/report.json`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_studio_local_checklist test_pilot_studio_reference_shelf test_pilot_studio_conversation_focus
.\.venv\Scripts\python.exe ops/test_voice_studio_local_checklist.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/local-checklist-NEW
```
