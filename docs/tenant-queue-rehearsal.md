# Local multi-owner durable intake rehearsal

This is a first modest shared-journal capacity and isolation test, not a
production scale claim. It uses real local SQLite, the production signed
Twilio adapter, exact synthetic per-owner routes, and the normal durable
serial pilot worker. The reasoner is scripted for precise outcome grading;
external SMS creation is a synthetic provider acceptance stub. No real
network provider, credentials, phone number owner, native inference or
delivery is involved.

For each fictional owner, register a distinct route, send multiple ordinary
signed inputs in sequence, and assert duplicate idempotency, changed-payload
refusal, wrong account route/sender/signature refusal. Input deliberately
reuses synthetic message IDs across different owners to prove tenant-qualified
deduplication. Four input threads operate the same journal. Reopen the journal
and instantiate a fresh pilot *before* draining it, then check each model
history against the exact owner and prior-turn markers, exclude future turns,
grade the response destination and body, and verify terminal journal state.

## Actual local results

| Measurement | Preflight | Matched bounded rehearsal |
|---|---:|---:|
| Synthetic owners | 3 | 20 |
| Turns per owner | 2 | 3 |
| Concurrent input threads | 2 | 4 |
| Accepted and correctly deduplicated (each) | 6 | 60 |
| Changed payload, wrong account route, wrong sender, invalid signature refused (each) | 6 | 60 |
| Scripted reasoning / synthetic provider submitted (each) | 6 | 60 |
| Actual delivered / action tasks / real provider calls | 0 | 0 |
| Accepted input latency median / p95 | 2.445 / 39.966ms | 3.266 / 47.729ms |
| Worker step median / p95 | 32.066 / 85.692ms (n=12) | 31.809 / 45.041ms (n=120) |
| Total drain wall time | 0.433s | 3.891s |

All exact journal, order, isolated history, routing and no pending/replayed
work assertions passed. The production single serial text worker drain is
measured with a scripted model; these timings exclude real reasoning,
network, carrier, playback, and long-running provider latency. A separate
small repeatable unit fixture protects the same properties. Both initial
outputs were preserved; the final repeat corrected the summary to use the
conventional midpoint median instead of the lower median. The final 20-owner
report is `.vance/tenant-queue-rehearsal-20261128-final/report.json`, SHA-256
`a1d5d2c7ee01ed91be626e0135a60063d1c1c3bafbcd441c83d59f37cac59cae`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest test_probe_tenant_queue
& .vance/activity-env/Scripts/python.exe ops/probe_tenant_queue.py --owners 20 --turns 3 --workers 4 --output .vance/tenant-queue-rehearsal-20261128-final
```

Production still needs proven ingress/routing and carrier delivery, database
partitioning or a managed equivalent, measured native/model-provider capacity,
concurrent work scheduling, privacy lifecycle, rate limits, worker fencing,
multi-host failure recovery and economics. The pilot is a single-machine
SQLite deployment. Forty or fewer synthetic accounts are the explicit driver
bound; it makes no extrapolation toward hundreds of thousands of users.

### Existing fixture upper-bound follow-up

The unchanged driver ran its existing maximum dimensions, 40 fictional
owners × 7 turns and eight intake threads. All 280 signed accepted events,
280 duplicates and 280 of each invalid route/sender/signature/conflicting
payload were graded correctly. Exact owner-specific ordered conversation
history and synthetic reply destinations remained correct after journal
reopen; 280 model fixture turns/submitted, zero delivered/real provider
requests/action tasks. Intake n280 median/p95/max 3.109/76.350/1678.704 ms,
1.755 s wall; serial worker n560 33.972/51.614/78.278 ms, 19.682 s drain.
The worst-case admission wait is material; these are finite local SQLite
fixture timings, not a carrier service-level or production capacity claim.
Actual report `.vance/tenant-queue-bound-rehearsal-20261128/report.json`,
SHA256 `c7c8b2c83c651d63f99b0a0f2fc1ab5dc26de12563c28c0985a06e232d802937`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_tenant_queue.py --owners 40 --turns 7 --workers 8 --output .vance/tenant-queue-bound-rehearsal-20261128
```
