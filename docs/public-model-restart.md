# Local model restart with a synthetic prompt cache

The local startup bottleneck was prefilling the complete tool catalog. The
previous managed run took 99.4 seconds from supervisor launch to the validated
readiness result. That includes 84.9 seconds in the startup inference.

## Benchmark design

The lab launches a fresh copy of the pinned Qwen3-4B model and CPU runtime on an
authenticated loopback port. It validates the existing startup response before
saving the model slot. At that point, the model has received the built-in public
catalog and a synthetic no-action request, with empty history and memory apart
from that request. The snapshot is saved before the fixture account and Calendar
workflow are constructed. The lab shuts that process down and restores the
snapshot into a fresh model process with a new key. Each start still requires a
complete validated startup response. The application runtime uses its usual
startup path. [Native slot API](https://github.com/ggml-org/llama.cpp/blob/6c01da627/tools/server/server-context.cpp#L6216-L6282).

The committed runner seals the snapshot directory to read and execute under the
current Windows token before both restore trials. It tests authenticated restore
and denied attempts to overwrite the seed or create another snapshot while the
process still contains synthetic startup state. It compares the seed hash at the
end. The lab keeps all output in an ignored workspace directory. The native API
enables save and restore together, so production integration needs a local route
that admits restore only at startup and keeps save away from the live inference
client. Compatibility and corruption fallback still need managed runtime tests.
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
