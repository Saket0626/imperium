# Human-channel recovery in Offline owner and dry-crew Studio

## User experience

The existing **Human channel · mute** control takes precedence over VANCE. In authenticated Offline owner personal/habitat Company or the separate dry-crew rehearsal profile, the conversation now shows a compact recovery card rather than relying on the user to remember a text command. While the mute is being saved it cannot be resumed. If the saved mute is not confirmed, the card asks for an explicit retry of the existing mute control. Acknowledged saved mute shows **Resume local conversation** only when the same current private session is idle and ready. If an unsent message exists, the control is disabled until it is cleared or copied; it does not overwrite or send that message. The existing typed `Resume company` command remains available and unchanged.

The button is an explicit request to resume **local text conversation**, not a switch for microphone capture, speech synthesis, external tasks or human communication equipment. Speech and microphone remain off until separately selected. Closed or lost-contact sessions show a clear instruction to open a fresh private session from the local launcher; no automatic connection, replay or unmute is attempted. A saved mute survives abrupt owner worker exit; on fresh authentication it can be resumed only by a new explicit action. Other normal connected Studio sessions and unsupported owner Company contexts have no new resume capability. A separate dry-crew operator signal always retains existing priority.

## Authority and exact receipt

`studio_human_recovery.current` is a read-only admission of an exact current authenticated private local Studio turn. The `studio-human-resume` frame is closed to session-local request ID, scope and generation; it carries neither arbitrary text nor payload. Host validation requires an actual saved muted Company row matching current scope and current session generation, an admitted Offline owner role (personal/habitat or no private context), no live competing owner context, or a separate local crew profile. Noncurrent/revoked/normal/other modes and active media/work are denied. The browser also checks visible current mode, saved scope, connection/heartbeat, idle, and blank composer. It does not infer saved mute merely from a local button click.

An admitted frame invokes only the **existing exact** `Resume company` turn with `expected_context` from the displayed scope. The same SQLite intake transaction rechecks scope and current account, and the existing crew priority acknowledgement barrier rechecks the latest operator signal before and just before commit. A newer operator mute can be delivered after a click; the old frame cannot clear it, even before the browser sees the new notice. A fresh acknowledged current mute must be explicitly resumed again. Request IDs are bounded and consumed; no automatic retry. No new durable preference, schema, authority, provider, model, or scheduler. The recovery card itself stores no private content. This is not an operational flight/dive interface, physical human-contact guarantee, or medical/mission control.

## Evidence — November 30, 2026

- **43/43** direct and related Python tests passed, including Offline owner, exact owner Studio role and Company control regressions. Direct tests reject stale scope/generation, normal/unsupported scope and revoked account; verify exact existing resume and no tasks/provider usage.
- Ruff passed on both implementation modules, direct and browser tests.
- Actual authenticated Chromium + SQLite + **four owned disposable child runtimes**: `.vance/evidence/human-recovery-20261130-c/report.json`, all five stages passed; final report SHA-256 `6d1381a481a12abe34416916b1bf9c1c008665453e1155cec11271bd6cd26c56`.
- Owner saved mute, unsent draft block, desktop and 320 px with a 44 px touch control, abrupt actual process termination and immediate same-journal private restart; stale earlier generation explicitly denied, only fresh click resumes. No microphone/reply auto-start.
- Separate dry-crew fixture delays a newer actual operator notice in the browser while its journal already records the latest signal; stale click leaves mute and zero resume turns, then a matching acknowledgment and fresh click admit one resume. Heartbeat drop triggers the existing contact-loss stop and requires fresh local authentication; saved mute persists and a new click resumes. Separate journal/owner state remains independent. No external tasks, provider requests, model calls or spend. Journal integrity checks passed. Chrome owner job active processes **11 → 0**, graceful exit 0, no forced termination. Child process exits recorded; no owned runtime remained.
- Actual screenshots in the final evidence directory: `owner-human-priority.png`, `owner-human-priority-mobile.png`, `owner-loss-fresh-session-required.png`, `drycrew-contact-loss.png`, `drycrew-confirmed-mute-reopen.png`.

Earlier failed evidence preserved: run A expected the wrong Offline Company wording (fixture); run B passed initial owner mute/abrupt evidence but exposed a real presentation timing gap when a new saved-mute session's ready frame arrived before the onboarding room became visible. Fixed with an exact room/Send state observer and current Studio-state sync, and corrected the card's contrast/margins after screenshot QA. Final run C passed the complete scenario, not merely the failed step. Simulated heartbeat dropout and an abrupt local process exit are not physical power-loss or human rehearsal evidence.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest -q test_pilot_studio_human_recovery test_pilot_offline_owner test_pilot_studio_owner_role test_pilot_company_controls
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_human_recovery.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output .vance/evidence/human-recovery-20261130-c
```
