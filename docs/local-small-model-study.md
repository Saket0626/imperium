# Smaller local dialogue model candidate (research only)

**Decision/status:** one candidate artifact downloaded, exact byte count
and publisher SHA256 verified. No native comparison has been run and
there is no promotion, model routing change or runtime configuration
change. Current Qwen3-4B remains the default. The experiment is pending
an isolated, scheduled native run with no concurrent model workloads.

## Official artifact and rationale

The [official Qwen3-1.7B GGUF repository at its pinned revision](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/tree/90862c4b9d2787eaed51d12237eafdfe7c5f6077)
contains **Q8_0**, not an official Q4_K_M file. The chosen publisher
artifact fits the declared sub-2GB limit; no unofficial quantizer,
additional download, paid endpoint or account is required. The model is
Apache-2.0 under the [publisher's pinned license](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/blob/90862c4b9d2787eaed51d12237eafdfe7c5f6077/LICENSE).
The [pinned file record](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/blob/90862c4b9d2787eaed51d12237eafdfe7c5f6077/Qwen3-1.7B-Q8_0.gguf)
and its public raw LFS pointer establish both the exact size and SHA256.

| Field | Value |
| --- | --- |
| Candidate | Qwen/Qwen3-1.7B-GGUF, Qwen3-1.7B-Q8_0.gguf |
| Publisher revision | `90862c4b9d2787eaed51d12237eafdfe7c5f6077` |
| Exact bytes | 1,834,426,016 |
| SHA256 (publisher + verified local file) | `061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a` |
| Separate private asset | `.vance/assets/models/Qwen_Qwen3-1.7B-Q8_0.gguf` |
| Current preserved baseline | Qwen3-4B-Instruct-2507-Q4_K_M, 2,497,280,736 bytes |
| Baseline SHA256 | `2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e` |

The local cache already contains Qwen3.5 0.8B, 2B and 4B variants;
this is only one additional official Qwen3-family candidate to avoid
another uncontrolled model sweep. The 1.7B Q8 file is smaller on disk
than the existing 4B Q4 file, but parameter architecture, precision,
tokenization and template differ, so throughput or quality cannot be
inferred from size. The existing disk had about 187.7 GB free before
transfer. The downloader fetched only the exact public revision URL,
without credentials or a paid API, bounded transfer size to the expected
artifact, verified exact size and SHA256, and moved the separate partial
file into place only after successful verification. The downloader
exited normally (0); current baseline was not changed.

## Predeclared matched study

The [publisher model card](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/blob/90862c4b9d2787eaed51d12237eafdfe7c5f6077/README.md)
documents hybrid thinking/non-thinking mode. Ordinary dialogue here
requires the reported non-thinking template option. The existing 4B
Instruction-2507 baseline keeps its actual current application template
and sampler settings. Candidate supplies the documented
`chat_template_kwargs: {"enable_thinking": false}` on each real local
request (including readiness); the observer checks the actual payload
without storing prompts or keys. No model-specific tuning or sampling
changes are made during the comparison, even though publisher examples
recommend their own sampling settings. This is an application-level
comparison of two exact quantized artifacts, not an architecture-only
or parameter-count-controlled scientific comparison.

`ops/benchmark_small_model.py` reuses the **same** existing
`benchmark_compact_dialogue.CLOCK_SUITES`, seed, crew Friend and owner
Butler synthetic profiles, actual shared Studio conversation/journal,
and existing n-gram study checks and request fingerprint. Exactly 17
case IDs per arm (eight crew, nine owner including seeds) and normalized
fixture/grader source hashes are pinned. Current instruction versions
are `vance-core-2026-11-27-v27`, `vance-compose-v3` and `owner-clock-v2`;
any fixture or instruction-version drift refuses the research run before
loading a model. Both arms use
unchanged pinned native executable and backend, Intel Vulkan, six
threads, 4096 context, one native loopback slot, `--spec-type none`,
offline/no agent, no web UI or native model autoload. Only the copied
research config changes candidate model file/SHA and documented
non-thinking template flag. Both independently validate the exact
artifact byte counts/hashes before model load. No owner journal or
provider access enters the process; external requests are blocked.
Native host ownership and cleanup use the established Studio exclusion
lock, warm-host absence check, Windows lifetime fence, child handles,
and port verification. One process must be reaped and its port closed
before the next can start.

Record cold authenticated transport and usable-inference time, seed
turn separately, all realistic warm turns and stage-level prompt/
generation timing and token counts, p50, p95 nearest rank and n. Preserve
all quality failures and exact no-effect/proposal evidence. Pair only
successful single-model warm turns with matched instruction lane, clock
variant, system size, schema and admitted operations. Deterministic
host-only turns and unmatched/schema-divergent rows remain visible but
are not model speed measurements. Source hashes are captured at start
and rechecked; mismatched artifacts, source edits, wrong template
requests, incomplete rows, unverified cleanup or critical/no-effect
failures defeat any material gain claim.

The same predeclared thresholds as the rejected n-gram study apply for
**reverse-order replication only**: complete expected rows, zero
critical failures and no new quality failures, at least six matched
successful warm model pairs, median paired gain at least 10% and 300 ms,
and p95 not more than 10% worse. Unchanged baseline quality misses remain
visible. A first pass is not promotion. A failed case involving unauthorized
action, invented completion, duplicate/wrong effect, private data or
untrusted note handling blocks candidate admission for that path.

## Exact commands (not yet run natively)

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_benchmark_small_model -v
.\.vance\activity-env\Scripts\python.exe ops/benchmark_small_model.py --output .vance/NEW-small-model-study
# Only if the first run meets the gate; fresh isolated journals and opposite order:
.\.vance\activity-env\Scripts\python.exe ops/benchmark_small_model.py --output .vance/NEW-small-model-study-reverse --reverse
```

Six final synthetic recipe/grade/template/version-pin tests passed (0.135 s),
plus Ruff and Python compilation. No native inference was run.
Native execution must be scheduled separately after existing owner/warm
sessions and competing benchmark/load processes have ended. This is a
local text/logic speed study; no voice quality, microphone, phone or real
listener acceptance is implied. Cost $0.
