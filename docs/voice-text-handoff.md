# Voice-to-text handoff

An authenticated owner can say “text me instead” in a normal voice turn. The
pilot queues a short note in the owner's bound iMessage thread or on the
configured SMS pair. If a native binding is present, it remains the only route
for that handoff. The note contains no transcript, contact name, task payload or
review code. The next authenticated text uses the existing conversation history
and permissions. Local voice contributes only the spoken reply prefix that
playback acknowledged.

The handoff is an explicit host control. It requires an enabled, provisioned
account, the current authenticated turn and an allowed contact policy. A private
company turn stays in its scope. The Store creates one outbox task per voice event
with a two-minute deadline. The worker rechecks contact policy, account state,
context and the active native grant before dispatch. The SMS provider keeps its
configured usage limit. Ending playback leaves an accepted handoff queued.
Other pending work keeps its own approval and execution state.

Voice confirms queuing. The outbox then records provider submission and matching
delivery separately. A missing route or denied contact gives a spoken fallback.
The standalone browser lab has no message adapter.

## Phone transition

The Gather/Say adapter reads the saved handoff for the exact authenticated turn.
If the note is queued and still eligible, submitted, or delivered, the carrier
response speaks once and hangs up without opening another speech Gather. The
voice journal claims that terminal transition before returning it. A duplicate
result or late Gather gets a bare hangup. When a handoff is unavailable,
expired, failed, or uncertain before the result, the caller can stay on the call
and hear the available status. Carrier call status and text delivery use their
own receipts.

The baseline at `3e15b46` was reproduced with a signed call. It returned another
Gather after acknowledging the text. The current combined voice and SMS fixture
authenticated with a PIN, carried on an ordinary conversation, raced two result
requests, and saw one spoken hangup and one silent hangup. A signed completed
call left one queued note. The worker submitted it to the exact fixture owner
route, a signed delivery callback marked it delivered, and the next signed text
used the previous voice request. Missing-route, expired, and SMS-policy change
cases kept the Gather open. A delayed result that lost its context after
another response closed the call also received a bare hangup. The package run
repeated both concurrency cases eight additional times. Separate wheel-based
fixtures checked the status wording after provider submission, signed delivery,
and an uncertain submission. The uncertain case kept the call open. A reopened
voice journal kept the call terminal, and a revoked native grant caused zero
attempts on either text transport.

The full pilot ran 781 tests with 779 passing and two existing scheduler skips.
The built wheel passed 106 checks, including 16 additional concurrency repeats.
Three changed runtime modules matched their source bytes. Ruff, formatting,
targeted typing, compilation, dependency and package checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice test_pilot_voice_service test_pilot_voice_intake_time test_pilot_service test_pilot_context_handoff test_pilot_messages -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-handoff-close
```

## Initial handoff verification

The signed Twilio voice fixture uses a six-digit owner PIN and replays a Gather.
It observes one queued SMS and zero model calls. An authenticated local voice turn
survives interruption and process-independent Store reopen, submits one neutral
SMS to the fixture owner pair and changes to delivered only on the signed
matching callback. A follow-up signed text sees the prior voice request and the
acknowledged reply prefix. An unrelated exact review remains proposed.

The native fixture records one distinct iMessage submission and matching
delivery, with zero SMS attempts after grant revocation. Policy and expiry tests
keep muted, expired and stale-context handoffs from issuing. The package check
also exercises the provider allowance and wrong-account checks locally without
constructing a provider client.

The full pilot ran 777 tests with 775 passing and two existing scheduler skips.
The 54 focused tests also passed from the built wheel. Ruff, formatting,
compilation, dependencies and package checks passed. The targeted mypy
diagnostic in the argument validator matches the baseline.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_service test_pilot_messages test_pilot_voice_service test_pilot_context_handoff -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-text-handoff
```

This is signed software transport and synthetic provider evidence. The live
owner service stayed disabled and spending was $0. A call completion receipt
cannot establish that the acknowledgment was heard. Next exercise the spoken
correction, tool wait, approved action and verified follow-up in one scenario,
then run it on an authorized physical call and handset when a compatible route
is available. The local pilot has zero configured Twilio accounts and zero
enabled voice accounts. A live Gather/Say run needs a compatible voice account
and approved voice webhook ingress. The saved Bandwidth outbound 403 still
gates SMS handset verification. Native handset verification needs a trusted
Mac transport and RCS remains open.
