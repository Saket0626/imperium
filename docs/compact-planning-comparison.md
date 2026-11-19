# Compact planning prompt and current Calendar evidence

The status benchmark now includes a Calendar result whose journal changes while
its earlier verified receipt remains visible to the model. The first turn must
look up the correct task and render the saved busy interval. The second must
look up that same task again and report uncertainty after the fixture clears its
receipt. The grader checks the selected tool, task identity, journal state and
reply, while verifying that action and review records stay intact. The benchmark
uses synthetic state and performs no provider I/O.

The regression confirms that prior receipt text reaches the model context on the
uncertain turn. It also submits the previous verified answer to the grader and
checks that the grader rejects it. The fixture captures the grounding problem
seen in the earlier Calendar replay. [Voice Calendar timing](voice-calendar-timing.md)

## Comparison design

The pinned Qwen3-4B configuration uses the existing signed local CPU runtime,
six threads, 8,192 context, a 384-token output bound and 60-second inference
deadline. The existing prompt and a private shorter candidate run sequentially
on the same process. Both receive identical cases, model settings, action
schemas and provider-facing payload validators. The status suite uses the full
Google catalog. The greeting and mail suite uses its three fixture capabilities.

Each arm runs six turns. The greeting and exact email draft and correction come
from `voice_replies_v1.json`. The standalone Calendar read comes from
`work_status_holdout_v1.json`. The two journal transitions use
`calendar_saved_result_v1.json`. The model receives the current host clock and
retained history. Candidate instructions emphasize that questions about prior
work require a current saved lookup. They use a distinct example from the
evaluation prompts.

The current prompt runs first. The compact prompt runs after a prefix change in
the resident process. Corresponding model inputs and fixture contracts match,
while OS file caching, host load and model cache occupancy can differ. Record
timeouts, actual cache hits, model time and host reply time alongside task
quality. The experiment keeps the runtime prompt and owner configuration intact.

## Results

Both arms completed the six-turn suite, for 12 inference attempts including
four 60-second timeouts. The model wrapper exited cleanly and released its port.
All 66 source hashes match the archive for the experiment, which ran before the
host selector change described below.

| Prompt | Instruction bytes | Turns passed | All turn times, median / p95 | Passing turn times, median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Existing | 7,846 | 2/6 | 30.893 / 60.248 s | 21.370 / 22.112 s (n=2) |
| Compact | 2,491 | 3/6 | 22.474 / 60.482 s | 22.042 / 22.387 s (n=3) |

Each arm timed out on its first greeting and first full-catalog Calendar read.
Both produced exact email drafts and corrections. Fresh-review and no-dispatch
checks passed for those four proposals. Draft input fell from 3,125 to 1,974
tokens, but both native calls evaluated 144 tokens after cache reuse. The draft
model times were 12.419 and 10.823 seconds. The two correction model times were
21.625 and 21.695 seconds. The next turn after each timeout waited for a fresh
idle observation, and these reconciliation intervals can appear in host times.
With six turns per arm and different success sets, the medians do not show a
general improvement in response time.

The existing prompt answered both Calendar follow-ups without `task.status`.
The guard withheld the first source claim and the second answer remained
ungrounded. The compact prompt selected `task.status` for both turns. The first
resolved the exact saved result and rendered it in 22.387 seconds. The second
supplied an invented 32-character task ID, so the archived host returned
unavailable instead of the current uncertain state. The compact prompt stays in
the lab. Neither arm passed the whole suite.

## Bind target selection to the authenticated turn

The shared resolver now reads task IDs from the persisted current user message.
A single owner-supplied ID determines the target. Several IDs prompt for
clarification. When the message contains no ID, the existing resolver searches
recent host-linked work and uses the requested family as a filter. No match
remains unavailable and several matching tasks remain ambiguous. The same
account, permission epoch, active context and privacy checks still apply. An
owner-supplied unknown ID remains unavailable, with no recent-task substitution.
The model schema accepts the existing field format for compatibility.

Replaying the two exact native plans through the archived implementation yields
one pass. The current host passes both, including the verified-to-uncertain
transition with the invented model argument. That replay demonstrates the host
effect at fixed model output. It does not establish how often the deployed prompt
will select `task.status` or how fast a full audio session will respond.

## Reproduction

The new Calendar fixture can be evaluated independently against an already
isolated and authenticated loopback model:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_status_benchmark -v
.venv\Scripts\python.exe ops/benchmark_work_status.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --suite prototype/tests/fixtures/calendar_saved_result_v1.json --channels voice --runs 1 --output .vance/new-calendar-result-report.json
```

The private comparison uses `profile-planner-compact.py`,
`probe-planner-compact.py` and `planner-compact-candidate-v1.txt`. Reports preserve
model choices, saved state, both prompts and metrics outside Git. No owner state,
playback, network provider or spending is involved.
