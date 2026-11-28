# Pinned Pocket tensor-thread and CPU contention study

Earlier local tests found large, sometimes multi-second producer
stalls before browser delivery, even with int8 quantization. The
[buffering candidate](pocket-speech-smoothness-study.md),
[Kokoro candidate](kokoro-speech-smoothness-study.md), and
[sequential clause candidate](pocket-clause-splitting-study.md)
failed their measured acceptance gates. The next hypothesis is the
native tensor-operation pool's dispatch/CPU contention cost.

## Exact supported control, not an invented flag

The installed hash-pinned Pocket binary is the Windows Rust
`3.3.0` executable distributed with release v4.0.1. Its actual
`serve --help` shows quantization but no command-line thread,
device or decoder-step switch. The release's
[Rust manifest](https://github.com/kyutai-labs/pocket-tts/blob/v4.0.1/rust/Cargo.toml)
identifies the same crate version and tensor CPU dependency.
The [versioned entry point](https://github.com/kyutai-labs/pocket-tts/blob/v4.0.1/rust/src/main.rs#L144-L153)
explicitly initializes tensor operations to at most four threads when
`RAYON_NUM_THREADS` is absent; setting that process environment
variable bypasses the default. The pinned binary contains the ASCII
marker `RAYON_NUM_THREADS` three times. This is corroborating static
evidence, not a runtime thread-count probe.

Upstream reports four threads were faster on its measured machines;
two threads are **not** presumed to win. This host has 16 logical CPUs
on an Intel Core i7-13620H (10 physical cores), and the history of
warm/repeated timing variation makes a narrowly measured comparison
worthwhile. The existing supervisor intentionally strips inherited
environment variables, including Rayon. The proposed arm adds one
explicit `RAYON_NUM_THREADS=2` variable to the **owned speech child
only**, leaving the normal path, host environment, scheduler priority,
affinity, model process, browser and provider scope unchanged.

The release also exposes decoder steps on the one-shot `generate`
command, but the server uses default load options; do not add an
unsupported server flag or change the pinned model/configuration.
The server [uses a serialized generation gate](https://github.com/kyutai-labs/pocket-tts/blob/v4.0.1/rust/src/server.rs)
and separate decoder work. Thread tuning cannot be assumed to remove
all waiting in this path.

## Matched direct design

`ops/probe_pocket_threads.py` starts four fresh exact local,
loopback-only **int8** sidecars, one at a time, in ABBA order:

| Process | Rayon control | Pair | Literal order |
|---|---|---:|---|
| A1 | absent (native default 4) | 1 | Short, long |
| B1 | explicit 2 | 1 | Short, long |
| B2 | explicit 2 | 2 | Long, short |
| A2 | absent (native default 4) | 2 | Long, short |

Each sidecar gets one excluded warmup; exact same pinned executable,
weights/configuration/tokenizer, selected Alba stock voice, synthetic
short and long telescope text, production bounded PCM adapter and
fast consumer. No duplicate concurrent native model, browser or
other deliberate load. Native frames, first PCM, complete wall
time, sample count/peak, sustained producer ratio and gaps are
recorded as in the preceding smoothness trial. The four fresh
owned child handles and ports must strictly close before another
is started. There is no automatic alternate backend or retry.

### Read-only CPU evidence

The probe samples Windows native CPU counters every approximately
100 ms during each request, plus start/end observations. It calls
[GetProcessTimes](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes)
on the exact Popen-owned handle, not by a process-name search or
reusable PID, and
[GetSystemTimes](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getsystemtimes)
for aggregate host time. The host is below the Windows 64-processor
group boundary. Process core-equivalent CPU usage is total
kernel-plus-user CPU milliseconds divided by observed wall
milliseconds. Aggregate host busy fraction subtracts idle time
from the system kernel-plus-user counter delta (kernel includes
idle). No unrelated process names, command lines, IDs, private
data, raw audio or uptime counters enter the report.

The script preserves sanitized per-interval relative timing and
coverage, whole-request and first-PCM windows, and the largest
eight frame gaps of at least 250 ms. Invalid/failed samples are
unknown, not zero, and a usable whole-request telemetry claim
requires at least 80% valid coverage for both interval estimates.
It records the actual maximum sampling interval, since a delayed
sampler cannot assign fine timing within that interval. Stall
window overlap is a time-weighted estimate, approximately aligned
to the same request start. It does not identify a particular CPU
core, competing process, cache effect, thermal throttle, native
kernel or causal attribution. Low owned process CPU during a busy
host period may suggest contention, but does not prove it.

```powershell
.\.venv\Scripts\python.exe ops/test_probe_pocket_threads.py
.\.venv\Scripts\python.exe ops/probe_pocket_threads.py --out .vance/pocket-rayon-abba-NEW
```

Seven non-model source tests pass: exact child env/command and
matched order, owned process/port cleanup, FILETIME and host
busy math, invalid-counter abstention, stall coverage, paired
timing gate, and an actual lightweight read-only CPU-clock sample
of the test process. These are not native TTS speed evidence.

## Decision

Require each pair's long synthesis wall time to improve at least
20%, both candidate long renders to sustain at least realtime,
first PCM/maximum native frame gap not to regress by more than
100 ms, and each short render's wall time not to worsen by more
than 15%. The screen is deliberately paired and repeatable, rather
than taking the best one-off sample. Two pairs remain a small
sample; no default promotion or human quality claim can follow
from direct timing alone. If no reliable improvement, stop this
thread-control track. Only a clean direct win justifies an
independently coordinated exact muted browser/receipt and
intelligibility trial, not automatic runtime promotion.

## Actual ABBA result: reject as a speed optimization (2026-11-28)

The single coordinated ABBA trial completed, with all eight exact
short/long native utterances and the four excluded warmups, valid
non-silent PCM, and no outbound HTTP. All four sequential owned
Pocket child handles exited and their exact loopback ports closed
before the next process. Private metadata:
`.vance/pocket-rayon-abba-20261128/report.json`. No browser,
microphone, external provider, stored voice, Vosk decode or physical
listener was used.

| Pair / arm / literal | First PCM ms | Total native wall ms | Sustained ratio | Max frame gap ms | Owned process CPU ms | Process cores equivalent | Host busy |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 / Default4 / Short | 67 | 471 | 5.65× | 183 | 1875 | 3.97 | 49.0% |
| 1 / Default4 / Long | 117 | 1294 | 6.49× | 383 | 5406 | 4.18 | 49.3% |
| 1 / Explicit2 / Short | 57 | 384 | 6.98× | 91 | 984 | 2.56 | 26.3% |
| 1 / Explicit2 / Long | 96 | 1250 | 6.55× | 328 | 3266 | 2.61 | 37.0% |
| 2 / Explicit2 / Long | 129 | 1349 | 5.87× | 355 | 3391 | 2.51 | 35.5% |
| 2 / Explicit2 / Short | 62 | 430 | 6.65× | 99 | 1078 | 2.51 | 36.2% |
| 2 / Default4 / Long | 90 | 1114 | 6.99× | 357 | 4469 | 4.01 | 39.6% |
| 2 / Default4 / Short | 62 | 364 | 8.10× | 116 | 1484 | 4.08 | 36.3% |

The paired long wall time improved only 3.5% in the first pair,
below the required 20%, then worsened 21.2% in the second. The
second short case also worsened 18.1%, outside its 15% limit.
Both candidate long cases exceeded realtime and first-PCM/max-gap
regressions remained within their limits, but the paired timing
screen explicitly failed. The environment control was a meaningful
process-local CPU change: long core-equivalent usage fell from
approximately 4.18 to 2.61 and 4.01 to 2.51, with lower summed CPU
time. This is not a literal thread-count measurement because the
server, audio decoder and I/O can also execute on other threads.
It is a measured reduction in owned process CPU consumption,
not a repeatable latency gain.

All eight timing rows had usable CPU telemetry; maximum actual
sampling interval was approximately 108–116 ms. Longest frame
stall windows (328–383 ms) had complete interval coverage; their
aggregate host busy estimates were roughly 25–59%, with
approximately 1.7–4.7 owned process cores-equivalent. These are
coarse interval estimates. The severe multi-second stalls from
prior runs were **not reproduced in this particular clean
session**, even under default4, so the study cannot attribute
those prior stalls to a particular CPU setting, process, thermal
condition or scheduler mechanism. It demonstrates that host/run
variation is large relative to the small thread-count changes.

**Decision:** retain current native defaults and existing explicit
int8 option. Do not add a thread-selector setting or tune additional
values on this evidence. Neither a browser follow-up nor listening
claim is warranted for this rejected speed optimization.
