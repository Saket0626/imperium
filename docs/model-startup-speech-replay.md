# Local model startup diagnostics and prepared speech replay

The follow-up [voice Calendar experiment](voice-calendar-timing.md) measures
model, proposal, local status lookup and worker time around an approved read.

Reference `982ae24`. The previous transport timeout is retained. A distinct
fixture run times the existing executable and weights checks and records native
launch and authenticated HTTP response status. It uses the same pinned Qwen3-4B
weights, verified runtime files, six CPU threads, 8,192-token context, and 60-second
inference deadline. The probe records fixed metadata and keeps credentials,
response bodies and native output out of the startup trace.

The weights check completed in 2.969 seconds. The native server returned HTTP 503
on both endpoints during startup, then returned 200 with the expected model alias.
The production transport check passed 13.125 seconds after launch was requested.
The earlier timeout was not reproduced, so its root cause remains unknown.

The managed supervisor now publishes the sanitized result of its existing health
check. A failed `/health` probe identifies the failure before checking the model
list. A healthy `/health` response still requires the exact configured model alias
from `/v1/models`. Both authentication checks, the response size bound, the request
timeouts and the separate inference canary remain part of the readiness contract.

## Prepared speech replay

One authenticated loopback WebSocket ran the same eight attempts as the earlier
replay, verified by PCM and transport hashes. Vosk prepared in 576.289 ms. All
eight attempts completed with exact expected transcripts. Two greetings used the
actual local foundation model and produced valid conversation replies. Six clock
requests took the deterministic route and correctly answered 12:07 PM Central
Standard Time using the injected fixture clock.

Source inspection during the later Calendar experiment confirmed that this
replay's fixture connector declared three capabilities but the `Pilot` received
only its default local and internal capabilities. The later benchmark explicitly
supplies its fixture Calendar and Gmail capabilities. The two greeting runs
therefore use different catalogs, so their timings do not isolate the effect of
prompt size or host load.

| Input | Finish to reply text | From annotated signal end to synthesized WAV |
| --- | --- | --- |
| Clean greeting | 45.954 s first and 11.467 s second | 47.873 s first and 13.477 s second |
| Clean clock | 140.499 / 146.177 ms | 1,744.463 / 1,831.702 ms |
| 8 kHz mu-law clock | 181.298 / 184.355 ms | 1,660.038 / 1,794.640 ms |
| Paused, noisy clock | 205.959 / 207.098 ms | 1,151.457 / 1,462.375 ms |

Clock columns show median and nearest-rank p95, with two samples per row. The
noisy fixture's signal threshold includes injected noise. These are explicit
Finish tests with synthetic input and Windows TTS output saved as WAV. Actual
first intelligible audio and acoustic Stop remain unmeasured. The model calls took
45.787 and 11.265 seconds. Prompt evaluation took 42.776 and 7.829 seconds, an
observed bottleneck worth measuring with a broader set of conversation turns.

The fixture had zero tasks and unplayed assistant history. Both inference requests
parsed successfully. The owned wrapper exited zero and the model port closed.
The 58 recorded source files match the experiment archive. This replay used the
preceding committed model-runtime code, with the new status field verified
separately through the supervisor entry point.

## Managed startup

An isolated run of `runtime-run` on the changed code reported `health-timeout`,
then `health-unavailable` and transport `ready` at 7.562 seconds. The first
inference canary timed out. The second succeeded in 53.219 seconds with 3,843
total tokens, and the stack reported ready at 120.875 seconds. One status sample
was unresponsive during the retry and recovered on the following poll. Startup
can exceed the launcher's normal wait window. Shutdown reported `stopped`,
released the model port and returned zero for the supervisor and all children.
No forced stop or child restart was recorded.

## Reproduce and verify

The private fixture scripts are `profile-asr-observed-native.py`,
`observe-owned-model-start.py`, `asr-observed-native-probe.py` and
`probe-asr-startup-managed.py`. Reports, fixture audio, logs and runtime state
are stored under `.vance`. Tests of the transport categories use a local HTTP
fixture, including 403, 503, malformed or oversized data, and an alias mismatch.
Supervisor tests cover transitions through inference verification and shutdown.
The five listed suites passed 40 checks in 57.046 seconds. Earlier test selection
errors included a nonexistent module name and a desktop test that requires POSIX
`fcntl`; those runs are kept separately. Lint and format checks passed for the
four changed Python files. Typing passed for the model runtime and the package
retained the same 57 pre-existing diagnostics. The preceding 724-case suite and
browser checks remain recorded under their own source revision.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_model_runtime test_pilot_model_supervision test_pilot_readiness test_pilot_supervision test_pilot_windows_launcher -v
```

Full VANCE goal and Batches A/B/C remain open. This cost $0. Current acceptance
still requires real handset delivery, voice and interruption measurements with
played audio, tool-assisted phone conversation, live Hume and human evaluation,
and offline crew trials. The prepared pipeline provides a baseline for measuring
prompt evaluation and synthesis on longer conversational and tool-assisted turns.
