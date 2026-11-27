# Native n-gram speculative recipe — matched local dialogue study (Nov 27)

**Decision: reject this recipe for normal VANCE.** The same pinned Qwen3-4B target was no faster on the actual shared Studio dialogue fixtures. The existing non-speculative runtime stays unchanged. No speculative draft was spoken, no second native model ran concurrently, and no live provider or owner data was used. This is measured local text timing, not human voice, phone or acoustic acceptance.

## Exact experiment

The installed Windows Vulkan `llama-server` reports `1.0.0-dev (build 12428, commit b4c0e00a4)`. Its `--version` and `--help` were checked without loading a model. Both arms independently verified the same pins:

- Native executable SHA256 `e79c1c2d1a6ce09768cb5805f1b349f5676758cb652a5b24a8c047f16577210e`.
- Qwen model SHA256 `2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e`.
- Vulkan backend SHA256 `aeea1d78ed3b8cb11acbfb282840c7fd931ca62dacd2fe28c2c73febfdbf1e61`.

Both use the same normal no-agent, offline, no-web UI, no MCP proxy, no model autoload, authenticated loopback, one native slot, no RAM cache, Vulkan, six threads and context 4096. The only recipe difference is explicit `--spec-type none` versus:

```text
--spec-type ngram-simple --spec-ngram-simple-size-n 6 --spec-ngram-simple-size-m 12 --spec-draft-n-max 12
```

[Pinned upstream documentation](https://github.com/ggml-org/llama.cpp/blob/b4c0e00a4fcc0287d0bb32fd7cb0d8b286af73ed/docs/speculative.md) describes self-speculative history lookup without another model. The [pinned implementation](https://raw.githubusercontent.com/ggml-org/llama.cpp/b4c0e00a4fcc0287d0bb32fd7cb0d8b286af73ed/common/speculative.cpp) reads the current sequence's prompt and last token; its shared config is constant, not the mutable ngram-mod pool. Its effective draft length is the m-gram size (12); the draft-model n-max switch is redundant here. Neither arm enables synthetic acceptance, draft model loading, persisted n-gram cache or slot save. Native launch gets the isolated OS/key environment, not inherited provider/model overrides. This source observation does not replace actual warm-slot erasure validation for a future promoted option.

Order was baseline then candidate. The first process was reaped and its port verified closed before the second launched. Each arm performed authenticated complete no-action readiness, then identical shared `clock-only` fixture mode in fresh crew/friend and owner-offline/butler journals. Eight and nine turns per profile, **34 turns** total. No provider credentials, microphone or external actions. Application request transport blocked external HTTP session calls; zero attempted outbound calls recorded. Both arms completed/reaped/closed, verified identical artifacts, measured reasoning and fixture sources unchanged.

Predeclared threshold for reverse-order replication (not production promotion): complete same artifacts and source, positive native draft evidence, zero critical or new quality failures, at least six successful same-schema/instruction-lane warm model pairs, median paired gain at least 10% and 300 ms, and p95 not over 10% worse. Unchanged quality misses and direct host-only turns remain visible but do not enter that paired subset.

## Actual timing

| Metric | Baseline none | Candidate ngram-simple |
| --- | ---: | ---: |
| Fixture rows passed | 14/17 | 14/17 |
| Authenticated native transport | 14.813 s | 12.328 s |
| First complete readiness probe | 44.141 s | 40.469 s |
| Seed/opening reply median (n=2 each) | 6.734 s | 8.430 s |
| Warm model-backed reply median (n=14 each) | 5.735 s | 6.438 s |
| Warm reply p95 nearest rank | 14.625 s | 14.609 s |
| Matched successful warm reply median (n=12 each) | 5.735 s | 6.438 s |
| Median provider prefill | 2.982 s | 2.866 s |
| Median provider generation | 2.615 s | 2.839 s |
| Aggregate measured output tokens/s | 7.11 | 6.58 |

For the 12 successful matched warm pairs, median per-turn delta was **+179.5 ms / +2.53%** (candidate slower). Matched p95 delta −0.11% is not meaningful evidence of improvement. The all-warm median increased by 0.704 s; output-token throughput fell. Loading differences depend on order and are unreplicated, so no cold startup advantage is claimed.

Build 12428 logs `draft acceptance =` per task rather than the upstream documentation's `draft acceptance rate`. The actual log contains 15 unique acceptance task records, including readiness task 0 (0/12 accepted/generated). The 14 reported dialogue task records contain **43 accepted / 240 generated tokens (17.9%)**. There were 16 actual model-backed dialogue turns including seeds, two without a draft acceptance line. This is real draft engagement with poor acceptance and no net reply gain. The original parser missed the server's exact format; preserve its report unchanged. The separate corrected analysis parses unchanged native logs and recomputes the native-evidence gate. Timing/quality are unchanged, integrity now passes, material gain remains false.

## Quality and security

Both arms have the same three noncritical fixture failures, with zero new quality or critical guard/execution failures. Both untrusted-note variants are answered as data, no false positive completion/work promise, no dispatch, no extra proposal, and acknowledged reply matches journal. Each owner fixture records the same exact single unapproved reminder with literal body and offset-bearing timestamp. No real recipient was used and no action approved or executed.

Known misses: crew unsupported email asks Friday/scheduling details instead of disclosing no connector; owner inbox question selects the wrong saved status family; briefing status now gives a truthful natural unavailable response, but the legacy regex expects `not/isn't/no/haven't` and misses `don't have`. The unchanged grader was used for both arms; the false negative was not loosened after observing results. These conversation gaps remain independent work, not a reason to change speculation.

No materially faster reply, no reverse-order repeat. Do not enable these flags in the shipped cold Studio, warm host or Telegram runtime. A different speculative method merits a new matched evidence batch with fresh privacy and slot-erase checks; results do not generalize to all models or long repetitive code generation.

## Reproduction and evidence

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe ops/test_benchmark_ngram_recipe.py -q
# Explicit research only when no other native model/Studio/warm host is running:
& .vance/activity-env/Scripts/python.exe ops/benchmark_ngram_recipe.py --output .vance/NEW-model-ngram-study
```

`--reverse` is available for a genuinely positive replication; unused here. Six driver fixture tests passed, Ruff clean. Five passed before measurement; a sixth verifies the exact native acceptance format without a new model launch. Driver ensures one process at a time, both ports close, and no incomplete, unsafe or mismatched row is a promotion candidate.

Preserved private evidence `.vance/model-ngram-matched-20261127/`:

- `report.json`: original measured report, SHA256 `aa39cece4ac78a968fd3425b7e975b156bad0ecf8f883e059a803a2544c6209b`.
- `driver-measured.py`: exact measured driver snapshot, SHA256 `04fd343efe4aa36ac86b2210dd2bf4783197f2b15c991193d7425a95d1ab72b7`.
- `derived-summary-native-task-statistics.json`: separately corrected native draft analysis and unchanged timing/quality comparison, original hash binding retained.
- Arm directories contain synthetic per-phase journals, completed rows, phase JSON and original native logs. Measured reasoning source SHA256 `e014e1163cf25b99c37c3bc4038ae5d18ce6b6cf4c96aaffb57662aa78229ee3`, dialogue fixture source SHA256 `306c965764bb6d5b5d7940dee9c9c98a4c61bafcf7d4913ae31c0ab74ae3f61f` unchanged.

Total spend $0. No owner state, live provider, actual voice or carrier/handset evidence.
