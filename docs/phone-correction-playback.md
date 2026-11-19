# Spoken Calendar correction and browser playback

This local Batch B increment exercises two parts of the same interaction. A
managed replay tests a spoken repair and its authorized outcome. A separate
Chrome run tests real local speech-engine events and the conversation journal.
The owner service stayed disabled. Real provider writes and spending were zero.

## Spoken correction over jittered phone-format audio

The managed replay started from `c4906c3` with the existing Qwen3-4B and Vosk
assets. It used an authenticated loopback WebSocket and synthetic 8 kHz μ-law
audio with 0–16 ms additional spacing per packet. The conversation anchor was
November 17, 2026 in America/Chicago. The replay passed all 20 checks in four
turns, with three spoken turns and one typed status question.

- The first utterance proposed checking Thursday, November 19 from 8 AM to noon.
  A second utterance, “Actually, this Friday, same time,” arrived while the
  proposal reply was active. The recognition watch confirmed speech 1,222.6 ms
  after packet submission began, at source sample 14,400. That clock measures
  from packet submission, with synthetic media and software notification.
- The test sent an interrupt with a 12-character simulated playback prefix and
  confirmed that the Thursday proposal still awaited approval. Processing the
  correction then cancelled that proposal without a provider effect. A stale
  Thursday approval was rejected. Friday, November 20 kept the same hours and
  calendar, and required its own exact review.
- After a fixture SMS approved Friday, the worker issued one exact Calendar
  availability read. During the connector hold, typed status reported queued or
  preparing work in 211.1 ms, including the saved-status lookup. The later
  spoken status used the verified receipt showing Friday busy from 9 to 10 AM.
  The fixture follow-up SMS reported the same result. A duplicate approval
  caused no second read. Only the simulated playback prefix entered history.

| Turn | Finish or submission to text | Model call | WAV synthesis |
| --- | ---: | ---: | ---: |
| Thursday request | 21.304 s | 20.516 s | 23.274 ms |
| Friday correction | 40.909 s | 40.484 s | 26.306 ms |
| Typed pending status | 211.147 ms | — | 9.518 ms |
| Spoken verified status | 26.910 s | 25.937 s | 40.494 ms |

Each row has one sample. WAV synthesis ran after obtaining the reply text.
Across the three distinct model turns, median inference was 25.937 s and
nearest-rank p95 was 40.484 s. The fixture connector took 218.5 ms, including its
intentional hold. Managed startup verified inference in 129.812 s, and Vosk
prepared in 1.468 s. All 102 media frames decoded. Peak feed queue wait was
188 ms and no frame was discarded. The 55 archived source hashes match. The
supervisor, model, web process and worker exited zero.

## Browser interruption and journal

An isolated, muted Chrome 157.0.8103.79 session ran the shipping voice page over
the actual authenticated lab WebSocket, using a local installed voice, a fixed
synthetic reply and an isolated SQLite store. Each Stop click came after the
first reported word boundary with a nonzero acknowledgment. The journal was
compared to that exact prefix after every click. The test observed the speech
engine, browser events and outbound frame order. There was no acoustic or
listener measurement.

Before the change, Chrome posted `cancel-reply` before calling local synthesis
cancellation in all three traces. One original timestamp-only comparison
treated a tie as a pass. The sequence recorded by the probe resolves that tie.
The new deterministic regression reproduced the ordering error with a
simulated 300 ms synchronous transport delay. The browser now fences late
events and cancels local playback before any cancellation frame. It samples
the return of the local cancellation call before entering transport code.

| Browser signal | Before | After |
| --- | ---: | ---: |
| Local cancellation returned before cancellation frames | 0/3 | 10/10 |
| Exact acknowledged prefix saved | 3/3 | 10/10 |
| Utterance started after Stop | 0 | 0 |
| Stop to `speaking` false, median / p95 | 0.4 / 1.0 ms | 0.2 / 0.5 ms |
| Stop to terminal synthesis event, median / p95 | 0.30 / 1.10 ms | 0.25 / 0.60 ms |

p95 uses nearest rank. The 3 and 10 repeats characterize these runs only. Both
Chrome processes exited zero. The second server logged one empty HTTP handshake
at shutdown, after the ten journal checks. Both managed and Chrome lanes need
actual device playback and an owner listening session to establish the acoustic
target. An end-to-end measurement still needs to include speech confirmation,
the browser Stop event and device output in the same run.

## Reproduce and review

Run the deterministic transport-delay and timing tests with Node and the Python
integration coverage in the existing environment.

```powershell
node ops/test_voice_timing.mjs
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -q test_pilot_local_voice test_pilot_voice_interruption test_pilot_voice_capture test_pilot_revisions test_pilot_voice_timing test_pilot_voice_activity test_pilot_voice_endpoint test_pilot_recognition_control test_pilot_recognition_preparation test_pilot_recognition_worker test_pilot_voice_contention test_pilot_voice_analysis
```

All 172 focused Python tests and eight browser contract suites passed. The
browser suites ran through Node REPL imports because the shell has no `node`
executable on its path. The private `.vance/managed-phone-correction-*` and
`.vance/native-chrome-playback*` evidence preserves the run commands, scripts,
hashes, timings and both browser results. The browser and managed probes use
fresh report directories on each replay to preserve the original evidence.

The next voice check needs measured device stop and first intelligible audio,
with separate cases for a Stop click, an intentional spoken interruption and
brief backchannels. Local general-model latency still exceeds the voice target.
The live handset needs Bandwidth outbound authorization for the existing free
trial. Native iPhone messaging, an actual owner call, Hume and human evaluation,
offline crew scenarios and production-scale acceptance remain open.
