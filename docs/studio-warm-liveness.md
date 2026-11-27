# Warm model lease liveness: atomic status read recovery

## Observed failure and scope

A real offline Studio warm lease authenticated and completed recognition,
then an isolated crew probe completed one ordinary Qwen answer before the
launcher ended with `local-model-exited`. Its cleanup confirmed the lease
reset and all child ports/processes reaped; the independent warm host was
still active and ready. Those original reports are preserved at
`.vance/native-local-capability-dialogue-20261127-2/{report,launcher}.json`.
They did not record the poll observation, so a transient status read,
actual broker retirement, or other terminal condition cannot be
identified retrospectively. A successful slot reset is **not** evidence
that the previous lease was still held at the failed poll.

The old `WarmLease.poll()` returned exit on a single unavailable
`warm_status()` result. It did not distinguish an atomic status read
collision from malformed or stale data, an actual host lock loss or a
changed lease. The new regression test reproduced a real Windows same-file
sharing collision using the disposable synthetic native model fixture:
with the supervisor lock still held, an exclusive handle briefly denied
reads of the exact status descriptor. This produced the previously
ambiguous unavailable state; the prior poll rule would report exit.
The updated lease retained its existing binding only inside the previous
heartbeat proof, then recovered on the same fresh binding. The gateway
still accepted its original key, the fake native slot had not been erased,
and the ordinary explicit release later closed the gateway and erased the
slot exactly once while leaving the fixture host alive. This establishes
one causal false-exit mechanism, not the cause of the original real run.

## Bounded observer contract

- `warm_status` now distinguishes a transient missing or Windows
  read-sharing observation from invalid/unsafe/malformed data, other I/O
  errors, future/stale heartbeat, host/lease expiry, and a terminal host
  state. A positively held supervisor lock is required before classifying
  a descriptor read as transient. Host lock loss or inability to verify
  the lock is terminal; no cached lock ownership is accepted.
- Only an **already acquired**, exact fresh lease can retain its earlier
  proof. The original instance, recipe, lease ID, gateway port, host
  expiration and lease expiration are immutable. A fresh changed phase,
  binding, contradictory release or regressed heartbeat terminates the
  observer immediately and irreversibly. Initial join still requires a
  fresh real descriptor; a failed observation cannot create a lease.
- A transient missing read is tolerated only before the original five-
  second heartbeat proof expires on both wall and monotonic clocks, and
  before the original lease/host expiration on both clocks. A repeated
  descriptor or failed read never extends that deadline. Only a strictly
  newer fresh heartbeat proving the same exact original binding can
  advance the heartbeat proof; even that cannot advance the initial
  absolute lease lifetime. Wall-clock rollback cannot extend a repeated
  sample's monotonic deadline. This is not a longer TTL or retrying a
  previously ended session.
- This client-side projection grants no provider, model, gateway or
  external-action authority. It starts no new request, touches no broker
  lease state and changes neither the independent gateway revocation nor
  native slot drain/reset. If the broker actually retires the gateway,
  the revoked transport remains unavailable. The observer cannot
  resurrect a terminal lease even when later data looks fresh.
- `WarmLease.liveness_snapshot()` reports only fixed state/reason and
  counts of transient observations/recoveries. No key, PID, private path,
  account, port, or binding identifiers are added to that diagnostic.
  An actual launcher outcome can now capture the observation instead of
  only the generic `local-model-exited` label.

## Verification

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_studio_warm_model test_pilot_warm_liveness -v
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/studio_warm_model.py prototype/tests/test_pilot_warm_liveness.py
.\.venv\Scripts\mypy.exe prototype/imperium/pilot/studio_warm_model.py
```

**14 tests passed in 4.177 seconds:** six existing real Windows lock,
DPAPI, fake native HTTP, in-flight revoke, crash, independent join and
failed-reset tests plus eight new liveness tests. The latter cover the
actual exclusive status-file collision; exact recovery; immutable
heartbeat and absolute expiry; same-descriptor/clock-rollback handling;
missing/stale data unable to admit a lease; fresh changed phase/recipe/
instance/lease/port/expiration; contradictory release; positive vs lost
host lock; malformed/duplicate/oversized/non-file descriptor; and
terminal latch. Ruff and Mypy passed. All fixture processes ended; no
new native model, actual owner data, provider traffic or spending.

A loaded real warm host retest and its redacted terminal reason are
separate evidence. The original failure remains unresolved as to cause
until that observation exists.

## Actual native retest with diagnostics

The same pinned Vulkan native instance, explicit new isolated crew lease,
eight synthetic text turns, and actual authenticated Studio were exercised
after the fix. All eight turns completed; the launcher reported
`state=active`, `reason=fresh-binding`, **2 transient observations and 2
recoveries**. Normal release, slot reset and all owned lease/voice/speech
endpoint closures passed. This is direct evidence the observer recovered
two actual transient reads during native dialogue, although the specific
earlier terminal observation remains unrecorded. The draft quality gate was
still 7/8 (unsupported draft was withheld), separate from lease liveness.
See `.vance/native-local-capability-dialogue-v27-warm-20261127/launcher.json`
and `report.json`. No owner data, real provider work or spending.
