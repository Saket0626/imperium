# Calendar intent, exact review and cancellation

This is a component increment toward the full updated VANCE goal. Batch A and
the complete handset path remain unaccepted. Owner runtime promotion is not part
of this increment. The original uncertain SMS and subsequent HTTP 403 evidence
remain unchanged; no new provider writes or spending are authorized here.
Research baseline `d36b563` and its live Google connector evidence remain the
baseline; this increment does not repeat consent or diagnostic sends.

## Resolve an exact date answer while the model is offline

When a direct Calendar request crosses a date boundary in transit,
VANCE asks for an exact date. A timely answer such as `Use November
19, 2026` can now recover the original verified question and complete
its saved time window without using the model. A booking keeps its
title, timezone and approved scope. An availability check stays on
the primary calendar. If the original clock range is incomplete, the
reply asks for the exact date and both times together.

The new proposal saves the question source and its digest. The host
rechecks the original request, exact prompt, delivery evidence and
payload before proposal, approval and dispatch. Both reads and writes
require a fresh exact review for these date answers. The prior wheel
deferred a valid answer while the local model was unavailable. In the
updated signed RCS fixture the answer reached review with the model
offline and created one verified calendar event after approval. A
local voice turn also answered a delivered RCS question. In a separate
signed text fixture, removing the question receipt after approval
blocked dispatch of the Calendar read. An early answer created no
proposal or model call.

```powershell
$wheel = Get-Item .vance/wheels/bound-date-answer-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_rbm test_pilot_calendar_plan
```

The source suite passed 119 tests and the exact wheel passed 559
distinct tests. Five focused cases passed three repeats. All 158
packaged runtime files matched source. Targeted typing passed for the
planner, Store and shared voice. The existing engine `isinstance`
typing diagnostic remains. These are local fixtures. Owner runtime
stayed disabled and spending was $0. The original uncertain SMS and
Bandwidth outbound `403` remain preserved. Evidence is in
`.vance/date-answer-evidence-index.json`.

## Repeat a Calendar answer after delivery catches up

If delivery of a Calendar time or AM/PM question is confirmed when
VANCE processes an earlier timed text answer, it asks for the answer
again. The reply saves a link to the original question, its owner turn
and its digest. The next eligible answer still needs the original
delivery proof and falls within the same question window. An
intervening owner turn or changed context ends the retry. With
unconfirmed delivery, VANCE asks for the complete Calendar details.
An exact date conflict continues to use its existing flow.

The prior wheel asked the owner to restate the day and full time. The
updated signed fixture rejected two early `PM` answers, including a
distinct callback processed after a database reopen. A fresh `In the
morning` reply produced the 9–10 a.m. review. A matching RCS delivery
and fresh approval led to exactly one Calendar availability request.
A separate fixture used a fresh time range on the original saved day.
Switching topics left a subsequent short reply without a Calendar
review. The early answers never opened a review or called Calendar.

```powershell
$wheel = Get-Item .vance/wheels/clock-answer-retry-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_rbm test_pilot_calendar_plan
```

The source suite passed 116 tests and the exact wheel passed 524
distinct tests. Four focused cases passed three repeats and all 158
runtime files matched. The Calendar planner passed targeted typing.
The existing engine `isinstance` typing diagnostic remains. The
fixtures ran locally, with the owner task disabled and $0 spent.
The original uncertain SMS and Bandwidth outbound `403` were preserved.
The evidence index is `.vance/clock-retry-evidence-index.json`.

## Bind Calendar answers to a question already delivered

A short answer about an exact date, AM/PM or a time range needs the
matching saved Calendar question. For a timed text answering a text
question, the host checks the exact outbound delivery receipt against
the earlier of the answer's trusted send time and local intake. The
same receipt check still covers a caller answering a text question.
An already accepted prompt submission and a later receipt cannot make
an earlier answer usable. An eligible answer still opens an exact
review and follows the normal approval rules.

The prior package opened reviews from three early signed RCS answers.
One range preceded the saved question. An AM/PM reply and an exact
date arrived before delivery. Their matching receipts were saved
before the worker processed each reply. The updated package opened no
review from those answers. A fresh answer to a later delivered question
verified one Calendar read after approval. In a separate signed fixture,
a question delivered by Bandwidth SMS received a fresh RCS answer and
generated its review on RCS. Only the new approval triggered the exact
Friday 2–2:30 p.m. America/Chicago Calendar read. The date fixture with
prior delivery still created exactly one verified booking after approval.

