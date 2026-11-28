# Exact Studio repeat: real browser fixture

This disposable browser fixture complements `test_pilot_voice_repeat.py` (session and real loopback WebSocket/media contracts) and `ops/test_voice_repeat_ui.mjs` (production browser-controller blocks, deterministic stubs). It exercises the actual Studio HTML/JavaScript, authenticated loopback WebSocket and SQLite using only a synthetic reasoner, no provider credentials, real account data, speech rendering, microphone or spending.

## Reproduction

Use a new evidence directory for every run. The existing browser helper creates one isolated Chromium profile, owns its process tree and records verified closure separately. Do not reuse an actual user browser profile.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_repeat.py --output .vance/studio-repeat-browser-fixture-unique
```

If needed, `--chrome` specifies the installed Chromium/Chrome executable; the default is the existing Windows Chrome installation. The script uses two disposable owner stores (normal and explicitly offline) in separate authenticated rooms. It does not access, mutate or copy actual owner state. The Chrome fixture deliberately disables user speech/microphone and fails if either unexpectedly starts. Provider HTTP attempts fail the test.

## Required evidence

For each normal and offline owner mode:

1. One ordinary fixture-reasoner turn produces exact Unicode text, including punctuation. The real page displays `VANCE · text only: …`; the actual display receipt commits one `local_voice_turns` row in state `displayed`, `heard=0`, with one exact non-journal assistant message.
2. `Repeat that` and `Could you say that again, please?` each display the exact prior string under `VANCE · repeated text: …`, distinct from the original. The browser timing sample reports zero model milliseconds. A second successful repeat also proves the host accepted the first completed replay presentation; a still-active prior replay cannot start another.
3. The entire durable conversation, turn, usage, activity, task and reminder snapshot remains byte-for-value equivalent after both repeats; the reasoner has exactly one call; there is no work review or action, no heard receipt and no media initiation.
4. Clicking the actual **Stop speaking** control retires the source. A repeat then returns the explicit unavailable status and creates neither new display nor journal turn/content. Ending that room and creating a new authenticated room using the same disposable journal also denies repeat, with no recovery from history.

Expected evidence files after a successful run: `report.json`, six normal/offline screenshots (completed exact repeats, retired after Stop, fresh session denying replay), and the browser ownership JSON with `verified_closed: true`.

**Verified 2026-11-28:** `.vance/activity-env/Scripts/python.exe ops/test_voice_studio_repeat.py --output .vance/studio-repeat-browser-fixture-20261128-1` exited 0. Both normal and offline modes passed all four cases: one model invocation and one durable displayed turn, two exact repeat displays, no new durable turn/work/media/provider call, explicit denial after Stop and after a fresh authenticated room. Six screenshots and `report.json` were produced. The exact owned Chromium job closed gracefully with acknowledged browser close, zero active processes, no forced job termination and root exit 0 (`browser-ownership-vance-repeat-chrome-9aondx23.json`). Ruff and Python compile checks passed.

These are synthetic fixture evidence only, not live provider, actual handset, audible playback or human-listening evidence. This is a browser acceptance fixture, not a new production feature.
