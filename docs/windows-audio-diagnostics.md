# Read-only Windows sound check

The owner reported inaudible voice samples. The four existing local WAV
recordings were non-silent, but an actual read of Windows Core Audio found
Chrome's application mixer session muted while the default speaker output
was not muted. At the owner's request the earlier interactive troubleshooting
unmuted Chrome only and verified the change. This is not automatic production
behavior and did not establish physical audibility.

The Start Menu now has **VANCE - Check sound**. It reads the default Windows
multimedia output's volume/mute and only the selected browser's audio sessions
on that output. It displays friendly recovery instructions. No settings change,
audio playback or recording, device name/identifier, PID, other application
details, account credentials, network or persistent report. It cannot tell
whether the listener heard anything or whether a browser was manually routed
to another device. A missing session calls for playing a test and checking
the selected device; it is not an assumed failure or success.

Commands (choose Chrome, Edge, Opera or Firefox):

```powershell
pwsh -NoProfile -File ops/vance-audio-diagnostics.ps1 -Browser Chrome -Json
pwsh -NoProfile -File ops/vance-audio-diagnostics.ps1 -Window
```

Actual local read-only JSON checks passed for Chrome (session present, no
mute detected on the default output) and Edge (no matching session on that
output). Windows Forms message-box assembly loaded successfully without
opening the dialog. Two focused tests passed including closed schema,
unrecognized browser/output-mode refusal, no setter/process launch and
launcher contract. `install-vance-studio-shortcuts.ps1 -Account fixture
-PlanOnly` returned one account-free diagnostic entry; no install in that
probe. A new per-user shortcut was separately installed, target/arguments
verified, not launched. No owner audio-state change during these checks,
no provider, physical hearing or money spent.
