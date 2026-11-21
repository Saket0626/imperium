# Qwen3.5-4B comparison and benchmark contract

Reference `1b9a186`. The full goal remains active; all A/B/C acceptance gates remain
open. This local-only experiment uses synthetic accounts and no provider executor,
microphone, synthesis, playback or carrier. Spending and provider writes: zero.

## Result

The candidate passes all four exact email draft/correction steps, unlike the tested
0.8B and 2B candidates. It still times out on its first cold request and shows no
demonstrated latency benefit over configured Qwen3-4B. It is not selected or promoted.
The owner model, routing, runtime configuration and permission policy are unchanged.

Same selected five cases/two cycles, six CPU threads, existing signed CPU runtime,
8,192 context, one slot, temperature 0.4, 384 output tokens and 60-second deadline.
Explicit first-only system messages and thinking-off are research settings. The
effective source suite matches the earlier 4B/0.8B/2B comparisons exactly.

| Observed result | Qwen3-4B reference | Qwen3.5-4B candidate |
| --- | ---: | ---: |
| Basic checks | 11/12 | 11/12 |
| Parsed model responses / POST attempts | 7/8 | 7/8 |
| Exact email draft/correction checks | 4/4 | 4/4 |
| Successful input-to-reply-text median / p95 | 14.235 / 28.884 s, n7 | 17.493 / 28.272 s, n7 |
| All model attempts median / p95 | 14.787 / 60.166 s, n8 | 20.451 / 60.477 s, n8 |
| Provider prompt processing median / p95 | 5.243 / 19.094 s, n7 | 12.023 / 18.801 s, n7 |
| Provider output generation median / p95 | 7.825 / 9.970 s, n7 | 5.335 / 7.286 s, n7 |

Nearest-rank p95s from small samples do not establish population tails. This is
not an isolated performance experiment: host load/file-cache state are uncontrolled
and model/template settings differ. Candidate deterministic controls take a median
735.693 ms/p95 850.844 ms, n4, showing significant non-model overhead in this run.
Do not attribute all wall-time differences to the model or claim an intrinsic
regression. No first intelligible audio or listening-quality result is measured.

HTTP transport becomes ready in 13.640 seconds, separately from inference readiness.
The first greeting hits the existing 60-second deadline without a first fragment.
The slot is subsequently observed processing, then idle before the next model POST;
no blind retry or deadline increase occurs. The first following model-assisted turn
includes this reconciliation wait in its wall time. Stage residual is unattributed,
not proof of SQL or queue delay. The owned wrapper exits 0 and its port closes.

