# Qwen3-4B on CPU and Intel Vulkan

## Shared Studio opt-in replay — November 25

The actual shared Studio launcher now accepts `--device vulkan` using the
same pinned model, installed/verified executable, Vulkan library and Intel
driver. CPU remains the default; the user can select Vulkan without changing
the owner service or provider configuration. Four real model-required turns
per device (question, correction, recall, new task), plus a separately
calculated arithmetic turn, all passed on the same crew profile scenario.

| Metric | CPU | Vulkan |
| --- | ---: | ---: |
| Cold-process validated startup | 59.172 s | 51.156 s |
| Transport startup | 7.312 s | 21.719 s |
| Startup synthetic model probe | 51.860 s | 29.437 s |
| Warm model turn median, n=4 | 9.008 s | 5.602 s |
| Warm model turn sample p95 | 11.687 s | 6.688 s |
| Exact arithmetic (no model) | 47 ms | 47 ms |

The median real model latency decreased 37.8%; matched cached prompt token
counts were 1850/2056/2080/2107 and prefill remained the dominant delay. GPU
shared sample 3.586 GB and model working set 3.730 GB overlap, not additive
system memory. CPU working set 5.024 GB. Small paired sample, not cold-disk
or production throughput evidence. A separate full actual Vulkan browser
run reached reviewed arithmetic render 609.6 ms (not ASR-to-hearing), Paris
and corrected Rome at 11.078/7.415 s to render, and retired active worklet
in 0.9 ms at browser boundary. No real provider, owner audio, or physical
listening. See [Studio streaming](local-voice-lab.md#incremental-exact-speech-local-activity-recovery-and-a-second-provider).

```powershell
& .vance/activity-env/Scripts/python.exe ops/run_shared_voice_studio.py --device vulkan --context-size 4096 --minutes 30
```

Private evidence `.vance/studio-device-comparison-1/comparison.json`,
`.vance/studio-vulkan-browser-1/report.json`. $0; all listeners/children
closed. CPU baseline remains the supported default; no active owner
supervisor changed.

## Earlier device evidence

### Sealed first-sentence prefetch was not promoted

A separate November 25 experiment overlapped local Pocket synthesis with
Qwen's partial JSON only for preclassified fixture dialogue and withheld
all audio until strict full response validation, exact first-range match
and current scope. Twelve genuine Qwen SSE/Pocket trials, three prompts ×
two modes × two repeats, all 12 candidates matched final validated JSON.
Prefetch eliminated median post-validation synthesis wait (299.5→0 ms)
but the strict sealed wait p95 worsened (314.8→1146.7 ms); end-to-end median
7.5235→8.2189 s and p95 10.2102→12.2637 s. Generated length/cache order
confounded the comparison; production PCM streaming already saves most
synthesis delay. Prefill was substantially cached; generation remained a
dominant bottleneck. Do **not** ship speculative audible prose or a costly
second model pass merely to reduce a narrow timing measurement. Retain the
validated-reply streaming architecture and evaluate concise user-controlled
voice delivery/real model throughput instead. No provider effect, real
owner audio or spending. Reproduce `ops/probe_sealed_dialogue_prefetch.py`
with `--device vulkan --repeats 2`; private report
`.vance/sealed-dialogue-prefetch-1/analysis.json`.

The same Qwen3-4B weights returned work drafts faster on the existing Intel
UHD GPU. The first reply still took over 40 seconds on both Vulkan starts.
This is local reasoning evidence for Batch B. The owner continues using the
existing CPU configuration.

## Compare the same conversation after an approved email

The tracked `ops/benchmark_post_approval.py` uses one pinned Qwen3-4B
build, one launcher version and the existing signed RCS and Gmail fixtures.
It compares CPU and Intel Vulkan in CPU, Vulkan, Vulkan, CPU order. Each
launch restores its own verified synthetic startup snapshot. The driver
checks both recipes use the same model settings and capability catalog,
and verifies the launcher, weights, Vulkan backend and seed hashes before
launching. The snapshots contain only the synthetic startup request.

Each process runs a Friend thread with an address supplied after a
clarification and a Butler thread with a confirmed alias. The fixture
requires delivery of the question and exact review before a fresh
approval. It verifies one Gmail send with the reviewed recipient, subject
and body, then asks an ordinary question and recalls the draft subject.
The Butler thread also asks for the saved send result. The grader checks
structured model decisions and the final mailbox and journal, including
zero additional provider calls after the send. This run measures model
and signed text reply latency using isolated fixtures.

The GPU recipe used the existing CPU seed recipe's settings and the
verified executable and Vulkan keys from the pinned opt-in configuration
below. Its state directory was separate. These commands use the verified
`a726555` wheel and the existing isolated cache environment.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/post-review-model-context/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u ops/benchmark_model_restart.py .vance/NEW-post-approval-vulkan-seed --runtime-config .vance/post-approval-vulkan-recipe.json --prepare-cache
& $python -u ops/benchmark_post_approval.py .vance/NEW-post-approval-device-replay --cpu-seed .vance/current-owner-recipe-cache --vulkan-seed .vance/NEW-post-approval-vulkan-seed
& $python -m unittest -q test_pilot_model_runtime test_pilot_model_supervision test_pilot_readiness test_pilot_reasoning
& $python -m unittest -q -k ambiguous_mail_recipient_in_natural -k short_mail_recipient_answer test_pilot_rbm.RbmTests
```

| Signed text turn | CPU median / p95 | Vulkan median / p95 | Samples per device |
| --- | ---: | ---: | ---: |
| First ordinary question after approval | 21.97 / 26.24 s | 14.12 / 15.86 s | 4 |
| Recall the draft subject | 10.14 / 10.93 s | 6.96 / 7.39 s | 4 |
| Read the saved send result | 10.42 / 11.02 s | 7.00 / 7.13 s | 2 |

All eight threads and 20 model turns passed. Each thread verified one
exact Gmail fixture send, and one sampled Vulkan process loaded the
pinned backend and reached 95.95% GPU engine utilization. The p95 is the
nearest-rank sample maximum in each row. These timings describe the local
machine during the replay.

Restored launch to a validated model took 8.89–11.62 s on CPU and
15.14–15.22 s on Vulkan. Preparing the Vulkan snapshot took 56.92 s
from a cold launch to a validated response, with 47.39 s for the first
inference. All six owned listeners closed, including the two seed-preparation
processes. The first driver attempt failed validation before launch because
the saved recipe omitted its per-process endpoint. The final driver uses
a loopback placeholder for validation and binds a fresh port for each trial.
A cross-device seed check rejected the CPU seed for the Vulkan lane.

All 97 related packaged tests, script lint, formatting, typing, compilation
and dependency checks passed. Reports are under `.vance/post-approval-vulkan-seed`
and `.vance/post-approval-device-replay`. Protected owner files and the journal
matched their hashes. Owner runtime disabled, $0. The next acceptance checks
need measured intelligible audio and a real handset observation on the
authorized owner route. [Live messaging evidence](bandwidth-provider.md).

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

## Replay a Calendar call with the real model

The signed loopback runs synthetic phone-quality speech through Vosk, an
actual local Qwen server and Windows SAPI. VANCE drafts a Thursday booking,
clears its reply on “wait,” preserves the clock window in a Friday
correction, and waits for a delivered review and approval. Google and
Bandwidth use fixture responses. The fixtures verify one Friday write,
zero Thursday writes, playback clear packets and a delivered text
matching the saved result. The caller asks the time during the held
verification read, then asks for the saved outcome.

The benchmark primes each isolated instance with a no-action readiness
probe and a separate ordinary voice turn using the same connector catalog
before measuring the call. The timed call keeps the existing 60-second
model deadline. The first probe waited only five seconds for the original
correction model path. Another run failed in the fixture's decoding of
stored action arguments. Those failures and CPU's first-proposal
timeouts are retained. Exact relative-week corrections now use the
authenticated intake date. See
[owner corrections](action-corrections.md#resolve-an-explicit-corrected-week-at-intake).

Both primed calls passed with identical input waveform hashes. Each
made two model requests for the draft and the final status lookup.
The correction and clock question used the shared local paths.
The exact Calendar event was Friday, December 4, 3–4 p.m. Central.
Both calls waited for review delivery and approval before issuing the
single fixture write and submitted the matching text. Their temporary
model processes exited cleanly and released both ports.

| Measurement | CPU | Vulkan |
| --- | ---: | ---: |
| Initial draft model time | 17.984 s | 12.031 s |
| End of speech to first draft packet at host | 18.873 s | 12.919 s |
| End of speech to first recognized word of corrected review at receiver | 1.187 s | 1.218 s |
| End of speech to first recognized clock word at receiver | 1.069 s | 1.115 s |
| End of speech to first recognized verified-status word at receiver | 10.628 s | 9.675 s |
| Estimated caller onset to clear, median / p95 (n=2 per device) | 826 / 826 ms | 835 / 844 ms |

The table has one observed turn per device for each reply type. The
first recognized word uses offline recognition of the received audio.
The short cleared draft prefixes provided packet evidence and did not
pass that opening check. Across the two calls, endpoint waits were
700–744 ms, endpoint-to-transcript another 15–47 ms, synthesis 10–42 ms
and initial WebSocket submission 0.2–0.7 ms. The deliberate fixture
verification hold was about 7.3 seconds. Reading the final receipt took
2.2–2.3 ms. The interruption samples represent clear submission, with
0–16 ms between recognition and clear. In all four interruptions, the
recognizer needed 800 ms of caller audio before it confirmed the words.

The warm clock word still arrived after one second and observed clears
exceeded the 300 ms lab target. The paired replay supports experimenting
with faster recognition of an intentional interruption while preserving
backchannels and echo suppression. Physical playback and carrier timing
still need direct observation. The scheduled owner runtime still selects CPU.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/relative-week-voice/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off --grade-openings --chat-endpoint http://127.0.0.1:8089/v1/chat/completions
```

Use the same ephemeral `VANCE_LOCAL_MODEL_KEY` and port as the isolated
server. The evidence index for the primed comparison and its earlier
attempts is `.vance/vulkan-probe-b12428/audio-evidence-index.json`.

All 391 distinct related packaged tests passed, including the signed
send/receive week boundary and the streamed work cases. All 159 runtime
files in the wheel matched source. The probe rejected a remote endpoint
before creating a model client. Lint, format, targeted typing,
compilation and dependency checks passed.

```powershell
& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/relative-week-voice
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_revisions test_pilot_service test_pilot_calendar_plan test_pilot_google test_pilot_google_review test_pilot_context_handoff test_pilot_privacy test_pilot_rbm_runtime test_pilot_voice_evaluation
& $python -m unittest -q -k relative_week -k streamed_calendar -k streamed_correction -k streamed_listen -k streamed_status test_pilot_bandwidth_voice
```
