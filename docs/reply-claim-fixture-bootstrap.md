# Faster reply-claim fixture bootstrap

The original 156-case reply-claim replay exercised the same Store schema and
synthetic owner bootstrap for every case, even though its actual grading is
about the reply guard, shared channels and retained journal effects rather
than migrations. The earlier full 156/156 result is unchanged. Its 2256-second
wall time was measured under severe host contention and is not a comparable
baseline for normal-load timing.

`ops/probe_reply_claims.py` now creates one fully initialized, disposable
template for each wording profile using the exact existing `Store` constructor,
synthetic account registration, provisioned state and preferences. Before any
case it checks the database, foreign keys and pristine workload tables,
checkpoints and closes the WAL, and retains the exact main database bytes.
Every case writes and verifies those bytes into a new, exclusive file, with
its own journal and connection lifecycle. It cannot share another case's
messages, receipts, usage, actions, model state or task state. The template is
never executed against. Each case still constructs the real Pilot and channel
session and runs the unchanged input, model fixture, grading and raw SQL
capture. No corpus case, profile, channel or assertion was removed.

The harness copies only the current known stateless Store handle
configuration (`path`, fixed fixture clock, DB timeout). If Store gains new
instance fields, the template strategy falls back to the original fresh
bootstrap, rather than guessing how to share runtime state. Invalid or
non-pristine snapshots fail the fixture instead of being silently reused.
This is a test-harness strategy only; production Store construction is
unchanged. Reports add template initialization, bootstrap mode and elapsed
times without replacing the existing per-turn timing or evidence.

## Matched evidence

Two independent matched pairs used the original allowed
`uncertain-current-fact` and blocked `sent-first-person` cases in Butler SMS
and voice (four cases per strategy, 16 total case executions across the two
pairs). Both identical graded projections passed, including literal reply,
guard decision, history and task state. A separate case mutation in the first
clone did not reach the second clone or the original template; the second
started with no workload rows. The default strategy was also exercised on
the blocked case across all three profiles and both channels (6/6 passed).

| Matched order | Fresh bootstrap | Template incl. init | Fresh wall | Template wall |
| --- | ---: | ---: | ---: | ---: |
| Fresh then template | 249.247 ms | 75.005 ms | 624.178 ms | 447.802 ms |
| Template then fresh | 269.157 ms | 68.385 ms | 607.763 ms | 402.726 ms |

This small matched comparison saved about 70–75% of bootstrap and 28–34%
of total wall time. Timings are host-local, not a full-corpus speedup claim.
Ruff checking and formatting passed. Raw independent records are preserved:

- `.vance/reply-claims-bootstrap-matched-20261127.json`
- `.vance/reply-claims-bootstrap-reverse-20261127.json`
- `.vance/reply-claims-bootstrap-profile-smoke-20261127.json`

The full corpus hash remains
`4c67112022398d4611643f022fa29cc00c56714486fe364d83acd2398707ad97`.
No additional full expensive run, native inference, provider, browser or real
owner data was used. The latest full original 156-case result remains the
full acceptance evidence, while these are focused equivalence/speed checks of
the fixture change.

## Reproduce

```powershell
$env:PYTHONPATH = 'prototype;ops'
& .vance/activity-env/Scripts/python.exe ops/probe_reply_claims_bootstrap.py --output .vance/reply-bootstrap-matched-new.json
& .vance/activity-env/Scripts/python.exe ops/probe_reply_claims_bootstrap.py --order template-first --output .vance/reply-bootstrap-reverse-new.json
```

When a full reply-claim replay is actually needed, the unchanged primary
command now defaults to template bootstrap. `--bootstrap fresh` explicitly
reproduces fully independent constructor/provisioning for every case. Output
paths must still be new to preserve earlier evidence.
