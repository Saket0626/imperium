# Messages home across link loss

The habitat and dry-crew analogs persist messages home locally until an exact
review and approval. A baseline replay of `3f8e66c` showed a gap after approval.
When the worker had claimed the action and authenticated intake set the analog
link offline, the stale worker still wrote one message to the fixture mailbox.
The replay used an isolated SQLite store and the existing connector fixture.

## Recovery behavior

- The account's analog link change and its dispatch fence are committed in the
  same authenticated intake transaction. This works from owner SMS or a local
  voice session. The reply worker can stop or restart after the transaction.
- An approved or proposed home message that has yet to reach the issuing
  marker is retired. The original action ID and review history stay available
  for inspection. The exact draft remains local. Repeated `Company online`
  while already online preserves a valid current review.
- When the link returns online, the owner can request review of a retained draft.
  Reconnection queues no send or review. An explicit `HOME REVIEW` creates one
  fresh review for a retired draft. The new task has a new ID, retains the exact destination,
  subject and body, and needs fresh approval. A standing Gmail grant cannot
  approve it. The earlier ID remains retired and duplicate review requests
  resolve to the current task.
- Approval, worker selection and issuing check the current link for home
  reviews. Reconnection also fences legacy reviews that were left pending by
  the previous implementation. A review that expired before issuing can be
  reviewed again after reconnect with its original expiry still in activity.
- At the issuing boundary, link loss records a request to stop further writes.
  A provider may already have accepted the current attempt. The original
  operation stays attached to the draft for verification. Reconnect and review
  cannot replace it or replay the send. Work that times out at that boundary
  stays uncertain until there is receipt or reconciliation evidence.

The analog link scopes messages home. Human mission and dive communications
use their own equipment and authority. Priority mute and external task
controls continue to serve separate purposes.

## Demonstration

The regression uses the actual Store, approval and action paths with a fixture
mailbox. It claims an approved home action, commits `Company offline` in a
child process and exits the child with `os._exit(23)` before its reply worker
runs. The parent tries the stale lease and checks that nothing reaches the
mailbox. After a simulated three-day delay and a database reopen, reconnect
preserves the draft and creates no task. A fresh exact review and approval
then produce exactly one attempt and one message, with its recipient and
entire payload compared to the original draft.

A separate case records one fixture provider acceptance before the worker's
receipt exists, then commits offline from an authenticated local voice turn.
Lease expiry leaves the operation uncertain. Reconnect and repeat review
preserve the original operation ID and the one fixture send. A legacy-store
case verifies offline approval and claim are blocked and fresh review works
following expiry. These are process-loss and simulated-link observations.
Physical power loss, actual crew deployments, real carrier reconnection and
provider-side reconciliation remain separate acceptance gates.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -q test_pilot_presence
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.venv\Scripts\python.exe -m mypy prototype/imperium/pilot/presence.py prototype/imperium/pilot/store.py
```

The private evidence includes the failing pre-fix test, the baseline fixture
send and the post-fix test output. The full pilot suite ran 741 tests, with 739
passing and two existing opt-in scheduler skips. The three new scenarios also
passed against the packaged wheel. Both changed modules passed targeted mypy.
The owner service stays disabled. Real provider writes and spending were zero.
Next exercise the protected queue in a dry-crew session using noisy simulated
contact loss and priority mute, with
separate evidence for any production communications.
