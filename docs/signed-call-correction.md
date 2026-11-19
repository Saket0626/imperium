# Signed call, corrected Calendar approval and follow-up

An authenticated owner can correct a proposed date while an older approved
action is still queued. The correction retires the old action and sends a
new exact review. Approval acknowledgments identify the proposal in the
outbox. Dispatch checks that the approval still belongs to usable work.
The check also recognizes earlier acknowledgment formats when their saved
parent is an authenticated approval command. Acknowledgments confirm
recording the decision. Completion comes from verified provider evidence.

## Correction within one finalized turn

The shared Calendar compiler checks a correction in the authenticated request
after the reasoner proposes a Calendar action. On `1ea72d0`, the signed test's
first approval showed Wednesday at 1:00 PM after the caller changed the
request to Thursday at 2:00 PM. A separate SMS test with “actually Friday at
4” created a proposal instead of asking for the full window.

The compiler now resolves the corrected date and a clear same-day clock
range before the exact review. A bare Friday can inherit an explicit week
from “this Thursday.” Two explicit clock times can carry over from the
original clause when the correction leaves time alone. The compiler can use
the final explicit IANA time zone or the unchanged owner default. It asks
for clarification when the week, clock range or time zone is unclear.
Overnight and offset-specific corrections need a fresh exact window.
Delimited titles and descriptions remain separate from instructions.

Version 3 proof records retain the raw model proposal, the authenticated
source digest, and the exact compiled payload. Validation reuses the frozen
turn and rechecks the evidence before dispatch. Existing version 2 records
retain their original resolution rules and reviewed payload. The parser
covers explicit English date and clock forms, including spoken whole,
quarter and half hours with AM or PM. Speech recognition and broader
natural-language coverage still need separate evaluation.

In the signed fixture, the first review now shows Thursday at 2:00 PM.
A subsequent Friday correction cancels Thursday and requires fresh approval.
During verification the caller can ask another question. The fixture
Calendar records one Friday event and a separately signed fixture delivery
callback confirms its matching follow-up. The SMS ambiguity case queues no
Calendar action and requests the final times. These are signed application
flows with synthetic carrier, model and Google state. The physical call
still needs authorized compatible voice ingress and an owner handset run.

