# Native recognizer startup reliability (local Studio)

Status: verified with the existing installed Vosk model through an actual
loopback authenticated `BrowserVoiceLab` and a disposable synthetic account;
no Qwen/Pocket model, real owner journal, microphone, external provider,
recording or spending. The original two real owner startup failures in
`.vance/studio-offline-owner-check-20261127-resume2/auth.json` are unchanged.
Those reports observed `preparing` followed by `unavailable`, but omitted
timing and reason, so their exact cause remains unknown.

## Causal measurement and fix

The former decoder warmed ten 100-ms zero PCM frames, flushed, and reset,
using a five-second elapsed wall deadline on the worker. This treated CPU
scheduling delay as decoder failure. Native decoder construction was also
synchronous before the control socket's `ready` event.

The same pinned model, disposable owner journal, production controls and
native decoder were exercised without imposed contention, with this probe
and twelve bounded busy child processes confined to **one** logical CPU,
and with a 5.25-second scheduling delay deliberately inserted after the
first native preparation feed. The stress children each have a 25-second
work ceiling, are terminated if still running at probe exit, and use no
user data. This severe synthetic stress is not a production workload or
an exact reproduction of the original owner's environment.

| Case | Former result / preparation wall | Intermediate result / total startup | Final result / total startup |
| --- | ---: | ---: | ---: |
| Three baseline trials | Ready 3/3, 481–2437 ms | Ready 3/3, 628–4336 ms | Ready 3/3, 430–481 ms |
| One-core / 12 busy contenders | Unavailable, 6519 ms, 516 ms native thread CPU | Unavailable, 20.05 s (hard total startup deadline), 328 ms warm-up thread CPU | Ready, 24.28 s; 12.70 s warm-up wall, 1.23 s warm-up thread CPU |
| Explicit 5.25 s scheduling delay | Unavailable, 5256 ms, 16 ms native thread CPU | Ready, 7.84 s | Ready, 7.97 s |

The former native wrapper explicitly caught the legacy wall-deadline
exception in both stress cases, proving this failure mode rather than
merely correlating with CPU use. Baseline and extreme runs varied with
machine scheduling and are small exploratory samples, not percentile or
significance estimates. The intermediate 20-second total bound failed
under the deliberately extreme contention because it now also included
native constructor wait. The final **30-second** wall cap provides finite
scheduling margin based on the observed 24.28-second total startup,
while retaining a five-second active-thread CPU budget. In the final
contended case all twelve children were alive before connect/at ready;
none were alive at the terminal recognition event. Thus recovery after
contention eased is demonstrated; continuous starvation beyond the bound
is intentionally not guaranteed to succeed.

The browser control socket no longer waits for native construction.
Final baseline `ready` events arrived 12.9–24.9 ms from authentication,
versus 182.0–220.5 ms before (non-matched background load); baseline
recognition terminal events arrived 465.8–524.2 ms. The deterministic
clock reply completed 37.5–86.6 ms after submission while recognition
was still preparing. Under extreme contention the ready event arrived
906 ms after auth and a typed clock reply completed in 2.94 s, before
ASR readiness; the injected-delay reply completed in 153 ms before ASR.
All cases closed cleanly with zero accepted capture frames, external tasks
or provider traffic. This tests readiness and control liveness, not actual
speech recognition quality, microphone ownership, audio playback or a
heard conversation.

## Actual owner-local recheck after the fix

The existing owner's credential-free offline Studio was launched using one
explicitly started pinned Vulkan warm host, without competing heavy tests.
The authenticated loopback handshake completed in 78.0 ms; native recognition
reported `preparing` and then `ready` at 3142.8 ms, null failure reason. All
four expressive stock voices, exact local reminders/review and work-media
capability were available; carrier and external execution were disabled.
Studio launch from the ready warm host was 3047 ms, with authenticated idle
slot preflight and local Pocket synthesis probe. On Stop, the lease reset
and all three owned endpoint roles closed, each confirmed twice; cleanup
109 ms and process exit zero. The independent warm host remained ready for
the next isolated synthetic profile, as expected. No owner utterance, action,
provider credential or physical listener was used.

Evidence: `.vance/warm-owner-voice-recheck-20261127/owner-auth.json` and
`owner-report.json`. This establishes actual owner readiness and local model/
synthesis availability, not actual speech transcription or a human-heard
conversation. The two original recognition failures remain preserved.

## Implementation fence

- The native constructor, synthetic preparation, and native decoder calls
  share one exclusive worker. Constructor failures leave authenticated
  text/control usable. The browser never admits capture while preparing.
- Worker startup has a single 30-second total wall deadline and a separate
  5-second active worker-thread CPU budget; the native preparation checks
  cancellation and these bounds between calls. Thread CPU does not measure
  other native threads, so the total wall deadline remains necessary.
  Standalone legacy preparation callers retain the prior five-second wall
  contract. There is no automatic retry or larger unbounded workload; the
  synthetic workload remains exactly ten zero PCM frames and flush/reset.
- The control loop independently observes the deadline even if a native
  call is stuck, reports terminal unavailable, rejects new capture, and
  never accepts a late ready result. A native call is not forcibly killed:
  close is acknowledged within the existing bounded wait, the worker
  owns and resets its decoder until it actually returns, and a second
  session/decoder is not admitted until the old worker exits.
- `ready.recognition` and `recognition-state` atomically publish only
  state, elapsed_ms, and fixed reason (`deadline`, `cpu-budget`,
  `cancelled`, `native-error`, `not-configured`, or `closed`; null on
  normal startup). The terminal decision never changes due to late work.
  Internal snapshots also distinguish worker wall time and worker-thread
  CPU time when it completes; never raw error text, paths, transcripts,
  PCM, or native exception details.
- Closing or cancellation of startup does not imply cancellation of any
  external work. The existing capture/playback/context fences remain in
  place; ordinary speech interruption while preparing does not manufacture
  a capture or cancel the assistant's independent startup.

## Reproduction and acceptance

Use the existing local Vosk environment and asset (no downloads):

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/probe_vosk_startup.py --model .vance/assets/vosk-model-small-en-us-0.15 --output .vance/vosk-startup-new.json
.\.venv\Scripts\python.exe -m unittest test_pilot_recognition_startup_budget test_pilot_recognition_preparation test_pilot_recognition_worker test_pilot_recognition_control test_pilot_voice_timing -v
```

Preserved local sanitized measured reports:

- `.vance/vosk-startup-before-20261127-115337.json` (legacy failure mode)
- `.vance/vosk-startup-after-20261127-115654.json` (intermediate 20 s bound)
- `.vance/vosk-startup-final-20261127-115916.json` (final 30 s bound)

31 existing focused tests passed; seven new tests passed for exact
synthetic volume, CPU/cancel boundaries, host deadline while blocked
constructor, close/late result fencing, redacted constructor failure,
authenticated text while blocked, early capture refusal and second-decoder
admission prevention. Ruff and Mypy of the two changed runtime modules
passed. A larger voice regression was intentionally interrupted before
completion to remove local contention for a fresh actual owner Studio
check; it is not counted as passed. Actual owner readiness and physical
microphone/voice acceptance remain separate evidence.