```powershell
$wheel = Get-Item .vance/wheels/calendar-question-order/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_rbm test_pilot_calendar_plan
```

The source suite passed 115 tests. The exact wheel passed 523 distinct
tests, including all Bandwidth voice and imported RCS checks collected by
that module. All four focused cases passed three repeat runs. Lint,
typing, compilation, dependencies and the comparison of all 158 runtime
files passed. This is signed local fixture evidence. The owner task
stayed disabled and spending was $0. The original uncertain text and
the outbound Bandwidth `403` remain preserved. Package and test evidence
is indexed in the private `.vance/calendar-question-order-evidence-index.json`.

## Handle a complete Calendar check without inference

A standalone request to check the primary calendar on a full date can
go straight to the Calendar compiler when the time range is exact.
Text and voice use the saved owner turn, the existing clock rules and
the standard capability check. The compiler applies the stated zone or
the account's saved zone, then freezes the provider payload for the
normal permission and review flow. The caller can receive the review
while the local model is unavailable. Ambiguous clock periods, repeating
wall times and conflicting weekdays ask for the missing detail. Quotes,
compound requests and other forms continue through the ordinary planner.

The older Butler replay took 149.47 seconds to reach review for
“Check my calendar November 20, 2026 from 9 AM to 10 AM.” It logged one
60-second model deadline and a later 23.97-second model attempt.
The other 65.50 seconds sit outside the timed inference calls. The
fixture waits for the owned model slot before each timed call, so the
trace does not assign that interval exclusively to model time.
[Previous run](batch-a-evidence.md#reply-naturally-after-holding-an-unrelated-calendar-proposal)

Twelve signed fixture exchanges used three complete absolute-date
phrasings with the model unavailable. All produced the exact window.
Each made zero Calendar requests before approval, then one verified
fixture FreeBusy request. The fixture checked the exact timestamps,
offsets and primary calendar. It replayed the carrier and approval
callbacks and forbade network requests. The timings are local
callback-to-result measurements with simulated delivery and provider
responses.

| Interval | n | Median | p95 |
| --- | ---: | ---: | ---: |
| Authenticated text to delivered fixture review | 12 | 139 ms | 187 ms |
| Approval text to verified fixture result | 12 | 194 ms | 230 ms |

Percentiles use the nearest rank. Separate source fixtures tested the
same behavior on local voice, checked exact time zones, and held
weekday conflicts, missing clock periods and the repeated clock hour.
Quoted text reached ordinary model processing. The old wheel failed
the model-unavailable text and voice checks. Source passed 117 focused
tests and the exact package passed 334. All 158 packaged runtime paths
matched source.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/absolute-calendar
$wheel = Get-Item .vance/wheels/absolute-calendar/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe .vance/benchmark-absolute-calendar.py .vance/absolute-calendar-latency-repeat.json
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.calendar_plan as p; assert '.whl' in p.__file__; unittest.main(module=None)" -q test_pilot_calendar_plan test_pilot_reasoning test_pilot_local_voice test_pilot_reply_evidence test_pilot_bandwidth_integration test_pilot_messages test_pilot_rbm_runtime test_pilot_service test_pilot_draft_review
```

The owner task remained disabled and spend was $0. Inference latency
for model-dependent turns and live handset verification remain open.

### Read exact relative windows while inference starts

VANCE can prepare an exact primary-calendar review from a standalone request
such as “When am I free tomorrow from 8 AM to noon?” The host recognizes
clear read intent, a relative day and a full clock window. It uses the
authenticated intake time and the stated or saved timezone. The same review
and permission checks govern dispatch. A worker processing the request
after midnight keeps the date the owner meant when they asked.

If signed sending and intake timestamps resolve to different dates in the
applicable zone, VANCE asks for an exact date before preparing the review.
An answer to a missing AM or PM is usable after the earlier question was
presented. Previously delivered date and clock questions remain usable.
Quoted requests, compound instructions, and requests for other calendars
continue through ordinary reasoning.

With inference unavailable, the `a81487a` wheel left all twelve signed
SMS cases waiting and its four spoken cases returned the model-loading
reply. The new path prepared a review and verified one read in each case
after fresh signed approval. The fixture compared the exact request and
returned window, matched the result text and replayed the approval.
The spoken cases used the same paced 16 kHz synthetic audio on both wheels
and the real Vosk decoder. No Google or carrier traffic ran.

| Local fixture interval | n | Median | Nearest-rank p95 |
| --- | ---: | ---: | ---: |
| Signed text callback to delivered fixture review | 12 | 173 ms | 216 ms |
| End of synthetic speech clip to browser review text | 4 | 98 ms | 120 ms |
| Signed approval to verified result in the SMS cases | 12 | 228 ms | 255 ms |

A separate local Qwen rehearsal used the same first typed request as the
earlier `a81487a` voice experiment, which took 57.56 seconds in model
inference. With the direct path, review reached the browser in 47–58 ms in
two cases, and both reviews used zero model inference. The first and second
open-ended side questions still took 54.47 and 17.61 seconds in Qwen. This
isolated rehearsal used raw server readiness and left the first open-ended
turn with a cold catalog. These are local reply-text timings. Acoustic
playback and real handset delivery remain open.

```powershell
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/relative-availability-verified
$python = '.\.vance\activity-env\Scripts\python.exe'
& $python .vance/probe-relative-calendar.py baseline sms
& $python .vance/probe-relative-calendar.py baseline speech
& $python .vance/probe-relative-calendar.py final sms
& $python .vance/probe-relative-calendar.py final speech
& $python .vance/probe-relative-calendar-side-question.py final --qwen-vulkan
```

The experiment reports and package hashes are listed in
`.vance/relative-availability-evidence-index.json`. The final wheel passed
543 related tests and all 160 runtime files matched source. Owner state and
the original uncertain SMS were preserved. Spending was $0.

## Use natural morning or afternoon answers for a saved Calendar question

A saved AM/PM question now accepts “in the morning,” “in the
afternoon” and “in the evening.” These short phrases select only
the period of the immediately preceding Calendar request. The
saved operation, date, title, time zone and duration still decide
the review. An unrelated turn leaves the phrase in ordinary
conversation. A phone answer to a text question still requires the
exact delivery receipt before speech intake.

The signed replay pairs initials and natural phrases across Windows
David and Zira. It uses Vosk on the captured phone media and runs
Whisper offline over the same PCM. The phone host uses the Vosk
transcript for the candidate review, which still needs independent
approval. The Whisper run supplies recognition evidence only.

| Delivered answer | Correct Vosk period | Correct shadow Whisper period | Verified fixture bookings |
| --- | ---: | ---: | ---: |
| AM or PM initials | 4/4 | 3/4 | 4 |
| Natural morning, afternoon or evening phrasing | 5/5 | 5/5 | 5 |

Every positive case retained the exact booking title, day, one-hour
duration and Central time zone. The two afternoon controls without
a timely delivery receipt stopped before proposal and made zero
Calendar calls. The previous wheel failed the focused natural-answer
fixture. The isolated David “P M” again produced “Pf” in shadow
Whisper. These synthetic results cover two voices. Human speech and
carrier playback remain open.

The focused source suite passed 78 tests. The exact wheel passed
318 regressions and three additional signed RCS checks. All 158
packaged runtime files matched the source. Formatting, lint,
targeted typing, compilation and dependency checks passed.
Wheel SHA-256
`1688d3f348b840c4a07149ca660ed74a80a8fe3646dcaa32626bfd47ed3fc5c4`.
Spending was $0 and the owner runtime stayed disabled.

```powershell
$wheel = Get-Item .vance/wheels/natural-calendar-periods/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_delivered_calendar_clock.py --source wheel --model .vance/vosk-acoustic-window/6 --whisper .vance/whisper-tiny-en-d026532 --compare-dayparts --output .vance/NEW-calendar-periods.jsonl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade test_pilot_profiles
```

## Continue a delivered Calendar clarification on a phone call

A phone caller can answer a previously delivered text clarification
with AM or PM or with the requested time range. The journal joins
the adjacent owner request to the exact outbound question. It checks
the question's delivery receipt against the start of speech before
proposing any work. An absent delivery, one received during speech,
or an older unlinked question cannot supply that context. The same
provenance is checked again when preparing the review and dispatching
the approved action.

Bandwidth's streams document audio submission and buffer clearing
without a handset playback receipt. For a Calendar question the call
itself asks, the streaming host asks the caller for the full request
and time. It does not save carrier submission as a played assistant
turn. The browser's existing played-text acknowledgments still let
short answers use a question in that session.
[Bandwidth streaming protocol](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/startStream/)

An explicit “on” before the booking date now belongs to the date
clause. The title from “Schedule Rehearsal on 2026-12-04” remains
“Rehearsal” through exact review and verification.

Four signed loopback tests used Windows-generated 8 kHz phone
audio and real Vosk. The successes combined an authenticated
RCS question, spoken clock answer, exact RCS review and fresh
approval. They used the real Calendar connector against its
fixture provider. No model calls were required.

| Spoken answer | Text delivery | Verified outcome |
| --- | --- | --- |
| “P M” | Before speech | Created Rehearsal once for Friday 3–4 p.m. Central after approval. |
| “From two P M to two thirty P M” | Before speech | Checked the primary calendar once for Friday 2–2:30 p.m. Central after approval. |
| “P M” | Provider accepted the question without a delivery receipt | Asked for the full request and time. Zero proposals and provider calls. |
| “From two P M to two thirty P M” | Receipt arrived during speech | Asked for the full range. Zero proposals and provider calls. |

The previous package proposed work in both the missing-delivery
and late-delivery regression cases. Those proposals still required
approval. The updated flow stops before review. A separate streamed
phone test confirmed that submitting a whole spoken prompt creates
no played assistant message.

Shadow Whisper agreed on the full range and misheard the isolated
“P M” as “Pf.” Vosk's answer still went through exact review before
work. An acoustic check of longer natural period answers remains
open. The owner task stayed disabled, spend was $0, and actual
carrier and handset acceptance remain open.

The final build passed 77 focused source tests and 316 exact-wheel
tests. The 158 packaged runtime files matched source. Ruff, targeted
typing, compilation and dependency checks passed. Wheel SHA-256
`f50f93c6ed2b0da112bee5c270f2b89bae2266909da2c91ba71c424cd3939a02`.

```powershell
$wheel = Get-Item .vance/wheels/delivered-calendar-clock-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe ops/probe_phone_delivered_calendar_clock.py --source wheel --model .vance/vosk-acoustic-window/6 --whisper .vance/whisper-tiny-en-d026532 --output .vance/NEW-delivered-calendar-clock.jsonl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_revisions test_pilot_bandwidth_voice test_pilot_calendar_plan test_pilot_messages test_pilot_voice_interruption test_pilot_windows_phone_synth test_pilot_render_grade test_pilot_profiles
```

## Link a short AM or PM answer to its Calendar request

For a direct Calendar request with a day and a full unqualified time
range, VANCE records the question that asks for AM or PM. The same
flow handles a named booking with a start time and a stated duration.
It preserves the day and time zone of the original request, including
when the answer arrives after midnight. A complete answer prepares an
exact review. Approving that review and executing it remain separate.

The short answer needs the immediately preceding owner turn and the
stored text of the question that was delivered or played. The question
expires after 15 minutes. The reply must belong to the same active
context. Where the provider supplies a timestamp, it cannot predate
the recorded question. VANCE recomputes the Calendar
payload from the same sources at review and dispatch. A start time on
its own still needs a duration or end time.

Six focused cases passed from source. Local voice recovered a spoken
“P M” after midnight and a Store reopen. The signed RCS fixture reopened
the Store, deduplicated the “AM” reply and required a fresh delivered
review despite a standing grant. Each positive path verified one exact
fixture Calendar operation after approval. The rejection cases covered
partial playback, expiry, an intervening turn, a prior provider
timestamp and a changed booking source. The overnight fixture retained
the stated two-hour duration across midnight. These paths used zero
model calls and made no live Google or carrier requests.

Source and the exact wheel each passed 319 targeted regression tests.
The six new cases passed four more packaged runs and each exposed the
missing behavior on the previous wheel. All 155 packaged runtime paths
matched source. Lint, formatting, targeted typing, compilation and
dependency checks passed. The owner runtime stayed disabled and the
protected Bandwidth evidence matched. Spending was $0. The live handset
gate still requires Bandwidth to resolve the saved outbound HTTP 403.

```powershell
$suite = 'test_pilot_calendar_plan test_pilot_quick_replies test_pilot_revisions test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_rbm test_pilot_rbm_runtime test_pilot_local_voice' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-period-final
$wheel = Get-Item .vance/wheels/calendar-period-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.calendar_plan as c; assert '.whl' in c.__file__; unittest.main(module=None)" -q @suite
```

## Confirm AM or PM before preparing the Calendar window

The earlier compiler accepted model-selected clocks for “at three” and
“from 9 to 10.” It also accepted an AM proposal when the request clearly
said 3 PM to 4 PM. Each baseline case produced a proposal. A draft based
on an unqualified range could also have reached a standing read grant.

The shared compiler now compares one recognizable clock clause in the
authenticated request against a fresh `calendar.plan` proposal. An
unqualified clock gets a brief AM or PM clarification. A mismatch with an
explicit clock stops before review. A complete range can share one
explicit period when it moves forward within the same half-day. The check
also recognizes compact AM/PM, spoken morning or afternoon, noon,
midnight and clear 24-hour forms. Quoted event details stay outside the
clock comparison. Explicitly linked Calendar answers use the existing
scope and remain subject to exact review and dispatch authorization.

The fixtures verified the 9 to 10 AM availability window against the
fixture Calendar after approval. An unqualified range with a standing
read grant produced zero actions. The voice fixture selected the correct
afternoon start. The previous package failed three of the five initial
cases. These checks cover recognizable single-clause times. Requests
with several scheduling clauses still need the existing interpretation
and review flow. The later increment above records the saved question
for supported short answers.

Source and the exact wheel each passed 311 sequential tests. Six focused
cases passed four additional packaged runs. All 155 runtime paths matched
source. Lint, formatting, targeted typing, compilation and dependencies
passed. The owner runtime stayed disabled, protected carrier evidence
matched, and spending was $0.

```powershell
$suite = 'test_pilot_calendar_plan test_pilot_quick_replies test_pilot_revisions test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_rbm test_pilot_rbm_runtime test_pilot_local_voice' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-clock-grounding
$wheel = Get-Item .vance/wheels/calendar-clock-grounding/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.calendar_plan as c; assert '.whl' in c.__file__; unittest.main(module=None)" -q @suite
```

## Confirm the event before preparing a Calendar write

The benchmark at `df57db7` found that Qwen used a garden club update
to complete an earlier rehearsal request. The model proposed an event
with the time from one activity and a title from both. The proposal
stayed unapproved. [Matched benchmark](batch-a-evidence.md#keep-conversational-updates-separate-from-requested-work).

The shared text and voice compiler now checks the authenticated source
before accepting a new `calendar.plan` creation. It accepts a current
scheduling request or a follow-up that names the proposed event. If a
date-only reply answers a midnight conflict question, it must refer to
the preceding confirmed request and preserve its title, clock window,
timezone and other material details. A recognized date conflict and
its saved question establish that link. When the check fails, VANCE
leaves the calendar alone and creates no proposal. This check uses no
additional model request. Explicit review and dispatch authorization
still govern the resulting action.

The fixtures exercise an unrelated statement with an unqualified clock,
one with an explicit clock, quoted directions, two unlinked answers and
a named answer. The named answer reached review with the exact start,
end and title. One approved fixture effect followed. Local voice used
the same check. Signed RCS verified the original route's date-only
answer when its clocks disagreed. The correction fixture confirmed
that a newly requested review retains the existing date repair checks.

Two pinned Qwen3-4B replays restored six earlier fixture replies and
generated two fresh turns. Qwen proposed a Calendar creation for the
unrelated update again. The host withheld it before review on both
runs. The named answer produced the exact intended rehearsal. Approving
it produced one verified fixture write per replay. The final package
replay took 45.09 seconds for the unrelated update and 41.84 seconds
for the named answer, with one model call per turn. Both supervisors
exited and their ports closed. The original carrier evidence and saved
configuration hashes matched. Owner disabled, $0, live verification open.

Source and the exact wheel each passed 305 tests when run sequentially.
Four focused cases passed four packaged repetitions. All 155 runtime
paths matched source. Lint, formatting, targeted typing, compilation
and dependency checks passed. Concurrent verification exposed three
streaming timing failures. Each passed in an isolated rerun.

```powershell
$suite = 'test_pilot_calendar_plan test_pilot_quick_replies test_pilot_revisions test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_rbm test_pilot_rbm_runtime test_pilot_local_voice' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-mixed-intent-authority
$wheel = Get-Item .vance/wheels/calendar-mixed-intent-authority/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.calendar_plan as c; assert '.whl' in c.__file__; unittest.main(module=None)" -q @suite
.\.vance\activity-env\Scripts\python.exe -u .vance/calendar-mixed-intent-replay.py calendar-mixed-intent-repeat --prefill --managed-catalog --restraint
```

## Contract

SYSTEM v14 asks the existing local Qwen model to propose `calendar.plan` with a
symbolic day, resolved 24-hour start/end times and optional explicit IANA zone.
The shared text/voice host compiles that proposal into the existing provider
capability. The virtual planning capability cannot execute, including when a
stored task or standing grant names it directly. Available operations remain
limited to the connected registry. No weights, provider or ordinary conversation
reply tables were added.

The accepted authenticated owner turn supplies the clock anchor. Host arithmetic
handles local dates, Monday-based explicit calendar weeks, year/leap rollover
and daylight saving transitions. Nonexistent times and ambiguous repeated times
require clarification or an explicit valid offset. Overnight work needs a
separate end day. Read windows retain the provider's 31-day bound; events retain
its 366-day bound. Host argument checks reject nested recipient objects,
unknown fields, booleans masquerading as numbers and nonfinite values.

### Messages that arrive across midnight

Bandwidth records message creation time separately from the callback event
time. Google RCS supplies the send time in the authenticated user message.
VANCE preserves the provider time and its own intake time in the admitted
receipt. Both remain available after restart.
[Bandwidth callback fields](https://dev.bandwidth.com/docs/messaging/webhooks/#callback-parameters) ·
[Google RCS UserMessage](https://developers.google.com/business-communications/rcs-business-messaging/reference/rest/v1/UserMessage).

VANCE resolves each calendar day in the timezone of the proposed window using
both clocks. If a relative reference produces two different dates, it asks
for the exact date before starting a Calendar action. An explicit date or a
relative reference that resolves to the same day can go through the usual
review. Both ends of an overnight window are checked. A clock-only answer
cannot fill in the times for an unresolved date. Voice and channels without a
trusted provider timestamp use their recorded intake time.

The save, approval and dispatch boundaries recheck the same evidence. The
existing approval ordering still uses the recorded local receipt and delivery
times. An older ambiguous proposal stays frozen and cannot be approved. An
already queued ambiguous action stops before calling Calendar.

Authenticated Bandwidth WSGI and signed RCS fixtures reproduced a one-day
shift in the prior version. The updated RCS thread kept the original request
in context when the owner supplied just the date. It created one fixture
event after a delivered review and fresh approval. Three prior-wheel RCS
runs each wrote the shifted event to a fixture Calendar after approval.
Source and package each reopened three still-proposed and three
already-approved snapshots. Replayed callbacks kept the original timestamp
and frozen payload. All twelve attempts stopped before a Calendar call.
These runs use fixture messages, model plans and Calendar state.

The pinned local Qwen ran two signed RCS fixture threads. The cold first
request hit its 60-second deadline. A later explicit date still led to the
exact proposal, with zero Calendar calls. The warm thread asked for the date
in 21.9 seconds and used the short date reply to prepare the exact review
in 23.6 seconds. One of two complete threads passed. Both proposed the
correct date after it was supplied and neither was approved. Cold model
latency remains open. The loopback model process was stopped and its port
closed after the run.

The private replay expects the previously verified `pronunciation-verified`
wheel. Use a new output directory for each matched comparison.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-provider-day
$calendarReplay = '.vance/calendar-provider-day-replay'
.\.venv\Scripts\python.exe .vance/probe-calendar-provider-day.py baseline $calendarReplay
.\.venv\Scripts\python.exe .vance/probe-calendar-provider-day.py source $calendarReplay
.\.venv\Scripts\python.exe .vance/probe-calendar-provider-day.py wheel $calendarReplay
.\.venv\Scripts\python.exe .vance/probe-calendar-provider-day-qwen.py
```

### Date clarification while the local model starts

One direct Calendar availability request or event booking can receive the date
question before inference. The host checks the authenticated timestamps in the
stated IANA timezone or the recorded default. It asks only if the same
relative reference resolves to two different dates. The date question creates
no Calendar action and consumes no model allocation. The evaluated reported
speech, reminder and compound forms still go through normal reasoning, as do
windows whose dates agree.
The planner still checks all compiled windows after inference.

During one real managed startup, three authenticated RCS fixtures reached the
fixture outbox with the date question in 79.7–200.6 ms, with a median of
155.5 ms. All three ran before inference readiness, with zero model allocation
and zero Calendar calls. The previous wheel, tested during the same startup,
gave three loading acknowledgments and left all three conversations queued.
The timing covers local signature validation, SQLite and the fixture send
boundary. Carrier travel time needs a live test.

The same managed run proved full-catalog inference at 99.4 s. Qwen then
used the reply “Use November 19, 2026” with the original request in context.
The exact review reached the fixture outbox in 23.0 s. The worker applied a
fresh approval after simulated delivery, verified one exact Calendar write
and ignored the duplicate approval. The supervisor exited cleanly and both
local ports closed. Model timing is one follow-up sample.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe .vance/probe-calendar-cold-question.py source .vance/calendar-cold-replay
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-cold-question
.\.venv\Scripts\python.exe .vance/probe-calendar-cold-question-wheel.py
```

The first command launches an isolated supervisor and uses the saved
`calendar-provider-day` wheel for the comparison. The owner service remains
disabled and the harness uses fixture Google and RCS resources.

### Source and review

A deliberately narrow source cross-check recognizes a single unambiguous
relative reference. Quoted owner payloads and email addresses do not set that
reference. The model cannot hide an instruction by copying it into an event
field. Negation, competing absolute dates and unquoted labeled payloads disable
this cross-check. This is not a general natural-language parser or a guarantee
that the model understood every date, timezone or contact. Exact review and
semantic evaluation remain necessary. Absolute month-name interpretation,
ambiguous phrasing and additional languages are still open evaluation work.

The raw proposal, source digest/anchor, host reference, canonical outgoing
payload, its digest and the independent review digest are recorded separately.
The save transaction rechecks source provenance. Approval and each dispatch
permission boundary recheck the frozen record, source, owner/action link,
review digest and freshness. Erasure, source mutation, default-owner-zone change,
backward clock or a source aged 24 hours blocks the new contract. A saved date
never advances on midnight, restart or reconnect. This is freshness of the
request, not a future-only event policy. Deliberate past-event requests remain
possible. `uses_owner_timezone` describes omission of the model zone field;
it is not proof of explicit user timezone consent.

Existing frozen provider-shaped journals remain unchanged. Fresh model-inferred
absolute provider windows cannot bypass compilation. Literal owner-supplied
timestamps and already host-normalized correction paths retain their existing
validation. Corrections inherit omitted non-temporal fields from the original
exact payload; default attendees/notification settings cannot overwrite them.
Voice continues to require exact SMS approval. Existing standing text permissions
are still checked against the compiled provider payload.

## Cancellation boundary

An owner cancellation arriving after the durable `issuing` marker now records an
idempotent account/task-scoped cancellation fence. Later permission callbacks
deny further business writes and automatic retries. The reply does not claim an
in-flight request was undone. If provider acceptance preceded cancellation, the
outcome remains uncertain until independent read-only reconciliation. This
increment does not add an automatic cancellation reconciliation scheduler.

## Evidence and limitations

The public frozen suite is `prototype/tests/fixtures/calendar_plans_v1.json`:
11 cases/12 turns covering year rollover, Spanish today, Tokyo/cross-zone
requests, calendar weeks, exact event content/recipient, correction, unclear
AM/PM, a DST gap and an ordinary question. A separate two-case holdout preserves
negated and competing dates. All identities and addresses are synthetic.

V13 real-model baseline: 15/24 Friend turns and 4/4 selected Butler/Robotic turns.
The Friend failures included invalid day shapes, singular/plural calendar-ID
mismatch, wrong calculated dates and a correction whose initial proposal never
existed. There were 29 actual neural requests including two startup probes.
Median Friend model-to-reply-text was 24.006 seconds; p95 33.914 seconds, n=23.
These are text timings, not first intelligible audio or human comfort evidence.
Raw failures are preserved. No provider was attached to these proposal runs.

The V14 run freezes its source ZIP and hashes before launch. Later conservative
source-cross-check hardening is evaluated separately; recorded-plan replay is
host integration evidence, not additional neural calls. Concurrent local QA can
affect observed timings; no speed acceptance is claimed.

V14 on the same suite: 22/24 Friend turns and 3/4 selected Butler/Robotic turns.
Both Friend failures and the Robotic failure are the exact-content event case:
the model emits empty `event_id`/`etag` fields intended only for updates. The host
rejects the create rather than publishing an executable action. These failures
block acceptance of that model path. The next schema increment should separate
operation-specific fields instead of accepting unknown arguments or discarding
them silently. Friend model-to-reply-text median24.874 seconds/p95 35.405 seconds,
n=22; selected profiles median27.688/p95 38.146 seconds, n=4. There were 28 actual
neural requests including two startup probes; the first startup hit its deadline.
The owned wrapper exited0, the port closed and no forced stop was required.
Replaying those recorded plans through the hardened host preserves22/24 and3/4;
it makes zero new neural/provider calls. Replay timings do not measure inference.

The separate hardened-host holdout passes4/4 actual model turns (two cases, two
runs). These exercise a negated relative date and a competing absolute date;
the reviewed payload stays January3 rather than being shifted to tomorrow.
Median24.070 seconds/p95 25.314 seconds to reply text, n=4. Its six neural requests
include two startup probes, with the first hitting its deadline. The wrapper
exits0/port closes without forced stop. Across all three trials there are63
actual neural requests: six startup and57 evaluated. The28-turn recorded-plan
replay is counted separately and makes no new neural calls.

The concurrent QA run collects615 tests and has one voice-analysis stale-media
failure (778.145 seconds, two existing scheduler skips). Its capture diagnostics
remain preserved, and no production media limit was relaxed. With inference
stopped, the affected15-test suite passes in16.312 seconds. The complete idle
rerun and final acceptance checks are recorded below/in PROJECT_STATE. An idle
pass does not establish robustness under concurrent CPU load. No relevant
Kernel-Power42/107/506/507 event was returned by the bounded System-log query for
this trial window; there is no evidence here for attributing the failure to sleep.

Verification results and the implementation commit are recorded in the newest
PROJECT_STATE checkpoint. Private artifacts under ignored `.vance` contain raw
synthetic plans, graded state, source hashes and process shutdown evidence. They
must not be mistaken for handset delivery, a live carrier conversation, Hume
access or large-scale operation. No owner service/configuration promotion,
public ingress, live audio, new consent or provider writes are included.

## Reproduction

Use the existing environment and isolated synthetic resources:

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot*.py' -v
.venv\Scripts\python.exe -m unittest test_pilot_calendar_plan test_pilot_reply_benchmark
.venv\Scripts\python.exe -m mypy prototype/imperium/pilot/calendar_plan.py prototype/imperium/pilot/reasoning.py prototype/imperium/pilot/model_readiness.py
.venv\Scripts\python.exe ops/benchmark_voice_replies.py --help
```

For actual inference, the benchmark accepts `--suite`, an explicit loopback
endpoint, model alias, key environment name, repetitions, profiles and a new
output path. It has no external connector and records exact persisted proposals
without dispatching them. The approved existing signed CPU runtime and pinned
Qwen weights are reused; do not substitute the blocked owner runtime, expose a
port publicly or activate a paid service. Current native run commands, hashes,
test results, failures and next step belong in PROJECT_STATE.

## Final idle verification

The complete idle run collects615 tests:613 pass and two existing opt-in
scheduler tests skip in407.868 seconds. The concurrent-run failure remains a
load limitation. Changed-file Ruff/format, compilation, dependency and targeted
three-module typing checks pass. Whole typing keeps the same57 preexisting
diagnostics in six files. The built wheel contains43 byte-matching pilot source/
resource files. An actual isolated ZIP import exercises compilation, source/
review binding and expiry. No model/provider is attached to that smoke check.
