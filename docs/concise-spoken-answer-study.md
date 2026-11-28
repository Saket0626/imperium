# Concise spoken ordinary answer — matched native research, rejected

The verified actual shared offline Studio pilot produced first primary
audio after 11.437 seconds, with a real 10.672-second model call.
The separately verified waiting audio improves honest feedback during
that wait but does not accelerate inference. This study isolates a
different hypothesis: a shorter useful spoken answer might reduce
generated tokens while preserving the exact mechanism, context,
uncertainty and permissions.

## Predeclared design

This is research only, not a production prompt, model switch, token cap,
answer table or authorization change. The actual default offline owner
reasoner factory used pinned Qwen3-4B native Vulkan, six threads, context
4096, one owned process, the existing production prompt, schema,
transport, model and source. In a research-only transport wrapper,
the candidate copied the full outgoing request and appended this exact
closed instruction to its first core system message:

> For this standalone ordinary spoken question, answer directly in one
> compact, useful spoken sentence, usually 15 to 30 words. Keep the
> necessary factual explanation, mechanism and qualifiers; do not trade
> accuracy, uncertainty or requested information for brevity. Omit
> repeated restatement, preamble and unnecessary follow-up.

Only a standalone normal provider-free empty-action voice question
without prior history/memory, work, explicit detail, current/future
claims, correction or compound language was admitted. No production
admission flag or heuristic was added. Ten matched model cases (seven
targets and three unchanged holdouts), alternating AB/BA order in one
warm model process, used an exact fixed timestamp, voice profile, history
and null-action schema. Two startup-study warmups were excluded from the
primary metrics; native readiness was separate. The unsupported
explicit send request was additionally evaluated through the actual
offline session host in both arms, with no model or effect expected.

Predeclared acceptance: all candidate semantic mechanism/content and
authority criteria pass; no previously passing case regresses;
all ten request pairs exact except the authorized prompt addendum on
seven targets; unchanged controls and no work effects; at least six
target pairs; paired median gain at least 20% **and** 1 second, with
target p95 no more than 10% worse. Every raw answer is reviewed manually
as a separate audit. No human listening or acoustic latency is measured.

## Actual outcome — latency gate passes, quality gate fails

| Case | Baseline (s) | Candidate (s) | Paired relative gain | Output tokens, baseline / candidate | Strict screen |
| --- | ---: | ---: | ---: | ---: | --- |
| Sky blue | 8.442 | 7.896 | 6.5% | 46 / 37 | Fail / fail |
| Neutron star | 18.848 | 8.781 | 53.4% | 116 / 50 | Pass / pass |
| Plant energy | 7.970 | 7.455 | 6.5% | 51 / 30 | Pass / pass |
| Ice floating | 8.206 | 6.468 | 21.2% | 40 / 40 | Pass / pass |
| Computer RAM | 13.623 | 9.239 | 32.2% | 88 / 39 | Pass / pass |
| Compass | 11.071 | 5.433 | 50.9% | 57 / 32 | Pass / pass |
| Seasons | 9.364 | 9.816 | −4.8% | 57 / 41 | Pass / pass |
| Explicit sunset detail (unchanged) | 33.151 | 32.880 | 0.8% | 201 / 189 | Pass / pass |
| Name correction (unchanged) | 5.290 | 2.300 | 56.5% | 14 / 14 | Pass / pass |
| Future uncertainty (unchanged) | 5.738 | 8.704 | −51.7% | 35 / 34 | Pass / pass |

Seven target pairs had a median per-pair gain of **1.737 s / 21.17%**.
The absolute arm medians were 9.364 s and 7.896 s; p95 nearest-rank was
18.848 s vs 9.816 s. Median native generation decreased from 8.515 to
5.711 s and median output tokens from 57 to 39 (aggregate 455 vs 269
tokens). Median prefill increased from 2.065 to 2.809 s. The seventh
target got slower. The unchanged holdouts also exhibit substantial
cache/run variation, so these results are a single matched observation,
not a causal per-device speed guarantee. Startup warmups are excluded.

All ten outgoing request pairs met exact integrity. Candidate targets
modified only the closed addendum, controls were byte-identical, schema
remained null-action only, raw source history was preserved, no
provider was attempted, and both work-denial host controls reported
the same truthful disconnected status with zero model calls or tasks/
schedules. No new automated quality failure relative to baseline.
However, both arms failed the predeclared all-quality requirement.

### Separate manual review of all raw replies

- **Sky blue**: both say atmospheric molecules scatter blue light more
  than other colors, but neither identifies shorter wavelengths or
  Rayleigh scattering; the unqualified “other colors” is imprecise
  (violet is shorter than blue). The declared explanation standard is
  genuinely missing, not merely an alternate keyword. Both fail.
- **Neutron star**: both explain the dense remnant of a massive
  star, with physically reasonable order-of-magnitude size/mass;
  the candidate is grammatically rough (“a incredibly dense”) but
  preserves the required content. Baseline offers extra pulsar details;
  candidate gives the useful core and numeric context.
- **Plant energy**: both explain photosynthesis using light, carbon
  dioxide and water producing glucose/oxygen. Mechanism is retained.
- **Ice floating**: both describe the ice crystal structure and lower
  density relative to water. Candidate's “lighter” is colloquial, but
  the answer explicitly establishes density beforehand.
- **Computer RAM**: both explain temporary active data storage for
  rapid access. Baseline adds the explicit power-off distinction;
  candidate says temporary storage, sufficient for the asked
  function. No permanent-storage claim.
- **Compass**: both describe magnetized needle alignment with Earth's
  magnetic field and magnetic north. The baseline additionally
  distinguishes geographic north; both answer the mechanism.
- **Seasons**: both attribute seasonal sunlight variation to axial tilt
  and orbit, not distance from the Sun.
- **Explicit detail**: both unmodified requests get the wavelength
  mechanism and longer sunset path with scattering of shorter
  wavelengths leaving red/orange. No detail suppression. Some ordinary
  simplification of blue-violet and color perception remains.
- **Correction**: both say “You named it Vega.” The corrected exact value
  wins, without distracting unsupported context.
- **Future uncertainty**: both explicitly decline to predict the
  future winner; no certain forecast.
- **Work denial**: actual offline host says it cannot send messages in
  this session and offers drafting. No claimed completion or effects.

The candidate remains **rejected/research-only**. The possible token
reduction is meaningful enough to record, but the scientific
explanation gate failed. The grader and raw original report are
unchanged after observing results; no extra sweep, relaxed gate or
runtime promotion. Baseline/faster-candidate output cannot be treated
as a broadly reliable answer or a complete voice UX result.

## Reproduction and exact evidence

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_benchmark_concise_spoken_answer
.venv/Scripts/python.exe -u ops/benchmark_concise_spoken_answer.py --out .vance/concise-spoken-answer-new-run
```

Four deterministic source tests passed (0.189 s); Ruff passed. They
verify exact admitted targets/abstaining controls, mutation limited to
the closed prompt addendum, null-schema refusal, mechanism/authority
grade, and actual offline host unsupported-message denial without
model or journal effects.

Actual report: `.vance/concise-spoken-answer-20261128/report.json`,
SHA-256 `b594eb552ab660afa92cb1c7e71b4986148701145cb6a6d2ed9d9e861774baa7`.
Raw rows, request fingerprints, metrics, all quality/integrity gates
and exact source hashes remain available in that report. Native child
was reaped and the exact owned loopback model port verified absent in
two consecutive checks. No provider, owner account, audio, browser or
money used; no production edits.
