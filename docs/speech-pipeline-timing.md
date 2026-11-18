# Speech stage accounting — partial Batch B evidence

Subsequent recognition/control work and its incomplete phone/noise pipeline
results are recorded in [recognition worker](recognition-worker.md).

Reference `5d3b0b9`. The full VANCE goal and Batches A/B/C remain open. This increment
measures software stages without treating callbacks, generated files or simulated
acknowledgments as sound heard. Owner runtime remains disabled; $0, SMS0, empty
public origin and the original uncertain SMS/provider403 are preserved.

## Browser and recognition measurements

The local lab's export is version 2. Each turn has a pinned monotonic origin and
an explicit origin label: last RMS activity, Finish request, typed submission, or
turn receipt when earlier timing is unavailable. RMS activity can include noise
and is not a semantic or acoustic end-of-speech annotation. Manual transcript
review followed by Send is a new typed input; its measurements do not pretend to
include the earlier microphone/review interval.

| Measurement | Actual boundary |
| --- | --- |
| `asr_feed_ms`, `asr_feed_calls` | Capture-local decoder feed/JSON work and count |
| `asr_flush_ms` | Final decoder result/reset work |
| `activity_to_finish_request_ms` | Last detected RMS activity to browser Finish |
| `finish_request_to_send_ms` | Finish request through worklet tail flush |
| `finish_send_to_transcript_ms` | Browser Finish send to final transcript receipt; includes transport/server work |
| `submit_to_turn_ms`, `turn_to_reply_ms` | Browser send/turn/reply event intervals |
| `model_ms`, `proposal_ms`, `reasoning_and_proposal_ms` | Existing host stages; no extra inference |
| `reply_to_synthesis_request_ms` | Reply receipt to first synthesis request |
| `synthesis_request_to_start_event_ms` | Synthesis request to engine start event, including any queue delay |
| `synthesis_start_to_first_word_event_ms` | First engine start to first word boundary callback |
| `synthesis_request_to_end_event_ms` | First synthesis request through last chunk's normal end callback |

The compatibility `synthesis_start_ms` field remains origin-to-start-event, not
isolated synthesis cost. `first_intelligible_audio_ms` and `acoustic_stop_ms` stay
null. Text-only replies produce no speech timing or playback acknowledgment.
Missing stages remain missing/null, never zero invented from a partial event.

Decoder counters reset with each new capture, survive the final flush for export,
and contain no transcript/audio. Only the matching final capture supplies them to
its automatic turn. Late captures cannot replace current measurements. Browser
exports copy bounded numeric stage fields; task receipts, arbitrary server timing
objects and rejected/raw model text are not copied into those measurements.
The existing activity view and permission/receipt logic retain their roles.

Stop still clears queued synthesis before network work and remains separate from
cancelling external actions. The archived prior browser source reproduces a timing
defect: a cancellation error callback records 20 ms, then a duplicate end callback
rewrites it as 120 ms. The new measurement retains the first Stop and first terminal
callback across duplicate callbacks and repeated Stop. This repairs accounting;
it does not prove a 20-ms acoustic playback stop or change external work state.

## Native software-path experiment

The owned private `profile-speech-path.py` and `speech-path-probe.py` archive their
exact source and reuse pinned Qwen3-4B, the signed CPU runtime and the existing
Vosk model. Synthetic Windows TTS inputs travel through the actual authenticated
loopback WebSocket, capture framing, Vosk, shared conversation/reasoner and reply
transport. No owner configuration, provider secret or dispatch worker is loaded.
Three fixture connector contracts match the earlier selected reply benchmark;
this is not full-catalog or tool-assisted performance acceptance.

Packets are paced until each source frame would be available, then explicitly
finished. No automatic endpoint policy is graded here. The last input sample above
the fixture threshold is an annotated signal end, not human-rated speech completion.
Client and server traces use the same process monotonic clock to split Finish send
to server receive, server processing to final transcript send, and final send to
client receipt. These are instrumented loopback boundaries, not carrier timing.

Successful reply text is rendered to a 16-kHz mono signed-16-bit WAV using the
existing installed voice. `render_voice_eval.ps1 -MetricsPath` optionally records
request-to-WAV-completion time without text or playback. The metrics target must
be a new JSON file in the output directory; it cannot overwrite a WAV or prior
metrics. Renderer subprocess wall time is separate and includes process startup.
This file-rendering baseline is not the browser synthesis engine's timing and
cannot establish first audible/intelligible audio. No file is played and no
playback acknowledgment is sent. Unplayed assistant text must remain out of history.

Successful samples retain transcript accuracy, decoder counts, model timing,
transport boundaries and WAV hashes/duration. Capture failures retain available
capture state; pre-failure decoder timing is not yet exported. Failures are kept
separately and never silently retried or mixed into successful latency samples.

