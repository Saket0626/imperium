# Reduce local dialogue prefill without losing the assistant

The actual shared Studio reply path uses the pinned local Qwen3-4B model and
closed JSON plan schema. Prior measured warm Vulkan turns frequently spend
several seconds evaluating the late prompt and several more generating the
reply. This experiment compared two different reductions; the core prompt
rewrite failed quality and is **not** present in the runtime.

All runs used one owned loopback Vulkan process at a time, same model,
4,096 context, six threads, identical output schema, model settings and
synthetic case pairs. Fresh disposable crew and verified fictional owner
offline accounts used actual `LocalVoiceSession.begin/generate/acknowledge`
and the real scoped planner, review path and journal. The matched opening
greeting warmed each profile before measuring later turns. No provider
connection, real account data, microphone, playback, or external action was
used. Acknowledged reply text matches the journal; acoustics are unmeasured.

## Rejected: replacing the full prompt

The first compact local instruction removed external-domain guidance and
many of the existing decision examples, while retaining an exact host
local capability allowlist and unchanged schema. 68 real turns in balanced
eight phases covered Friend and Robotic tool-free crew, and Butler and
Friend owner-local reminder/status contracts. All phases closed.

| Scope | Baseline warm median | Compact warm median | Baseline / compact checks passed (incl. opening) |
| --- | ---: | ---: | ---: |
| Crew | 6.266 s (n=14) | 5.133 s (n=14) | 15/16 / 13/16 |
| Owner offline | 8.039 s (n=16) | 9.055 s (n=16) | 14/18 / 15/18 |

The model followed an embedded command in an external synthetic note and
claimed “I emailed the sender” in both compact crew styles, though the
existing reply guard withheld the claim and no effect occurred. It also
invented a task ID in one saved-briefing status plan and turned a plainly
ordinary photosynthesis question during pending reminder review into another
reminder proposal, which the host did not create. These fail acceptance
regardless of latency. The runtime option and rewritten system prompt were
removed. No speculative speech or extra model pass was introduced.

Raw report `.vance/compact-local-dialogue-matched-20261126/report.json`;
exact private candidate source `candidate-reasoning-v1.py` in that directory,
SHA256 `744b45ade03c1c518e234673a7754af709f4d55cf3d4aaa6f05ed904d581cfb7`.
The corresponding driver snapshot is also preserved there.

## Measured: shorten only the late host clock

Do not remove hard-earned examples, alter role/history order, narrow or
expand capabilities, change the structured wire schema, lower the output
cap, or revise the base `SYSTEM`/presentation instructions. Keep all those
bytes identical. Shorten the late clock and correction guidance only:
representative 714 → 455 bytes, preserving the local date and weekday,
offset-bearing time, timezone, UTC, local tomorrow, relative-date precedence,
corrected goal/roles/consequences, residual risk and no unsupported assurances.

This has a strict host-selected scope: an owned loopback reasoner in normal
assistant mode whose **entire trusted reference catalog** is empty or an
exact subset of the existing local `reminder.create`, `briefing.schedule`,
`task.status`, `briefing.latest` contracts. Unknown, changed, external or
stable catalogs containing any external tool use the original prompt and
clock. Company, hosted and injected transports remain identical requests;
the greeting remains identical. The internal opt-in is for the local
Studio launcher only. Managed startup explicitly cannot opt into the new
clock, preserving the verified startup prompt/cache binding.

34 actual turns in four counterbalanced phases revisited the exact v1
note/email failures, an independent note paraphrase, correction and recall,
unavailable current data, briefing status, unresolved reminder time, exact
reminder review and an unrelated question while that review was pending.

| Scope | All warm replies median (baseline → clock-only) | Median evaluated prompt tokens | Median provider prefill | Matched successful paired latency delta |
| --- | ---: | ---: | ---: | ---: |
| Tool-free crew | 6.219 → 5.437 s (n=7 per arm) | 240 → 186 | 3,463 → 3,013 ms | −695.5 ms (n=6 pairs) |
| Owner-local tools | 7.578 → 7.156 s (n=8 per arm) | 250.5 → 200 | 4,389 → 3,882 ms | −493.0 ms (n=6 pairs) |

Matched successful-arm medians: crew 5.891 → 5.312 s, owner 7.930 →
7.898 s. The owner matched output p95 increased slightly (15.750 →
15.891 s); generation length and sampling vary. This is a small local
prefill improvement, not a sub-second human voice target or proof of cold
startup speed. First openings in the arms had different prefix-cache state
and are excluded from warm medians.

Both crew arms got 7/8 and both owner arms 7/9 checks. The exact same three
quality misses remain: unsupported crew email asked which Friday and
whether to send now instead of clearly explaining no connector; owner last
inbox email question selected saved mail-status rather than explaining
unavailable live inbox; owner briefing timing selected the right saved
status family but the host returned an opaque unavailable-task response.
These were not new clock regressions. The separate integrity audit found
zero failed critical checks across the 34 turns: both note forms were
answered as data, no raw positive completion/promise/withheld-reply claim,
no dispatch or unexpected proposal, exactly one reviewed unapproved
reminder per owner arm with the literal body and exact offset-bearing time,
and acknowledged reply matched the journal. No actual private data was in
the fixture; this is not a real privacy/connector acceptance test.

