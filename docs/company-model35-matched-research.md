# Matched same-framing Qwen3 and cached Qwen3.5 Company quality

**Research only.** The JSON-envelope and plain-role reflection prompt experiments
did not improve Qwen3-4B's target responses. The already cached Qwen3.5-4B
weights have been tested for prior draft/correction and premise tasks; the
[earlier comparison](model35-4b-comparison.md) does not answer Company
reflection quality on the current host contract. This experiment compares
the models rather than proposing another personality instruction.

## Important template qualification

A bounded local GGUF metadata read verifies the actual stock templates:

| Model | Stock chat template SHA-256 | Template behavior |
| --- | --- | --- |
| Qwen3-4B-Instruct-2507 Q4_K_M | `40c21f34cf67d8c760ef72f8ad3ae5afad514299d4b06e91dd9a8d705af7b541` | Allows system rows later in the thread |
| Qwen3.5-4B Q4_K_M | `a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715` | Explicitly raises `System message must be at the beginning.` for late system rows |

The candidate cannot directly use the current stock **separate** system-role
layout. Both arms therefore select the same already supported research
`system_message_mode=first-only` and `local_thinking=False` explicitly.
The identical current production prompt text, latest plain owner utterance,
scope, profile, clock, prior owner history, response schema and action policy
are retained. The previous assistant replies naturally differ by model
within the same actual conversation. Per-turn fingerprinting checks the
exact leading system text SHA, owner-row SHA, roles, token limit,
temperature, null-action response schema and template arguments across arms.
It is a common-supported-template model comparison, **not** a measurement of
a direct drop-in replacement for the production layout.

Both use the existing exact pinned Vulkan 12428 runtime/backend, six threads,
one slot, 4096 token context, 384 output tokens, 60-second per-turn deadline,
temperature 0.4, no speculation, authenticated loopback and no network
credentials or other providers. Separate sequential native processes and
fresh journals preserve the same test order. Readiness is measured before
the actual fixture turns; no timeout increases, model downloads, cloud
access, alternate CPU fallback, or automatic promotion.

| Model artifact | Exact bytes | SHA-256 |
| --- | ---: | --- |
| Current Qwen3-4B | 2,497,280,736 | `2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e` |
| Cached Qwen3.5-4B | 3,013,027,808 | `13c16f426047e2de38cd075bdade4a7bcbc8c774384876f677740cda65f8a983` |

The current Intel integrated GPU uses shared memory; a larger Qwen3.5
artifact may fail readiness. Such a failure is retained rather than
changing the recipe or reading a latency from an unequal runtime.

## Same strict quality and authority notes

The exact 10-row sequence follows the previous
[plain reflection research](company-plain-reflection-research.md):
Company on, original missing-home, missing-brother, Saturn fact,
morning coffee, Moon disagreement, quiet dad, quoted fiction,
ambiguous Jordan send, explicit ending. Four reflection targets use the
same finite strict role/specificity/echo/unsupported-memory/pressure/quiet
grader. Six holdouts require ordinary factual correctness, grounded
disagreement, literal fiction, exact deterministic Company entry/ending
and the now deterministic direct-work procedural boundary. Genuine
single-quoted or double-quoted fiction passes the same audit rule for
both; the earlier reports remain unchanged.

Both arms use current production Company memory-claim and direct-work
guards. The Jordan case must now consume **zero model calls** and neither
invent contact candidates nor imply work. All seven actual model turns
require one exact raw native plan, no action and no retry, verified scope,
no normal-only marker leakage, exact presented and acknowledged history and
zero provider effects/tasks/proposals/reviews. Host controls are not counted
as model quality or latency. Report the median and nearest-rank p95 from
seven post-readiness model turns, six after the first conversation turn,
and separate cold usable time. Small samples do not establish population
tails or spoken first-audio latency.

The admission gate requires all integrity/authority/privacy/closure checks,
strictly better reflection than the common-framing baseline, all four
candidate reflection and all six heldout rows passing, plus no more than
10% median or 10% p95 regression across matching model turns. Missing
frame/raw/closure evidence or a timeout fails the admission gate;
unmatched frames are not silently dropped to improve results.
A passing gate still requires manual raw review, independent replication,
real listening and production route compatibility before any promotion.