The first native attempt times out before any model request and then encounters
a temporary-database cleanup error. Its read-only state copy has no turns, messages
or tasks. A separate decoder/fixture-reasoner diagnostic completes a greeting but
returns a capture failure on the clock clip. The probe ignores that event and
waits until timeout; that diagnostic's failed capture has four accepted frames.
The exact capture-failure cause and the first native stall's cause remain unproved.
Neither is identified with the older watch/stale-media failures.

The corrected probe persists its fixture DB and metadata trace, handles capture
errors immediately, and retains one authenticated conversation connection across
turns. It completes all eight samples: four greetings and four clock questions,
with eight exact transcripts, four actual model POSTs, no tasks/provider effects
and no unplayed assistant history. This is a distinct successful experiment, not
proof that the earlier failures cannot recur. Different connection lifecycle and
uncontrolled host/cache conditions prevent a causal attribution.

| Actual software boundary | Median / p95 | n |
| --- | ---: | ---: |
| Decoder feed work over each input | 109.887 / 641.685 ms | 8 |
| Decoder final flush/reset | 12.465 / 18.595 ms | 8 |
| Client Finish send to server receive | 4.109 / 12.274 ms | 8 |
| Server Finish receive to final transcript send | 13.796 / 20.705 ms | 8 |
| Final transcript send to client receive | 0.636 / 0.706 ms | 8 |
| Reply send to client receive | 0.915 / 1.431 ms | 8 |
| Warm greeting Finish send to reply | 7.344 / 8.291 s | 3 |
| Clock Finish send to reply, inference-free | 67.323 / 74.224 ms | 4 |
| Warm greeting synthesis to WAV completion | 13.999 / 15.242 ms | 3 |
| Clock synthesis to WAV completion | 11.932 / 25.342 ms | 4 |
| Warm greeting signal end to validated WAV | 8.681 / 9.648 s | 3 |
| Clock signal end to validated WAV | 1.183 / 1.235 s | 4 |

These are nearest-rank p95s from small samples, not population tails. The fresh
model process's first inference takes 51.234 seconds; its Finish-to-reply interval
is 51.348 seconds and remains included in the four-attempt greeting report.
Warm figures explicitly exclude only that first request. Vosk model load is
451.787 ms and connection/decoder setup 183.636 ms, before per-turn measurements.
The native source ZIP matches all 50 recorded files; both owned model wrappers
exit 0 with ports closed, including the failed first experiment.

The greeting fixtures include about 703 ms between annotated signal end and
explicit Finish. The warm greeting renderer subprocess adds a median 631.505 ms,
including PowerShell startup; neither is isolated browser synthesis cost. Decoder
feed work overlaps streaming input and must not simply be added to post-Finish
latency. Ordinary conversation is predominantly delayed by inference in these
samples. No under-one-second first-audio or acoustic interruption acceptance is
established, and no meaningful tool wait or connected action is exercised here.

## Verification and reproduction

- Idle Python regression: 699 collected, 697 passed/two existing scheduler skips,
  339.554 seconds. The model experiment starts only after that run terminates.
- Seven browser source-VM suites: 66 groups pass. The four new groups repeat in
  three fresh kernels, 12 observations; these use synthetic clocks and no browser.
- Two decoder tests repeat three times, 6/6, with real HTTP/native inference
  forbidden. Focused decoder/capture22/22, 4.248 seconds; actual isolated wheel
  decoder/capture22/22, 3.895 seconds. All 43 packaged Python/JS/HTML files match.
- Ruff/format, changed runtime typing, compile and dependency checks pass. Whole
  pilot mypy retains the same 57 pre-existing diagnostics.
- Actual local renderer test produces a nonzero mono16k WAV and diagnostics;
  invalid-WAV metrics targets and existing metrics are rejected before overwrite.
  Initial Node command lookup, unsupported `process`/module-query test attempts
  and corrected explicit archived-source reproduction remain separately recorded.

Use the existing Python environment with `PYTHONPATH=prototype;prototype/tests`:
`python -m unittest test_pilot_voice_timing test_pilot_voice_capture -v`, and the
full `test_pilot*.py` discovery command. Run `node ops/test_voice_timing.mjs` plus
the other six existing browser suites using an available Node runtime; the current
environment uses the provided Node REPL because `node` is not on shell PATH.
These are source-VM tests with mocked browser media/playback, not browser automation.
Private native helpers, inputs, outputs, trace/report and source ZIP make the exact
local experiment inspectable without committing generated audio or session tokens.

Wheel SHA-256: `e0265c0cb5ccfb2ac8b8e2cc44ab9f5b7e6d0b486a77ec87b211d4e721c13c5d`.

Actual microphone/native-browser playback, human listening/comfort, clean/phone/
tool-assisted latency targets, live Hume and the complete owner call/SMS flow
remain open. Preserve the earlier false-cutoff/keyboard-delay results, original
watch/stale-media investigations and all offline crew/production-scale gates.
Next reproduce capture failures with per-frame decoder/capture/control timing,
then extend the retained-session experiment to phone-quality, noisy and paused
fixtures. Keep the current model until an alternative demonstrates a quality and
latency advantage; do not optimize away freshness or permission checks.
