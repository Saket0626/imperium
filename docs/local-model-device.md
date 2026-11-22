# Qwen3-4B on CPU and Intel Vulkan

The same Qwen3-4B weights returned work drafts faster on the existing Intel
UHD GPU. The first reply still took over 40 seconds on both Vulkan starts.
This is local reasoning evidence for Batch B. The owner continues using the
existing CPU configuration.

## Matched trial

Both devices ran the same five cases from the existing voice reply suite
twice. The cases cover greeting, arithmetic, local time, a plain question,
and an exact email draft followed by a corrected recipient. Each arm used
llama.cpp b12428, the pinned Qwen3-4B GGUF, six CPU threads, 8,192 context,
one slot, the same prompt and schema, and the existing 60-second deadline.
One pair ran CPU then Vulkan, and one ran in reverse order. Across the four
arms, the report matched the case and source hashes for baseline `c53458e`.

| Device | First greeting, two starts | Later model replies, median / p95 (n=10) | Fixture checks |
| --- | --- | --- | --- |
| CPU | Both timed out at about 60.1 s | 8.955 / 38.888 s | 22/24 |
| Vulkan | 42.316 s and 40.595 s | 6.150 / 8.709 s | 24/24 |

Every draft and correction passed exact-payload, fresh-review and
no-dispatch checks. The corrections exercised the host's exact repair
path. The Vulkan arm's four model-generated drafts took 5.782–6.252 s.
The CPU drafts took 8.583–8.996 s. The later CPU sample after the second
cold timeout included a 28.6-second delay before response headers.
The small-sample p95 here is the observed maximum. File-cache state and
host load were uncontrolled, and model sampling was enabled. These are
reply-text timings from a shared voice-session fixture with simulated
playback acknowledgments. Real speech, synthesis and handset playback
were outside the comparison.

Device enumeration identified `Vulkan0` as Intel(R) UHD Graphics on
driver 32.0.101.7088. Windows counters for the actual trial process
sampled up to 4.20 GB of shared GPU memory and 98.25% engine utilization.
One counter collection reported an invalid sample at teardown. Across
all four arms, the temporary loopback listeners closed. No provider
operations, payment, public route or Windows driver change occurred.

## Pinned opt-in configuration

The packages came from the [llama.cpp b12428 release](https://github.com/ggml-org/llama.cpp/releases/tag/b12428).
The Vulkan ZIP was 38,289,478 bytes and matched the official SHA-256
`598b0672b20784752a6fbea3b73523f0905f094326b13b0d734ee47e94e6b986`.
The probe extracted 53 bounded files and recorded their hashes. Windows
reported the server executable as unsigned. The hash of that executable
matches the CPU build's launcher, so the managed Vulkan configuration
also verifies the backend library. Existing Windows trust controls apply.

Use the [managed runtime configuration](windows-runtime.md#managed-local-inference)
in a separate state directory. Point its executable at the verified Vulkan
build, retain the weights and their pin, and set this `local_runtime.vulkan`
object for the measured hardware.

```json
{
  "device": "Vulkan0",
  "layers": 99,
  "backend_sha256": "aeea1d78ed3b8cb11acbfb282840c7fd931ca62dacd2fe28c2c73febfdbf1e61"
}
```

The separate probe used one ephemeral credential per arm and only loopback
transport. For a fresh report on either backend, project the same five
fixture cases and run the existing grader with the selected server running.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$suite = Get-Content prototype/tests/fixtures/voice_replies_v1.json -Raw | ConvertFrom-Json
$cases = 'greeting','arithmetic','local-time','plain-question','exact-draft-correction'
$suite.cases = @($suite.cases | Where-Object id -In $cases)
$suite | ConvertTo-Json -Depth 30 | Set-Content -Encoding utf8NoBOM .vance/selected-device-suite.json
& $python ops/benchmark_voice_replies.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --suite .vance/selected-device-suite.json --runs 2 --profiles friend --stage-metrics --output .vance/new-device-report.json
```

The chosen port and API-key environment value must match the isolated
model process. Start a new process for each arm. Record the first request
separately and preserve timed-out requests.

The exact package also ran the actual managed `model-run` entry point
with fresh fixture state. It accepted the correct key, rejected a
different key, returned the exact model alias and completed the
structured no-action readiness prompt. Transport was ready in 11.347 s,
and that separate inference took 21.890 s. A configuration selecting an
unavailable device exited nonzero without becoming ready. Both managed
processes closed their ports. Two older tests assumed that exact repair
made another model call. The updated grader tests verify the saved
replacement and zero repair inference on both package versions.
All 122 related packaged tests passed. All 159 packaged runtime files
matched source. Lint, format, targeted typing, compilation and dependency
checks passed.

```powershell
& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/managed-vulkan
$wheel = (Get-Item .vance/wheels/managed-vulkan/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -q test_pilot_model_runtime test_pilot_model_supervision test_pilot_model_gateway test_pilot_supervision test_pilot_readiness test_pilot_reply_benchmark test_pilot_reasoning
```

The local evidence index is `.vance/vulkan-probe-b12428/evidence-index.json`.

The next selection gate is a signed local audio replay under model load,
with the same timings for recognition, inference, synthesis, interruption
and playback. The shared graphics load makes that a separate check before
using the candidate in the owner runtime.
