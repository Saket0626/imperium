# Messages home across link loss

The habitat and dry-crew analogs persist messages home locally until an exact
review and approval. A baseline replay of `3f8e66c` showed a gap after approval.
When the worker had claimed the action and authenticated intake set the analog
link offline, the stale worker still wrote one message to the fixture mailbox.
The replay used an isolated SQLite store and the existing connector fixture.

## Natural questions about home drafts

A Company conversation can ask about a saved home draft in ordinary
language. The model selects `company.home_status` with empty arguments.
The host reads the authenticated turn and uses its exact draft ID or
the only draft in that account and Company context when the question
arrived. Several drafts prompt a clarification. The model receives no
candidate payloads and cannot designate a draft or dispatch work.

The reply uses the saved receipt. An open draft, uncertain provider
attempt and verified Sent result each have distinct wording. Exact
`HOME STATUS <draft-id>` remains available while the model is offline.
The outbox and supported voice playback refresh the selected draft
before release. In the socket-drop test, a new draft arrived after the
status question. Both queued replies still reported the original
verified Sent result. The independent mailbox counted one send.

Previously entered literal home-message payloads stay in the private
draft view and are represented by a short reference in model history.
The host also refuses a status selection for recognizable direct
requests to send, retry or change work. The normal action executor
rejects the read capability if it appears as a persisted action.

### Local Qwen results

The first isolated Qwen3-4B arm passed 9 of 10 routing and saved-state
checks. It misclassified a request to send as an outcome question.
The revised Company instructions and host guard passed 11 of 12 checks
with two held-out prompts. The first status query hit its 60-second
deadline. On the later held-out send request, the model again selected
the read. The host withheld the read and pointed to exact review.
Neither trial sent another message or produced an approval.

The first request took 49.95 seconds for v3 and 60.10 seconds for v4.
Subsequent v3 turns had a 10.10-second median and 25.61-second maximum
(9 turns). Subsequent v4 turns had a 13.14-second median and
44.00-second maximum (11 turns). Tests overlapped the native runs.
These are wall times for synthetic text and browser voice turns against
loopback model transport. The quote case selected no tool and
received a generic reply from the completion guard. Both isolated
model processes exited successfully and closed their ports. External
provider calls and spending were zero.

The concurrent full regression run hit Windows socket error 10053 while
testing the model gateway's content-type rejection. The three gateway
tests passed immediately on their own. The isolated full run passed
946 tests with two scheduler skips in 216.59 seconds. The wheel passed
244 tests and matched all 150 packaged paths. Lint, formatting,
compilation and dependency checks passed. The engine typing diagnostic
matched the baseline.

The cold timing follow-up is to run the same first Company question
with other checks stopped, then measure it after a synthetic Company
prompt warm-up.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/run-natural-home-model.py
.\.venv\Scripts\python.exe .vance/run-natural-home-model-v4.py
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/natural-home-v4
.\.venv\Scripts\python.exe .vance/check-natural-home-v4-wheel.py
```

## Live Gmail search and saved home status

On November 20 at 11:06 UTC, a read-only probe used the already
approved November 16 self-send. Metadata retrieved by its saved API ID
returned HTTP 200, the exact operation marker and a rewritten RFC
Message-ID. The original RFC lookup returned HTTP 200 with zero
results. The exact custom-header lookup returned HTTP 200 with one
result and no next page. The result matched the saved API ID. A bounded
recipient and time lookup returned two candidates, illustrating why the
operation identity matters.

The probe used one OAuth refresh against a disposable encrypted copy
and four Gmail GETs. It read metadata only from the known approved
message, fetched no bodies and sent nothing. The original token store
and approval manifest hashes remained identical. The live check proves
search discovery for this saved message. The socket-drop fixture below
exercises the complete recovery and payload verification.

Within the active Company context, `HOME STATUS <draft-id>` reads
saved status by draft ID. It opens no approval. A local draft remains
readable while offline. A recovered Gmail receipt gives the Sent result
and leaves recipient delivery unconfirmed. The activity view retains
structured evidence.

The socket-drop regression now asks for status before reconciliation
and holds that reply in the SMS outbox and browser playback queue.
The outbox replaces stale uncertainty and the browser prepares the
verified Sent result after recovery. Another account,
another Company context and the ordinary assistant cannot retrieve the
draft through this control. Status performs zero inference or provider
calls. The independent fixture mailbox still counts one send.
A signed phone callback fixture also reads an unreviewed draft through
the assistant journal and leaves it local.

The full run collected 944 tests with 942 passes and two scheduler
skips. A signed phone case added after that run began passed separately.
The wheel passed 191 tests including all three status scenarios, and
matched all 150 package paths. Lint, formatting, targeted production
typing, compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_service.VoiceServiceTests.test_signed_phone_reads_a_home_draft_from_the_current_company_context -v
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-status
.\.venv\Scripts\python.exe .vance/check-home-status-wheel.py
```

