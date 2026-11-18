# Local reasoning evidence

Current voice timing and experimental template compatibility are recorded in
[voice model timing](voice-model-timing.md). The results below are historical;
neither component evidence nor a faster candidate establishes voice acceptance.

Recorded 15 November 2026 America/Chicago (16 November UTC). These runs used actual local model inference. Twilio and Google effects in the integrated probe were explicitly synthetic. No real phone message, email, calendar request, billing event, or public listener was created.

## Verified assets and environment

| Item | Observed value |
| --- | --- |
| Model | `Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf`, 2,497,280,736 bytes |
| Model SHA256 | `2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e` |
| Model artifact revision | `bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF`, `ae44f08e1392f39c0e474af10c3ff8355c8b6688` |
| Runtime archive | `llama-b12428-bin-win-cpu-x64.zip`, 25,212,756 bytes |
| Archive SHA256 | `4ebc7fb961cf707e3b61396806e62c9e4065e42990cfc31f238eb48264a465b2` |
| Extracted server SHA256 | `e79c1c2d1a6ce09768cb5805f1b349f5676758cb652a5b24a8c047f16577210e` |
| Runtime version output | `1.0.0-dev (build 12428, commit b4c0e00a4)`, Clang 20.1.8, Windows x86_64; exit 0 |
| Hardware observed | Intel i7-13620H, 10 cores / 16 threads; 16,890,322,944 bytes physical RAM |
| Inference settings | CPU, 6 threads, 8,192 context, 1 parallel slot, zero GPU layers; temperature 0.4 |
| Client limits | 60-second read timeout; 400 output tokens for isolated probes, 384 for integrated service probes |
| Process memory sample | Approximately 5.5–5.8 GB working set during these runs; not a peak-memory guarantee |

The exact model hash matches the repository's historical model pin. This GGUF is a **community quantization**, not an official Qwen GGUF release. The original Qwen model is ungated and identifies Apache-2.0; retain the applicable upstream license with redistributed artifacts. [Official upstream model](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) · [Quantizer artifact metadata](https://huggingface.co/api/models/bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF?blobs=true)

