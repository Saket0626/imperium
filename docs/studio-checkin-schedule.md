# Studio Company check-in schedule planner

## What is actually available

The existing Company panel now includes a check-in planner in the current authenticated, private, connected owner **personal** or **habitat** Company context. Choose daily or weekly frequency, weekday if applicable, local clock time and explicit IANA time zone. Preview the computed next occurrence, time-zone label, current routine SMS policy at that time, exact present wording profile's sample, saved masked owner route and analog link state. Preview does not modify the journal or opt anyone in. A blocked quiet-hours slot is a visible conflict rather than evidence of delivery.

The normal production Studio launcher has no independently admitted SMS scheduling route. The interface explicitly identifies this as **Preview only**, with no Save control. The existing authenticated text/local account management remains separate. An existing schedule with native texting route consent or unconfirmed route cannot be replaced with SMS by this planner. Offline owner Studio, separate crew, dry-crew context, paused/muted/noncurrent private contexts and revoked access do not expose the operation. The product does not establish real carrier reachability, budget eligibility, scheduled dispatch, delivery, or human receipt.

## Exact fixture-only consent

The host-only, immutable `RouteAdmission` binds account, epoch, exact owner and dedicated number, carrier, provider account, and canonical local journal identity. There is no production configuration or launcher that creates it. Only the disposable test injects this positive admission. The fixture preview can issue a 90-second single-use review bound to current owner session, scope and generation, proposed frequency/date/time zone, exact route, current schedule revision/consent, trusted edit order, contact rules, current wording, analog link and current next slot. Explicit checked consent and Save are separate from Preview. The current state is revalidated in the same immediate SQLite transaction as the already-established `company_controls.configure_db` consent operation; stale changes or expiry cannot be silently retried. The prior review is invalidated on another operation, clear, changed inputs, hidden/scope/priority/session transitions or any lost eligibility.

The only fixture persistence is the existing Company schedule/consent anchor and relevant scope transition. No worker/tick, external action, outbound message, provider call, newly privileged model, or separate durable schedule table was added. The native-route management and trusted ordering of signed authenticated owner messages remain independent. A future live enablement requires separately verified route admission, budget, transport, consent, actual provider eligibility and handset/delivery evidence; these fixtures cannot substitute for that.

## Verification (November 30, 2026)

Direct and related regression: **36/36 passed**. `ruff check` on `local_voice.py`, `studio_checkin_schedule.py`, the new direct tests and actual browser harness passed.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest -q test_pilot_studio_checkin_schedule.StudioCheckinScheduleTests test_pilot_studio_quiet_hours.StudioQuietHoursTests test_pilot_company_controls.CompanyControlsTests
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_checkin_schedule.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output .vance/evidence/checkin-plan-20261130-h
```

Actual Chromium + authenticated WebSocket + real disposable SQLite journal: final evidence `.vance/evidence/checkin-plan-20261130-h/report.json`, all seven stages passed. It verifies production read-only preview with the complete journal unchanged; exact synthetic-route weekly consent; the unchecked, cancelled and replayed controls; 320 px mobile layout and desktop; quiet-rule conflict and concurrent quiet-hour change rejection; exact reschedule; native-route refusal; priority mute and dry-crew scope; excluded Offline owner and separate crew; and actual revoke clears preview. The direct tests also exercise explicit false consent, expiry, exact route/journal mismatch, analog link, and signed older/tied/newer cross-channel schedule edits. Zero carrier/provider requests, model calls, SMS tasks or spend. Actual owned Chromium cleanup active processes **11 → 0**, graceful root exit code 0, no forced termination. Source hashes are in the report. Screenshots are `checkin-plan-preview-only.png`, `checkin-exact-fixture-consent-desktop.png` and `checkin-exact-fixture-consent-mobile.png` under that same evidence directory.

Preserved earlier unsuccessful runs A–D: browser fixture sampled the prior ordinary Company-on turn before its display acknowledgment persisted; sanitized differences showed an existing local voice turn completing and one assistant message, not a plan write. The fixture now waits for the actual displayed receipt in SQLite before taking the complete-journal baseline. Runs E–G advanced to production read-only pass but subsequent connected Company startup failed; fixture-only trace found the new handler's `available` local binding shadowed the existing model-readiness helper. Renamed it `checkin_idle` and verified the complete actual H run, including reconnect. This was a real integration defect, not an ignored fixture failure. Earlier evidence is preserved. No live SMS scheduling or delivery is claimed.
