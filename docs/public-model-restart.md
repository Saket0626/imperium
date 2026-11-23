# Local model restart with a synthetic prompt cache

The local startup bottleneck was prefilling the complete tool catalog. The
previous managed run took 99.4 seconds from supervisor launch to the validated
readiness result. That includes 84.9 seconds in the startup inference.

## Prepare a cache after the runtime recipe changes

The earlier b12428 CPU seed still matched its archive digest, but its
binding was incompatible with the current pilot. The new `--prepare-cache`
mode projects the selected local model settings and the public tool catalog
into a fresh lab directory. It runs one validated synthetic startup, saves
that prompt state, seals the directory, and proves that a fresh process can
reuse the cache. It works with both local-only and configured Google
catalogs. The preparation run does not create a Calendar fixture.

The mode checks the pinned executable, weights and Vulkan backend when
selected. It requires a successful startup plan and observed cache reuse
before recording a verified seed. No account settings, routes, saved
conversations or provider secrets enter the generated snapshot.

```powershell
$env:PYTHONPATH = 'prototype;ops'
./.vance/activity-env/Scripts/python.exe ops/benchmark_model_restart.py .vance/NEW-current-recipe-cache --runtime-config pilot.local.json --prepare-cache
```

Use a new directory. The seed and its exact `startup_cache` binding are
in `synthetic-slot/startup.bin` and `report.json`. A later recipe change
requires a fresh compatible seed. The owner configuration stays unchanged.

The current pinned b12428 CPU and Qwen3-4B run took 87.26 s from native
launch to validated cold startup. The matching sealed restore took 9.97 s
and reused 3,964 prompt tokens. The seed is 605,373,476 bytes. The native
endpoint denied unauthenticated restore and both attempts to save into
the sealed directory. Both model ports closed and the digest matched.
These are two sequential observations from one Windows host.

The isolated supervisor reached full readiness in 13.69 s with the same
seed. Qwen answered the first signed fixture question in 6.39 s from
intake. The RCS fixture then verified one exact Calendar booking after
fresh approval and rejected its duplicate. The date follow-up used the
saved request and delivered clarification with zero extra model calls.
The app key could read the idle flag and could not access native slot
writes. The seed digest matched and the supervisor closed all ports.

The first two managed runs reached readiness and answered the ordinary
question. Their Calendar benchmark answered the date clarification without
a delivery receipt, so VANCE left the request unresolved with zero writes.
The benchmark now records the signed clarification delivery before using
the date answer. It also preserves the fixture reply and attempted model
plans if an assertion fails. No Calendar authority rule changed.

All 253 related checks passed against the existing byte-matched runtime
wheel. Three focused cases passed three repeats. Ruff, formatting, typing,
compilation and dependency checks passed. All 160 packaged runtime files
matched source because the change is in the operator tool and its tests.
The fresh seed, matched runs and baseline failures are indexed privately in
`.vance/current-owner-recipe-cache-evidence.json`. The owner journal and
configuration digests matched, owner runtime disabled, $0. The handset
round trip and live carrier playback remain open.

## Match the cache to the configured local runtime

The benchmark now accepts `--runtime-config`. It reads the pinned executable,
model and inference settings from the selected configuration and checks its
public tool catalog. The benchmark uses a new loopback port, synthetic account,
temporary key and separate state. The fixture setup contains no owner account,
credential values, provider routes, saved history or model cache. It verifies
the executable and model hashes before launch.

The configured pilot points to the pinned llama.cpp b12428 CPU build. The
historical measurements below used the Ollama-bundled CPU build. The cache
binding includes the executable hash. The new benchmark produced a separate
seed for b12428 and the configured Qwen3-4B model.

| Direct model process | Launch through validated startup | Cached prompt tokens | Calendar review |
| --- | ---: | ---: | ---: |
| Cold | 87.73 s | 0 | 22.40 s |
| Restore 1 | 10.40 s | 3,710 | 22.56 s |
| Restore 2 | 11.14 s | 3,710 | 22.65 s |

