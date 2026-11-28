# Committed duplicate intake read-lane experiment — rejected

The existing signed 40-owner queue rehearsal showed material worst-case
SQLite intake wait. This matched experiment investigates the specific avoidable
write-lock cost of already committed duplicate and conflicting classic Twilio
receipts, without changing production.

The candidate is a test-only `Store` subclass. Only an exact plain
authenticated Twilio receipt with valid text and no other transport/source
binding can resolve a committed digest using a read-only account-qualified
SQLite snapshot. A new event, missing/ambiguous record, changed route or read
failure uses the unchanged atomic write transaction. Neither candidate nor
baseline changes signature/route validation, receipt identity, opt-out,
privacy, durable history, queue or provider communication. Four source tests
passed: exact committed no-write duplicate/conflict, two simultaneous first
arrivals with different bodies (one accepted, one refused), changed route/
source-binding refusal, actual signed small rehearsal.

## Actual matched experiment

Same unchanged existing rehearsal, 40 fictional owners ×7 turns, eight
parallel intake threads, one normal serial worker; isolated fresh journals,
same fixture model and synthetic submissions, baseline then candidate. Both
accepted/deduplicated 280 and refused 280 each conflicting payload, wrong
route/sender/signature. Exact isolated history/order/routing and 280 synthetic
submissions, zero delivered/action/provider HTTP, no spend.

| Metric | Baseline | Candidate |
| --- | ---: | ---: |
| Accepted intake median, n=280 | 3.204 ms | 5.639 ms |
| Accepted intake p95 | 57.372 ms | 75.652 ms |
| Accepted intake maximum | 1,532.391 ms | 968.571 ms |
| Total intake wall | 1.620 s | 1.345 s |
| Serial worker median, n=560 | 33.682 ms | 33.565 ms |
| Serial worker p95 | 41.953 ms | 42.954 ms |

Integrity passed but timing gate failed: the candidate has a ~76% slower
median and ~32% slower p95, despite a lower sampled maximum and total intake
wall. Extra read-snapshot overhead likely contributes, but one matched pair
does not isolate causality. The predeclared gate requires ≥10% p95 improvement,
no >10% median/max/total regression. **Do not promote or rerun unchanged.** The
actual existing production receive logic remains unchanged. Future work should
target measured transaction duration and partitionable ingress/queue
architecture, not add a speculative pre-read to every legitimate accepted
event. These local fixture timings do not establish production capacity.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest ops.test_twilio_duplicate_read -v
.\.venv\Scripts\python.exe ops/probe_twilio_duplicate_read.py --owners 40 --turns 7 --workers 8 --output .vance/twilio-duplicate-read-matched-20261128
```

Actual immutable report `.vance/twilio-duplicate-read-matched-20261128/report.json`.
Four source tests in0.807s, Ruff/format passed. No carrier, owner data,
live inference, deployment or transaction involving actual money.
