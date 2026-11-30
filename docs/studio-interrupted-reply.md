# Studio speech interruption and repeat affordance

When a user stops a spoken reply, Studio previously kept the full generated
text visible without identifying which part playback had actually confirmed.
That was particularly confusing in a follow-up: the browser showed words
that VANCE's durable conversational journal correctly did **not** retain.

Studio now preserves the exact generated visible reply, visually marks the
unconfirmed remainder, and adds a separate accessible explanation of the
conservative browser-reported Unicode-character boundary. For an original
reply the note explains that visible text is not proof of hearing or a fully
available retained speech context. A stopped repetition explicitly leaves
the original completed reply unchanged. A withdrawn saved-work status
retires its previous note rather than attaching stale playback evidence to
the new status. Local audio cancellation still precedes the visual update
and interrupt wire message. There is no extra played/displayed receipt,
durable journal write, action change, or claim of a physical listener.

When the existing authenticated host positively confirms an exact completed
ordinary normal/Offline conversation reply, a **Repeat reply** button appears
alongside Copy reply. It sends the same explicit local `say that again`
control, independently revalidated at the host. It neither regenerates the
answer nor creates a model turn, new durable conversation entry, external
action or clipboard write. Current voice/text presentation preferences apply.
An incomplete reply never opens the button. A stale, hidden, withdrawn,
private, muted, busy, superseded or changed source cannot trigger repetition;
the existing exact repeat control and its limits remain unchanged. Clicking
leaves unrelated unsent composer text intact.

## Actual browser and journal evidence

The disposable real authenticated Chrome fixture used the production host,
WebSocket, streamed PCM AudioWorklet, Stop/acknowledgment paths, Studio UI and
SQLite journal. The reasoner returned two fixed ordinary literals, and a
synthetic 24 kHz PCM tone stood in for each rendered range. There was no native
model run, external provider, physical microphone or human hearing.

In `.vance/studio-interrupted-reply-20261201-3/report.json` (SHA-256
`41977c11e29f3f92f7b82d0c630cf50ee982ec6af1da06e658f4a48e6b069038`), all four
body stages passed and the owned Chrome and relay worker closed, relay port
closed, and source hashes remained unchanged:

- Stop after a complete first range and a real rendered digital signal in
  the second range preserved precisely **18 of 77** original Unicode
  characters, including `Zoë saw a lens ✨. `, and visually distinguished the
  other 59 characters without altering the literal reply. No complete played
  ACK was sent. Stop click to worklet disconnect was **1.9 ms** and local
  cancellation returned in **1.7 ms** on this one fixture observation; these
  are digital browser measurements, not acoustic stop time or latency p95.
- The next model fixture's actual host-supplied history contained exactly
  the conservative original 18-character assistant prefix, not the visible
  77-character reply. A second reply completed and the positive host proof
  enabled Repeat reply.
- Clicking Repeat reply presented precisely the saved second reply through
  the same real browser stream, retained the unsent composer, made no model
  call, and left the complete durable turn/message/task/activity/usage/local
  reminder snapshot unchanged. Exactly two fixture model calls in total,
  zero provider requests, work, physical mic use or installed/buffered voice.
- Ending the authenticated private session reached the Session ended state
  and closed the owned components.

Actual screenshot evidence in the report directory: `interrupted-reply-exact-tail.png`,
`repeat-complete-reply-affordance.png`, and `repeat-reply-no-model-no-work.png`.
The first two were visually inspected. The earlier two incomplete reports
remain preserved: a fixture script evaluated before `voice.js` initialized,
then a fixture account lacked the connected local-review capability. Neither
reached the product assertions; the final run used the existing connected
revision fixture. Production permission checks were not changed.

## Source regressions and reproducibility

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_repeat test_pilot_voice_interruption test_pilot_studio_presentation
.\.venv\Scripts\python.exe ops/test_voice_studio_interrupted_reply.py --out .vance/<new-output-dir>
node ops/test_voice_interrupted_reply_ui.mjs
node ops/test_voice_copy_ui.mjs
node ops/test_voice_repeat_ui.mjs
```

- **55/55** related host source regressions passed (31.925 s), including
  ordinary repeat, media, interruption/persistence and presentation controls.
- **7/7** deterministic exact-production JavaScript groups passed for the
  new feature: zero/partial Unicode boundaries, complete/stale/no source,
  withdrawn-status cleanup, transient repetition, stale/private/busy
  repeat guards, and stop/acknowledgment order. No extra wire authority.
- The older copy/repeat JS fixtures initially failed even against the
  unmodified parent source due to an obsolete visibility-handler locator
  and missing new runtime stubs. Their test-only locator/stubs now match the
  actual current production controls; **28** copy cases and **3** repeat
  groups pass. No production checks were bypassed. The independently stale
  task-date JS fixture also lacked `retireFinishWait`; no claim is made for
  that unrelated suite. V8 executed the exact source test functions because
  Node was not installed; no runtime or spend was added. Python Ruff and
  formatting checks passed.

No claim of subjective voice quality, physical hearing, natural speech ASR,
carrier, Google/Hume access, paid access, or live owner data accompanies this
local product increment.