The read-only run preserved the original uncertain SMS journal.
Outbound owner SMS remains gated by Bandwidth HTTP 403. A participant
rehearsal and physical link-loss evidence still need completion.

## Connection drops before Gmail's response

A loopback mailbox accepted one approved home message, rewrote its
RFC Message-ID and closed the socket before returning the API ID.
The production connector recorded uncertainty. After a simulated
three-day offline period and store reopen, reconnect and repeat
review left that same operation attached to the draft.

Explicit reconciliation previously returned uncertainty because
the RFC lookup could no longer find the message. It now searches
for the reserved operation's custom header when the RFC search is
empty. The fixture recovered the original receipt with three GETs.
It compared the raw sender, recipient, subject and full body.
The task moved from uncertain to verified in the Sent mailbox.
The independent mailbox still contained one message and recipient
delivery stayed unknown.

The negative cases supplied duplicate results, a partial page,
the wrong marker, and a legacy message with no marker and a
rewritten RFC ID. All retained uncertainty. These checks used real
loopback HTTP with synthetic credentials and message data. The later
read-only live header check is recorded above.

The full pilot passed 941 tests with two scheduler skips. The wheel
passed 94 focused checks, and all 150 packaged paths matched source.
Lint, formatting, compilation and dependency checks passed. The
Gmail MIME typing diagnostics match the baseline. Spending was $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_google test_pilot_google_review test_pilot_presence test_pilot_privacy -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-link-socket-recovery
.\.venv\Scripts\python.exe .vance/check-home-link-socket-recovery-wheel.py
```

## Worker restart with a saved online link

The previous implementation could dispatch an approved home draft
after the worker stopped abruptly, even though no new process had
confirmed the saved online link. The reproduction acquired the worker
lock, approved the draft and exited with `os._exit(23)`. The replacement
entered the actual worker command with its fixture clock advanced by
30 seconds and sent once using the old approval.

The worker now checks the saved link before its first claim, under its
exclusive runtime lock. It marks the saved online link unknown and
retires unissued home approvals and their pending review notices in one
SQLite transaction. The exact local draft and its previous operation
remain inspectable. Already issuing home operations become uncertain
immediately. Their original ID and recovery arguments stay attached to
the draft for verification.

Restart also preserves an authenticated `HOME QUEUE` request waiting
to save its draft in the same private context. The worker saves that
literal payload locally. Other stale turns retain their prior generation.

In the updated fixture, the worker processed ordinary pending work
and made zero home sends after restart. After a simulated three-day
gap, reconnect produced neither a send nor a review. Fresh exact
review and approval produced one verified fixture send of the
original payload. A second fixture persisted acceptance before
exiting. The restarted worker retained the uncertain operation and
made zero additional attempts across reconnect and repeat review.

Run the continuous worker during a connected rehearsal. A fresh
`worker --once` invocation also applies the restart check before its
one claim. Then `Company online` confirms the analog link, and
`HOME REVIEW` and exact approval govern any later dispatch. The
rehearsal uses abrupt process exit and an on-disk fixture mailbox.
Physical outage and participant acceptance remain open.

The full suite passed 939 tests with two scheduler skips. The packaged
restart and related privacy/control checks passed 62 tests. All 150
wheel paths match source. Lint, formatting, targeted typing,
compilation and dependency checks passed. Spending was $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_presence test_pilot_company_controls test_pilot_voice_worker_storage -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-worker-restart-final
.\.venv\Scripts\python.exe .vance/check-home-worker-restart-final-wheel.py
```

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
