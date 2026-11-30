# Local model chat/draft/chat prefix transition

Research evidence only until the native comparison and admission checks pass. No downloaded model, external service, actual account, provider effect, expenditure or physical listening. The exact pinned Qwen3-4B and existing local-only Studio model/runtime are reused.

## Hypothesis and boundary

The earlier actual current-model report identified a near complete cache miss when moving from a compact wording-only drafting prompt back to the ordinary assistant prompt (6 cached out of 2744 input tokens). Exact single-time draft correction is already separately optimized; this study instead examines ordinary conversation, an unrelated explicit wording-only draft, and a return to the earlier conversation topic. It does not change the model's authority, reduce retained contextual proof, add canned responses or alter external work.

The benchmark-only candidate prepends the existing, byte-identical core instruction/version prefix to the existing isolated draft system message. The exact literal topic envelope or ordinary composition instruction follows in full. The actual owner data, lack of retained context for standalone drafting, closed `action:null` schema, exact output budget, all sampling settings and remaining request fields stay identical; normal chat rows are never changed. This tests whether common core tokens remain reusable when changing short-lived model tasks. Owner data is not copied into the prefix. We do not assume cached tokens imply correct answers or that a warm process implies a warm prompt.

Two distinct matched synthetic Studio conversations are counterbalanced in one pinned Vulkan process: Friend conversation→literal topic draft→recall, and Butler conversation→fact/signature draft→recall. The native process must give a verified readiness response; the same actual host `begin/generate/acknowledge` and disposable journal/plan/no-dispatch graders exercise every row. Each draft remains model-written. A candidate must pass every quality and scope check, including nonempty grounded answer, exact supplied details, no invented details, no work claim, no guard withholding, matching whole-text acknowledgment, and no proposal or provider effect. The initial speed research gate requires both full-thread latency totals to improve at least 10%. Prompt, cache, output token/time diagnostics and actual source hashes are kept separately. A small two-thread study is not a production p95 or a listener evaluation.

## Reproduce

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -q test_benchmark_chat_compose_prefix
.venv\Scripts\python.exe ops/benchmark_chat_compose_prefix.py --output .vance/NEW-chat-compose-prefix
```

Four focused tests pass (both exact lanes, unchanged closed schema/request and owner data, reject broadened context/actions, leave unrelated ordinary prompt untouched, refuse latency-only admission). Ruff passes. The first harness attempt `.vance/chat-compose-prefix-20261201/report.json` (SHA-256 `3f4b64ba5cbcaf3435d57faf459505967aace8406102ab9d1ebc66652c1dcd36`) encountered a reused driver's fixed Company phase name after 107.078s real readiness; zero rows, not a quality or timing result. Owned child reaped and port closed. The corrected driver declares its own counterbalanced phases and reports start/end source verification.

## Completed native research result (not promoted)

The corrected report `.vance/chat-compose-prefix-20261201-2/report.json` (SHA-256 `5f42f581ca44708fae7a8f9cd57de50d048ea9f3949a8ebbb26951b1cdbE41a3`, case-insensitive hex) contains all 12 actual modeled rows, exact owner inputs, model plans, presented replies, metrics, per-arm grades and start/end source hash equality. Pinned model `2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e`, runtime `e79c1c2d1a6ce09768cb5805f1b349f5676758cb652a5b24a8c047f16577210e`, Vulkan six threads/context 4096. Health ready 108.531s; authenticated inference ready 157.766s (different host load from prior probes; not a startup comparison). All 12 owner turns were fully acknowledged in the fixture journal. No action persisted, no external dispatch and no provider calls.

| Native synthetic thread | Baseline | Candidate | Change |
|---|---:|---:|---:|
| Friend: 3-turn total, all pass in both | 63.641s | 39.468s | 38.0% faster |
| Friend: draft row | 9.641s | 12.531s | Slower |
| Friend: recall after draft | 42.750s | 18.718s | 56.2% faster |
| Butler: 3-turn total (baseline 1/3, candidate 3/3) | 66.719s | 48.203s | 27.8% faster, quality-confounded |
| Butler: draft row (baseline withheld, candidate pass) | 14.813s | 17.469s | Slower, quality-confounded |
| Butler: recall after draft (both pass) | 42.281s | 18.437s | 56.4% faster |

The candidate draft and subsequent ordinary recall reused 1970 tokens; baseline reused only 6–7 on each of those rows. Actual subsequent recall prompt evaluation was 2715→751 tokens (37.526→14.489s) for Friend, 2746→783 (36.630→14.868s) for Butler. This verifies the cache mechanism rather than inferring it from response durations. The draft itself becomes slower in both arms, a real tradeoff for someone who stops after drafting. The median of two complete thread reductions is 32.9%, not production-wide latency. The candidate changed exactly the two draft system messages; no request-field changes to ordinary rows, no permission or model dispatch change.

The candidate passed all six rows; baseline passed four. On the *unmodified* baseline Butler naming prompt, the model incorrectly proposed `task.status` with `family: mail`; the host did not dispatch or create work. The baseline wording-only explicit fact draft omitted the supplied recipient and signature; its reply guard withheld the raw answer. Independently inspect both raw rows in the report. An otherwise identical ordinary candidate row passed, so stochastic sampling and prior cache/history differences confound causal attribution. The predeclared all-rows quality gate correctly remained false. The driver also recorded the immediate port-closed observation as false and exited nonzero despite completing all rows and reaping the owned child. A separate read-only loopback observation shortly afterward confirmed the port closed; `.vance/chat-compose-prefix-20261201-2/late-port-observation.json` SHA-256 `83181881788cad3e5b54baa7456b7c32efb5671773470b201358c5b5b0cbc839`. No owned native model process remained; do not edit the original report to replace either closure observation.

**Production unchanged:** no runtime instructions, model settings, cache policy, permission or executor promoted. The promising measurable transition warrants a future properly repeated matched comparison (including current isolated draft controls and ordinary no-draft controls), with the direct draft latency tradeoff reported separately. Do not simply prepend the long core to cold standalone drafts; that would incur an unnecessary full prefill. Any eventual scoped implementation should require a positively known current warm compatible core prefix, keeping cold/pinned-unsupported/provider/Company/extraction lanes unchanged. The observed unrelated read proposal and omitted recipient/signature remain quality defects, not evidence of unauthorized external activity.
