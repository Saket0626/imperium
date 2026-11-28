# Exact native repeat — real browser media fixture

2026-11-28 local time. The text-repeat feature already had text-only and protected host/session coverage. This separate fixture verifies its actual local expressive media path with the existing pinned Pocket TTS sidecar, selected public Alba stock voice, muted Chromium, and a synthetic ordinary answer. It uses no actual owner data, real model inference service, provider, carrier, microphone, audio recording or expenditure.

## Proven behavior

Full corrected evidence: `.vance/studio-pocket-repeat-fixed-20261128/report.json`, `partial-report.json`, four screenshots and the strict ownership marker. `ops/test_voice_studio_pocket_repeat.py` records only native/browser PCM counts, peak and event timing; neither raw audio nor speech keys are retained. Native rendering and the production browser speech-stream/WebSocket/24 kHz PCM worklet are real. The instrumentation observes their existing events and delegates rendering/transport to the browser; it deliberately rejects installed-voice fallback or microphone use.

- The ordinary reply's exact literal was fully played as the selected Alba voice, and the durable original `played` receipt recorded its entire character count. Native PCM samples matched actual ordered browser frames, posted worklet samples, and the worklet's completed drain.
- A new explicit `Could you say that again, please?` repeated the exact original literal through the same selected native voice. Its PCM frames and worklet drain again matched. Synthesis is not assumed byte-identical; the repeated text and voice identity are exact. Only one ordinary fixture inference invocation occurred. Repeat added no durable conversation turn, message, activity, usage, task, schedule or local reminder; optional absent work tables remained absent.
- A second repeat reached actual rendered signal before Stop, then posted the stop control, disconnected the renderer, and invalidated the source. Its native stream retired with `stale-local-speech` after 5,760 samples; no full-drain completion was observed or acknowledged. A later repeat request was denied without media, model, journal or work changes. This is a transient media cancellation, not cancellation of any external work.
- The actual browser acknowledged `Browser.close`, recorded completed body, 23 total job process associations and zero active final processes, root wait/exit 0, no forced termination, `verified_closed: true`. The pinned Pocket helper independently verified its owned process and listening port closed. No fallback audio or carrier was used.

The first attempt `.vance/studio-pocket-repeat-20261128/` reached original real playback and completed the media validation, then failed a fixture snapshot that assumed an optional `studio_reminders` table existed in a room without local review/reminder support. It never attempted replay. Its exact ownership marker proves strict browser closure (19 total, zero active, root wait/exit 0; body failed). The corrected fixture fingerprints absence as `None` without initializing optional work tables and writes original media evidence before the snapshot. No production change was necessary. Earlier failure remains preserved.

## Measured browser/native events, not acoustic quality acceptance

One original and one complete repeat only; milliseconds are observed software/native events on this host, not human intelligibility or acoustic playback. The complete-repeat stream had substantial underrun, so this does **not** establish conversational latency, smoothness, or physical-listener quality.

| Measurement | Original | Complete repeat |
|---|---:|---:|
| Native first PCM | 228.4 ms | 2360.0 ms |
| Browser first rendered signal (from typed-send origin) | 651.8 ms | 3198.4 ms |
| PCM samples, native = wire = drained worklet | 175,680 | 181,440 |
| Audio data duration at 24 kHz | 7.320 s | 7.560 s |
| Synthesis request to completed browser drain | 13.316 s | 23.694 s |
| Worklet underrun | 5.699 s | 13.317 s |

The interrupted repeat measured 3.7 ms from local Stop command to cancel return, after a real rendered signal. This is **not** an acoustic stop-latency measurement. The remaining engineering question is why this host's repeated native synthesis and streaming queue delivered many underrun samples. Whole-turn listening tests and a matched multi-run buffering/throughput measurement are separate gates, not inferred from successful completion.

Reproduce with already-installed pinned assets and a new ignored output directory; do not download or enable a paid service:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe ops/test_voice_studio_pocket_repeat.py --output .vance/studio-pocket-repeat-new
```