Each trial independently passed the same exact Calendar fixture with fresh
approval, provider verification and zero duplicate effects on replay. Both
restores rejected unauthenticated restore and denied attempts to save to the
sealed slot directory. The original seed hash matched after the three model
ports closed. These are sequential samples from the same Windows host.

The normal supervisor also restored a copy of the same 567,768,116-byte seed
in an isolated state directory. It reached validated readiness in 12.09 s
and reused 3,710 input tokens. The fixture received and reconciled the
model's answer to an ordinary question 8.39 s after authenticated intake.
That response proposed no action. The following Calendar review took 22.98 s
and verified one exact fixture write after approval. The supervisor exited
zero, closed all listeners and preserved the seed. The app key could read
only the projected idle flag and was refused access to slot writes.

The source and the byte-matched runtime wheel each passed 123 checks,
including a fixture proving the copied configuration retains the same cache
binding without copying private settings. Lint, format, compilation, typing
and dependency checks passed. The managed test driver and reports are in the
private evidence directory. These runs measure local restarts and one
fixture reply. Live carrier delivery and host reboot are still open.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/benchmark_model_restart.py .vance/configured-model-restart --runtime-config pilot.local.json
```

Choose a fresh output directory. The deliverable includes the staged
`synthetic-slot/startup.bin` and its compatible `startup_cache` metadata in
`report.json`. The owner configuration and protected SMS evidence are
unchanged. The owner runtime remains disabled and spending was $0.

## Managed startup with a verified synthetic cache

The optional managed path uses the same readiness check as a standard start.
It verifies the seed SHA-256 and binds it to the pinned native binary, model
weights, context size, startup prompt, instruction version, public tool catalog,
response schema and template settings. The private staging directory is created
for each start and removed before the application relay accepts requests.
Missing, incompatible or altered bytes go through full startup. If the native
restore fails, the wrapper retires that model process and launches a clean
model before the full readiness check.

The native process has a separate random key and private loopback port. The
application key can access chat, health, model identity and the idle flag. The
relay drops other native slot data and has no save, restore or erase route.
An application disconnect shuts down the connection to the model even during
prefill. Readiness still depends on a complete validated no-action response.

For isolated use, run the benchmark below to generate a trusted synthetic
snapshot. Copy its `synthetic-slot/startup.bin` into the selected pilot state
directory as `model-startup-cache.bin` and use the report's `startup_cache`
object under `reasoning.local_runtime`. Use the same public tool catalog,
model and runtime settings when generating and restoring a seed. Startup
reports `model_startup_cache` alongside the separate inference proof.
The owner runtime remains disabled.

Two isolated Windows supervisor runs restored the seed, reusing 3,726 prompt
tokens each. Launch to validated readiness took 17.34 s and 17.77 s. An invalid
file with a matching test checksum exercised the native failure path. A clean
model then reached readiness in 120.82 s with zero cached tokens. In all three
instances, the app key was rejected by the native slot endpoint and the app
relay refused slot writes, restores and erases. The startup staging directory
was gone before any fixture request. Each Calendar thread verified one exact
write after approval. All supervisor, relay and native listeners closed.

The built wheel also launched a fresh supervisor with the seed and reached
verified readiness in 19.83 s. It passed the same route and Calendar checks.
The wheel matched 147 source paths and passed 153 isolated checks.

Client interruption and native slot release have separate timings. The relay
closed the connection to a test native server before response headers. In a
real long-prompt trial with Qwen, the client returned the interrupted outcome
in 969 ms and the slot was first observed idle 31.58 s after cancellation. A
direct-native run with the same prompt returned the client in 996 ms and
observed the slot idle in 26.41 s. An earlier relayed trial exceeded its
eight-second idle observation window. The relayed trial with the longer
window completed the next approved Calendar fixture. A second relayed trial
returned in 1,002 ms and observed the slot idle in 29.98 s. The initial direct
comparison script retained its result and verified port closure, then hit a
reporting assertion that expected supervisor exit fields. The smoke runner
now checks the standalone process separately. Qwen slot release after an
interrupted long prompt remains a latency gap.

The private managed smoke runner reproduces these cases with the seed from
the original benchmark. Use independent output directories for fresh runs.

```powershell
.\.venv\Scripts\python.exe .vance/probe-managed-startup-cache.py .vance/managed-cache-replay
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/managed-startup-cache
.\.venv\Scripts\python.exe .vance/probe-managed-startup-cache-wheel.py
.\.venv\Scripts\python.exe .vance/probe-managed-startup-cache.py .vance/managed-cache-wheel-replay wheel
```

## Benchmark design

The lab launches a fresh copy of the pinned Qwen3-4B model and CPU runtime on an
authenticated loopback port. It validates the existing startup response before
saving the model slot. At that point, the model has received the built-in public
catalog and a synthetic no-action request, with empty history and memory apart
from that request. The snapshot is saved before the fixture account and Calendar
workflow are constructed. The lab shuts that process down and restores the
snapshot into a fresh model process with a new key. Each start still requires a
complete validated startup response. [Native slot API](https://github.com/ggml-org/llama.cpp/blob/6c01da627/tools/server/server-context.cpp#L6216-L6282).

The committed runner seals the snapshot directory to read and execute under the
current Windows token before both restore trials. It tests authenticated restore
and denied attempts to overwrite the seed or create another snapshot while the
process still contains synthetic startup state. It compares the seed hash at the
end. The lab keeps all output in an ignored workspace directory. The native API
enables save and restore together. The managed relay confines restoration to
startup and keeps slot operations away from the inference client.
[Windows access rights](https://learn.microsoft.com/en-us/windows/win32/fileio/file-access-rights-constants).

## Observed startup and work

The first run reused the same prompt, schema, model, context size and six
generation threads. The one prefill comparison used ten threads for prompt
processing. These are small sequential samples on one Windows host.

| Start | Model transport ready | Validated startup request | Cached prompt tokens | Calendar review |
| --- | ---: | ---: | ---: | ---: |
| Fresh, default prefill | 3.86 s | 79.30 s | 0 | 23.58 s |
| Restore, first restart | 3.82 s | 7.36 s | 3,729 | 23.93 s |
| Fresh, ten prefill threads | 3.87 s | 101.52 s | 0 | 24.26 s |
| Restore, second restart | 3.81 s | 6.62 s | 3,729 | 25.87 s |
| Restore from sealed directory | 3.87 s | 7.61 s | 3,729 | 24.95 s |

Snapshot restore took 213–383 ms before the validation request. The cache
occupies 570,570,084 bytes and holds 3,869 slot tokens. In the sealed run, a
request without the key received HTTP 401. Both authenticated save attempts
received HTTP 500 and left one byte-identical file. The same process continued
through the Calendar workflow and released its port.

In each trial, the deployed assistant carried an original Calendar request
into a short date reply. The protocol required a delivered review and fresh
approval. The Google connector verified one fixture event at the exact start
time with no attendees. Approval replay created no duplicate. The timings
describe local readiness and the fixture review boundary. Each review still
took roughly 24 seconds, so the saved slot addresses restart latency.

The committed runner repeated the comparison with one fresh start and two
sealed restores. Launch through readiness validation took 89.85 seconds
cold, then 11.04 and 10.75 seconds with restore. Both restore trials reused
3,729 prompt tokens, rejected unauthenticated restore and denied both save
attempts. The seed hash matched after the last model process exited. All three
fixture workflows passed. These runs restart the model process on the same
machine. Host reboot and power-loss recovery still need validation.

## Reproduce

Use the same local pinned assets already exercised by the
[managed startup probes](startup-canary-speech.md). Choose a fresh output
directory directly inside `.vance`.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/benchmark_model_restart.py .vance/public-model-restart-check
.\.venv\Scripts\python.exe ops/benchmark_model_restart.py .vance/public-model-restart-threads --compare-prefill-threads 10
```

