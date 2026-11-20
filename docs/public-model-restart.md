# Local model restart with a synthetic prompt cache

The local startup bottleneck was prefilling the complete tool catalog. The
previous managed run took 99.4 seconds from supervisor launch to the validated
readiness result. That includes 84.9 seconds in the startup inference.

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
