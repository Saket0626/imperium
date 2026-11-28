# Expressive output loss and retry

## A functional voice failure, not another synthesis-speed recipe

The streaming local expressive renderer previously checked that Web Audio was
running only when a media range started. If the browser subsequently
suspended/interrupted its output context, it could continue accepting and
queueing PCM with a live renderer that could not play; its only general
timeout was 45 seconds. Closing the context alone also did not synchronously
retire all owned range objects. This can leave an apparently active voice
session with no sound, or resume stale buffered output after a later user
gesture. This is distinct from a slow Pocket producer's measured underrun;
no buffer or synthesis-parameter tuning is proposed here.

`speech-stream.js` now binds each media stream to the exact owning audio
context, session/range and existing higher-level `live` fence. A non-running
context state or subsequent media callback immediately disconnects and
retires that renderer and closes the exact WebSocket. Mid-range context
loss signals the existing no-fallback expressive failure; it cannot mark
a range drained, invent a heard prefix, or replay the same words through
another voice. The UI retains the visible text and existing Stop behavior;
work updates use their existing text fallback, not a new action state.
Explicit global shutdown synchronously retires every owned media object
before closing the context. Late state, wire or worklet callbacks are inert.
An explicit later preparation gesture can resume a suspended context or
recreate a closed one, but only new media is admitted. No speech starts
automatically and no external task is cancelled by this renderer change.

## Actual matched browser evidence

The pre-change asset from commit
`1a241d73385da2e5db315459d3e82eea74538a71` was served only by a disposable
baseline fixture. Both arms used the same previously generated synthetic
speech clip from the isolated LFM3 lab, exact literal “The capital of France
is Paris.” (24 kHz, 61,440 samples, 2.56 s). The cached clip's SHA-256 is
`87b606cb8020c26844f185f63f2b961d8e13bec4b5bd339e8ee6fae1cbf19fb0`.
It is the first synthetic response documented in the earlier native voice
lab, not real user speech. The fixture performs no new synthesis. It
replays the verified clip with bounded 25 ms frame-arrival pacing through
the actual authenticated Studio host, exact range, WebSocket, production
speech worklet and muted Chromium. The reasoner and renderer are fixtures;
this is not a new Pocket-vs-LFM3 speed or naturalness comparison.

Both arms reached actual worklet signal and active streaming. The fixture
then called actual `AudioContext.suspend()` while the range was playing.

| Measure | Pre-change | Current |
|---|---:|---:|
| Renderer remains attached after 350 ms of suspension | Yes | No |
| Browser suspension state notification to disconnect | Not observed in fault window | 0.1 ms |
| Journal at fault-window observation | `ready`, heard 0 | `interrupted`, heard 0 |
| Completed range or fallback after fault | None observed in window; explicit Stop needed | None |
| New explicit retry | Not part of baseline arm | Exact 61,440 sample drain; new reply `played`, heard 31 |

The baseline was explicitly stopped and ended after the observation; the
test does not claim that the old code fabricated a completion. In the
candidate, the old node never emitted finished even after the context
was explicitly resumed and a new turn completed. No buffered or installed
voice fallback, duplicate completion, old-range ACK or provider effect.
The screenshot confirms the honest existing “Expressive speech stopped.
The reply is available as text.” status. Timing is from browser events,
not actual speaker/acoustic interruption latency or human hearing.

One paired real Chromium run completed in 7.653 seconds with strict owned
closure: acknowledged Browser.close, 21 total processes to zero active,
root wait and exit 0, no forced termination. Both fixture host threads and
sessions closed. Private evidence:
`.vance/studio-output-recovery-20261128/report.json`, ownership marker and
local screenshot. Exact baseline asset SHA-256:
`ea7f12317c6e97ebe08dcf683ee9fb51ce82c7d20b06ed094312200cdc4fc6e9`.
Current tested asset SHA-256:
`4a1e658d0234d27b47d789493edb126e715d01a8e99fc0ff291aa65ba5b2b26c`.

## Source regression and reproduction

The full existing `ops/test_speech_stream.mjs` protocol/worklet assertions
pass against the actual current source in available V8, including exact
authorization, sequence/format/bounds, complete drain, no fallback after
PCM, stale stop and bounded queue. Five new output-context gate groups
pass: suspended and interrupted context, a callback preceding statechange,
explicit global shutdown and old-context retirement, and a normal complete
range followed by closed-context recreation. Tests cover late completion,
late PCM and stale state events after new ownership. Node was not on this
shell PATH; the same source test was executed in V8 using a Node VM/timer
interface shim. Ruff, compile and Git diff checks pass.

Reproduce without download, native inference or a physical microphone, using
the existing cached synthetic fixture and fresh ignored output:

```powershell
node ops/test_speech_stream.mjs
@'
import subprocess
from pathlib import Path
Path('.vance/output-context-baseline-1a241d7.js').write_bytes(subprocess.check_output([
    'git','show','1a241d73385da2e5db315459d3e82eea74538a71:prototype/imperium/pilot/voice_lab/speech-stream.js']))
'@ | .\.venv\Scripts\python.exe -
.\.venv\Scripts\python.exe ops/test_voice_studio_output_recovery.py --out .vance/NEW-output-recovery --baseline .vance/output-context-baseline-1a241d7.js
```

The actual user's audio hardware, device settings, listening comfort and
speech quality remain separate acceptance gates. The verified change is
immediate, exact cancellation on output-context loss and reliable recovery
on a fresh explicit turn.