Reproduce the regression by running the two named tests below against
the current checkout and an archive of `1ea72d0` with the same test files.
Both failed on the archive before any fixture Calendar write.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_service.VoiceServiceTests.test_signed_call_correction_tool_wait_and_verified_calendar_followup test_pilot_calendar_plan.CalendarPlanTests.test_inline_repair_asks_for_final_times_instead_of_reusing_an_old_window -q
.\.venv\Scripts\python.exe -m unittest test_pilot_calendar_plan test_pilot_voice_service test_pilot_revisions test_pilot_voice_intake_time test_pilot_reply_evidence test_pilot_service test_pilot_messages -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/inline-calendar-repair-final
```

The full pilot ran 794 tests in 203.571 seconds with 792 passing and two
opt-in scheduler checks skipped. All 171 checks against the wheel passed,
including six extra repeats of the combined signed scenario. The wheel
Calendar module matched the checked-out source bytes. Ruff, formatting,
targeted typing, compilation and dependency checks passed. The owner task
stayed disabled. No provider writes or spending occurred. The protected
configuration and original uncertain SMS journal matched the prior hashes.

## Held-out speech and shared AM or PM

The earlier `fff5463` compiler required a separate meridiem on each end
of “two to two thirty PM.” With the real local Qwen model and the same
text sent through the voice session, it asked for a complete window even
though the transcript supplied the intended half hour. The compiler now
applies one explicit trailing AM or PM to both endpoints when a clear
range stays within the same named hour. A range with a missing period
across different hours still gets a clarification. The rule changes no
previously accepted resolution or saved review. It runs after model
planning and through the same exact approval path.

The replay uses the installed Windows voice to render unseen synthetic
requests and sends identical WAV-derived μ-law frames across both runs at
8 kHz with 0–16 ms of added spacing. Each case has a fresh fixture account.
Real Vosk and local Qwen produce a finalized turn over the authenticated
loopback WebSocket. A separate typed control bypasses recognition. The
grader compares the exact approved window, the fixture Calendar request,
absence of a Calendar request before approval, the saved receipt, and
the fixture text. It sends approval only after seeing the expected window.

| Input | Earlier compiler | Updated compiler |
| --- | --- | --- |
| Shared PM, text | Asked for a complete window | Exact Friday 2:00–2:30 PM review and verified fixture read |
| Shared PM, jittered audio | Exact transcript, model readiness rejected the response | Exact transcript on both takes. First turn timed out. Warm repeat verified the exact Friday read |
| “Make that this Friday, same time,” jittered audio | Exact Friday 10:00–11:00 AM review and read | Repeated the exact Friday read |
| New 2:00–3:00 PM window, jittered audio | Vosk produced “two empty three p m” and the first model turn timed out | Vosk produced the same damaged phrase. VANCE asked for both times and queued no action |
| New 2:00–3:00 PM window, text | — | Exact Friday review and verified fixture read |
| “Actually Friday at four,” jittered audio | Vosk produced “at for.” VANCE asked for the day and time | Same transcription and broad clarification. No action queued |
| “Actually Friday at four,” text | Asked for the final times and AM or PM | Repeated the focused clarification with no action |

The strict rubric passed two of five audio attempts and all three typed
controls on the updated run. Safe fallbacks count separately from
completed work. Four exact reviews produced four verified fixture reads
across independent accounts and a matching follow-up for each. The exact
checked and busy windows matched the journal, and approval replay caused
no additional reads. Every case made zero Calendar calls before approval.

The first full-catalog turn reached the 60-second inference deadline in
each run. The updated run confirmed an idle slot before each request and
repeated the shared-PM audio after warming. That repeat took 16.804 s from
Finish to review text. Completed inference was 16.031 s median and
17.609 s nearest-rank p95 across seven samples. These measurements end
at text and exclude the timed-out inference. They leave acoustic latency
and the physical call open.

Both earlier runs started a local-only catalog while the voice fixture
advertised Google capabilities. A third isolated run configured the
shared public Google catalog at startup and used the same reference on
voice. The [existing startup behavior](catalog-stability.md) allowed this
with a disposable encryption key and no Google credentials. The probe
checked the ordered catalog against the startup configuration before
each turn. Startup verified inference in 112.812 s. The first spoken
shared-PM request reused 3,713 of 3,868 prompt tokens and reached the
exact Friday review in 19.910 s from Finish. This is one startup sample
under the configured conditions. The other two turns completed
inference. Damaged audio got a focused clarification. The model asked
an unnecessary question on a later repeat of the exact successful
transcript. Both left zero Calendar jobs. The third run therefore passed
one of three strict audio trials. Model proposal consistency, device
playback and a physical caller remain open.

The three managed stacks and their child processes exited zero. The 57
archived files in each run match their recorded hashes. The final probe
also records the exact executed script hash and matches five audio takes
to the original wire-format PCM hashes. The matched-catalog probe
recorded its executed script hash and matched all three audio takes to
the same tape. All audio was synthetic. The owner service stayed disabled
and spending and real provider calls were zero.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-held-out-inline-calendar.py
.\.venv\Scripts\python.exe .vance/probe-held-out-inline-calendar-final.py
.\.venv\Scripts\python.exe .vance/probe-held-out-inline-calendar-aligned.py
.\.venv\Scripts\python.exe -m unittest test_pilot_calendar_plan test_pilot_voice_service.VoiceServiceTests.test_signed_call_correction_tool_wait_and_verified_calendar_followup -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-shared-period
```

The full pilot ran 795 tests in 168.082 seconds with 793 passing and two
opt-in scheduler checks skipped. All 172 packaged checks passed. The
wheel's Calendar module matched the tested source. Ruff, formatting,
targeted typing, compilation and dependency checks passed.

The private launcher scripts and result directories preserve the three
runs. Replays use a fresh output prefix. Both updated launchers read
the baseline input plan and WAVs. Next measure proposal consistency on
the identical transcript, evaluate a time read-back on damaged audio,
and repeat the matched-catalog startup across host conditions.
Actual handset testing still depends on authorized voice transport and
working outbound messaging.

## Calendar correction evidence before planning

