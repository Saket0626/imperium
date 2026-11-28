# Studio microphone start and recovery

## Product defect and fix

The previous conversation microphone path created an `AudioContext` after
the asynchronous permission request, but never verified that its audio
actually ran. It could show **Listening locally** and submit a capture start
while its worklet had a suspended context. A revoked permission or removed
device also left the UI owning a dead stream and showing **Stop microphone**.
Recognition readiness could be lost while permission was pending, and the
late grant was not fenced by recognition state. The onboarding microphone
test had its own activation path; this correction is specifically to normal
conversation capture.

The conversation now distinguishes waiting for permission, activating local
audio, and listening. Start is cancellable while permission/activation is
pending. It explicitly resumes and requires running audio prior to the worklet
and capture start, with a 2.5-second activation wait bound. Common denied,
missing-device, busy-device, unsupported-API and activation errors give a
specific actionable status and a text alternative. The actual audio track
and context are generation-owned: unexpected track ending or context
suspension retires only that capture, releases the device and immediately
makes Retry available. An old close promise or late event cannot retire a
new device. Readiness, privacy, priority, connection and start-epoch checks
fence asynchronous permission, activation and worklet setup. This does **not**
automatically reacquire a microphone.

The hardware-loss handler does not use Stop speaking or cancel any previously
submitted turn, authorized task or external action. Its ordinary mic-cancel
is scoped to the exact live capture. It preserves any submitted transcript
request already awaiting acknowledgment; the normal explicit Stop/typing/
priority behavior remains separate.

## Evidence

`ops/test_microphone_recovery.mjs` executed the exact production mic lifecycle
source in available deterministic V8 (Node was not on the shell PATH). All 15
cases passed: denied, absent and busy device errors with retry; unsupported
API; suspended context resumes before capture; blocked/rejected activation;
late permission after recognition unavailable, mute or explicit cancellation;
device loss and stale callback; context loss; retry while old close is still
pending; context loss during worklet loading; and preserving an already
submitted turn. The existing capture/worklet regression's 19 assertions also
passed in the available V8 using a Node-VM interface shim. The existing fake
objects now implement standard track/context and DOM event APIs used by the
production controller. Synthetic control timing is not acoustic proof.

One actual muted, disposable Chromium run succeeded in 4.79s using the real
Studio, `MediaStream`/silent tracks, AudioWorklet, authenticated local
WebSocket, capture protocol and recognition worker. Its device-permission
failures and blocked activation were injected at the browser API, while the
successful retries used genuine browser audio contexts and worklet capture.
Nine checks passed:

1. Permission denied, no device, busy device, and blocked activation each
   returned actionable retry state without a mic-start wire event.
2. Actual worklet/host capture started on explicit retry.
3. A stopped synthetic track's ended event retired only that live capture.
4. A delayed event for the prior track left the new capture active.
5. Actual `AudioContext.suspend()` retired only the current capture.
6. A second retry reached live capture successfully.

No physical mic or audio provider, owner data, speech/model inference,
external requests, journal messages or tasks. The recognition worker closed.
Strict owned Chrome cleanup: Browser.close acknowledged, 21 total processes,
0 active on close, root wait/exit 0, no forced termination. The first attempt
stopped before Chrome on invalid synthetic fixture account format; corrected
to the existing valid synthetic account shape, then ran once successfully.

Private evidence: `.vance/studio-mic-recovery-20261128-2/report.json`, strict
`browser-ownership-*.json`, three local screenshots. Tested production
`voice.js` SHA-256:
`a6dd8a6fe20453d84d86663abbcdc84389bba3af9369a1c34346e025eeae0254`.

Reproduce from the checkout with an existing locally installed Chromium,
Python voice-lab dependencies, and a fresh ignored evidence directory:

```powershell
node ops/test_microphone_recovery.mjs
node ops/test_voice_capture.mjs
.\.venv\Scripts\python.exe ops/test_voice_studio_mic_recovery.py --out .vance/NEW-mic-recovery
```

The actual user's hardware, OS permission prompt, speech intelligibility and
conversation hearing are still unverified by this run. The result is a real
recoverable mic-control improvement, not a claim of physical microphone
availability or human listening quality.
