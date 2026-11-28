# Daily briefing: exact local stop control

The normal, authenticated owner Studio now has **Activity → Daily briefing → Inspect**. This is a bounded saved-journal inspection, not a briefing delivery or a connected-provider status query. No model or provider request is made by opening the panel. The page shows up to eight current-epoch verified saved schedules (time, timezone, masked ID, enabled/off, saved next run/due state). A pending setup proposal is explicitly not a verified schedule.

To stop an enabled schedule:

1. Select **Review stop** beside that exact schedule.
2. Check its time, timezone, masked ID and next saved occurrence. The host rereads the current verified schedule and returns a single-use, 120-second preview, bound to the authenticated session, account epoch, scope, turn generation, exact material schedule fields and request ID.
3. Select **Keep schedule** to discard the preview without stopping anything, or explicitly select **Stop future briefings**. The separate confirm request must match the server-held preview and use a different request ID. The host consumes it, rechecks the exact schedule inside the existing durable cancellation transaction, and rereads the committed disabled row before reporting success.

The control uses the same `Store._cancel` semantics as the existing authenticated owner cancellation. The original verified schedule-creation task and its receipt remain historical evidence. The future schedule is disabled and only pending non-issuing descendants are cancelled. Already issuing, accepted or terminal effects are not retracted. An occurrence that has been advanced since the preview changes the exact target evidence and must be reviewed again. There is no automatic retry after an uncertain outcome; explicitly inspect the saved schedule first. Starting again requires a new reviewed schedule, not a misleading resume toggle.

The stop is an explicit owner-local journal mutation, not a new external action, a model proposal, a connected-provider write or a new permission policy. The audit row `studio-briefing-stop-confirmed` records the exact bound confirmation digest and scope. The panel is unavailable in owner offline mode, crew, private Company, muted, disconnected, or active-media/turn states. Changing scope/generation, beginning a turn, ending the session or hiding the document retires the displayed preview. A late response cannot reopen it. Clearing a preview does not claim to cancel a sent stop request or any external work.

## Verification (disposable synthetic fixture, $0)

- `test_pilot_studio_briefing_controls`: **5/5**. Actual verified schedule setup and scheduler tick; pending setup remains proposed; exact read and single-use wire review; missing/forged/stale/wrong-scope/expired/private/offline proof refused; explicit Keep and replay do not mutate; original setup receipt unchanged; one stop audit; issuing and accepted descendants preserved; pending descendants cancelled and no future replay. The authenticated loopback WebSocket case exercises closed message shapes and real database writes. Together with existing briefing status and lead queue regressions, **23/23** Python tests pass; touched Python sources pass Ruff.
- Deterministic V8 test `ops/test_studio_briefing_controls_ui.mjs`: actual Studio and voice transport source; explicit read/preview and separate confirm, masked literal labels, Keep, stale proof/generation/mute/end, closed wire shape. Existing lead/Contacts source fixture regressions also pass. This is not browser evidence.
- Actual owned Chromium fixture `.vance/briefing-stop-browser-20261128/report.json`: five stages complete, explicit open only, exact saved schedule still enabled before confirmation, Keep did not stop, private Company transition retired preview and refused injected old frame, normal return requires a fresh preview, distinct exact confirmation produced one committed stop and one audit, original verified setup unchanged, no model after fixture setup, zero provider calls and spend. Desktop and 390px mobile screenshots were inspected; no horizontal overflow; the explicit warning and both buttons remain readable. Owned Chrome process closure is independently verified in the companion `browser-ownership-*.json` marker (Windows job active process count zero). These screenshots and reports are local ignored fixture evidence, not real owner/provider activity.

Reproduce from the repository root:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_studio_briefing_controls -v
.\.venv\Scripts\python.exe ops/test_voice_studio_briefing_controls.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-briefing-browser-run>
```

The UI fixture can also be executed as `node ops/test_studio_briefing_controls_ui.mjs` in a Node environment, or its exported `run()` function can receive the actual production source strings in an isolated V8 runtime.

The feature does not configure a live owner schedule, deliver a briefing, supply a communications transport, or demonstrate a carrier delivery. It does not support pausing and restoring the same schedule; only the existing verified stop contract is implemented here.