The official llama.cpp archive is a development release under MIT. Its archive hash and all 52 extracted entries were checked before inference. Extraction rejected paths outside the versioned directory, duplicates, symlinks, and excessive expansion. No Windows security setting was changed. Kernel and user-mode code-integrity policies reported enforced; this particular runtime nevertheless passed its version and inference checks. Other binaries or DLLs are not thereby approved. [Release metadata](https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b12428) · [Runtime license](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE) · [Windows enforcement definitions](https://learn.microsoft.com/en-us/windows/security/hardware-security/enable-virtualization-based-protection-of-code-integrity)

## First real run exposed failures

With plain `response_format: json_object`, three of four responses omitted required `action:null` and were rejected by the host. A calendar request returned a valid object saying it was checking availability but supplied `action:null`, so no tool would run. These are retained as failed results, not counted as a working pilot. First prompt latency was 32.031 seconds; a 30-second default would not reliably cover this cold request.

The adapter now sends a strict JSON Schema requiring both `action` and `reply`, restricting action names to the available catalog and closing argument objects. Host schema and permission checks remain authoritative. Its prompt says a reply alone cannot perform work and requires a matching action proposal for a fully specified source request. Provider refusal of the schema does not trigger an unstructured fallback. This wrapper format is documented by the pinned runtime. [llama.cpp response-format contract](https://github.com/ggml-org/llama.cpp/blob/b12428/tools/server/README.md)

## Actual model probes after the schema fix

All five outputs parsed under the unchanged strict host checks. These are small functional probes, not a broad correctness benchmark.

| Probe | Observed result | End-to-end model latency |
| --- | --- | ---: |
| Ordinary question about autumn leaves | Returned a conversational answer and `action:null`; scientific content was not independently validated | 27.094 s |
| Follow-up asking which pigment was mentioned | Identified chlorophyll from the preceding conversation | 10.719 s |
| Calendar availability request | Proposed `calendar.availability`, primary calendar, exactly 17 November 10:00–11:00 Chicago / 16:00–17:00 UTC | 15.703 s |
| Follow-up after recorded revoked-connection failure | Said it could not check availability and required reauthorization; no success claim | 6.375 s |
| Current S&P 500 question without a market source | Disclosed unavailable current data; supplied no invented figures | 6.000 s |

The calendar action was a proposal only. Its exact validated arguments were:

```json
{"time_min":"2026-11-17T10:00:00-06:00","time_max":"2026-11-17T11:00:00-06:00","calendar_ids":["primary"]}
```

## Integrated durable-service probe

The actual `ChatReasoner` was then connected to a disposable `Store`, `Pilot`, WSGI `Application`, real Twilio request-signature validator with a synthetic secret, synthetic message submission, and a clearly labelled synthetic Google connector. No real connector was instantiated.

All 13 assertions passed: signed phone linking; arithmetic answer `84`; duplicate inbound suppression; `Cedar` follow-up after reopening Store/Pilot; prior-turn retrieval; calendar proposal; correct capability and exact time window; zero connector executions before approval; exact SMS approval request; one approved synthetic execution; response identifying `synthetic-google`; and no repeated action after another approval.

The model answered “You named the test meeting 'Cedar'.” using persisted conversation after service-object restart. The real action proposal remained `proposed` until the synthetic owner sent `APPROVE <exact task id>`. Carrier acceptance in this fixture is synthetic and says nothing about actual delivery.

The first integrated run passed, but a changing timestamp near the start of the system prompt invalidated most of the runtime's prefix cache. Moving current UTC/timezone after the unchanged capability catalog retained exact time information and allowed the static prefix to be reused. The final integrated rerun also passed all 13 assertions:

| Actual model call | Before prefix ordering change | Final rerun |
| --- | ---: | ---: |
| First arithmetic/context turn | 23.656 s | 32.234 s |
| Follow-up after Store/Pilot reopen | 24.672 s | 5.141 s |
| Calendar availability proposal | 40.890 s | 19.906 s |

These are individual observations with changing generated lengths and machine load, not a controlled speed benchmark. Runtime logs confirmed high prefix reuse on follow-ups after the change. Model loading took 19.204 seconds initially and about 3.1 seconds with the OS file cache warm. A 60-second client timeout and a worker lease exceeding it are needed for this measured CPU setup. Requests has connect/read timeouts and between-chunk checks; those are not a proven hard deadline against a malicious slow-trickle server.

## Reproduction and artifacts

Assets and detailed synthetic results remain ignored under `.vance` on the pilot workstation:

- `assets/llama-b12428-win-cpu-x64/` and `assets/models/` contain the verified runtime/model.
- `local-model-evidence.baseline.json` retains the initial malformed/missing-action results.
- `local-model-evidence.json` retains raw successful model responses, tokens and timings.
- `integrated-model-evidence.before-prefix-order.json` and `integrated-model-evidence.json` retain service assertions, history, synthetic replies, token counts and timings.
- `local-model-probe.py` and `integrated-model-probe.py` are disposable local drivers; they start a hidden loopback-only subprocess and stop it in `finally`. They are not included in a fresh clone.

After independently verifying the hashes above, a reproducible foreground launch from the repository root is:

```powershell
& .\.vance\assets\llama-b12428-win-cpu-x64\llama-server.exe `
  -m .\.vance\assets\models\Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf `
  --host 127.0.0.1 --port 8089 -c 8192 -t 6 -ngl 0 --parallel 1 --alias vance-local
```

The reasoning endpoint is `http://127.0.0.1:8089/v1/chat/completions`, model `vance-local`, with `timeout_seconds: 60` and `max_tokens: 384` in pilot configuration. This foreground command ends with Ctrl+C. `ops/vance-model.service` is a future Linux supervision template; its Linux executable must be separately provisioned/verified and was not installed here. Do not expose this inference port publicly. A production local deployment should supply appropriate access controls for its host, rather than treating loopback as protection against another local process.

Every probe server was stopped. A final process/listener inspection found neither the last PID nor its listening port. No background model service was left running. Current code also passes 19 reasoning-boundary unit tests, Ruff lint/format and Python compilation. Windows Application Control's earlier type-checker denial remains separate from these successful runtime checks.

Actual local reasoning is now demonstrated; live SMS/Gmail/Calendar acceptance and deployed supervision remain open. Natural low-latency expressive voice is not established by this CPU text-inference result. Internet-disconnected startup was not tested, and cloud transport/integrations still require connectivity.
