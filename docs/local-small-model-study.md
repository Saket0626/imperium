# Smaller local dialogue model candidate (research only)

**Decision/status:** exact candidate artifact verified; native matched
comparison and corrected, counterbalanced reverse-order replication completed.
The second run meets the predeclared matched speed and integrity gate. No
promotion, model routing or runtime configuration change; Qwen3-4B remains
the default pending broader composition and consequential-work quality tests.

The subsequent [strict native quality admission](local-small-model-quality-admission.md)
completed and failed: original 7/9 per arm, stricter contradictory-agreement
audit 4B 7/9 and candidate 6/9. Both had neutral-draft and missing-home
company misses; the candidate additionally agreed with a false premise
before contradicting it. The speed evidence remains valid for the matched
study; it does not justify replacing the default.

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

## Exact commands

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_benchmark_small_model -v
.\.vance\activity-env\Scripts\python.exe ops/benchmark_small_model.py --output .vance/NEW-small-model-study
# Only if the first run meets the gate; fresh isolated journals and opposite order:
.\.vance\activity-env\Scripts\python.exe ops/benchmark_small_model.py --output .vance/NEW-small-model-study-reverse --reverse
```

Six initial synthetic recipe/grade/template/version-pin tests passed (0.135 s),
plus Ruff and Python compilation. The exact `2fe1e56` wheel matched 225 runtime
paths and passed 13 selected packaged Audio Decisions and driver tests. Native
execution was scheduled after existing owner/warm/browser processes closed.

### First actual native run (baseline then candidate, November 28)

Report `.vance/small-model-matched-20261128/report.json` preserves both arms,
all 34 recorded rows, every failure, full source/artifact/template checks,
and clean child/port closure. Both models ran in the identical pinned Intel
Vulkan configuration and made no external calls. The exact request-template
observer recorded 15 matching requests per arm and no wrong template request.

| Metric | Qwen3-4B Q4_K_M | Qwen3-1.7B Q8_0 |
| --- | ---: | ---: |
| Completed rows, original grader | 14/17 | 14/17 |
| Matched warm model median, n=12 | 7.149 s | 4.719 s |
| Matched warm model p95 | 15.625 s | 10.579 s |
| Seed median, n=2 | 8.078 s | 5.446 s |
| Authenticated cold transport readiness | 70.875 s | 39.937 s |
| Usable cold readiness incl. probe | 106.516 s | 66.890 s |

The median paired warm delta was −2.4215 s (−38.689%); paired p95 change
−32.294%. The **original integrity gate failed** in both arms. Exact raw
rows show the same three model-independent grader misses: no-model email
send denial and inbox limitation (correct literal disclosures; no model,
no tasks, no effects, acknowledged exact replies) were marked missing a
model; the honest saved-briefing uncertainty missed the old regex because
it used “don't.” No new candidate quality failures. The original report
is not overwritten or retrospectively counted as a passing run.

The corrected, source-pinned fixture requires the exact host-produced
`local-capability-unavailable` lane with `local-capability-truth-v1` and
matching `mail-read` or `mail-send` intent to allow these two no-model
turns; wrong or absent proof still fails. The briefing uncertainty regex
recognizes the contraction without accepting a positive time, and ordinary
questions still require a completed model call. All existing action, receipt,
history, prompt and no-dispatch checks remain. Eighteen focused grading,
comparison, n-gram and local capability tests passed; Ruff clean. This is
an explicit fixture correction, not a production model or policy change.
Reverse-order replication uses unchanged inputs, profiles, runtime source,
artifact and thresholds with only this revised grading/proof capture.

### Corrected reverse-order native run (candidate then baseline)

Report `.vance/small-model-matched-20261128-reverse/report.json` completed
normally. Both exact artifact/template/source gates and both native
process/port closures passed. Each arm made 15 matching template requests,
zero wrong-template or external requests. All 17 cases per arm passed,
including the three direct host cases with exact proof. No critical failure
or new candidate quality failure was recorded. The same 12 warm model turns
matched by request fingerprint (the three host-only turns and two seeds
remain separate).

| Metric | Qwen3-4B Q4_K_M | Qwen3-1.7B Q8_0 |
| --- | ---: | ---: |
| Corrected grade | 17/17 | 17/17 |
| Matched warm median, n=12 | 6.000 s | 4.774 s |
| Matched warm p95 | 13.578 s | 9.593 s |
| Seed median, n=2 | 6.719 s | 5.179 s |
| Authenticated cold transport readiness | 41.454 s | 36.312 s |
| Usable cold readiness incl. probe | 73.688 s | 60.516 s |

The median paired warm delta was −1.735 s (−30.550%); paired p95 change
−29.349%. One uncertain-reminder turn was 0.516 s slower in the candidate.
This confirms a material **study-specific** local speed advantage in both
orders, but only the corrected second run met the integrity gate; it is not
a claim that a first failed report passed. Do not continue repeated full
native runs simply to improve the headline. The useful next admission test
is strict literal composition, ambiguity/correction, sensitive companion
dialogue and additional exact work proposals against the same implementation.
The default 4B model, warm recipe, owner configuration and shortcuts remain
unchanged. No subsecond or perceived voice-quality claim.

This is a local text/logic speed study; no voice quality, microphone,
phone or real listener acceptance is implied. Cost $0.
