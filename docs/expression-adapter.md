# Optional expression analysis boundary

Batch B implementation increment; **not voice or Hume live acceptance**.
The boundary is now attached to the actual local browser capture/voice path with
opt-in synthetic fixtures; see [integrated lab evidence](voice-analysis-lab.md).
The [sequenced capture path](voice-capture-faults.md) also supplies aligned decoded
phone frames and fences stale media. This is local replay, not carrier acceptance.
See [account/billing/data research](hume-integration.md) for unresolved live gates.

`pilot/audio.py` and `pilot/expression.py` implement a replaceable transport contract
and the current Hume Expression Measurement v1 audio protocol. This is independent
of EVI voice synthesis. The fixed network endpoint uses TLS, a server-side API key,
no inherited proxy, bounded message sizes/queues and a silent payload logger.
The optional transport is pinned to `websockets==15.0.1`; install with
`python -m pip install -e '.[expression]'` or the existing environment lock.

## Settings and authority

`communication.analysis` is separate from wording and voice settings:

```json
{"analysis": {"enabled": false, "provider": "none"}}
```

`voice analysis on/off` changes the explicit owner preference. Style switching
and wording reset preserve it. A preference is insufficient to transmit audio.
`ExpressionSidecar.from_preferences` can read a current preference callback so
opt-out drops queued frames and prevents subsequent media dispatch. The existing
conversation handlers persist the preference. The browser harness now attaches
it to capture using local fixtures only; live provider session gates remain open.

Network audio also requires an ephemeral session-bound `AnalysisPermit`, issued
outside conversational/model input, with independently verified product access,
session consent, retention/deletion and zero-cost resource eligibility. It is
single-use, has a monotonic expiry of at most five minutes, can be revoked, and caps media within a reserved free
allowance (10–30 seconds). No permit or Hume key is configured in the owner's
runtime. A fixture permit cannot open a network transport. There is no automatic
retry, reconnect, budget renewal or replay of audio after a lost session.

Raw PCM and expression arrays are transient and excluded from normal repr/logging.
The component does not import or write the personal memory store, execute tools,
approve work, establish speaker identity or classify a clinical condition. Its
only optional output is a bounded cadence suggestion. Explicit instructions win.
The current hesitation/confusion thresholds are **untested adaptation hypotheses**,
not evidence of comfort or better conversation.

## Audio and timing

The current provider protocol accepts mono signed little-endian 16-bit PCM at
16 kHz. The adapter configures it before media, sends binary samples and reads
session-relative measurement windows; IDs restart on a new connection.
[Hume audio protocol](https://dev.hume.ai/expression-measurement/docs/audio/realtime),
[session lifecycle](https://dev.hume.ai/expression-measurement/docs/sessions).

`PhoneMulawFrames` decodes continuous 8 kHz G.711 μ-law and performs deterministic
2× linear interpolation. One source sample (125 μs) is held for its neighbour;
flush repeats the last sample. Chunked and whole-file conversions produce identical
bytes and exactly 2N output samples. Source/output positions and capture timestamps
remain aligned. Conversion cannot restore frequencies lost in phone audio.
Gaps are rejected rather than silently joined or filled.

Each frame and cue is bound to the local session, trusted speaker identifier,
turn and generation. Cues also carry provider-session and window IDs. Mixed,
duplicate, out-of-order, future, expired and stale-generation results cannot change
cadence. Unknown labels are accepted as inert observations; scores are independent,
not probabilities that must sum to one.

The voice producer offers frames without performing network I/O. At most eight
frames (configurable up to 32), one current cue, and two worker threads per process
are retained. Slow analysis/backpressure retires the sidecar; conversation continues
without it. A throttled/lost frame retires the provider clock rather than letting
accepted-media time drift against local capture. A new session needs fresh binding
and authorization. Provider loss, settings revocation, source gaps and expiry do
not cancel or otherwise alter external work.

Close reports whether its worker actually exited and cleanup succeeded. It does
not claim to kill a blocked thread. An already-dispatched network write cannot be
retracted; no new frames are scheduled after the gate retires, and an in-flight
send may still finish. The provider contract allows another analysis implementation
to supply the same scoped cues/lifecycle without exposing Hume's socket or permit
internals to the conversation.

## Reproduction and evidence

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p test_pilot_expression.py -v
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_profile*.py' -v
.\.venv\Scripts\python -m mypy prototype/imperium/pilot/audio.py prototype/imperium/pilot/expression.py prototype/imperium/pilot/profiles.py
```

Seventeen component tests pass, including an actual loopback WebSocket exchange
with synthetic credentials/zero PCM, binary media, the close handshake and bounded
provider outage. Tests cover canonical μ-law values, chunk invariance, phone window
alignment, separate live gates, media cap, pacing, stale/duplicate/cross-speaker
cues, interruption/reconnect generations, opt-out during a stalled connection,
queue overflow and worker capacity. Nine profile/thread tests pass, including
independent opt-in/reset and unchanged execution authority. Three changed modules
pass mypy. These are synthetic/local protocol results, not provider entitlement,
real-microphone transcription, carrier audio or human listening results.

Next: extend the integrated local fixture path with blinded same-voice listening
tests and actual owner-microphone timing. Existing local voice instrumentation
and cancellation remain distinct from carrier/acoustic acceptance. Live Hume media remains gated until the separate
account, consent, retention/deletion and $0 checks are genuinely verified.
