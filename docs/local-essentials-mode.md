# Local Essentials — private no-model fallback

**Start Menu > VANCE Studio > VANCE Studio - Local Essentials** is a separately installed, explicitly chosen fallback when the normal local AI model, recognition or native voice renderer cannot start. It reuses the existing enabled owner profile and the same authorized private Offline Studio runtime, not a separate assistant identity or a new cloud service. Normal Quick start Offline remains unchanged. Use it again whenever model-generated dialogue is wanted.

- Does not start Qwen, lease an existing warm model, load Vosk, instantiate Pocket TTS, load provider credentials, connect to a service, run a carrier/dispatch worker, open a public listener, or alter saved provider authorization. The existing private owner profile and standard Studio/worker ownership locks are rechecked before starting. Only the same credential-free local browser child starts with a new minimal state-only configuration and an isolated environment.
- The workspace title and separate accessible note explicitly say there is no conversational model or microphone. Model-dependent starter cards are replaced with local time, a local reminder and the optional private Company entry. Ordinary open conversation gets a truthful unavailable response, not a promise that the model is starting. An installed browser/system text voice may still read a reply if selected; no native speech engine is started or physical hearing asserted. Existing local privacy, human-priority, scope and exact review boundaries continue to apply.
- Create an exact local reminder through Activity → Local reminders → New reminder, select date/time in the saved timezone, inspect exact review, approve once. It saves only the local-visual-only reminder, not a text or call; the existing optional local reminder monitor remains independent. Other model-free controls and reference/Company affordances remain subject to their existing rules.
- The separate one-use loopback browser link is never printed as a bearer; the user can Leave or stop the launcher. The process, port and URL are retired using the same owned-child checks. The new Start Menu entry was installed using the existing verified Offline shortcut's exact owner config/account arguments and verified not to modify that shortcut. The actual owner profile was not launched for testing.

## Actual evidence

The first isolated synthetic-owner browser run A exposed a real product issue: ordinary open conversation falsely said the model was still starting when no model had been started. Fixed the no-model branch to report unavailable; separate actual run B passed five behavior stages, but 320px visual inspection found the mode note overlapping generic starter cards. Fixed the note layout, actual title/intro and model-free starters; run C passed the five actual stages with no overflow or note/starter overlap at 320 and 390px. The local launcher reported readiness 0.859s; the authenticated mode was visible 1.891s from synthetic launcher spawn (not the model-ready timing or a performance guarantee). Exact local reminder review produced one durable verified local schedule with the expected selected timezone/instant, no SMS, and explicit Leave; the owned process, Chromium job, local port and URL all closed. Report .vance/offline-essentials-browser-20261202-c/report.json SHA256 69bac32ae3140f51cbc7e601323bbf38a92d6ccae00be83b3e3331ab30251d37. No real owner/provider/model or money involved.

Three launcher admission unit checks and a direct Offline no-model reply/mode constructor check passed. The EssentialsOnly PlanOnly returned exactly one new shortcut, and the actual Start Menu target and arguments were verified without launching real owner state.

Commands (use disposable fixture, not the actual owner profile, for verification):

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .venv/Scripts/python.exe -B -m unittest test_offline_essentials test_pilot_offline_owner
    .vance/activity-env/Scripts/python.exe -B ops/test_offline_essentials_browser.py --output .vance/offline-essentials-browser-NEW

This is a real local degraded-mode fallback for private tools, not a claim that conversational AI works without a model, a live phone or habitat deployment.

Final source-pinned integrated browser run D repeated all five stages, 11 exact source hashes unchanged, local launcher ready 0.656s, authenticated mode visible 1.375s, usable room 1.422s from synthetic launcher spawn. Strict child, port, URL and browser closure. Report .vance/offline-essentials-browser-20261202-d/report.json SHA256 0495330a75b8e85cd962ffa761c9bc59efde952f292a591fb099e80a4fc63195. No model, ASR, provider or spending.

The normal/Offline startup failure status now names the installed Local Essentials fallback rather than only suggesting another model restart. Experimental trial wording remains separate; no automatic mode switch. Five actual preparation browser gates passed; .vance/preparation-essentials-fallback-20261202/report.json SHA256 8f7e5ba184326067f75b249b6c82fab2abdf8ca5c616274e4b62f39c87852cc2.

The independent [local reminder monitor](local-reminder-monitor.md) now also
provides an explicit **Open Local Essentials** choice alongside its regular
Offline Studio option. It supplies the same current exact owner admission
fence under the existing Studio/worker locks; it never auto-launches or exposes
reminder details. Actual synthetic native Tk and private Chromium due-notice
proof is documented in the monitor record.
