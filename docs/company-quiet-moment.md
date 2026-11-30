# Optional Company quiet moment

The existing Studio already exposes saved-fact inspection/correction/forget,
conversation activity, recent dialogue, conversation lanes and focus,
reference shelf, and latest-exchange deletion. Company also has an actual
short word chain and a temporary private writing space. The new quiet moment
offers a different experience: space without any question, response, or
pressure to keep engaging.

In an authenticated offline owner Studio, turn Company on in personal or
habitat context and expand **Company & memory → Take a quiet moment**. Choose
**Your own pace** or an optional page-local one-, three-, or five-minute
countdown, then **Begin quiet moment**. The panel presents a simple neutral
invitation, and if you choose a duration, a visible countdown/progress bar.
There is no alarm, sound, notification, autonomous follow-up, or need to
answer. Finish at any time; a timed completion displays a quiet message only.
It respects an unsent composer draft and does not move focus away from the
composer at automatic completion. The ordinary conversation, mic, mute,
work review and external action controls remain independent. This is not an
operational timer, clinical intervention, medical guidance, or inference
about how anyone feels.

The feature reuses the existing authenticated offline owner Company
activity capability, scope and turn generation, current enabled owner
snapshot, idle media/work gate, visible expanded panel and current unmuted
session. Connected Company, normal owner, dry-crew and independent crew
profiles cannot use it. A current local writing draft or word game blocks
starting a quiet moment; the panel never discards those local activities
to start itself. Explicitly starting either other activity retires the
quiet moment. Ordinary turns, acknowledged Stop, scope/turn change, parent
collapse, visibility loss, priority mute, observed account revocation or End
retire it, clearing selection, countdown and status. New sessions cannot
resume it. While timed, its bounded one-second monotonic-clock callback
rechecks the exact local binding; late callbacks cannot recreate state or
cancel a newer timer. An expired timer completes only while current and
visible; hidden timers are retired, not paused for later replay. The current
saved owner snapshot is updated by the existing Studio state flow; there is
no new background authorization polling or remote connection.

`company_quiet_panel.js` is an isolated page-RAM controller. It has no
conversation/model/tool/provider/socket API, no storage, notification,
speech, audio or write dependency, no durable engagement statistics or
personal data. No session content, elapsed time, activity, preference or
completion is journalled. The only CSS/host changes are the Company panel
asset, section and existing lifecycle/binding hooks. No new natural-language
grammar, reasoning policy, or operational capability is introduced.

## Verification (2026-11-30)

- 21 exact-source isolated V8 guards PASS: duration choices, self-paced,
  monotonic clock, explicit and automatic finish, no focus steal, concurrent
  activity, stale callbacks, scope/generation, hidden/collapse/revoke/End.
- Actual authenticated disposable Chromium B PASS all eight stages. A real
  one-second countdown tick was observed; expiry was accelerated by advancing
  the fixture's monotonic clock. Self-paced and timed completion made zero
  new WebSocket frames, no media creation or speech calls and no SQL journal
  changes; the unsent composer draft remained exact. Actual letter/game
  interlocks, Stop ACK, visibility/collapse, habitat and dry-crew switches,
  priority mute/resume, new session, connected owner exclusion, independent
  crew exclusion and account revoke/refresh all passed. Desktop and 320px
  mobile screenshots inspected; Finish button ≥44 px, no horizontal
  overflow. Strict Windows owned browser job closure verified 11 active
  processes to zero, no forced termination, root exit zero.
- Attempt A exercised the timer and responsive screenshots but failed the
  combined unchanged DB/wire/media assertion before distinguishing those
  three cases. It remains preserved. B awaited the preceding ordinary
  context state response before taking the baseline, and separated diagnostics
  without weakening any invariants; all eight stages passed.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe ops/test_voice_studio_company_quiet.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/company-quiet-20261130-b'
.\.venv\Scripts\ruff.exe check ops/test_voice_studio_company_quiet.py
```

The portable isolated controller test is `node ops/test_company_quiet_panel.mjs`;
the exact source ran in V8 on this host. Evidence:
`.vance/evidence/company-quiet-20261130-b/report.json`, screenshots, source
hashes and browser ownership record. Provider calls 0, model calls 0, spend
$0. This demonstrates local interaction and privacy, not wellbeing or physical
hearing, operational crew readiness, or consent to any external action.