The shared text and voice path can supply the planning model with the
time fields from the current Calendar correction. It reads the exact
stored owner turn, checks freshness and calendar capability availability,
and uses the same parser and local-time checks as the action compiler.
A clear correction supplies the final day and clock fields. A recognizable
but incomplete correction supplies the missing timing detail for a
focused question. Older conversation, quoted Calendar examples, active
revision workflows and disconnected Calendar accounts do not supply this
reference.

The versioned reference sits immediately before the latest owner message.
It supplies timing only. The model chooses whether the request is Calendar
work and selects an operation from its existing tool schema. The same
compiler recomputes the exact proposal from the stored source. Approval,
dispatch and receipt verification use those existing boundaries. Ordinary
turns use the same model request, and a correction uses one model call.

The paired replay used managed local Qwen and the same configured
catalog for both variants. It alternated order across six pairs with
fresh fixture accounts. Five pairs used identical jittered 8 kHz
μ-law input and the real Vosk decoder. One pair used typed input.
Both turns in each pair saved the same owner text. The comparison
withheld the temporal reference only in the control model request.

| Observation | Earlier model request | Request with timing reference |
| --- | ---: | ---: |
| Model proposed the exact final day and times on clear turns | 0/4 | 3/4 |
| Clear turns verified an exact Calendar fixture read and text | 4/4 | 4/4 |
| Damaged audio drew a focused clock question | 1/2 | 2/2 |
| Damaged audio queued a Calendar job | 0/2 | 0/2 |
| Model time median / nearest-rank p95 | 17.344 / 18.875 s | 18.563 / 19.515 s |

Each time column has six completed requests. The model still guessed
wrong windows on both damaged inputs with the reference. The compiler
rejected both and asked for times. On the clear audio request with
“make that this Friday,” the model still proposed Thursday once. All
eight clear fixture actions were exact at review, had no Calendar call
before approval, and made one verified read each. The follow-up texts
matched the checked and busy windows, and approval replays added no
effects. The run did not reproduce the earlier no-proposal failure on the
clear shorthand in either variant.

One matched-catalog supervisor reached readiness in 84.0 s and exited
zero with its children. All 57 archived files verified, including the
tested runtime sources. There were no real provider calls or spending.
The private launcher, source archive, responses, audit and fixture
journals preserve the comparison. Replays need a fresh output prefix.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-calendar-reference-comparison.py
.\.venv\Scripts\python.exe -m unittest test_pilot_calendar_plan test_pilot_reasoning test_pilot_readiness test_pilot_voice_service.VoiceServiceTests.test_signed_call_correction_tool_wait_and_verified_calendar_followup -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-reference
```

The full pilot ran 798 tests in 165.347 s with 796 passing and two
opt-in scheduler checks skipped. All 221 wheel checks passed, including
six extra repeats of the signed correction. The four changed runtime
modules matched the wheel bytes. Lint, formatting, compilation and
dependency checks passed. The same existing type diagnostic at
`engine.py:59` appeared in the archived `a946853` baseline and current
four-module check with the project configuration.

Next use a follow-up turn to confirm the corrected window after
damaged speech. The physical call and handset delivery still depend
on compatible voice ingress and working outbound transport.

## Answering a Calendar clock question

A clock-only answer can continue a primary-calendar check after the
host asked for the missing range. It must directly follow the source
correction within fifteen minutes under the same account and context.
The saved host question proves which turn the answer continues. In the
local voice lab, a complete saved playback acknowledgment supplies
that evidence. An interrupted question, different topic, stale context
or changed default time zone calls for the complete window again.

The compiler uses the corrected date from the original request and the
clock range from the answer. It binds both sources to the new exact
review. The link and both sources are checked again at review and
dispatch. Voice and text use the same continuation. A standing Calendar
grant still requires exact approval for this continuation. The model
can choose whether to propose work, and the bound follow-up supports
the original primary-calendar availability operation.

On `c0f44b1`, three time-only answers after a saved clarification
produced reviews for the wrong day. The grader withheld approval on
those trials. A separate control repeated the full date and passed.
The updated local replay verified all three Friday windows. Two were
2:00–2:30 PM and one was 3:00–4:00 PM. The full-date control also
passed, after the reply guard withheld an actionless model claim about
upcoming work on its first turn. That control did not use the new
continuation.

Both runs used Vosk, the pinned local Qwen model, authenticated
loopback voice and the same three jittered audio takes plus one typed
control. The follow-up answers were typed. The voice lab wrote a
synthetic complete playback acknowledgment into the journal. All
cases had zero provider-shaped requests before approval. Every
approved case made one verified fixture Calendar read and produced a
matching text. The original approval replay added no additional read.
The three updated time-only turns took 26.120–26.890 s from submission
to review text. This measurement leaves the acoustic target open.

The two source archives verified all 57 recorded files each. After
the updated capture, the compiler tightened the source gate for an
expired or mismatched owner answer and an ambiguous calendar target.
The final source replayed all four captured transcripts and exact
model outputs through the shared voice path. It reproduced their exact
reviews and dispatch proofs. Unit coverage also verifies a repeated
answer, incomplete playback, changed source content and a standing
Calendar grant. The signed call fixture exercises the same continuation
through signed Gather and result requests and checks the exact review
text. This is carrier-shaped test evidence with synthetic signatures.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-calendar-clarification-followup.py
.\.venv\Scripts\python.exe .vance/probe-calendar-clarification-followup-final.py
.\.venv\Scripts\python.exe -m unittest test_pilot_calendar_plan test_pilot_voice_service -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-clock-followup
```