The runner starts no owner service and uses fixture RCS and Calendar state.
Budget and provider effects were zero. Raw data and the snapshot stay local.

## Logical decode batches and interrupted work

The optional integer `reasoning.local_runtime.batch_size` sets the native
logical decode batch size in tokens. Omitting it uses the pinned binary's
default of 2,048. The runtime accepts 1 through 2,048. A smaller value changes
the startup-cache binding, so a saved seed for the default layout is
incompatible with 128. Generate a new synthetic seed for the chosen setting.

The pinned native loop services its task queue between slot updates, and a
disconnect posts a high-priority cancellation task for that request. A shorter
decode batch can let the loop service that queue sooner.
[Native task loop](https://github.com/ggml-org/llama.cpp/blob/6c01da627/tools/server/server-queue.cpp#L278-L301)
· [Cancellation scheduling](https://github.com/ggml-org/llama.cpp/blob/6c01da627/tools/server/server-queue.cpp#L556-L571).

Five sequential trials used the same pinned Qwen model, the same synthetic
prompt and a fixed warm startup state on one Windows host. The client
interrupted 200 ms after receiving the initial streaming headers and before
receiving content. An authenticated native slot read measured when the slot
was observed idle again. Each trial then verified one Calendar fixture write
with the exact approved date, no attendees and zero duplicate effects on replay.

| Trial | Client returned | Native slot idle | Following Calendar review |
| --- | ---: | ---: | ---: |
| Default, first | 0.80 s | 29.04 s | 33.04 s |
| Default with progress and stream pings | 0.80 s | 28.75 s | 31.74 s |
| 128 tokens, first | 0.79 s | 4.62 s | 35.23 s |
| 128 tokens, second | 0.79 s | 8.37 s | 42.57 s |
| Default, last | 0.81 s | 27.05 s | 28.87 s |

Median native slot release was 28.04 s with the stock configuration and
6.50 s with 128 tokens, with two observations each. Client cancellation
remained around 0.8 s. The longer following reviews make this an opt-in
tradeoff. These observations measure direct local inference, not speech playback
or live carrier behavior. The exploratory comparison retained a common
warm seed across arms. Managed restore uses a fresh, configuration-bound seed.

With 128 tokens, launch through validated readiness took 162.29 s from cold
and 20.80 s and 18.16 s on two sealed restores. Both restored processes
reused the synthetic prompt and denied both save attempts. The archive hash
matched after all three processes exited. Each independently verified one
exact Calendar fixture write. The cold sample was close to the existing
170-second inference budget for startup validation.

A managed run restored that bound seed while the broader unit suite was
running. The relay and model took 66.56 s to reach transport readiness.
The startup inference took 13.39 s and managed readiness was observed at
80.40 s. The long pre-inference interval was not reproduced in the
direct starts. Treat this managed run as a behavior test.

The first turn was interrupted before streaming any content. A second
request had already been written to the same relay and was still awaiting
headers. The cancelled client exited in 0.99 s. The second turn finished in
24.57 s after cancellation with an ordinary answer and no action. The same
runtime then verified one exact approved Calendar fixture write. Native
slot operations stayed inaccessible to the assistant key, the seed was
unchanged, and the supervisor closed all three ports.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-native-cancel-batches.py .vance/native-cancel-batches
.\.venv\Scripts\python.exe ops/benchmark_model_restart.py .vance/native-cancel-batch-128-seed --batch-size 128
.\.venv\Scripts\python.exe .vance/probe-native-cancel-managed-queue.py .vance/native-cancel-managed-queue batch-queue
```

The exploratory trace is in `.vance/native-cancel-batches/report.json`.
The archive and startup trials are in `.vance/native-cancel-batch-128-seed`.
The two probe scripts and the managed queue report are local lab evidence.
Use fresh output directories and keep the seed path expected by the managed
probe when rerunning the checks.