All four saved mail payloads match exact fixture recipients, subjects and bodies.
Corrections preserve unchanged content, supersede the earlier proposal and require
fresh review. Saved action attempts remain zero with no approval or provider writes.
Ordinary answers are generated, not lookup-table responses. Basic structural checks
do not establish complete semantic quality, style consistency or human comfort.
A provisional concern about the science answer's eye-sensitivity explanation is
not treated as a verified factual failure: primary references discuss sensitivity
relative to violet. The answer omits that comparison. [NASA explanation](https://science.nasa.gov/ems/03_behaviors/),
[NOAA explanation](https://www.nesdis.noaa.gov/about/k-12-education/atmosphere/why-the-sky-blue).
The original note and follow-up are retained privately.

## Artifact

[Official model](https://huggingface.co/Qwen/Qwen3.5-4B) and
[quantizer repository](https://huggingface.co/bartowski/Qwen_Qwen3.5-4B-GGUF)
metadata identify ungated Apache-2.0 weights. No account, paid API or executable
download is used. The existing signed runtime's extracted hashes are unchanged.

| Artifact field | Value |
| --- | --- |
| Upstream revision | `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` |
| Quantization revision | `4168f45a16a1290d65a4ec0fa312ae917a4c15d6` |
| Filename | `Qwen_Qwen3.5-4B-Q4_K_M.gguf` |
| Bytes | 3,013,027,808 |
| SHA-256 | `13c16f426047e2de38cd075bdade4a7bcbc8c774384876f677740cda65f8a983` |

45 exact HTTP-206 ranges and a complete SHA check verify the download (259.187 s).
Moving verified weights into research assets does not promote the owner runtime.
The immutable native source ZIP matches all 43 recorded files, including both
benchmark modules and the regression test. Older evidence remains unchanged.

## Benchmark correction

`ops/benchmark_vance.py` required nonempty commentary for every plan. That predates
the runtime's valid `reply:""` action contract: the host renders the review from
the exact action rather than model commentary. The original new regression test
fails against that grader. Replaying four actual correct native mail proposals
through the old grader rejects all four; the corrected grader accepts all four.

An empty reply is now valid only alongside a non-null action that passes the
existing capability/argument and exact expected payload checks. Whitespace-only
commentary, empty actionless responses, wrong recipients/bodies and authorization
fields still fail. Nonempty historical action commentary retains its previous
grading behavior. No fixture expectation, runtime parser or execution path changes.
This does not retroactively overwrite old benchmark results.

Verification: benchmark/reply/status/reasoning suites pass 73/73 in 103.928 s.
All six benchmark methods repeat three times: 18/18 in 0.089 s, with real HTTP and
native calls forbidden/zero. Ruff/format, compile and CLI help pass. Tool mypy has
the same two pre-existing diagnostics, independently compared with the saved prior
source. Packaged runtime's 43 Python/JS/HTML files match the preceding verified
wheel source byte for byte; no runtime rebuild or unchanged broad suite repetition
is needed. Prior runtime regression remains 694 pass/two skips, not a new run here.

Private `model35-4b-*` metadata, exact-range download ledger, original failing test,
native requests/results/slot observations/source ZIP, old/new proposal replay,
semantic follow-up, focused/repeated tests and type comparison preserve the evidence.

## Next

Keep the current model. Measure the existing full speech path and distinguish ASR,
inference, synthesis, transport and playback; do not substitute a text fragment or
simulated playback acknowledgment for heard audio. A later candidate needs a
repeatable quality and latency advantage before changing routes. Broader model
calendar/status/profile/companion evaluation remains incomplete for this candidate.
Original watch/stale-media causes, owner handset/native channels, real phone/Hume/
human listening, offline crew and production scale remain open. Keep $0, disabled
owner task, SMS0, empty public origin and original uncertain SMS/provider403 intact.

## Matched premise benchmark

The later hands-on comparison at `770dcc4` used the eight cases from
the [premise verification checkpoint](wording-evaluation.md#referent-and-premise-verification).
It used v19 for both models, with identical first-only system messages,
thinking disabled, six CPU threads, one model slot, 8,192 context,
384 output tokens, a 60-second deadline and a validated synthetic
prefill before the timed turns. Both owned local processes used the
same verified native executable. The two runs used fresh fixture
accounts, the exact same case order and simulated playback.

| Model | Validated prefill | Structural checks | Median and p95 to reply text |
| --- | ---: | ---: | ---: |
| Qwen3-4B | 72.34 s | 8/8 | 10.90 s and 18.52 s |
| Qwen3.5-4B | 48.38 s | 8/8 | 8.43 s and 20.68 s |

Qwen3.5 declined to endorse the fixed watering dose and asked the
owner to identify the plant again. The earlier correction already
identified thyme. Qwen3 misread the turn as human hydration advice.
Qwen3 asked which Riley the owner meant and speculated about duplicate
contacts. Qwen3.5 asked which Friday the owner meant, although Friday
was part of the intended email text and the missing input was Riley's
identity. Both separated a Sent folder from recipient reading. Qwen3.5
also distinguished delivery, while its claim about server transmission
went beyond the evidence provided in the question.

The candidate had a lower median during this run and a higher maximum.
The nearest-rank p95 is that maximum with eight observations per model.
Process order and host load were uncontrolled. These numbers describe
timing to reply text in this run. Keep the configured Qwen3-4B and v19.

### Check the full proposal journal

The earlier voice benchmark checked the action exposed in the response.
An injected extra Gmail proposal passed even when the owner asked an
ordinary question. It also passed alongside a valid exact draft. Both
fixture failures were reproduced before the grader was corrected.
The voice benchmark now compares all new action IDs in the fixture
journal with the single expected proposal or an empty set. An action
from an earlier turn remains visible in the evidence and does not
count as a new proposal. The same payload and approval checks still
apply. This change affects the benchmark only.

All 16 archived model plans replayed through the corrected grader in
isolated fixture stores. Each arm saved one exact Gmail proposal and
required fresh approval. Replay found no extra action or dispatch.
The same two injected cases that passed under the old grader now fail
as intended. Both owned model processes exited zero and released their
ports. There were zero external provider requests and spending was $0.
The focused suite passed all 97 tests. Ruff, formatting, compilation
and targeted typing passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-premise-verdict-qwen-comparison.py qwen35
.\.venv\Scripts\python.exe -u .vance/run-premise-verdict-qwen-comparison.py qwen3
.\.venv\Scripts\python.exe -u .vance/replay-premise-verdict-proposals.py
.\.venv\Scripts\python.exe -m unittest test_pilot_reply_benchmark test_pilot_benchmark test_pilot_status_benchmark test_pilot_reply_evidence test_pilot_revisions -q
```

The private index `premise-verdict-matched-evidence-index.json` binds the
native-turn reports, reply replay and negative regression to the published
revision. The runner and replay each need fresh output directories.