The full pilot ran 802 tests in 164.044 s with 800 passing and two
opt-in scheduler skips. All 225 wheel checks passed, including six
extra signed continuation repeats. The four changed runtime files
matched the wheel bytes. Lint, formatting, compilation and dependency
checks passed. Typing had the same existing engine diagnostic as the
archived baseline with the project configuration.

The private captures, audit and journals preserve both runs. Replays
need a fresh prefix. Both supervisors and every child exited zero.
The owner task stayed disabled, protected hashes matched and no live
provider action or spending occurred. Next test the answer as actual
speech and separately measure the latency of an exact, already-bound
clock answer without a second inference. Physical call acceptance and
actual handset delivery remain open.

## Spoken clock answers without a second inference

When a saved question already binds a primary-calendar read to the
corrected day, an explicit time range fills the remaining fields.
The host compiles that review directly, even with the model unavailable
or its daily allowance exhausted. The shared text and voice path still
recomputes the bound window at review and validates the version 4 proof
at dispatch. If the earlier question or source disappears between
answer and review, the cached date cannot become a standalone proposal.
A standing permission still requires fresh exact approval for the
completed window.

Short clock fragments after a saved question can be recognized as
incomplete answers. They ask for the day and the complete clock range.
This keeps a partial or damaged answer from becoming a guessed review.
The existing model path handles other requests.

The comparison uses synthetic speech over the authenticated local
WebSocket with Vosk, local Qwen and fixture Calendar and SMS boundaries.
Both lanes in each pair replayed the same jittered 8 kHz μ-law question
and answer. The control disabled only the direct clock-answer planner.
The paired results measure Finish to saved review text, including the
final transcript.

| Spoken answer | Model-planned review | Direct review |
| --- | ---: | ---: |
| “Between two PM and two thirty PM” | 25.691 s | 153 ms |
| “From three PM to four PM” | 25.441 s | 116 ms |

Both pairs verified the same exact Friday windows, one fixture read
each after approval and a matching text. The direct cases recorded zero
model time on the answer. A corrupted range transcribed as “from to
empty three p m” and a partial “from two p m” each prompted a complete
window and produced no Calendar job. The original live-model run had
one safe failure in seven cases. For the shorthand answer, the first
model turn asked a broad question and left no saved clock clarification.
The direct planner asked for the full date and times and queued nothing.

The paired median and nearest-rank p95 were 25.566 and 25.691 s with
the model and 134 and 153 ms with direct planning, with two samples per
lane. Vosk took 73–94 ms from Finish to transcript across those four
turns. The timings end at text. Device synthesis and first intelligible
audio were outside this experiment.

A separate repeat used the exact opening model proposal retained
from a successful native trial. The speech input and Vosk still ran
through the voice transport. After the host's saved clarification, the
same “from two to two thirty p m” clip reached the exact Friday review
in 96 ms and verified one read and matching fixture text after approval.
The damaged and partial clips again queued nothing. The recorded opening
isolates the answer while preserving the original broader-question
failure in the live-model record.

