# Voice-to-text handoff

An authenticated owner can say “text me instead” in a normal voice turn. The
pilot queues a short note using the owner's bound RCS or iMessage thread when
configured, or the configured SMS pair. A native binding remains the only route
for that handoff. The note contains no transcript, contact name, task payload or
review code. The next authenticated text uses the existing conversation history
and permissions. Spoken local voice contributes only the acknowledged playback
prefix. A [separate text-display receipt](studio-text-display.md) can retain an
action-free Studio reply while speech is disabled; it is never proof of playback.

The handoff is an explicit host control. It requires an enabled, provisioned
account, the current authenticated turn and an allowed contact policy. A private
company turn stays in its scope. The Store creates one outbox task per voice event
with a deadline of up to two minutes. The worker rechecks contact policy, account state,
context and the active native grant before dispatch. The SMS provider keeps its
configured usage limit. Ending playback leaves an accepted handoff queued.
Other pending work keeps its own approval and execution state.

Voice confirms queuing. The outbox then records provider submission and matching
delivery separately. A missing route or denied contact gives a spoken fallback.
The standalone browser lab has no message adapter.

A delivered neutral handoff can carry one saved task into the owner's
first status question by text. [Work status evidence](current-work-status.md#carry-the-spoken-task-into-the-first-text-status-question)

## Keep the acknowledged words when Stop meets a busy journal

The local browser can report the words it played while another process
holds the journal writer lock. On Stop, VANCE immediately retires the
reply and keeps only the acknowledged prefix in a single in-memory slot.
It retries while idle or saves the prefix before the next admitted voice
turn, including “text me instead.” Recovery checks the original session,
account, context and current permissions. The stopped turn stays marked
interrupted. Pending external work keeps its own saved state.

If the process exits or the journal stays busy through session cleanup,
the unsaved prefix is discarded. A context change or revoked access also
prevents recovery. The recovered prefix supplies conversation history.
It cannot serve as a completed playback receipt for accepting an answer
to a sensitive follow-up question.

The `4dd9e7d` package omitted the prefix from the next signed RCS turn
when the browser acknowledgment and Stop both hit a held write lock.
Two Chrome trials with synthetic speech events reproduced that omission.
All three updated trials carried the exact prefix into the next text
turn, with one delivered handoff in each trial. The unheard tail stayed
out of history. A separate signed fixture checked that an independent
Gmail proposal stayed pending. Loopback checks covered a writer release
between Stop and next-turn admission, request cancellation, and a
private context change before recovery.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-played-prefix-recovery
$prior = (Get-Item .vance/wheels/crew-resume-barrier/*.whl).FullName
$wheel = (Get-Item .vance/wheels/voice-played-prefix-recovery/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k voice_handoff_recovers_played_prefix test_pilot_rbm
& $python -u .vance/probe-voice-prefix-text-handoff.py baseline .vance/NEW-voice-prefix-text-baseline.json 2
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-voice-prefix-text-handoff.py candidate .vance/NEW-voice-prefix-text-candidate.json 3
& $python -m unittest -q -k voice_handoff_recovers_played_prefix -k active_reply_stop -k request_cancel_reports_busy -k unlocked_retry -k busy_playback_ack -k played_prefix_saves_in_next_turn test_pilot_rbm test_pilot_voice_contention
& $python -m unittest -q test_pilot_local_voice test_pilot_company_controls test_pilot_voice_contention test_pilot_voice_worker_storage test_pilot_context_handoff test_pilot_voice_service
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_privacy
& $python -m unittest -q -k handoff -k priority_mute -k interruption -k recheck test_pilot_bandwidth_voice
```

These are browser protocol and signed transport fixture results. A live
carrier conversation, actual playback and the matching text on the owner's
handset still need verification. Owner runtime disabled, $0.

All 420 distinct packaged tests passed. Six focused cases passed three
repeat runs. Ruff, formatting, targeted mypy, compilation and dependency
checks passed. All 160 packaged runtime files matched source. The
protected owner database and configuration hashes matched.

## Keep the original Calendar answer deadline during a handoff

A Calendar clarification keeps the original request's 15-minute answer
window when the caller says “text me instead.” Its text may have less than
two minutes to send. The worker also checks the exact question and its
deadline immediately before dispatch. Older queued tasks with a longer
deadline get the same check.

If a carrier reports delivery after the question closes, VANCE keeps the
delivery receipt and asks for a fresh Calendar request on the call. Gather
and streaming voice both stay open. No edit or new approval follows from
that receipt.

At `f4055de`, the fixture sent an expired question. It also sent a legacy
question after the worker's reservation crossed the deadline. A late SMS
receipt ended a fixture Gather call, and a late RCS receipt closed the
streaming connection. The updated fixtures made no SMS submission for
either expired send. Both calls continued through a new question after
late delivery, with one text each and no Google Calendar requests. The
RCS case made zero SMS fallback submissions.

The exact wheel passed 650 targeted tests. All four deadline cases
passed three additional packaged runs. Ruff, targeted typing,
compilation and dependency checks passed. All 160 packaged runtime
files matched source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-handoff-window
$wheel = (Get-Item .vance/wheels/calendar-handoff-window/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k handoff -k exact_review -k streamed_calendar_result -k voice_reconciliation -k bound_rcs test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_calendar_plan test_pilot_local_voice test_pilot_voice_service test_pilot_voice test_pilot_context_handoff test_pilot_profiles test_pilot_profile_threads test_pilot_reply_evidence
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_privacy test_pilot_revisions test_pilot_sms_parts
```

The evidence is indexed in `.vance/calendar-handoff-window-evidence.json`.
These are authenticated local fixtures. The owner runtime stayed disabled
and spending was $0. Actual carrier and handset acceptance remain open.

## Carry a Calendar time question into the text thread

When a supported Calendar request is missing AM or PM or needs the
final start and end times, a phone caller can say “text me instead.”
The SMS, RCS or iMessage prompt asks only for the missing detail.
It leaves the title, date and original spoken text in the saved
context. The same handoff delivery and reply checks now cover time
questions and the existing guest question.

The Bandwidth streaming fixture booked January 1 after a short `PM`
reply came in after midnight and the journal reopened. The request's
original date and one-hour duration survived. The fixture approved one
write after the Calendar review was delivered. A signed Gather and RCS
fixture rejected a start-and-end answer sent before delivery, then
approved a fresh answer and verified the exact Friday availability
window. SMS could not answer an RCS question. Forgetting the old
context retired an unsent prompt.

A previously saved guest-question task uses its original metadata and
delivery receipt. Bandwidth's spoken prompt gives the text route and
the full-request fallback. The signed Twilio Gather baseline still
supports an in-call answer, and the local browser still uses its own
playback acknowledgment.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/calendar-guest-handoff-release/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k calendar_time_handoff test_pilot_bandwidth_voice.BandwidthVoiceTests

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-time-handoff-release
$wheel = (Get-Item .vance/wheels/calendar-time-handoff-release/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object {
    & $python -m unittest -q -k calendar_time_handoff -k calendar_guest_handoff -k phone_submitted_question -k continues_a_clock_question test_pilot_bandwidth_voice.BandwidthVoiceTests test_pilot_voice_service.VoiceServiceTests
    if ($LASTEXITCODE) { throw 'The focused handoff tests failed' }
}
& $python -m unittest -v test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -m unittest -q test_pilot_calendar_plan test_pilot_bandwidth_integration test_pilot_service test_pilot_voice_service test_pilot_context_handoff test_pilot_rbm.RbmTests test_pilot_profiles test_pilot_profile_threads test_pilot_privacy test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_rbm_runtime test_pilot_receipts
```

The four new cases reproduced gaps in the preceding package. The first
combined run caught the spoken prompt changing the Twilio baseline.
The release preserves that baseline. All 143 Bandwidth voice tests and
573 related tests passed, for 716 distinct tests. The 12 focused tests
passed three runs. The 159 packaged runtime files match source.
Lint, formatting, targeted typing, compilation and dependency checks
passed.

These runs used loopback voice and signed transport fixtures. Google
Calendar used its real connector with a fixture service. Physical
handset and carrier-call acceptance remain open. Bandwidth needs to
confirm outbound eligibility and the minimum grant for the existing
number. Owner runtime disabled, $0.

## Carry a Calendar guest question into the text thread

When a phone caller needs to clarify a meeting's guests, VANCE explains
how to request the text handoff or repeat the complete meeting request
on the call. The explicit handoff sends a short guest question without
the event fields, names, guessed addresses or approval code. The saved
draft stays bound to the authenticated call and current working context.
A browser session with acknowledged playback can still take a spoken
answer to its original question.

A short text answer uses the saved date, time and meeting fields only
when the matching handoff was delivered on that route before the answer.
A guest answer has a 15-minute window from the original request. The
handoff uses the existing two-minute dispatch window.
A reply sent before the receipt prompts for a fresh answer. Another
route, a different topic or retired context cannot complete that
draft. Repeating the same handoff while it is pending observes its
original task. A separate topic after delivery can start a neutral
handoff. The guest list still needs a fresh Calendar review and owner
approval before Google dispatch.

A signed Bandwidth streaming loopback kept unacknowledged call audio
out of heard history. The matching signed SMS fixture produced a
review with the model offline, held an early approval and verified
one booking with the two exact guests after the delivered review and
new approval. Signed Gather and RCS fixtures exercised an early answer,
a short no-guests retry, the native route, a route mismatch and Google
disconnect. The local-session fixture observed one handoff for a repeat
and kept the old draft out of a later topic's neutral text.

### Reproduce the Calendar handoff checks

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/voice-repeat-handoff/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k calendar_guest_handoff test_pilot_bandwidth_voice.BandwidthVoiceTests

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-guest-handoff-release
$wheel = (Get-Item .vance/wheels/calendar-guest-handoff-release/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object {
    & $python -m unittest -q -k calendar_guest_handoff -k priority_control test_pilot_bandwidth_voice.BandwidthVoiceTests
    if ($LASTEXITCODE) { throw 'The focused handoff tests failed' }
}
& $python -m unittest -v test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -m unittest -q test_pilot_calendar_plan test_pilot_bandwidth_integration test_pilot_service test_pilot_voice_service test_pilot_context_handoff test_pilot_rbm.RbmTests test_pilot_profiles test_pilot_profile_threads test_pilot_privacy test_pilot_google test_pilot_google_review
```

The prior package sent a neutral text, lost the guest question at the
channel switch, and offered a short spoken answer on the call.
An intermediate build reused a guest question
for a later topic. Its matching fixture caught this before the final
build. The broad voice regression also found a priority-mute clear
ordering failure. A synchronized loopback reproduced the failure after
packet admission and before the capture-policy read. See the paired
[mute fixture](drycrew-contact-loss.md#retire-queued-phone-audio-on-a-timed-priority-mute).
The release passed all 139 phone-voice tests and 450 related tests,
for 589 distinct tests. The ten focused cases passed three runs.
The 159 packaged runtime files match source. Lint, formatting,
targeted typing, compilation and dependency checks passed.

These runs use signed fixtures, loopback audio and the Calendar connector
against a fixture service. A physical call and handset delivery remain
open. Bandwidth still needs to confirm outbound SMS eligibility and the
minimum grant for the existing trial number using the saved refusal
correlation. Owner runtime disabled, $0.

## Reuse the original text when the caller repeats the request

A second “text me instead” during the same authenticated call or local
voice session watches the original text while it is queued, issued,
unconfirmed or delivered. The original route and task ID stay attached.
The caller can say it again after a definite failure or after an unissued
request expires. An independent authenticated session starts its own
handoff. Pending Gmail and Calendar work keep their original state.

The store finds the earlier request through the admitted call or local
session journal. A distinct repeat records a link to the original text
task. Existing event-keyed tasks can supply that original. Polling uses
the same delivery receipt for either event. When a submission is still
unconfirmed at its original deadline, the new voice turn reports that
state without queuing another text or extending the send window.

The previous package queued a second text on a local repeat. It also
prepared a new send on signed Gather, streaming and native-route-removal
repeats. The updated Gather and loopback streams each submitted one
fixture text and closed on its matching receipt. The native fixture kept
the original delivered RCS receipt after the route disappeared and made
zero SMS attempts. The local fixture reconciled a late receipt after a
Store reopen. The known-failure fixture accepted a new explicit retry.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/guest-followup/*.whl).FullName
$focus = '-k','repeated_voice_handoff','-k','voice_handoff_can_retry','test_pilot_service.PilotServiceTests','test_pilot_voice_service.VoiceServiceTests','test_pilot_rbm.RbmTests','test_pilot_bandwidth_voice.BandwidthVoiceTests'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-repeat-handoff
$wheel = (Get-Item .vance/wheels/voice-repeat-handoff/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_service test_pilot_context_handoff test_pilot_rbm.RbmTests
& $python -m unittest -q test_pilot_voice_service
& $python -m unittest -q -k handoff -k priority test_pilot_bandwidth_voice.BandwidthVoiceTests
```

All 161 targeted packaged tests passed. Four regressions failed on
the previous build, and all five focused cases passed three repeats
on the update. The 159 runtime files matched source. Formatting, lint,
compilation and dependency checks passed. Typing reproduced one
existing engine diagnostic.

Tests used signed fixtures and synthetic loopback audio. A physical call
and handset delivery remain unverified. Owner runtime disabled, $0.

## Keep a disconnected phone stream from changing saved work

The Bandwidth media host checks the bound WebSocket as well as carrier
authority. A known closed socket stops new media, playback and turn
admission. The shared voice session applies the same check when saving
a correction or committing a text handoff. A text the outbox already
accepted keeps its saved route and can deliver through the normal worker.
The caller's last admitted words can remain in history. Unplayed
assistant audio does not become heard history.

With the previous wheel, a synthetic Friday correction held at turn
admission cancelled an existing Thursday request after the handset
socket dropped. A separate case closed the socket with the speech
thread held and the handoff worker about to commit. It queued a text.
The updated wheel leaves the Thursday request waiting, saves no late
correction and creates no handoff for the second case. The tests use
abrupt TCP loss for the correction and a normal WebSocket close for
the handoff. Both observe the server-side closure before releasing the
held operation.

A third case closes the socket after the handoff has been saved but
before its acknowledgment is synthesized. The outbox submits the
original task to the verified fixture recipient exactly once. The
matching callback marks it delivered and the worker sends no duplicate.
No assistant reply from that call enters conversation history.

All 143 checks collected by the Bandwidth voice module and 226 related
checks passed on the exact wheel, for 333 unique test identifiers. The
three disconnect cases also passed in three repeat runs. Ruff, typing,
compilation, dependencies and the comparison of all 158 packaged
runtime files passed.

```powershell
$wheel = Get-Item .vance/wheels/phone-transport-close/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v -k stream_transport test_pilot_bandwidth_voice
```

The commands, artifact hash and loopback results are indexed in the
private `.vance/phone-close-evidence-index.json`. These checks use a
PIN-authenticated local media host, synthetic phone audio, and a fixture
text provider. A real carrier conversation and matching handset text
still need verification. The owner runtime stayed disabled and spending
was $0.

## Give a spoken update when the delivery wait ends

The streaming call gives the caller a status when the two-minute wait
ends. A queued or submitted handoff without a terminal result is
unconfirmed. An expired, unissued handoff can report a known failure.
The voice host has an additional eight seconds to read the saved
outcome and prepare the final notice. It checks that outcome again
before submitting audio. The bound text task keeps its existing route,
dispatch rules and receipt state.

Delivery observed within the wait can complete the handoff. Delivery
observed after the wait gives the caller a choice to keep talking or
switch to text. If the matching callback arrives during synthesis, the
newly confirmed delivery replaces the unplayed uncertainty notice.
New caller speech still takes precedence. A callback that arrives
after the uncertainty notice begins updates activity while the call
continues.

The prior wheel played no final notice in either shortened-wait test.
With the current wheel, a signed SMS fixture accepted one submission,
played an unconfirmed-delivery notice, and reconciled the same text
when the callback arrived during the caller's next turn. The signed
RCS fixture delivered the original message while the uncertainty
notice was being synthesized. The loopback received the confirmation
audio and completed another voice turn. Each submitted a single text
and saved no unplayed voice notice to conversation history. The test
clock shortened the voice wait to 1.8 seconds.

The first broad run found two older profile assertions that failed on
both packages. The updated thread tests verify that Wait asks what to
change in all three styles while the exact draft stays proposed. The
model-timeout test checks that the first retry gives a single queued
notice and later reports the terminal timeout after three attempts.
Both updated tests passed on the preceding and current wheels.

The exact wheel passed 400 checks with two skips. Both deadline cases
passed three additional packaged repetitions each. All 158 packaged
runtime paths matched source. The wheel hash, commands, local carrier
read and fixture results are in `.vance/handoff-receipt-timeout-evidence-index.json`.

The owner journal read verified one earlier outbound attempt with HTTP
403 and a correlation, and no provider message ID or callback. It also
confirmed the saved authenticated inbound challenge. The current owner
RCS route is unconfigured. These runs observed no real handset or
call audio. The owner runtime stayed disabled and spending was $0.

```powershell
$wheel = Get-Item .vance/wheels/handoff-receipt-timeout/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v -k handoff test_pilot_bandwidth_voice
```

## Phone transition

The Gather/Say adapters keep a speech window open while an eligible handoff
is queued or awaiting delivery. Speech can start the next turn immediately.
If the window ends in silence, the signed callback checks the exact text's
receipt. Only a matching delivered receipt on the current route ends the call
as a successful handoff. When the text fails or delivery cannot be confirmed,
VANCE gives a factual update and opens an ordinary speech window. Once that
window opens, a late text receipt still updates activity and leaves the call
available. The voice journal claims the successful transition once. Duplicate
terminal results receive a bare hangup.

Twilio reports silence via the empty speech result. Bandwidth can report its
documented timeout text in the transcription field. The adapter treats that
exact provider result as silence and sends no new user turn to the model.
The extra check uses a distinct, authenticated Gather link. The Twilio trial
path reserves a hop for ordinary speech before opening the extra window.
A delayed timeout for an older turn cannot close a newer turn.
[Twilio Gather](https://www.twilio.com/docs/voice/twiml/gather#actiononemptyresult)
· [Twilio trial limits](https://www.twilio.com/docs/usage/trials/try-out-voice)
· [Bandwidth Gather callback](https://dev.bandwidth.com/docs/voice/programmable-voice/webhooks/gather/).

The signed fixtures cover a queued text, an accepted submission, exact
delivery with concurrent results, a late delivery after a silence result,
new speech input before fixture delivery, and the trial hop boundary. The
timed-out and continued calls each send once. The signed owner SMS after a
successful handoff recalls the earlier call request. The prior package
`dbf461d` failed five of the six focused scenarios.

Source and the exact wheel each passed 271 tests. Six focused cases
passed four additional packaged runs. All 155 runtime paths matched
source. Lint, formatting, compilation and dependency checks passed.
Targeted typing retained the existing Gather form-reader diagnostic.

```powershell
$suite = 'test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_voice test_pilot_voice_intake_time test_pilot_bandwidth_integration test_pilot_context_handoff test_pilot_messages test_pilot_rbm_runtime test_pilot_service' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/gather-handoff-final
$wheel = Get-Item .vance/wheels/gather-handoff-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.voice as host; assert '.whl' in host.__file__; unittest.main(module=None)" -q @suite
```

The owner runtime stayed disabled at $0. The next phone check requires
eligible voice transport, scoped callback ingress and approved owner handset
use. The saved Bandwidth outbound SMS 403 remains open.

### Earlier Gather/Say checkpoint

The baseline at `3e15b46` was reproduced with a signed call. It returned another
Gather after acknowledging the text. That combined voice and SMS fixture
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

## Streaming phone transition

The Bandwidth media host watches the exact outbox task created by the current
authenticated “text me instead” turn. The caller can continue while delivery is
pending or if it fails. After a matching delivery callback, the host allows the
acknowledgment time to play, checks that the turn is still current, retires the
call journal and ends the WebSocket. The existing BXML resumes at `Hangup` when
the socket closes. Local audio pacing estimates available playback time. The
transport report continues to show that actual playback evidence is unavailable.
[Bandwidth StopStream documentation](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/stopStream/).

New speech keeps the call open while capture is active. An accepted new voice
turn or an interruption discards the old handoff watch. The text stays in its
own delivery state. The socket checks the SQLite row at most four times per
second for up to two minutes. A busy delivery read defers the check to a later
poll. The ordinary outbox worker still owns routing, dispatch and receipts.

The unmodified host at `2af0c74` reproduced the missing transition in a PIN-authenticated
loopback call. It stayed open after the fixture provider marked the exact text
delivered. The updated fixture observes one neutral text, a matching callback,
normal WebSocket closure, and a closed call journal. The next signed owner text
retains the original voice request while excluding the voice acknowledgment that
lacks playback evidence. A second case issues the delivery callback while the
caller is speaking and lets the new turn finish. A third case preserves the
call after a signed failure callback marks the text undelivered.

Source and the exact wheel each passed 260 tests. The three handoff tests each
passed four additional wheel runs. All 155 runtime paths matched source. Lint,
formatting, compilation and dependencies passed. Targeted typing reported the
same existing progress-generation diagnostic as the prior wheel.

These tests use real loopback WebSockets and fixture carrier and speech services.
The next live run requires resolving the saved Build outbound HTTP 403 at
Bandwidth and confirming eligibility and scoped TLS ingress for Voice. The
owner runtime stayed disabled at $0. See the [pilot gates](PILOT_ACCEPTANCE.md).

```powershell
$suite = 'test_pilot_bandwidth_voice test_pilot_bandwidth_integration test_pilot_voice_service test_pilot_context_handoff test_pilot_messages test_pilot_voice test_pilot_local_voice test_pilot_rbm_runtime test_pilot_profiles test_pilot_voice_interruption' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/stream-handoff
$wheel = Get-Item .vance/wheels/stream-handoff/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.bandwidth_speech_host as host; assert '.whl' in host.__file__; unittest.main(module=None)" -q @suite
```

## Tell the caller when the text did not go through

The prior package at `efdfde9` kept the line open and stayed silent after
both a signed failed-delivery callback and a submission with a lost response.
The idle streaming call now gives one short update in the active voice
wording profile. It distinguishes a known failure from an unconfirmed send.
The media host reads the exact saved state and checks it again before
playing the first audio packet. This update uses synthesis only.

If the caller starts speaking while the update is being prepared, the
update yields and the new turn continues. If matching delivery reconciles
before any update audio is submitted, the stale uncertainty is withdrawn
and the original handoff can finish. After the host starts submitting the
fallback message, it leaves the call open for the rest of that turn.

The loopback used different audio markers for ordinary replies and fallback
updates. Four cases cover a signed delivery failure, a lost response after
one provider-fixture submission, matching delivery during synthesis, and
new speech during synthesis. The caller could continue on voice after a
fallback. The update was absent from conversation history and produced no
additional text submission.

Source and the exact wheel each passed 193 tests. Four handoff cases each
passed four additional wheel runs. All 155 runtime paths matched source. Lint,
formatting, compilation and dependencies passed. Targeted typing showed the
same existing progress-generation diagnostic as the prior wheel.

```powershell
$suite = 'test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_context_handoff test_pilot_profile_threads test_pilot_profiles test_pilot_voice test_pilot_local_voice test_pilot_voice_interruption' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/handoff-notice
$wheel = Get-Item .vance/wheels/handoff-notice/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.bandwidth_speech_host as host; assert '.whl' in host.__file__; unittest.main(module=None)" -q @suite
```

The exact next live gate remains the saved Bandwidth outbound HTTP 403 plus
eligible Voice transport and scoped TLS ingress. All exercised calls used
fixture carrier evidence. The owner runtime stayed disabled and spending was $0.

## Review voice-proposed work on the bound native thread

The prior build at `a3ca76b` could use the configured native thread for
“text me instead” and still send a voice-proposed action review to SMS.
Voice proposals now use the same route selection as the handoff. A native
review saves the exact authenticated binding with the action. If that route
is unavailable the voice turn reports that the review could not be queued.
Accounts with a configured SMS route and no native binding use SMS review.

The exact review must have matching delivered evidence before an approval.
Native approval must arrive from the bound thread and grant. The action
executor checks that grant again before it touches the connector. Immediate
corrections require a fresh review. A queued reconciliation of an already
issued voice action retains the original binding for its follow-up and any
new exact calendar review.

The Bandwidth WebSocket fixture authenticated the caller, received a correction
from Thursday to Friday, and submitted the new review over signed fixture
RCS. It held the Calendar response to exercise progress speech, accepted the
exact approved Calendar create once, and checked the resulting event and the
delivered RCS receipt. Approval before delivery, using SMS for a native
approval, and revoking the grant after approval were tested independently.
The iMessage fixture delivered the exact Gmail review and verified one send.
All carrier and Google effects described here are fixtures.

Source and the exact wheel each passed 331 tests. Five focused cases passed
four additional wheel runs. All 155 runtime paths matched source. Lint,
formatting, compilation and dependency checks passed. Targeted typing
showed the same existing schema-validator diagnostic as the prior wheel.

```powershell
$suite = 'test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_voice test_pilot_local_voice test_pilot_context_handoff test_pilot_revisions test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_bandwidth_integration test_pilot_profiles' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-rcs-final
$wheel = Get-Item .vance/wheels/voice-rcs-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.voice_conversation as voice; assert '.whl' in voice.__file__; unittest.main(module=None)" -q @suite
```

An actual call still needs eligible voice transport and approved ingress.
Native delivery requires the authorized provider and device. The owner
runtime stayed disabled at $0. [Pilot acceptance](PILOT_ACCEPTANCE.md).

## Keep talking when the delivered native thread is unavailable

The streaming host now checks the current native grant before completing a
voice-to-text handoff. A matching delivered receipt stays in the activity
history even if the grant has been revoked. In that case VANCE tells the
caller that the text arrived and the thread is unavailable. The caller can
continue on the same call. VANCE makes no second send and does not fall
back to SMS. The Gather path uses the same distinction between delivery
and a currently usable thread.

The signed RCS fixture with an active grant rejects delivery evidence for
the wrong handset, closes on the exact receipt, and accepts the next signed
RCS turn. The next turn recalls the earlier voice request and excludes the
voice reply that had no playback acknowledgment. The separate fixture
revokes the grant before matching delivery. It retains the receipt and
completes a new turn on the same call. Before this change that case ended
the socket without the spoken update.

Source and the exact wheel each passed 224 tests. The two focused tests
passed four additional packaged runs. All 155 runtime paths matched source.
Lint, formatting, compilation and dependencies passed. Targeted typing
still reports the existing Gather form-reader diagnostic.

```powershell
$suite = 'test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_voice test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_context_handoff test_pilot_profiles' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/rcs-handoff
$wheel = Get-Item .vance/wheels/rcs-handoff/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.bandwidth_speech_host as host; assert '.whl' in host.__file__; unittest.main(module=None)" -q @suite
```

These are local carrier and speech fixtures. A physical call and a native
handset transcript still require eligible carrier access and approved ingress.

## Keep the original text thread when its route disappears

Each handoff gets one saved task on its original route. If VANCE handles
the same voice event again, it checks that task before looking up a
route for a new send. A delivered task can still have a matching
receipt when its original thread is unavailable. VANCE reports both
facts and continues on voice.

Streaming and Gather read the same saved handoff. If an undispatched
task loses its bound thread, the caller hears that the thread is
unavailable and can keep talking. The receipt check runs again before
playback or successful handoff. The observation does not change
the task, and the worker still checks the original native permission
at dispatch, including after the call ends.

In the previous packaged build, a queued RCS handoff lost its grant and
the streaming caller heard no update. The same voice turn could lose
its recorded delivery status or suggest continuing on an unavailable
thread. The updated signed loopback receives the unavailability update,
continues speaking, ends the call and then runs the worker. It produces
zero RCS or SMS submissions. The delivered fixture repeats the same
event after the grant is lost and again after the route is removed.
The original receipt stays visible and the text is sent only once to
the fixture route.

All 168 source checks passed and the exact wheel matched 158 source
paths. Both focused handoff cases passed three packaged repetitions
each. The broad packaged run passed 358 of 359 tests. One Calendar
correction case observed three playback-clear packets where the
fixture expected two. That case passed all three isolated repeats on
each of the previous and updated wheels. Targeted typing retained the
existing engine diagnostic. The wheel, commands and results are in
`.vance/voice-bound-handoff-evidence-index.json`.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_rbm.RbmTests.test_voice_continues_context_and_handoff_delivers_to_rcs test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_predispatch_route_loss_lets_the_caller_keep_talking
```

The owner runtime stayed disabled. The real RCS route remains
unconfigured, with live phone transport and handset evidence open.
Neither the transport tests nor the local readiness read cost money.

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
