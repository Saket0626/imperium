# Current work status across text and voice

## Recheck spoken work from the first handoff text

“Check Google again” can use the action carried by a delivered voice-to-text
handoff. The host checks the preceding voice turn, the authenticated text
route, delivery time, the action link and revisions at intake. An early
text or a different route asks for an exact task rather than selecting
other work. A matching, non-Google action leaves the recheck unspecified.
The existing worker still checks the active account, route and exact
operation before a read. The recheck grants no approval and makes no
external write.

The `c0b9eb1` package asked which action the owner meant in both the
signed Gather/SMS and RCS fixtures. In the updated Gather fixture an
explicit local fixture approval submitted the spoken Gmail draft once.
Gmail saved the exact message before the send response timed out. After
the journal reopened, the first handset fixture text made two Google
GETs, verified that exact Sent item, and received a matching delivery
callback for the result. The unrelated draft stayed proposed. A
duplicate incoming recheck made no further reads or sends.

In the RCS fixture the same wording selected the spoken pending draft
and reported that it was waiting for exact approval, with zero Google
requests. An early RCS input and an SMS input on a different route
both left the recheck unbound. None of these cases needed another
model call to interpret the recheck.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-handoff-google-recheck
$prior = (Get-Item .vance/wheels/voice-handoff-work-status/*.whl).FullName
$wheel = (Get-Item .vance/wheels/voice-handoff-google-recheck/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$focus = '-k','voice_handoff_recheck','-k','delivered_gather_handoff_rechecks_only','test_pilot_rbm.RbmTests','test_pilot_bandwidth_voice.BandwidthVoiceTests'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q @focus
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q @focus
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth_integration test_pilot_google_review test_pilot_sms_parts
& $python -m unittest -q test_pilot_reply_evidence test_pilot_context_handoff test_pilot_revisions test_pilot_privacy test_pilot_status_benchmark test_pilot_local_voice test_pilot_voice_service test_pilot_voice_contention
& $python -m unittest -q -k handoff -k recheck -k priority_mute test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -m unittest -q test_pilot_google
```

Evidence comes from signed transport fixtures and an isolated Gmail
fixture. Owner runtime disabled, $0. Live handset and phone acceptance
still require Bandwidth outbound authorization and an actual owner test.
All 680 targeted packaged tests passed. The four focused tests passed in
three runs. Ruff, formatting, targeted mypy, compilation and dependency
checks passed. All 160 packaged runtime files matched source. The
protected owner database and configuration hashes matched.

## Carry the spoken task into the first text status question

When “text me instead” follows a voice turn with one saved action, the
host records that action with the neutral handoff note. The action and
its source must belong to the same authenticated voice session. The note
keeps its usual wording and includes no details about the work. Repeating
the same handoff can reuse its existing delivery receipt.

The first short status question on the same authenticated text route
can use the recorded action. The provider timestamp and intake must
both follow the recorded delivery. The host checks the source, scope,
permission epoch and action again. A changed action asks for a fresh
question. An early text, another route, or a turn without a unique
spoken action uses the existing status lookup and clarification. This
path reads the saved status and does not check a connected provider.

The prior `c2d3961` wheel asked which task the owner meant in both the
signed Bandwidth Gather/SMS and RCS rehearsals. The updated fixtures
selected the spoken draft while the unrelated text draft stayed pending.
Both used the saved approval state with zero Google requests or new model
calls for the status turn. In the RCS fixture, a later explicit approval
sent one exact Gmail test message. A new explicit status lookup reported
the Sent-folder evidence and made no additional write. A status text that
predated delivery and one arriving over SMS instead of the delivered RCS
thread both used the existing clarification.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-handoff-work-status
$prior = (Get-Item .vance/wheels/voice-played-prefix-recovery/*.whl).FullName
$wheel = (Get-Item .vance/wheels/voice-handoff-work-status/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$focus = '-k','first_status_after_delivered','-k','voice_handoff_focus','-k','delivered_gather_handoff_binds','test_pilot_rbm.RbmTests','test_pilot_bandwidth_voice.BandwidthVoiceTests'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q @focus
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q @focus
& $python -m unittest -q test_pilot_reply_evidence test_pilot_context_handoff test_pilot_revisions test_pilot_privacy test_pilot_status_benchmark
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth_integration test_pilot_google_review test_pilot_sms_parts
& $python -m unittest -q -k handoff -k recheck -k priority_mute test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service test_pilot_voice_contention
```

These rehearsals used signed transport fixtures and an isolated Gmail
fixture. Owner runtime disabled, $0. The next live step is to repeat the
spoken request and matching handset status after outbound authorization.

All 616 targeted packaged tests passed. The four focused cases passed
three repeat runs. Ruff, formatting, targeted mypy, compilation and
dependency checks passed. All 160 packaged runtime files matched source.
The protected owner database and configuration hashes matched.

## Keep texting during a Google recheck

The managed worker runs a bound text recheck alongside ordinary chat and
text delivery. The original conversation task still owns the exact
Google operation, scope, route and final reply. When the check is still
running after two seconds, the worker can send one brief progress text.
That notice follows the account's contact policy and the same route as
the request. Its lease and the visible original action are checked again
before the carrier gets the payload.

The previous wheel held the later signed SMS behind the Google read.
The updated signed SMS and RCS fixtures each answered a later question
while Google was waiting. Each delivered one progress note and returned
the verified result in the same thread. Gmail performed its original
operation search and exact message read. Calendar read the one existing
event. Neither issued a new provider write. Signed fixture receipts
settled the SMS and RCS results. A duplicate SMS callback repeated no
read or reply.

A Google result recorded during Bandwidth OAuth stopped the reserved
progress text before POST. A separate case let the progress text submit,
then made the saved outcome uncertain before the final reply. The final
text refreshed from the current evidence and the progress receipt stayed
intact. An unbound request still asks for clarification using the saved
context. The managed worker is required for independent chat and work.

The installed local Qwen3-4B also answered two general questions while
fixture Gmail held the outcome read. The prism answer discussed how
wavelengths refract differently, and the clear-sky answer explained
scattering. The signed input-to-first-SMS-part times were 30.89 s and
10.41 s after priming. Each used one model request and proposed no new
action. After release, each run verified the original Gmail message with
the two expected GETs. The initial model readiness prompt took 109.45 s.
The isolated model exited cleanly and the loopback listener closed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/voice-recheck-worker-final/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k responsive_during_a_held_read test_pilot_bandwidth_integration

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/text-recheck-worker
$wheel = (Get-Item .vance/wheels/text-recheck-worker/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k owner_recheck -k background_spoken_recheck test_pilot_bandwidth_integration test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_bandwidth test_pilot_service test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_sms_parts test_pilot_number_verification
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_receipts test_pilot_reply_evidence test_pilot_privacy test_pilot_presence test_pilot_status_benchmark test_pilot_context_handoff
& $python -m unittest -q -k owner_recheck -k background_spoken_recheck -k streamed_status -k streamed_progress -k streamed_calendar_result -k cross_channel -k lineage test_pilot_bandwidth_voice
& $python -u .vance/probe-text-recheck-local-model.py .vance/NEW-text-recheck-local-model
```

The exact wheel passed 693 distinct targeted tests. Twenty-two focused
tests passed in each of three runs. All 160 packaged runtime files
matched source. Ruff, formatting, compilation, dependencies and typing
for Store and work status passed. Engine typing produced the same
existing diagnostic on both builds. The private evidence index is
`.vance/text-recheck-worker-evidence.json`.

The protected owner journal matched its digest. Owner runtime disabled,
zero live message or Google requests, $0. The signed-in Bandwidth
browser was unavailable during this check. Provider confirmation of the
saved 403 remains the next live handset dependency.

## Keep talking during a Google recheck

On a streaming phone session or a browser session with connector and
work-result support, “Check Google again” saves a read-only job for the
exact action. VANCE acknowledges the saved queue entry and can answer
another question while the worker reads Google. A progress message
requires the active worker lease. The spoken or displayed outcome uses
the original operation's receipt and the current session scope. Gather
keeps its turn-taking path, and the standalone browser lab still runs
without provider credentials.

Repeated spoken requests reuse the pending job. A replacement worker
recovered an abandoned lease and read the event once within the request
window. Unknown Google results stayed uncertain. A revoked connection
or a change to the Company context prevented a queued check from reading.
The stop-playback fixture withheld speech while the read-only job still
verified the original booking. The pending text notice kept its existing
delivery path and can read the verified outcome at dispatch.

The signed phone fixture checked that the acknowledgment preceded the
provider read. While the GET was held, VANCE answered a clock question
and gave one progress update. The call then spoke the verified booking.
The WebSocket browser fixture answered a separate browser question and a
signed SMS while the managed worker held the same read. It granted the
result only to the current playback generation. Each scenario made one
fixture GET and retained one original calendar event.

The prior wheel produced no audio during the held-read observation. In
the paired synthetic phone replays, both wheels received identical check
audio from two installed voices. The prior wheel waited for the test to
release Google before speaking. The final wheel played its acknowledgment,
answered the clock question and gave a progress update while the fixture
held each read for about seven seconds. It then delivered the complete
verified response over the signed local socket.

| Local signed socket measure | Median | p95 | n |
| --- | ---: | ---: | ---: |
| Prior speech-end estimate to first submitted packet | 2,910 ms | 2,911 ms | 2 |
| Final speech-end estimate to first acknowledgment packet | 840 ms | 848 ms | 2 |
| Final side question speech-end estimate to first reply packet | 820 ms | 830 ms | 2 |
| Final worker check, including the deliberate fixture wait | 7,040 ms | 7,064 ms | 2 |

The nearest-rank p95 is the larger observation in each row. These
digital timings do not measure the first intelligible audio on a handset.
Live Google delay and a full call heard by the owner remain open.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/spoken-google-recheck/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k keeps_a_signed_stream_responsive test_pilot_bandwidth_voice

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-recheck-worker-final
$wheel = (Get-Item .vance/wheels/voice-recheck-worker-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k owner_recheck -k background_spoken_recheck test_pilot_bandwidth_integration test_pilot_bandwidth_voice
& $python -m unittest -q -k owner_recheck -k background_spoken_recheck -k streamed_status -k streamed_progress -k streamed_calendar_result -k cross_channel -k mounted_keypad -k lineage -k streamed_listen -k streamed_correction -k streamed_handoff test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service test_pilot_voice_intake_time test_pilot_voice_worker_storage test_pilot_voice_interruption test_pilot_voice_contention test_pilot_profiles
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_receipts test_pilot_reply_evidence test_pilot_privacy test_pilot_presence test_pilot_status_benchmark test_pilot_bandwidth_integration test_pilot_service test_pilot_rbm_runtime test_pilot_messages test_pilot_mac_messages test_pilot_context_handoff test_pilot_sms_parts
```

The final wheel passed 791 distinct targeted tests. Eighteen focused
tests passed three runs. All 160 packaged runtime files matched source.
Ruff, formatting, compilation, dependencies and typing for six runtime
modules passed. The same existing engine type diagnostic appeared on
both revisions. The private measurements, fixture runner and baseline
failure are indexed in `.vance/voice-recheck-worker-evidence.json`.
The protected owner journal matched its digest. Owner runtime disabled,
no live provider requests and $0.

## Recheck a text-started Google action by voice

Say “Check Google again” when the conversation identifies one prior
Gmail or Calendar write. The authenticated voice turn captures the same
action reference as text. Streaming uses the history boundary at speech
onset. A later message cannot redirect the check. The existing read-only
reconciliation uses the original operation and exact payload. Current
session, account context, correction state and Google identity govern
whether that result can be saved. A public or private Company session
has no access to this normal work, and multiple matches ask for the task ID.

The browser session, signed Gather callback and signed streaming replays
each recovered one existing RCS-started Calendar event. Each made one GET,
with no repeat write and no model call on the check. The signed Gather
poll retry made no extra GET. The already pending RCS follow-up refreshed
from the verified receipt and delivered the same result. The interruption
test discarded a GET result after the voice turn was cancelled. A later
fresh request recovered the event. Ambiguity and Company separation both
made zero Google requests.

Voice keeps any original, unsent text notice eligible for the normal
delivery policy and final receipt check. This preserves a fallback if
the caller leaves before hearing the result. The worker creates no new
outbound notice from the voice request alone. Spoken receipt playback
uses the existing last-moment evidence checks.

All three main scenarios failed on the prior wheel. In two prior
signed audio replays, local Vosk recognized the request and the model
fixture returned “I left your calendar alone.” The event already
existed in the fixture. Four updated replays used the same two Windows
speech inputs and the same Vosk model. Each confirmed the event with
one fixture GET and received the complete synthesized reply over the
local socket. Estimated speech-end to first packet submission was 871 ms
median and 910 ms p95 (n=4). The local check path took 42 ms median and
47 ms p95, including journal reads. These are synthetic-audio loopback
results. Live provider latency, first intelligible audio and handset
playback still need separate evidence. This earlier build waited for its
bounded Google read before speaking. The existing text notice remained
available on its original schedule.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/owner-text-bound-recheck/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k spoken_owner_recheck_uses_bound -k spoken_owner_recheck_reconciles test_pilot_bandwidth_voice

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/spoken-google-recheck
$wheel = (Get-Item .vance/wheels/spoken-google-recheck/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k owner_recheck test_pilot_bandwidth_integration test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_voice_intake_time test_pilot_voice_worker_storage
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_receipts test_pilot_reply_evidence test_pilot_privacy test_pilot_presence test_pilot_status_benchmark test_pilot_bandwidth_integration test_pilot_service test_pilot_rbm_runtime test_pilot_messages test_pilot_mac_messages test_pilot_context_handoff test_pilot_sms_parts
```

The wheel passed 905 distinct targeted tests across the voice and work
groups. Twelve focused cases passed three repeated runs. All 160
packaged runtime files matched source. Ruff, formatting, compilation,
dependency checks and typing for the four changed runtime modules passed.
The private audio runner and matched input hashes are indexed in
`.vance/spoken-google-recheck-evidence.json`. The protected owner journal
digests matched. The owner runtime stayed disabled and spending was $0.

## Keep a short Google recheck tied to the original request

Text “Check Google again” to recheck an uncertain action when the
prior request identifies one Gmail or Calendar write. An immediately
preceding approval or status request can name that action. Otherwise,
VANCE looks at recent connected work and asks for the task ID if the
reference is ambiguous. The worker saves the selection at authenticated
intake, rechecks it before a provider read and keeps the reply on the
requesting route. A later unrelated message cannot redirect the check.
`RECHECK <task-id>` still selects an exact action directly.

The SMS fixture linked an uncertain Gmail write and queued a short
recheck. A newer status request named a different action before the
worker started. Gmail was searched for the original operation and the
same message was verified without a second send. A short request with
two plausible targets asked for clarification even after one was
cancelled. A later correction held the original and prevented the
queued recheck from reading Google. A signed SMS authored before newer
voice activity also prompted for a task ID. The RCS fixture kept its
target across journal reopen and verified the one existing event.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/owner-text-outcome-recheck/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k signed_handset_thread -k short_owner_recheck -k rcs_owner_recheck test_pilot_bandwidth_integration test_pilot_bandwidth_voice

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/owner-text-bound-recheck
$wheel = (Get-Item .vance/wheels/owner-text-bound-recheck/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k owner_recheck -k signed_handset_thread test_pilot_bandwidth_integration test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_rbm_runtime test_pilot_messages test_pilot_mac_messages test_pilot_context_handoff test_pilot_sms_parts
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_receipts test_pilot_reply_evidence test_pilot_privacy test_pilot_presence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_voice_service
& $python -m unittest -q -k owner_recheck -k cross_channel_correction -k lineage test_pilot_bandwidth_voice
```

All five baseline scenarios lacked the intake binding. The updated wheel
passed 628 distinct targeted tests, with seven focused cases passing
three repeated runs. All 160 packaged runtime files matched source.
Lint, formatting, compilation, dependencies and typing for Store and work
status passed. Engine typing retained its existing diagnostic. The evidence
index is `.vance/owner-text-bound-recheck-evidence.json`.

These are local fixture results. Live handset and carrier checks remain
open. The protected owner journal matched its recorded digest, the owner
runtime stayed disabled and spending was $0.

## Recheck an uncertain Google action from text

Send `RECHECK <task-id>` after an uncertain Gmail or Calendar result.
`CHECK AGAIN <task-id>` also works. The check reads the original Google
operation and can record a verified receipt in the existing task.
`STATUS <task-id>` reads the journal without asking Google. The recheck
accepts an authenticated text in the current normal account context.
The worker rechecks the sender's route, account scope and exact action
before reading and before saving the receipt.

The connector uses the original operation ID and payload. It can
recover accepted results and leaves an insufficient result uncertain.
The receipt and its reply commit together. A recovered result retires
any unsent automatic notice for the same action. Notices already
submitted retain their delivery evidence. The explicit reply stays on
the route that requested it.

The signed SMS fixture recovered an accepted Gmail send with one GET.
A duplicate callback did not create another check, and a second
authenticated request read the saved receipt. The RCS fixture reopened
the queue after intake and recovered one Calendar event with one GET.
It retired the waiting uncertainty text and delivered the confirmed
time through RCS. A Google revocation during the read left the action
unconfirmed. A command from Company returned an unavailable reply
without revealing the task and made zero Google requests. Each provider fixture kept its
one original write.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/calendar-correction-outbox/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k owner_recheck -k signed_handset_thread test_pilot_bandwidth_integration test_pilot_bandwidth_voice

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/owner-text-outcome-recheck
$wheel = (Get-Item .vance/wheels/owner-text-outcome-recheck/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k owner_recheck -k signed_handset_thread test_pilot_bandwidth_integration test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_rbm_runtime test_pilot_messages test_pilot_mac_messages test_pilot_context_handoff test_pilot_sms_parts
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_receipts test_pilot_reply_evidence test_pilot_privacy test_pilot_presence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_voice_service
& $python -m unittest -q -k owner_recheck -k calendar_correction -k reconciliation test_pilot_bandwidth_voice
```

The prior wheel failed the four focused cases. The final wheel passed
628 related tests. All four focused cases passed three more packaged
runs. Lint, formatting, targeted Store and work-status typing,
compilation and dependencies passed. The existing Engine typing
diagnostic reproduced on both versions. All 160 wheel runtime files
matched source. The private record is `.vance/owner-text-outcome-recheck-evidence.json`.
Owner runtime disabled, $0. The SMS and RCS results used local fixtures.

## Lead with the saved Gmail result in voice

An authenticated spoken status reply for a verified Gmail send or reply
leads with the result in the current wording profile. It immediately says
that recipient delivery is unconfirmed, then gives the exact recipient
and subject from the saved Gmail Sent record. It says that no fresh
provider check took place. SMS and RCS retain the existing saved-result
wording. Missing or mismatched evidence still produces an unverified
result. An uncertain attempt still calls for reconciliation.

The render uses the existing receipt, with the same task selection and
final freshness checks. It needs no further Google request or model
response. Connector fixtures checked the exact send and reply payloads
and all three voice profiles. The browser fixture compared the same
result in voice and SMS and checked the fallback for a mismatched
recipient. The earlier [spoken status timing comparison](#answer-a-short-spoken-follow-up-from-saved-work)
left the verified opening unrecognized in both builds.

The matched replay sent the same synthetic questions through the local
signed phone socket in both builds. Vosk recognized each question and
independently graded the opening of the received 8 kHz μ-law reply from
Windows SAPI. The verified cases exercised each profile with David on a
send and Zira on a reply. The two uncertainty controls kept identical
text and byte-identical audio across builds. All trials made zero model
calls and zero connector requests and kept the original fixture task.

Times are from the end of the synthetic speech signal to the receive
boundary. The p95 uses nearest rank. Word timing samples include only
openings that the independent decoder matched.

| Verified status | Opening matches | First packet median / p95 | First matched word median / p95 |
| --- | ---: | ---: | ---: |
| Prior | 3/6 | 849 / 915 ms | 1,220 / 1,267 ms (n=3) |
| Updated | 6/6 | 872 / 915 ms | 1,142 / 1,212 ms (n=6) |

Both uncertainty openings matched in both builds. The verified opening
was recognizable more often in this small local replay. The first
matched word still took over one second in every verified trial.
A second decode of the identical updated audio matched “recipient
delivery is unconfirmed” in all six verified trials. Human listening
and actual carrier playback are still open.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/gmail-spoken-status
$prior = (Get-Item .vance/wheels/voice-bound-followup/*.whl).FullName
$wheel = (Get-Item .vance/wheels/gmail-spoken-status/*.whl).FullName
foreach ($arm in @('prior','updated')) {
    $build = if ($arm -eq 'prior') { $prior } else { $wheel }
    $env:PYTHONPATH = "$build;prototype/tests;ops"
    & $python -u .vance/probe-gmail-spoken-status.py ".vance/NEW-gmail-spoken-$arm.json" $arm
}
$env:PYTHONPATH = "$wheel;ops"
& $python .vance/grade-gmail-delivery-caveat.py .vance/NEW-gmail-spoken-updated.json .vance/NEW-gmail-spoken-delivery-caveat.json
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_receipts test_pilot_reply_evidence test_pilot_voice_service test_pilot_status_benchmark test_pilot_revisions test_pilot_local_voice test_pilot_voice_intake_time test_pilot_voice_worker_storage test_pilot_profile_threads
& $python -m unittest -q test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_context_handoff test_pilot_privacy test_pilot_presence test_pilot_google test_pilot_google_review
& $python -m unittest -q test_pilot_bandwidth_voice
& $python ops/probe_recovery_handoff.py --runs 2 --output .vance/NEW-gmail-spoken-recovery.json
```

The final wheel passed 825 related tests, including all 210 Bandwidth
voice tests. Six focused cases passed three additional packaged runs.
The crash-recovery probe passed six cases against an isolated mailbox.
Lint, formatting, targeted typing, compilation and dependency checks
passed. All 160 wheel runtime files matched source. The private record
is `.vance/gmail-spoken-status-evidence.json`. Owner runtime disabled,
$0. The next physical check is hearing the result and delivery caveat
during an approved end-to-end owner call.

## Answer a short spoken follow-up from saved work

Browser voice, signed phone callbacks and streaming calls now bind short
status questions to the visible task linked at intake. Streaming keeps the
speech-onset history boundary. The browser and phone still recheck the same
record before playback or returning audio. A change after speech onset asks
the owner to ask again. Multiple possibilities prompt a clarification.
Questions without matching work still use the conversation model. No
spoken status question grants execution or approval authority.

The browser regression captured one verified email, then introduced a
different proposal before generation. The same email changed to uncertain
before playback, and VANCE spoke uncertainty tied to the original task.
An authenticated phone callback recovered a verified SMS-linked result
with the model allowance set to zero. A further fixture applied a Calendar
correction after the original speech boundary, then verified that a new
question could select the replacement. The signed streaming Calendar
fixture reported the verified result after its exact approved correction
with zero inference calls. These checks used local fixture transports.

The paired audio run used the pinned local Qwen3-4B, Vosk and Windows
SAPI. Both wheels loaded and primed the same model in separate local
processes. Each received the same two synthetic inputs through the
authenticated local phone socket. The saved Gmail proof was seeded.
Both builds returned the same text and identical output audio in each
pair. Each row has one sample per wheel.

| Saved result | Prior / updated model time | Prior / updated first packet at host | Prior / updated first verified word packet at receiver |
| --- | ---: | ---: | ---: |
| Verified | 13.625 / 0 s | 14.661 / 0.926 s | Opening grade failed in both |
| Uncertain | 4.344 / 0 s | 5.247 / 0.872 s | 5.470 / 1.064 s |

The host time starts at its estimated caller speech end. The receiver's
word metric uses the synthetic input's signal end and independently aligned
audio. The independent decoder could not verify the verified reply's
opening words in either build. Acoustic arrival, listener comfort, carrier
playback and repeatability across more speakers remain open. Neither
build contacted a live provider, and both model processes exited cleanly.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-bound-followup
$prior = (Get-Item .vance/wheels/handset-saved-followup/*.whl).FullName
$wheel = (Get-Item .vance/wheels/voice-bound-followup/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
foreach ($arm in @('prior','updated')) {
    $build = if ($arm -eq 'prior') { $prior } else { $wheel }
    $env:PYTHONPATH = "$build;prototype/tests;ops"
    & $python -u .vance/probe-voice-bound-followup.py ".vance/NEW-voice-followup-$arm"
}
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_reply_evidence test_pilot_voice_service test_pilot_revisions test_pilot_local_voice test_pilot_voice_intake_time test_pilot_voice_worker_storage
& $python -m unittest -q test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_context_handoff test_pilot_privacy test_pilot_presence test_pilot_status_benchmark
& $python -m unittest -q -k status -k spoken_calendar_restatement -k stale_calendar_refresh -k stale_phone_update -k mounted_pin test_pilot_bandwidth_voice
```

The wheel passed 546 packaged tests, including 17 streaming phone cases.
The five focused checks passed three additional runs. All 160 packaged
runtime files matched source. Ruff, targeted typing, compilation and
dependency checks passed. The private evidence index is
`.vance/voice-bound-followup-evidence.json`. Owner runtime disabled, $0.

## Answer a short status text after a result reply fails

The short text follow-ups already recognized at intake now bind to one
visible, recently linked task in the same context regardless of its state.
The answer reads the current saved record for that task. If several tasks
could fit, VANCE asks which one. A sole running lease may let that
clarification run sooner. Questions without matching work stay on the
ordinary conversational path. A later task cannot take over an earlier
question, and the existing revision, epoch and privacy checks still apply.

The signed Bandwidth fixture approved one exact Gmail message and injected
HTTP 403 on its first result text. It reopened the journal and processed
“Did it go through?” with the model unavailable. With a verified Gmail
receipt, the new text named the Sent-folder confirmation and kept
recipient delivery unconfirmed. With a failed verification read, the
message reported uncertainty and pointed to reconciliation. Independent
inspection of the fixture mailbox found one exact email in each case.
The status lookup made zero additional Gmail requests. A later Calendar
proposal stayed unapproved.
Both new cases and the ambiguity case without an active lease failed on
the previous wheel.

Two configured RCS replays per build used a seeded result tied to an
authenticated local voice turn. The prior build returned a model-usage
fallback. The updated build sent the saved result over fixture RCS and
accepted the matching signed delivery callback once. It made zero
connector calls. These replays used fixture transport and receipts.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/handset-saved-followup
$prior = (Get-Item .vance/wheels/home-draft-intake/*.whl).FullName
$wheel = (Get-Item .vance/wheels/handset-saved-followup/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
foreach ($arm in @('prior','updated')) {
    $build = if ($arm -eq 'prior') { $prior } else { $wheel }
    $env:PYTHONPATH = "$build;prototype/tests;ops"
    & $python -u .vance/probe-handset-saved-followup-rcs.py $arm ".vance/NEW-handset-followup-rcs-$arm.json"
}
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k failed_text_result -k ambiguous_followup -k followup_does_not_bind test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_bandwidth test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_reply_evidence test_pilot_status_benchmark test_pilot_number_verification
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_revisions test_pilot_context_handoff test_pilot_privacy test_pilot_presence test_pilot_google test_pilot_google_review test_pilot_voice_service test_pilot_adversarial
& $python -m unittest -q -k status -k google_disconnect test_pilot_bandwidth_voice
```

The package passed 695 tests, including 12 selected streaming phone
cases. Four focused cases passed four packaged runs. All 160 packaged
runtime files matched source. Ruff, targeted typing, compilation and
dependency checks passed. The local evidence index is
`.vance/handset-saved-followup-evidence.json`. The live Bandwidth send
still needs provider clearance for the saved 403. The owner runtime
stayed disabled and spending was $0.

The [catalog comparison](catalog-layout-comparison.md) captured a Calendar reply
that repeated a busy interval after its saved receipt had been cleared and the
task had become uncertain. The reply cited an earlier availability check in
one sentence and put the finding in the next. The model chose no tool, and the
previous reply guard passed the prose unchanged.

Normal SMS and shared voice reasoning now receive a journal reference in place
of earlier host-rendered action outcomes and status replies. They keep ordinary
conversation and the authenticated current turn. The stored transcript and
activity still hold the original result. An existing `task.status` decision
resolves the authenticated owner turn to a journal entry and renders its current
state and verified facts. It does not contact Google or initiate work.

The Store marks new replies at the SMS, signed phone and local playback
boundaries. The local playback path marks only the text acknowledged as heard.
Older worker replies can be recognized by the originating action or status task.
Older spoken verified status replies also retain the host's saved-result prefix.
The reply guard withholds the captured finding in both SMS and voice even if a
model repeats it. That guard covers recognizable prose patterns and cannot prove
arbitrary generated text correct. Unmarked model paraphrases and owner-provided
quotes can still appear in conversation history. Their presence grants no
authority and does not replace a current status lookup.

Selections and wording remain separate. The model can choose a status lookup,
ask for clarification or generate normal dialogue. The host checks identity,
context, task state and the saved receipt. A current-result reference can be used
for a lookup. Work that depends on particular receipt fields, such as sending
someone the free times, still needs a separate grounded payload and review.

The [signed correction fixture](signed-call-correction.md) distinguishes an
active issuing lease from an interrupted or uncertain operation. It lets
the call continue while Calendar verification is pending. The signed phone
result also [refreshes that exact selection](signed-call-correction.md#status-refreshed-at-phone-result)
before generating speech.

## Keep follow-up status tied to the request as asked

An implicit reference such as “Where are we with that booking?” uses
owner turns from the current conversation context. The lookup follows
corrections already known to that turn. If a correction arrived later,
VANCE says the request changed and asks for a fresh status question.
The model's suggested task ID cannot override the authenticated turn.
Naming an exact task ID still retrieves that task's own status.

The SMS and voice playback boundaries keep the selected task stable.
If a selected implicit reference is replaced before playback or dispatch,
the reply gives the change notice. A new follow-up can select the
replacement when it is already part of the thread. The lookup remains
read-only and the replacement still requires its own approval.

The previous package failed the five focused cases. A delayed SMS and a
signed phone turn selected the newer proposal. Browser playback read the
original's cancellation after its replacement. A broad voice reference
also selected a task from before a Company context change. The updated
fixtures cover those boundaries and verify that an exact reference still
works across a return to the regular assistant. In a separate paired
SMS replay, a voice correction arrived after the status had reserved
its outbound submission. The previous build replied about the original
cancellation. The updated build gave the change notice and left the new
review unapproved. Both withheld the stale queued message and made zero
connector calls. Live handset and acoustic acceptance remain open.
Owner runtime disabled, $0.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/correction-status/*.whl).FullName
$focus = '-k','status_lineage','test_pilot_revisions','test_pilot_service','test_pilot_voice_service'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/status-lineage
$wheel = (Get-Item .vance/wheels/status-lineage/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_revisions test_pilot_status_benchmark test_pilot_context_handoff test_pilot_privacy
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_reply_evidence
& $python -m unittest -q -k status -k correction test_pilot_bandwidth_voice
& $python .vance/probe-status-lineage-sms-boundary.py
```

All 442 targeted packaged tests passed, including 22 streaming phone
fixtures. The five focused cases passed four packaged runs. All 159
runtime files matched source and compiled. Lint, targeted typing and
dependency checks passed.

## Show when a correction holds a request

An unresolved correction can hold one or more tasks while the owner
identifies the one to change or the worker checks an earlier attempt.
`STATUS` and an exact saved-status reply now report that hold. A
previously delivered review keeps its delivery evidence. VANCE stops
presenting it as ready for approval while the hold is active. If the
original write could have reached the provider, status preserves that
uncertainty and mentions the pending correction. A verified receipt
still describes the original outcome.

The shared renderer runs again before SMS submission and voice playback.
In the authenticated Bandwidth fixture, a correction arrived during OAuth
after every earlier review part had a matching delivery callback. The old
status made zero send requests. The replacement reported the hold and the
review receipts stayed delivered. The signed Twilio fixture withheld the
same stale approval wording and rejected both attempted approvals under
the ambiguous hold. Local voice read the hold at playback. After selecting
a target, the unrelated review became available again and the replacement
required fresh approval. The crash fixture retained one original Calendar
write and made zero provider requests during status lookup.

The previous package reproduced all four failures. The new cases use
fixture transports and the existing exact review policy. Live handset
and carrier acceptance remain open.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/spoken-calendar-read-paced/*.whl).FullName
$focus = '-k','correction_status','test_pilot_service','test_pilot_revisions','test_pilot_bandwidth_integration'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/correction-status
$wheel = (Get-Item .vance/wheels/correction-status/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_revisions test_pilot_context_handoff test_pilot_calendar_plan test_pilot_google_review
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service test_pilot_profiles test_pilot_status_benchmark
& $python -m unittest -q -k status -k correction test_pilot_bandwidth_voice
```

All 430 targeted packaged tests passed, including 22 streaming phone
fixtures. The four new cases passed four focused runs. All 159 packaged
runtime files matched source and compiled. Lint, targeted typing and
dependency checks passed.

## Speak saved Calendar availability and event lists

Voice status now distinguishes a saved availability result from a new
Calendar check. It speaks the date, meridiem and local time zone. Event
times can reuse the spoken day and zone when both endpoints match that
context. A repeated daylight-saving hour keeps both zone names. An
all-day event uses its original calendar dates and excludes Google's
end date. A partial event list still says more events may be available.
An event list does not establish availability.

The voice preview reads up to three events or busy periods. Below
0.75× saved speed it reads one, so the slower voice can finish dense
results within the local phone synthesizer's audio limit in the measured
fixtures. The reply gives the count of returned events or merged busy
periods when it previews fewer items. Full receipts and text formatting
are preserved. The browser rechecks the selected receipt and saved speed before
playback. The signed phone result uses the same renderer without a provider
check or an inference call.

The paired probe uses signed fixture phone callbacks and the same Windows
SAPI voice. Each value is the median duration of three successful renders
of synthetic 8 kHz phone audio. Failed cells had three render failures.

| Fixture | Previous at 1× | Updated at 1× | Updated at 0.5× |
| --- | ---: | ---: | ---: |
| One busy period | 29.24 s | 15.93 s | 27.16 s |
| Repeated daylight-saving hour | 21.50 s | 16.92 s | 28.85 s |
| Partial all-day event list | 28.04 s | 23.42 s | 39.96 s |
| Five-event result | Failed | 31.27 s | 40.68 s |

The first candidate also failed the five-event result at 1×. Limiting the
preview to three events fixed the default-speed case. It still failed at
0.5× until the preview began honoring the saved speed. Browser and phone
fixtures verify the coverage limits and retain all original receipt fields.
Thirty saved-status benchmark turns across all three profiles and both
channels retain the exact busy interval while verified and withhold it
when the journal changes to uncertain. The audio probe
does not measure carrier transport, intelligibility or human listening.
The owner runtime stayed disabled and spending was $0.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/briefing-completion/*.whl).FullName
$focus = '-k','spoken_calendar_read','test_pilot_receipts','test_pilot_local_voice','test_pilot_voice_service'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/spoken-calendar-read-paced
$wheel = (Get-Item .vance/wheels/spoken-calendar-read-paced/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service test_pilot_context_handoff
& $python -m unittest -q test_pilot_receipts test_pilot_reply_evidence test_pilot_profiles test_pilot_profile_threads test_pilot_status_benchmark test_pilot_quick_replies
& $python -m unittest -q test_pilot_service test_pilot_google test_pilot_google_review test_pilot_privacy
& $python -m unittest -q -k status -k stream_calendar test_pilot_bandwidth_voice
& $python .vance/probe-spoken-calendar-read-paced-sapi.py
& $python .vance/probe-spoken-calendar-read-paced-slow-sapi.py
```

All 345 targeted packaged tests passed. The five new cases passed four
focused runs and failed against the previous wheel. All 159 packaged
runtime files matched source and compiled. Lint, dependency and targeted
typing checks passed.

## Reuse read connections during signed phone calls

The native Calendar replay uses the same pinned PCMU inputs, Vosk and
Windows synthesis as the recognition investigation. On the previous
build, the profiled call reached one turn and then closed on stale
recognition. The median live carrier check was 7.916 ms and the median
playback submission path was 47.810 ms in that run. These are inclusive
measurements. The playback path includes session, permission, evidence
and transport checks, so the recorded timings cannot be added together.

The socket now keeps read-only SQLite handles for the media loop. The
check defines when the transaction starts and ends. No permission,
reply, receipt or snapshot carries over to the next check. Nested reads
use separate handles. The socket closes its handles before reporting
the call as finished. Write operations and reasoning worker threads
keep separate connections.

Two tests exposed stale reads in an early candidate. A context switch
committed after the session check was invisible to the following context
query, and a voice grant revoked during account lookup was still visible
in that lookup's snapshot. The final path retains separate observations
for both boundaries, reusing the connection between them. Saved status
and progress retain their existing zero-wait snapshots before playback.
The SQLite test covers reuse, nested reads, write rejection and closure.

The final wheel completed all four native speech turns. The caller
corrected Thursday to Friday, gave exact approval through the fixture
SMS route, spoke again while Calendar verification was held and asked
for the outcome. The Calendar fixture contained one exact Friday event.
The matching fixture SMS and saved receipt were checked, including the
external event ID and the absence of attendees.

| Socket operation | Previous wheel median / p95, calls | Final wheel median / p95, calls |
| --- | --- | --- |
| Carrier grant and call check | 7.916 / 18.546 ms, 432 | 0.528 / 1.606 ms, 4,544 |
| Playback submission path | 47.810 / 96.612 ms, 17 | 3.150 / 5.924 ms, 630 |
| Local media lag peak | 970 ms | 74 ms |

The previous run stopped early. These are per-operation observations
under varying local load, with different turn counts. In the final run,
end of speech to first audio submission was 915 ms median and 945 ms
p95 across four replies. Synthetic speech onset to clear submission was
839 ms median and 850 ms p95 across two interruptions, above the 300 ms
lab target. Both recognition results used 800 ms of captured speech.
Submitting a clear after receiving that result took 15 and 31 ms.
Those small-sample p95s use the nearest observed rank.
Recognition and synthesis ran locally with a fixture planner and Google
HTTP adapter. The timing stops at transport submission. Physical
playback and handset receipt remain open.

The three direct reader tests passed from final source. All 184 voice,
callback, intake and contention checks passed using the final wheel.
The wheel's 156 runtime files matched source byte for byte. Lint,
formatting, type and dependency checks passed. The owner runtime
remained disabled and spending stayed at $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -v test_pilot_bandwidth_voice -k test_socket_
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/sqlite-socket-reads-final
$wheel = Get-Item .vance/wheels/sqlite-socket-reads-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/native-socket-profile.py
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_bandwidth_voice test_pilot_local_voice test_pilot_voice_service test_pilot_voice_intake_time test_pilot_voice_contention
```

## Recover from a local decoder stall

The paired replay regenerated the same synthetic PCMU inputs used by the
Calendar call probe and pinned their hashes. Eight direct Vosk replays of
the first request produced the exact transcript at 50, 100 and 200 ms
chunk sizes, with and without warmup. A single feed took up to 699 ms at
100 ms chunking. The signed call replay got through the proposed and
corrected Calendar turns, then closed while waiting for the next spoken
reply. At that later failure the frame was already old when VANCE queued
it. Maximum socket lag was 9,330 ms and the failing frame waited 0 ms in
recognition. That differs from the earlier first-turn failure, where the
frame spent 1,000 ms inside the worker queue.

Two narrower Vosk configurations were tested on the same six synthetic
inputs, including the separate and combined correction phrases. The
default and the moderate reduction matched all six transcripts. The
moderate reduction still had an estimated 1,246 ms peak frame age at a
nominal cadence. The stronger reduction changed “Schedule” to “Casual”
in the booking request and matched five of six. These sequential samples
varied with host load, and the default configuration remains in use.

If fresh media hits a recognition backlog or becomes stale in the decoder
queue, VANCE discards the capture and cancels its decoder, analysis and
playback work. The existing readback prompt can play after 720 ms of
fresh quiet, when the decoder and any interrupted generation are idle
and the same authorized context is active. The prompt uses the saved
wording and voice settings. The discarded wording stays out of the
conversation, model and action journal. A later fresh utterance starts a
new turn. A second overload before that turn, four seconds without a
usable boundary or media already stale at intake closes the call.
Recovery leaves the original freshness and queue limits in place.

The signed replay checks that discarded speech cannot start an action,
that VANCE can ask for a repeat and take a fresh question, and that late
carrier input and repeated overload still close the call. Speech
recognition recovery leaves earlier accepted work in its durable state.
The first new recovery case failed on the previous wheel because the
call closed before the remainder of the request could be sent. Thirteen
focused tests passed from final source and the byte-matching packaged
build, including the separate idle deadline check and seven existing
status cases. Ruff, targeted typing and the package identity check passed.

The packaged native probe used pinned PCMU, Vosk and Windows speech with
an injected 1.15-second pause in the first native feed. One fully graded
call submitted the exact repeat prompt and accepted the next clock
question. The saved transcript contained only that fresh question. The
playback bytes matched both native renders and the fixture recorded zero
actions or provider requests. One earlier run reached both replies but
the test incorrectly required the word “repeat” in the Friend prompt.
Another run submitted the prompt, then closed on stale transport before
the new question. Maximum local socket lag was 108 ms on the graded
call and 2,397 ms on the transport failure.

Next measure the socket's authorization, playback and receipt reads on
the same complete native Calendar call to locate the sustained lag.
The experiment used local signed sockets and synthetic inputs. Physical
carrier playback and handset delivery remain open. The owner runtime
stayed disabled and spending was $0.

```powershell
$filters = 'decoder_backlog,stale_in_decoder_queue,late_media_reports,streamed_status,caller_can_interrupt_the_status_refresh,stream_revoke_during_synthesis' -split ',' | ForEach-Object { '-k'; $_ }
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -v test_pilot_bandwidth_voice @filters
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/asr-phone-recovery
$wheel = Get-Item .vance/wheels/asr-phone-recovery/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -v test_pilot_bandwidth_voice @filters
.\.vance\activity-env\Scripts\python.exe .vance/asr-phone-isolation.py --full
.\.vance\activity-env\Scripts\python.exe .vance/asr-phone-profiles.py
.\.vance\activity-env\Scripts\python.exe .vance/asr-phone-native-recovery.py
```

## Diagnose stale phone audio at the socket

The Bandwidth loopback report now records how many inbound frames the
socket processed, their maximum lag against the local sample clock, and
the recognition worker's existing queue, decode and failure counters.
These measurements distinguish audio arriving late at the speech loop
from audio delayed inside recognition. The local sample clock begins at
the stream's start event. Its lag estimate includes setup and socket-loop
delays and cannot measure handset-to-carrier latency. The report keeps no
audio, transcript or new durable records.

A media packet already passed the live grant check before its immediate
socket tick. VANCE reuses that check within the tick. Idle ticks, new
packets, conversation admission and playback retain their live checks.
The grant is read again on the next packet, without a timed cache.

A signed local test sends speech after a deliberately stalled media stream.
The report shows at least a second of local lag and the recognizer rejects
the capture before decoding a frame, starting a conversation turn or
proposing work. Revocation, recognition deadlines and the transport's
playback checks use their existing rules.

The timing investigation also found gaps in the synthetic carrier. It now
sends paced silence independently of the test's callback and receipt
checks. The marker-only fixtures time their stamps at socket intake and
retain original sample positions. The stale-media test and the native audio
probe use the untouched stream clock. The synthetic Calendar scenario
places the pause after “wait” within the waveform, so the test client's
receipt of “clear” cannot extend the silence before “Friday.”

In the handoff race, the delivery callback waits for the socket to observe
speech. A client write alone does not prove the caller's turn reached VANCE.
The reply markers use a different signal from the incoming words so this
test targets handoff and turn handling. The separate echo cases still test
returned playback and overlap. Fixed-clock tests measure early release after
a backchannel. The real-time socket test checks that the reply waits, plays
once and does not clear the call or create a new turn for “mm-hm.”

All 12 focused cases passed from source. The exact wheel passed 11
on its first run and 79 component checks. The remaining wheel case
timed out waiting for the clear during a Calendar progress reply and
passed on immediate repeat. The wheel's 155 runtime files matched
source byte for byte. All results are from local tests.

The packaged native Vosk and Windows synthesis probe still closed on
stale recognition during its first utterance. The socket reported up to
517 ms of local media lag. The rejected recognition feed waited 1,000 ms
in the worker queue and reached 1,124 ms of age before decoding. The
longest decoded feed took 561 ms. No conversation turn or Calendar action
started. Next, replay the same synthetic PCMU input through the decoder
and the signed socket and isolate the queue buildup before changing
endpoint or freshness limits. Carrier playback and the physical handset
remain unverified. The owner runtime stayed disabled and spending was $0.

```powershell
$suite = @(
    'test_late_media_reports_capture_lag_before_any_action',
    'test_reply_ready_during_backchannel_resumes_without_a_clear',
    'test_reply_ready_during_caller_speech_stays_off_wire',
    'test_streamed_correction_after_backchannel_keeps_exact_calendar_approval',
    'test_streamed_correction_and_calendar_receipt_use_the_bound_rcs_thread',
    'test_streamed_correction_clears_playback_and_keeps_exact_calendar_approval',
    'test_streamed_progress_is_withdrawn_if_work_finishes_during_synthesis',
    'test_delivered_rcs_handoff_stays_on_the_call_if_the_thread_was_revoked',
    'test_streamed_handoff_does_not_close_a_newer_voice_turn',
    'test_streamed_handoff_keeps_the_call_open_on_failed_delivery',
    'test_stream_revoke_during_synthesis_drops_all_late_audio',
    'test_backchannel_release_needs_stable_words_and_decoded_quiet'
) | ForEach-Object { 'test_pilot_bandwidth_voice.BandwidthVoiceTests.' + $_ }
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
foreach ($case in $suite) { .\.vance\activity-env\Scripts\python.exe -m unittest -v $case }
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-cadence-final
$wheel = Get-Item .vance/wheels/voice-cadence-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
foreach ($case in $suite) { .\.vance\activity-env\Scripts\python.exe -m unittest -v $case }
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_recognition_worker test_pilot_phone_echo test_pilot_voice_interruption test_pilot_voice_endpoint
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off
```

## Recover a changed status at final phone playback

The streamed Bandwidth host already rechecked a status during synthesis
and before each audio submission. A later change could withdraw the old
audio and leave the caller without a reply. Signed loopback fixtures
reproduced that silence before the first frame and after a partial reply.

If the same call and turn still have a current status, the host can
synthesize it once more at the final audio check. It uses the saved
result and current voice settings without another model or Google call.
If audio was already submitted, the host clears the transport and
introduces the replacement with “Update.” A further evidence change
withdraws that replacement. The host keeps track of resumed caller
speech during synthesis. A new caller turn or a revoked session
prevents playback of the earlier turn's replacement.

The loopback verified that a Calendar result completing before the
first frame used only the new audio. Completion mid-reply cleared the
old preview and submitted the new result. Two successive evidence
changes produced no audio and no third render. When the caller spoke
during replacement synthesis, the loopback received only the next
question's reply. The Calendar action remained verified. These
checks distinguish audio submission and clear frames from handset
playback. Physical hearing remains unverified.

The earlier candidate passed 325 selected source regressions. Its broad
wheel run exposed the caller-priority case and hit failures in eight
existing timing-sensitive loopbacks. The last change records the caller's
speech activity at socket intake, even if the capture finishes before the
replacement renderer returns. The status fixtures synchronize on that
intake, model synthetic packet times at the socket, and wait for their
bounded synthesis worker before deleting temporary SQLite state. All
seven focused cases passed from final source and the exact wheel.
All 155 packaged runtime paths matched source. Lint, formatting, typing,
compilation and dependency checks passed. Eight existing timing-sensitive
loopbacks still failed in the final wheel replay. Three of those also
failed on the previous wheel. The broader timed suite remains open.
The owner runtime stayed disabled, protected carrier evidence matched,
and spending was $0. The live handset still needs outbound authorization.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_bandwidth_voice -k streamed_status -q
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_bandwidth_voice.BandwidthVoiceTests.test_caller_can_interrupt_the_status_refresh -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-final-status-release
$wheel = Get-Item .vance/wheels/voice-final-status-release/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_bandwidth_voice -k streamed_status -q
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_bandwidth_voice.BandwidthVoiceTests.test_caller_can_interrupt_the_status_refresh -q
```

## Refresh again after Bandwidth authentication

A waiting status used to be checked when the worker reserved its SMS
attempt. The configured Bandwidth path could then wait for OAuth. The
prior build posted an in-progress reply after the work had verified
during that wait. A receipt-loss fixture also posted part of an older
status after the first part had already been submitted.

The configured Bandwidth client now rechecks the saved status after
OAuth, immediately before its message POST. Before any part has been
submitted, a stale reservation is retired and the current result is
queued on the same route and deadline. If a prefix has already been
submitted, the check retires the unsent suffix and keeps the prefix's
submission and callback evidence. The transaction releases the current
local reservation before any POST for that part. The check uses the
journal and makes no model or Google request.

The two configured transport fixtures passed. Work completed during
OAuth in the first case, and only the refreshed Gmail status reached the
fixture handset route. Duplicate signed callbacks left each replacement
part delivered. In the second case the saved receipt disappeared during
OAuth. The already submitted prefix accepted its delivery callback,
and a callback for the retired suffix was refused. The suppressed
attempt did not consume a trial reservation. These checks used local
provider fixtures.

The full source suite passed 1,198 tests with two opt-in skips. The
exact wheel passed 299 tests and both new cases passed four more
wheel runs. The previous wheel reached the stale POST in both cases.
All 155 runtime files matched source. Lint, formatting, compilation,
dependencies and targeted Store and privacy typing passed. The
configuration module reports the same three existing typing diagnostics.
The owner runtime stayed disabled, the protected carrier evidence
matched and spending was $0. The outbound HTTP 403 still gates the
live handset round trip.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/oauth-status-final
$wheel = Get-Item .vance/wheels/oauth-status-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$suite = 'test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_privacy test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_service test_pilot_reply_evidence test_pilot_policy test_pilot_voice_service' -split ' '
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.config as c; assert '.whl' in c.__file__; unittest.main(module=None)" -q @suite
```

## Keep private tasks out of the text overview

The earlier SMS `STATUS` and `HELP` commands listed rows from the
local operator's task view. The signed Bandwidth fixture reproduced
a private task ID in an already queued overview. The old package
passed that text to the model history and to the fixture carrier.

Bare `STATUS` now lists up to four normal actions in the authenticated
account's current epoch. It uses the same visibility check as detailed
status. In Company it points to `HOME STATUS` with a draft ID. `HELP`
describes the commands without listing tasks. The local operator view
still carries the detailed audit.

Before carrier submission, the worker refreshes a queued overview
against the original turn and current task state. The signed fixture
replaced a legacy reply before its first submission and replaced a
second overview after its target was cancelled. The matching fixture
delivery callback verified that second replacement. The archived
transcript remains available locally. Model history uses the existing
journal reference in place of both old and new overview text.

The presence fixture checked current ordinary work, private home
review, an older account epoch and a separate account. Detailed home
status was available in the appropriate context. Source and the exact
wheel each passed 203 tests. Both regressions passed four times from
the built package. Lint, formatting, compilation,
dependency checks and all 155 runtime path comparisons passed. Targeted
mypy reported the same existing engine diagnostic in both versions.

```powershell
$wheel = Get-Item .vance/wheels/text-status-overview/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_presence test_pilot_bandwidth_integration test_pilot_context_handoff test_pilot_revisions test_pilot_messages test_pilot_rbm_runtime test_pilot_readiness test_pilot_service test_pilot_profile_threads
```

Evidence is local fixture only. The owner runtime stayed disabled,
the protected SMS evidence hashes matched, and spending was $0.
Live handset testing still depends on Bandwidth Build send eligibility.

## Short spoken Calendar confirmations

A saved Calendar creation or update in a voice status reply opens with
“Google Calendar last confirmed” and gives the action, event name and full
local time window. It speaks the weekday and month in full. Both ends share
the meridiem and zone when those are the same for a single day. Across noon,
midnight or a daylight-saving change, it gives the parts needed to distinguish
the endpoints. If invitations are involved, the exact attendee list and the
unconfirmed invitation delivery remain part of the reply.

The receipt still must match the requested operation, event ID, calendar,
summary, start, end and attendees. Channel wording and voice preferences
remain independent. Text delivery keeps its existing exact receipt. The
saved activity keeps provider identifiers, the receipt timestamp, and
structured event details. Browser playback, signed phone result and carrier
stream submission keep their existing revalidation of the selected action.

The comparison repeats the
[signed Calendar conversation](voice-listening-evaluation.md#a-full-calendar-correction-and-follow-up)
under the same synthetic request, exact SMS review, Friday event and fixture
provider. It compares received audio sample counts with the preserved
`50f49de` run. Real Vosk and Windows SAPI run locally. No owner provider
requests or spending are involved.

Across four calls (analysis off and scripted cadence on, each from source
and wheel), all four kept the exact approved outcome and matching follow-up
text. The complete neutral status went from 145,832 to 77,112 μ-law samples,
or 18.23 to 9.64 seconds at 8 kHz. The scripted cadence version went from
19.91 to 10.48 seconds. First WebSocket submission for the new result was
928 ms median and 952 ms p95 (n=4). This measures local send timing and
audio duration. Human hearing and carrier playback still need verification.
The new private player is `.vance/short-receipt-phone-wheel/listener/index.html`.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_receipts test_pilot_reply_evidence test_pilot_quick_replies test_pilot_profiles test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_bandwidth_integration -q
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --source source --model .vance/assets/vosk-model-small-en-us-0.15 --listener-output .vance/short-receipt-phone-new
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/short-calendar-voice
$env:PYTHONPATH = '.vance/wheels/short-calendar-voice/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --listener-output .vance/short-receipt-phone-wheel-new
```

## Refresh before text dispatch

A queued work-status text keeps the task selected by the authenticated
turn. The outbox reads that same task again under the dispatch transaction.
The text uses the current local state and receipt. This check shares the
contact, account, conversation and transport authorization boundary. No
extra model call or provider lookup is needed.

If a waiting reply differs from the current rendering before its first
dispatch, the worker retires the old batch and queues one freshly rendered
batch. The replacement keeps the original deadline and route. Older
queued replies use their saved presentation record. A missing iMessage
binding blocks the replacement. Pacing counts only attempts that cross
the existing dispatch boundary.

If a multipart submission has begun and its status changes, the worker
retires the unsent suffix. The issued prefix keeps its operation ID and
delivery evidence. The recipient may have seen that prefix. A new status
request can produce a complete current reply.

The signed Twilio fixture held a status during quiet hours, reopened the
SQLite store, and sent the verified Gmail result when contact resumed.
The Bandwidth fixtures exercised replacement before the first part,
and retirement after the first part. A stale callback could not mark a
retired operation delivered. The bound iMessage fixture changed the
task during endpoint resolution and sent the refreshed result once.
A missing source binding produced zero SMS fallback attempts. The
four cases reproduced stale behavior on `64c4fe5`. A separate fixture
detected a late Google disconnect and produced zero sends.

The final full run passed 786 tests with two existing scheduler skips.
All 152 packaged checks passed, including 16 extra transport repeats.
Ruff, formatting, Store typing, compilation, dependency and package
checks passed. An earlier run and one repeated voice-analysis fixture
used default speed while a previous sidecar was still closing. An
injected cleanup delay reproduced the fallback on the untouched baseline.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_service test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_messages test_pilot_voice_service test_pilot_reply_evidence test_pilot_context_handoff test_pilot_privacy -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/text-status-dispatch
```

These are signed transport and synthetic delivery fixtures. Owner runtime
remained disabled and spending was $0. The real handset needs Bandwidth outbound
authorization. Native iPhone messaging needs a trusted Mac route or
approved RCS access.

## Refresh before local playback

The shipped browser advertises `vance-status-playback-v1` when it opens its
authenticated socket. A resolved status gets a one-use playback offer for
the active request and generation. The offer carries no prepared wording.
The browser asks for playback before displaying or speaking the result.
The host reads the exact previously selected task, refreshes its evidence,
and rechecks the session, generation and conversation context. Older
loopback clients receive a refreshed reply directly as their usual reply
frame. Ordinary replies use the immediate path.

An offer cannot be acknowledged as played. Once the refreshed text is
released, the existing browser acknowledgment still saves only the played
prefix. Stop fences a pending offer without cancelling work. Lease or
receipt changes appear in the refreshed status. Revoked sessions release
no pending wording. This check recorded zero extra model calls and provider
requests.

The real loopback WebSocket fixture covered a pending status that verified
before playback, an incorrect request ID, duplicate and late requests,
receipt loss and Google revocation. A packaged legacy client received the
updated status in its normal reply frame. Eight browser source suites
passed through the existing Node REPL.
In three muted, isolated Chrome samples an installed local speech engine
started on the refreshed Calendar result. All three journals matched the
observed played prefix. A fourth sample stopped while the offer was held
and produced zero speech calls or played acknowledgments. Server refresh
took a median of 4.775 ms and a nearest-rank p95 of 5.021 ms over the three
starts. The fixture intentionally held the browser request, so the recorded
browser round trip includes that hold. This is browser and engine event
evidence. Physical audio and listener timing remain open.

The optional voice-analysis speed fixture now waits for previous cleanup
between captures. It checks adaptation after a new fixture capture is
eligible. It passed with 900 ms deliberately added to each of two
inter-capture cleanup intervals. Runtime cue cleanup and fallback are
exercised separately.

The full pilot passed 787 tests with two existing scheduler skips.
All 140 focused tests and 147 packaged tests passed. The package run
includes seven extra loopback repetitions. Ruff, formatting, typing,
compilation, dependencies and build passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_local_voice test_pilot_voice_analysis test_pilot_voice_service test_pilot_reply_evidence test_pilot_context_handoff test_pilot_privacy test_pilot_messages test_pilot_bandwidth_integration -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/local-status-playback
node ops/test_voice_timing.mjs
```

## Matched local model check

The same signed CPU runtime and Qwen3-4B ran six shared voice text-input turns
with the original full catalog, the same response schemas and updated instructions
and history projection. The email draft, exact recipient correction, fresh
Calendar proposal and both saved-result turns passed. The previous code passed
4/6, the factored catalog passed 3/6 and this revision passed 5/6. Each is a
single run. The greeting hit its 60-second deadline on all three. The current
run waited for the active slot to become idle before submitting the next turn.

The verified Calendar lookup took 20.899 s from input to reply text. The
uncertain follow-up took 14.096 s. Qwen selected `task.status` twice and the
host resolved the same task in its current state. The audit matched both
transcripts against the journal, found the earlier busy interval in the stored
transcript and confirmed it was absent from the model history. It checks all
six corresponding response schemas and 69 archived source hashes. The model
wrapper exited successfully and released its port after six actual requests.

This check uses fixture Calendar receipts and text input. Next repeat the
status requests with unseen phrasings and across repeated runs, and work on
model cold-start latency before repeating the prepared-audio scenario. The
Bandwidth outbound 403 still prevents a verified handset reply. Live Hume,
phone, native iPhone messaging, crew demonstrations and all three batch
acceptance gates remain open.

## Reproduction

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_status_benchmark test_pilot_reply_evidence test_pilot_voice_service -v
```

The Calendar benchmark runs a saved result, preserves its real fixture text in
the transcript, changes the task to uncertain and checks the next reply against
the journal. Both SMS and local voice run this with injected, explicit tool
decisions. An additional replay injects the exact unsupported model prose into
both channels and checks that no interval is shown. The signed-phone fixture
checks provenance on a host-rendered reply. A browser acknowledgment test checks
provenance when playback stops before the complete text has been heard.

The expanded regression passed 292 tests in 284.218 s on 19 modules. It covers
the command above plus `test_pilot_catalog_layout`, `test_pilot_reasoning`,
`test_pilot_reply_benchmark`, `test_pilot_context_handoff`,
`test_pilot_intake_settings`, `test_pilot_privacy`, `test_pilot_profiles`,
`test_pilot_profile_threads`, `test_pilot_local_voice`, `test_pilot_voice_intake_time`,
`test_pilot_voice_worker_storage`, `test_pilot_voice_contention`,
`test_pilot_calendar_plan`, `test_pilot_google`, `test_pilot_sms_parts` and
`test_pilot_bandwidth_integration`. A separate SQLite check opened a fixture with
the earlier schema and confirmed the additive migration kept the original receipt
and normal dialogue. Lint, format, compile and dependency checks passed. Seven
edited source modules passed targeted mypy; the `engine.py` check retains the
same pre-existing `isinstance` argument diagnostic as the baseline.

Private `profile-journal-history-projection.py` runs the model comparison.
`audit-journal-history-projection.py` verifies the archived sources, request
schemas and history evidence. Raw attempts remain in `.vance` with the earlier
catalog results. No owner configuration, provider writes, microphone or cost
was involved.