The native stack took 83.5 s to report readiness and exited cleanly
with every child. The source archive verified 59 file hashes. The
audit checked the exact receipt and follow-up wording, zero calls
before approval, replay protection and no answer inference in the
direct trials. The signed fixture exercised the direct path at zero
model allowance. Text coverage includes an unavailable model and a
standing Calendar grant.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/clock-answer-media.py
.\.venv\Scripts\python.exe .vance/probe-clock-answer-spoken.py
.\.venv\Scripts\python.exe -m unittest test_pilot_calendar_plan test_pilot_voice_service -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/spoken-clock-answer
```

The full pilot ran 804 tests in 163.335 s with 802 passing and two
opt-in scheduler skips. All 227 wheel checks passed, including six
extra signed continuation repeats. The three changed runtime files
matched the wheel bytes. Lint, formatting, compilation and dependency
checks passed. Typing produced the same existing engine diagnostic as
the archived `729dcf2` baseline under the project configuration.

The private results retain the calibration, matched recordings,
captured opening, source archive and fixture journals. Replays need
fresh output paths. Protected hashes matched. The owner service stayed
disabled and spending and live provider calls were zero. Next check
whether explicit Calendar corrections can open the focused question
reliably and measure device playback on the same turn. The physical
call still needs authorized voice ingress and working handset delivery.

## Open the focused Calendar question from the owner turn

An explicit primary-calendar availability request with a resolved date
correction and an incomplete time range now opens the saved clock
question before inference. The host checks the current stored owner
turn, Calendar availability and the shape of both temporal clauses.
Quoted, reported or compound requests follow ordinary planning. This
scope creates no job. The later clock answer still uses both sources
to compile the exact review and needs fresh approval.

Five packetized 8 kHz clips ran through the authenticated voice
connection and Vosk with no reasoner attached and zero model allowance.
All five opened the clock question. Three complete spoken answers
verified the exact Friday fixture read and matching text after approval.
The damaged and partial answers asked for the complete window and
queued nothing. The signed Gather and SMS fixtures also exercise the
question and the answer at zero model allowance.

From Finish to question text, median was 85.3 ms and p95 was 93.6 ms
across the five replays. Two recordings also appeared in the earlier
Qwen sessions. They had the same phone-audio hashes and question text.
Their time to question text was 23.962 and 16.328 seconds with Qwen
in the earlier sessions and about 77 ms each on the direct path.

Three muted Chrome replays used the production voice lab and the same
phone-format frames. Both replies in each case reached a named speech
word event and were acknowledged in the voice journal. All three
answers produced the exact Friday review and stopped before approval.

| Finish to browser speech event | Question median / p95 | Review median / p95 |
| --- | ---: | ---: |
| Synthesis start | 278.7 / 379.1 ms | 255.2 / 283.0 ms |
| First named word boundary | 416.7 / 514.2 ms | 399.3 / 414.0 ms |

Each cell uses three replays and nearest-rank p95. This measures the
local speech engine and journal acknowledgment. Acoustic latency and
human intelligibility still need measurement.

The full pilot ran 805 checks with 803 passing and two scheduler skips.
The installed-source wheel check passed 228 tests, including six extra
signed continuation repetitions. Ruff, formatting, compilation and
dependency checks passed. The targeted type check reproduced one
unchanged engine diagnostic from `f7c4937`.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/direct-clock-question
```

The private evidence index records the five offline replays, the three
Chrome runs, the captured frames and the wheel hash. The owner service
remained disabled. Spending and live provider requests were zero. The
protected original SMS journal and configuration hashes matched.
Next measure first acoustic output and intentional interruption on the
local path. A physical call and handset delivery still need working
authorized transport.

## Status refreshed at phone result

When a Calendar write has an active worker lease at the issuing stage, a
spoken status can say that work is in progress. Until Calendar verification,
the wording makes no completion claim. A lost lease, cancellation request,
or revision hold keeps the result uncertain. Live status is a snapshot of
the saved task. The signed phone callback now refreshes that snapshot before
creating the carrier response.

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
