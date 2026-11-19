# Local model startup and repeated Calendar status

The [full startup check](startup-canary-speech.md) follows the missed canary
deadlines documented here with a separate startup budget and speech replay.

## Prompt processing on the existing CPU

Two fresh owned Qwen3-4B processes used the same signed runtime, six generation
threads, one model slot and the 60-second request deadline. The first used the
runtime's default prompt-processing thread count. The second used ten. Each
attempted a cold greeting and six Calendar status turns. The shared assistant
read a verified result, handled a change to uncertain, and read a restored
receipt for the same fixture task over both SMS and local voice text input.

| Check | Default | Ten prompt threads |
| --- | ---: | ---: |
| Cold greeting | Timeout | Timeout |
| Time from greeting deadline to observed idle slot | 36.111 s | 1.985 s |
| Calendar status sequence | 6/6 | 5/6 |
| Median model duration for completed status turns | 15.601 s (n=6) | 15.730 s (n=5) |
| Median model duration on the three matched SMS turns | 16.514 s | 15.335 s |

Neither greeting returned a model fragment within the deadline. The ten-thread
run also timed out on the first voice status turn. All completed status turns
selected `task.status`, resolved the expected task and reported its current
journal state with no dispatch attempt. The uncertain turns omitted the old
busy interval and the restored turns showed the saved receipt again. The
default run passed all three new phrasings in both channels. Independent grading
with injected decisions also passed all six fixture turns.

Five of seven request bodies were byte-identical. The two later voice turns had
different conversation history after the earlier timeout. Each arm used one
process and the host load and caches were uncontrolled. Slot idle time after a
closed request is distinct from completed inference. With both greetings expired
and one additional expiry, the ten-thread configuration remains a private
experiment. The application's model runtime flags use the existing defaults.
All 71 source hashes match both archived arms. Both model wrappers exited zero,
released their port and made seven actual requests each. An initial lab driver
failed validation on an unsupported 150-second timeout before any inference.
The corrected comparison uses the existing 60-second limit.

## Readiness retries

The prior startup loop could retry a canary immediately after a client deadline,
while the native slot was still processing. The harness reproduced the overlap
with the real readiness loop and a controlled adapter. The owned model also
reported a busy slot after the greeting expired in both runs above.

The first candidate entered `waiting-for-model-slot` after a deadline, transport
failure or invalid model response when a retry remained. It polled the native
loopback endpoint with the existing model key and accepts one well-formed idle
slot. A missing, malformed or busy slot cannot admit another probe.
[llama.cpp slot endpoint](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md#get-slots-returns-the-current-slots-processing-state).

The wait is cancellable and bounded to 60 seconds, within the first 120 seconds
of the readiness generation. If evidence remains unavailable, the generation
reports `readiness-slot-unverified` and retains the probe failure category.
Model replacement, transport loss and supervisor resume still invalidate the
previous proof. The web and worker can serve independent work during warmup.

The first two managed recovery runs used a cold full-catalog canary and stopped
safely without reaching readiness. The diagnostic run got authenticated HTTP
200 slot responses around 1.27 KB. They reported the slot still processing at
124.172 s after launch, shortly before the wait expired. Both owned stacks shut
down cleanly. The first failed probe is preserved along with those samples.

The third managed trial added a no-action primer using the beginning of the same
ordered catalog. It timed out, and an authenticated sample showed the native slot
idle at 66.110 s after launch. The full canary followed at 66.657 s, then also
timed out. Its generation failed at 126.782 s with two attempts and the worker
still active. The candidates stay archived outside the application. The current
managed startup behavior and owner model settings remain in use. Each of the three
trials verified 48 source hashes and clean exit for the supervisor and its three
children, with the model port released. The next test should give one synthetic
startup proof a distinct bounded lab budget and measure complete prompt work,
while holding ordinary turn deadlines and the full readiness check constant.

## Reproduction

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_status_benchmark test_pilot_model_runtime test_pilot_model_supervision test_pilot_readiness -v
```

The checked fixture is `prototype/tests/fixtures/calendar_status_paraphrases_v1.json`.
The `cold-catalog-batch-v2-*` reports and source archives preserve the exact
private experiment for both arms. `readiness-slot-{recovery,diagnostics,primed}`
reports preserve the managed readiness states and child shutdown. The targeted
93-case suite passed on the idle-slot candidate before the live startup trials.
The final 28 tests passed in 25.962 s on the published fixture and existing
runtime. Lint and formatting checks passed. These checks use fixture receipts
and local text input. The real handset and phone, native iPhone transport, Hume
and human listening, offline crew exercises and scale gates remain open.