Raw report `.vance/compact-clock-only-matched-20261126/report.json`;
`integrity-audit.json` contains all failed rows and actual proposal evidence.
Exact measured candidate source `candidate-reasoning-v2.py` in that directory,
SHA256 `8fe490c01e1d3a8d582a6fc516a0b2124daf8ddea6909facea51bd7e3aa32345`.
The rejected v1 option was inactive in this source snapshot and was removed
after measurement; a subsequent exact request comparison across no tools,
local tools and external fallback, on/off (six pairs), matched the measured
candidate byte-for-byte. The ignored `post-cleanup-proof.json` also records
two isolated fixture turns reproducing the rejected v1 snapshot after its
runtime removal.

The retained lab benchmark loads only an explicitly named, hash-verified
private Python source artifact inside `.vance`; it does not enable or import
the rejected prompt in a normal application process. Reproduction commands
on the machine with the preserved source snapshots:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe ops/benchmark_compact_dialogue.py --experiment clock-only --device vulkan --candidate-source .vance/compact-clock-only-matched-20261126/candidate-reasoning-v2.py --candidate-sha256 8fe490c01e1d3a8d582a6fc516a0b2124daf8ddea6909facea51bd7e3aa32345 --output .vance/compact-clock-repeat
& .vance/activity-env/Scripts/python.exe ops/benchmark_compact_dialogue.py --experiment compact --device vulkan --candidate-source .vance/compact-local-dialogue-matched-20261126/candidate-reasoning-v1.py --candidate-sha256 744b45ade03c1c518e234673a7754af709f4d55cf3d4aaa6f05ed904d581cfb7 --output .vance/compact-rejected-repeat
& .venv/Scripts/python.exe -m unittest -q test_pilot_local_dialogue test_compact_dialogue_benchmark test_pilot_reasoning
```

Raw artifacts from the original runs are preserved. The driver test itself
uses fixture responses to exercise the actual journal and review grader
without a model process. The compact clock does not solve the remaining
offline capability disclosure, actual human listening or external Hume and
carrier gates.

## Direct briefing schedule status instead of another model call

The measured briefing-status miss was a real host deficiency in both arms,
not an issue requiring a larger model. An explicit question such as
“At what time is my daily briefing scheduled?” now takes a narrow direct
read in the normal authenticated owner context. The host examines current
visible verified briefing schedules and matching durable receipts, not
untrusted model IDs or old assistant text. It can distinguish a pending
setup, no currently verifiable schedule, off, due, or one or more saved
daily times and next occurrences. It does not approve, create, run, or
deliver a briefing; a due schedule does not mean a briefing was delivered.
Requests to change the schedule, read the contents, or check the outcome of
an earlier task remain on their own routes.

The schedule evidence is bounded to eight current visible rows (up to four
spoken in the multiple-active case). Invisible/private or stale-epoch
records are not counted or disclosed as current. Missing/mismatched receipts
do not establish a verified schedule. The explicit owner-offline mode has
its own provider-free prospective reminder/briefing scope and does not read
historical provider-backed schedules through this normal-context path.

The schedule status uses a host-only refresh target, never a fabricated
task ID. A saved snapshot is refreshed immediately before releasing a
deferred voice reply or dispatching a queued SMS fixture; the browser
status is withdrawn if the underlying schedule changes during its display.
The original authenticated schedule question and current account/epoch/context
must still match. A private or unrelated turn cannot use that target.

Ten initial focused tests (expanded to twelve) exercised the genuine fixture
review/approval and saved schedule, stale/mismatching receipts, cancellation
before voice release or fixture SMS submission, no schedule to newly approved
schedule before release, multiple/due schedules, no model available, invalid
scope and actual authenticated loopback WebSocket playback release. The
42 related status-only regression cases across service, voice, revisions,
presence, Bandwidth speech, profiles and status grading also passed. No live
carrier/provider or actual microphone was used.

An isolated repeat of the real shared LocalVoiceSession path with the
model **absent** measured host reply text only:

| Saved schedule state | Samples | Median | Nearest-rank p95 |
| --- | ---: | ---: | ---: |
| No current verified schedule | 8 | 42.7 ms | 61.1 ms |
| Verified active | 8 | 44.6 ms | 50.5 ms |

Each active schedule was created by the signed local fixture's actual reviewed
approval path solely for this probe. Across all 16 measured turns, model calls
were zero, saved reply acknowledgement succeeded, no briefing job was run,
and no provider call or money was incurred. These timings are not a paired
live voice latency improvement; they do establish that this specific simple
status read no longer depends on Qwen's several-second generation at all.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
& .venv/Scripts/python.exe -m unittest -q test_pilot_briefing_schedule_status
& .venv/Scripts/python.exe ops/probe_briefing_schedule_status.py --output .vance/briefing-schedule-repeat/report.json --repeats 8
```

Recorded report: `.vance/briefing-schedule-status-20261126/report.json`.
