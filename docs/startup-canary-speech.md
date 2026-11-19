# Local startup proof and prepared speech

The [managed catalog follow-up](catalog-stability.md#managed-startup-and-provider-disconnect)
aligns the startup reference with configured providers and records a first
signed named-contact request after the managed proof.

The [managed spoken Calendar replay](managed-spoken-calendar.md) follows the
capture failures documented here with stage timing and a complete synthetic
speech workflow against the same Calendar and SMS fixtures.

## One full startup request

The previous [slot recovery tests](model-slot-recovery.md) ended before the
local model finished its full cold prompt. The isolated follow-up made one
full no-action request with a 170-second lab budget. It used the same signed
runtime, pinned Qwen3-4B, complete capability descriptions and validation.
Authenticated HTTP transport was ready in 6.047 s. The full proof took
114.962 s after request submission and 121.032 s from model launch. The
provider reported 3,858 evaluated prompt tokens, zero cached and 111.844 s of
prompt evaluation. It generated 12 tokens in 3.026 s. The reply had no action.

The supervisor now gives its synthetic startup check the separate 170-second
budget. That internal mode requires the authenticated IPv4 loopback chat route
and its owned HTTP transport. The ordinary reasoner still accepts requests
with deadlines of at most 60 seconds. A generation publishes readiness only
after one complete, validated no-action plan. It keeps a failed generation
unready. If transport recovery or a resume starts a new generation on the same
native process, the supervisor first waits up to 15 seconds for an authenticated
idle slot. A different owned model process starts a fresh generation. Prior
generation results cannot restore readiness. The model check receives no owner
history, and work that does not need inference remains available during startup.

This change lets the complete cold check finish without a timed-out retry. It
does not establish a shorter cold computation time. The first fragment at
111.906 s belonged to the private synthetic probe and was never a user reply.

## Prepared speech replay

The warmed native process handled eight turns over one authenticated local
WebSocket. The replay reused byte-matched prepared audio and the existing Vosk
recognizer. All eight transcripts matched. Two greetings used Qwen under the
60-second user-turn deadline. Six clock requests used the deterministic path.
Every result rendered to a local WAV with Windows synthesis, and the voice
journal retained no unplayed assistant replies and created no tasks.

| Input | Finish to reply text, median / p95 | Annotated signal end to WAV ready, median / p95 |
| --- | ---: | ---: |
| Greeting | 16.712 / 24.921 s | 18.317 / 26.705 s |
| Clean clock | 346.473 / 419.985 ms | 1,511.628 / 1,623.913 ms |
| 8 kHz mu-law clock | 901.035 / 902.862 ms | 2,046.315 / 2,059.960 ms |
| Paused, noisy clock | 376.573 / 408.458 ms | 842.354 / 850.822 ms |

Each row has two samples and uses nearest-rank p95. The noise threshold can
place the annotated end later in the noisy fixture. Finish and WAV timestamps
measure software boundaries. Hearing, first intelligible audio, acoustic Stop,
native browser playback and real carrier audio remain separate checks. Startup
used a separate budget from the two ordinary voice inferences. The 58 archived
source hashes matched, the model wrapper exited zero and the port closed.

## Managed runtime checks

Two separate launches of the real web, worker and model supervisor each
published a fresh readiness proof with one complete attempt. Their first full
readiness observations were 164.453 s and 151.547 s from launch. The proofs
reported 155.234 s and 145.016 s of inference, with 151.780 s and 141.902 s of
prompt evaluation. The worker was running before both proofs. Intermediate
status observations briefly reported unresponsive under load and recovered.
The startup sample is small and host load was uncontrolled.

Each started the fixture voice workflow after readiness. The first stopped at
recognition preparation. The second prepared its decoder in 3.171 s, then
rejected the first capture as stale before transcription. Neither attempt
entered model reasoning for the voice workflow. Both preserve the actual
failure and release their child processes and listener. The completed basic
speech replay above uses a separate owned model run. A full spoken Calendar
workflow still needs repeatable capture and actual device evaluation.

A third managed launch passed proof at 151.547 s. It deliberately used the
authenticated WebSocket text path with recognition disabled. The greeting's
first model fragment arrived at 57.844 s, and the plan reached the 60-second
deadline before validation. The fixture accepted no action. This trial used a
three-tool Google subset with a different prompt prefix from the startup check.
It confirms startup readiness and exposes a separate user-turn latency problem.

The fourth managed launch published proof at 162.750 s after one 152.890 s
startup request. The typed workflow used the full Google catalog, matching the
configured startup probe. The greeting completed in 14.154 s from submission
to reply text. Its prompt had 3,716 cached tokens out of 3,853. This is one
observation of reuse, with separate processes and uncontrolled load in the
subset trial.

All 13 Calendar checks passed across four typed turns. The model proposed the
exact read and the worker waited for the matching fixture SMS approval. The
pending status check replied in 388.149 ms through the local journal, with no
model request for that turn. The fixture Calendar connector held briefly and
recorded one read. The follow-up selected `task.status`, then rendered the
verified receipt in 31.046 s. Its busy interval matched the fixture SMS. An
approval replay produced no second Calendar request. The exact approval policy
and the restriction on persisting unplayed voice replies were checked.

| Full-catalog typed turn | Input to reply text | Windows WAV synthesis |
| --- | ---: | ---: |
| Greeting | 14.154 s | 37.648 ms |
| Calendar proposal | 24.600 s | 36.171 ms |
| Running status | 388.149 ms | 12.114 ms |
| Verified result | 31.046 s | 56.550 ms |

Each row has one observation. Synthesis was measured after replies were
collected. The tool took 397.445 ms at the fixture boundary, including the
intentional hold. These are local typed-input and generated-output measurements.
The 60-second deadline held for each of the four actual managed voice-model
requests across the successful and timed-out typed runs. The four supervisors
and all children exited zero, with 53 source hashes verified per run and the
model port closed. The owner scheduled task remained disabled, and spending and
real provider writes stayed at zero.

## Verification and next step

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_model_runtime test_pilot_model_supervision test_pilot_readiness test_pilot_reasoning test_pilot_status_benchmark -v
```

The 81 focused tests passed in 140.418 s. Ruff, formatter, compilation and
dependency checks passed. Targeted typing passed for reasoning, readiness and
the native runtime. The supervisor's 50 existing diagnostics matched the
baseline. Private `long-canary-asr-*` and `managed-full-canary-*` archives retain
actual request timing, source hashes, output WAVs, readiness proofs and failed
capture evidence.

Next reproduce the managed capture freshness error with detailed decoder queue
and stage timing, then replay the approved Calendar workflow with synthetic
speech. Native handset delivery, actual phone voice and playback, Hume and
human evaluation, offline crew and production-scale checks remain open.
