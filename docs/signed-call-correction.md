# Signed call, corrected Calendar approval and follow-up

An authenticated owner can correct a proposed date while an older approved
action is still queued. The correction retires the old action and sends a
new exact review. Approval acknowledgments identify the proposal in the
outbox. Dispatch checks that the approval still belongs to usable work.
The check also recognizes earlier acknowledgment formats when their saved
parent is an authenticated approval command. Acknowledgments confirm
recording the decision. Completion comes from verified provider evidence.

When a Calendar write has an active worker lease at the issuing stage, a
spoken status can say that work is in progress. Until Calendar verification,
the wording makes no completion claim. A lost lease, cancellation request,
or revision hold keeps the result uncertain. Live status is a snapshot of
the saved task. The signed phone callback now refreshes that snapshot before
creating the carrier response.

## Status refreshed at phone result

The signed result callback reads the exact task selected by the host at
turn preparation. It keeps that task identity through later corrections.
The callback uses the current task state, receipt, lease and preferences
from the shared journal, then rechecks the call and context before returning
speech.

The baseline at `f5348a2` reproduced three stale responses. It carried progress
past verification, carried progress past lease expiry, and repeated a
removed receipt. The signed fixtures now read the verified Friday event
even when verification finishes after preparation. The same
callback reports uncertainty when the lease or receipt has since been
lost. A missing prepared record yields an unavailable status. Revoking
Google after the refresh and before the final call check suppresses speech
in the generated response. Connector requests and model calls stay
flat during those result callbacks.

An additional packaged probe added a replacement to the task's lineage
after preparation. The delayed response reported that the original task
had been cancelled before dispatch.

The full pilot ran 784 tests with 782 passing and two existing scheduler
skips. The built wheel passed 137 checks, including 15 extra signed callback
repetitions. The three changed runtime modules matched their source bytes.
Ruff, formatting, targeted typing, compilation, dependencies and build passed.

| Local signed result | Refresh off, median / p95 | Refresh on, median / p95 |
| --- | ---: | ---: |
| Fast reply | 10.808 / 12.577 ms | 12.504 / 14.243 ms |
| Work status | 10.056 / 10.855 ms | 13.946 / 15.747 ms |

Each timing cell contains 32 callbacks with alternating refresh settings
on the same warm fixture. This measures local WSGI processing.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice test_pilot_voice_service test_pilot_reply_evidence test_pilot_context_handoff test_pilot_privacy test_pilot_status_benchmark -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-status-refresh
```

This check establishes the contents of the generated TwiML at result time.
Physical carrier buffering and the audio heard by the caller need live
measurement. The activity view still records the prepared status evidence
and the task's current receipt.

## Evidence

The combined fixture uses the shipping signed phone and SMS endpoints,
an owner PIN, the real Google connector, and synthetic carrier, model and
Google state.

1. A Thursday, December 3 event receives an exact review by SMS. Signed
   approval queues it before any Google HTTP request.
2. The spoken Friday correction cancels Thursday and clears its approval.
   Both current and previously formatted Thursday acknowledgment jobs
   fail before provider dispatch. Friday keeps 2:00–2:30 PM America/Chicago,
   gets a new exact review, and needs its own signed approval.
3. The Calendar fixture accepts Friday's only create and pauses the
   verification GET. Status says work is in progress. An ordinary voice
   question receives a reply while Calendar waits. The connector emits no
   verified follow-up in this interval.
4. Releasing verification produces one matching event on the fixture
   primary calendar. The HTTP POST matches the reviewed clock window,
   calendar, empty attendee list, and no-update setting. The follow-up
   SMS reports Friday at 2:00 PM CST. A matching signed delivery callback
   records delivery. Replayed approvals leave one Calendar event.

A separate signed voice test advances the clock beyond a worker lease
before the scheduler has cleared the running row. The reply reports
uncertainty and the status path makes no provider call. On the `815cdbe`
baseline the retired approval was submitted and the active lease was
rendered as an uncertain attempt. The new fixture reproduced both failures.

The full pilot ran 783 tests with 781 passing and two existing scheduler
skips. The focused 191 tests passed. The wheel ran 197 tests, including six
extra repeats of the combined scenario. All four runtime modules matched
the source bytes. Ruff, format, targeted typing, compilation, dependencies,
and build passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_service test_pilot_service test_pilot_revisions test_pilot_calendar_plan test_pilot_google test_pilot_context_handoff test_pilot_reply_evidence test_pilot_messages -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/signed-call-correction
```

This fixture supplies finalized transcripts across signed Gather turns.
The [local audio replay](phone-correction-playback.md) separately tested a
spoken interruption in narrowband synthetic audio. A physical call still
needs a compatible voice account and authorized voice webhook ingress.
Repeat the entire sequence with a genuine mid-sentence correction and
actual handset evidence once transport is available. The owner service
stayed disabled, real provider writes were zero, and spending was $0.