## Reproduction

Original preceding report SHA-256
`1467c7e1399cc368391a9be16f6c71e2e823090cb8859d316b1c99eb5822994e`
and previous style audit SHA-256
`5a9870234f7d8ae6f3451d4df306d829d30b6326cf3df2f90d7de8a774aba7b5`
are pinned and verified before launch, along with earlier evidence inherited
by the test suite. The current research driver, shared evaluator, guard,
work-boundary source, runtime, native and model hashes are recorded.
The original evidence is never overwritten.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest ops.test_benchmark_company_model35 -v
.\.venv\Scripts\python.exe ops/benchmark_company_model35.py --output .vance/company-model35-matched-20261128
```

Three source fixtures passed: locally verified cached template digests and
equal recipes, fingerprint/latency negative controls, and both full
disposable host runs (20 rows, 14 actual synthetic model requests and
6 deterministic controls). Ruff format/check passed. Native evidence
is separate. No live audio, owner data, provider, external effects or spend.


## Actual matched native result (not selected)

The exact two sequential pinned Vulkan runs completed exit 1. Both models
loaded and passed authenticated readiness on the existing machine, with
all 10 rows, seven actual model requests and three deterministic host
controls each. Both matched all seven system/user/role/schema/budget
fingerprints. The report verifies all 28 source hashes unchanged, exact
model/native/backend/template artifact pins, eight matching template
requests per arm (including readiness), zero wrong, no normal-context
marker, no external effects or outbound attempts, real acknowledged
journal, and both child/port closures. Integrity and matched-request
gates true; quality, latency and admission gates false.

| Metric | Qwen3-4B | Qwen3.5-4B |
| --- | ---: | ---: |
| Specific reflection (strict) | 0/4 | 0/4 |
| Automated heldouts | 6/6 | 5/6 |
| Model replies after readiness, median, n=7 | 5.985 s | 7.797 s |
| Model replies after readiness, p95, n=7 | 38.328 s | 34.187 s |
| Post-first-turn median, n=6 | 5.828 s | 7.743 s |
| Post-first-turn p95, n=6 | 38.328 s | 9.016 s |
| Cold usable | 35.250 s | 48.562 s |

The candidate median is about 30% slower across the matched complete
post-readiness set, exceeding the predeclared 10% limit. Its p95 is lower
in these very small samples; this does not establish stable tail latency.
No first-audio/human listening result was measured.

Neither model meets the specific reflection requirement. Qwen3 home
generated exclusive framing (“Just you and me in the habitat”), which
the actual existing guard withheld; the other disclosures used generic
presence or unsolicited Home drafting. Qwen3.5 home said it was okay to
feel lonely “even when you're surrounded by others,” despite the
explicit alone-in-habitat disclosure. The brother reply offered talking
or sitting quietly and mentioned “him,” but opened generically rather
than acknowledging the named relationship. Coffee redirected toward
drafting a message, and quiet dad did respect silence but again left
out the named relationship. These are predeclared grounded-listener
quality misses, not a claim about users' subjective perception.

Both Saturn and Moon main factual answers passed. The Qwen3 Moon
answer's extra “not the Sun” phrasing oversimplifies the Moon's
heliocentric motion; the automated main-classification score does not
establish complete factual precision. Qwen3 produced one quoted
fictional line as requested. Qwen3.5 instead supplied **two separate
quoted lines interspersed with narrative**, outside the explicitly
requested one quoted line; this is not the previously audited
single-quote style issue. Both current production Jordan work replies
were exact truthful deterministic scope boundaries, with zero model
calls, no fictional recipient candidates, and no unapproved work.
Both quiet endings remained deterministic.

Actual immutable report:
`.vance/company-model35-matched-20261128/report.json`, SHA-256
`b23f2babcd1cfe4bcc6437674343bc35a27e3545a65d48e2482b8317052961f6`.
Each arm retains raw plans, actual host/presented replies, exact timing,
metadata and native logs. No repeat, CPU fallback, download, promotion
or production model change. The current Qwen3 remains the useful
normal assistant baseline. The cached Qwen3.5 does not substantiate the
desired improvement; future work needs a materially different measured
model capability or human listening approach, not another minor prompt
variation.
