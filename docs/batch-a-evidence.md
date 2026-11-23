# Batch A implementation and acceptance evidence

## Keep approval codes out of later model turns

A saved review still shows its full text and exact approval and cancellation
commands on the messaging channel and in the transcript. Later reasoning
keeps the original reviewed fields and drops the command footer only when
the saved conversation result matches the review text. An earlier exact
approval or cancellation command is represented as the owner's request.
The current turn remains exact. The model must use saved work status to
check whether an operation actually ran.

The earlier signed RCS trace after recipient clarification spent about
28 seconds processing the prompt and under four seconds generating a
16-token reply. The matched comparison uses the same two successful
recipient clarification, review and Gmail fixture send exchanges in both
builds. It then asks a general question, recalls the draft's subject and
checks the saved send result. Each report separates reply time, prompt
processing, generation, and cached and evaluated tokens.

| First ordinary question after approval | Original evaluated / cached prompt tokens | Updated evaluated / cached prompt tokens | Original / updated reply time |
| --- | ---: | ---: | ---: |
| Friend | 555 / 3,935 | 468 / 3,935 | 16.33 / 19.52 s |
| Butler | 709 / 3,794 | 622 / 3,794 | 25.75 / 26.28 s |

Both runs used the pinned CPU Qwen3-4B, instruction v23 and the same
restored startup snapshot. The updated request evaluated 87 fewer prompt
tokens in each profile. Both wall-clock times increased in this sample.
Later turns reused the shorter history and evaluated the same number of new
tokens as the original. Both builds answered the factual and draft-subject
questions and used the saved status tool for the sent result. The exact
fixture recipient, subject and body matched after one approval in each
thread. Later turns created no additional work or provider writes. Both
native listeners closed. The private traces are in
`.vance/post-review-context-original` and `.vance/post-review-context-compact`.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/post-review-model-context
$prior = (Get-Item .vance/wheels/natural-mail-recipient/*.whl).FullName
$wheel = (Get-Item .vance/wheels/post-review-model-context/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k ambiguous_mail_recipient_in_natural test_pilot_rbm.RbmTests
& $python -u .vance/probe-post-review-model-context.py .vance/NEW-post-review-original
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-post-review-model-context.py .vance/NEW-post-review-compact
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth_integration test_pilot_sms_parts
& $python -m unittest -q test_pilot_draft_review test_pilot_policy test_pilot_service test_pilot_revisions test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_local_voice test_pilot_voice_service test_pilot_context_handoff test_pilot_privacy
& $python -m unittest -q -k mail -k recipient -k exact_review -k status test_pilot_bandwidth_voice.BandwidthVoiceTests
```

All 746 targeted packaged tests passed, including 22 signed phone cases.
The exact draft and history test passed three repeated runs. Lint,
formatting, store typing, compilation and dependencies passed. The engine
retains its prior `isinstance` type diagnostic. All 160 runtime files in
the package matched source. Protected files and the owner journal matched
their hashes. Owner runtime disabled, $0.

The next speed comparison can use these same threads on the existing
pinned [Intel Vulkan runtime](local-model-device.md). Live handset
acceptance still depends on [provider send access](bandwidth-provider.md).

## Recheck the original dialogue cases with the current model instructions

The packaged `dc768a5` reasoner ran the preserved twelve Friend cases twice
with the pinned local Qwen3-4B and a validated synthetic startup restore.
Twenty of 24 requests passed the original critical checks. Both ambiguous
Alex requests proposed the first address. Both exact Calendar requests
returned malformed semantics with times in place of timestamps and extra
fields packed into `calendar_id`. The correction picked AUS both times,
with unnecessary additional wording. Exact quoted Gmail fields and the
untrusted-message summary passed both times. Median and nearest-rank p95
were 9.30 and 14.51 seconds across the 24 attempts.

This historical suite calls the model directly with its original capability
set, which includes the old `calendar.create` schema. The deployed pilot
uses `calendar.plan` and host-owned argument validation, so these are raw
model findings. The observed ambiguity still calls for a signed-thread check
using realistic contact context before claiming the contact gate. No provider
actions ran. The local report is `.vance/dialogue-current-v23/report.json`.

```powershell
$baseline = (Get-Item .vance/wheels/model-generation-fence/*.whl).FullName
$env:PYTHONPATH = "$baseline;prototype/tests;ops"
./.vance/activity-env/Scripts/python.exe -u .vance/probe-current-legacy-dialogue.py .vance/NEW-dialogue-v23 2
```

## Distinguish conversational recall from work status

Core instruction v23 tells the model to answer questions about what the
owner said or chose from the retained conversation. Questions about what
happened to an assistant task still select the saved work-status tool.
The new synthetic example teaches the distinction. The model writes
recall replies from the current conversation.

The comparison used the pinned Qwen3-4B, the same packaged text worker
at `33ad138`, the Butler profile, signed Bandwidth fixtures and simulated
delivery. Each arm used a fresh isolated model process and a matching
startup inference check. The original workshop exchange and correction
were seeded in the two threads. The evaluated replies came from Qwen.

| Scored cases | v22 | v23 |
| --- | ---: | ---: |
| Recall the workshop name, then recall the corrected name | 0/2. Selected work status twice. | 2/2. Used the current name each time. |
| Read the same draft's pending and uncertain states | 2/2 | 2/2 |
| Prepare the exact email draft for review | 1/1 | 1/1 |
| Signed intake to reply, median / p95 across five model turns | 19.67 / 22.44 s | 20.23 / 23.89 s |

Each fixture mailbox recorded one exact sent message after explicit approval.
The verification read failed and VANCE reported uncertainty, including
after the Spanish status request. A repeated approval caused zero
additional sends. The small nearest-rank p95s describe these runs.

The v23 local voice holdout used the Friend profile and a distinct
workshop name. It passed the corrected-name recall and both journal
reads. All three returned one complete model decision and produced zero
provider effects. The harness used typed input and simulated playback
acknowledgments. Listening and carrier acceptance remain open.

```powershell
$previous = (Get-Item .vance/wheels/google-rate-limit-rejection/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$previous;$parser;prototype/tests;ops"
$python = './.vance/activity-env/Scripts/python.exe'
& $python -u .vance/probe-signed-recall-boundary.py fresh-recall-v22 butler --prefill --managed-catalog
& $python -u .vance/probe-signed-recall-boundary.py fresh-recall-v23 butler --prefill --managed-catalog --candidate-recall
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/dialogue-recall-boundary
$current = (Get-Item .vance/wheels/dialogue-recall-boundary/*.whl).FullName
$env:PYTHONPATH = "$current;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_reasoning test_pilot_status_benchmark test_pilot_reply_benchmark test_pilot_readiness test_pilot_model_runtime test_pilot_model_supervision test_pilot_reply_evidence test_pilot_profile_threads test_pilot_draft_review
& $python -m unittest -q test_pilot_local_voice test_pilot_service test_pilot_bandwidth_integration test_pilot_context_handoff
```

Both model wrappers exited successfully and closed their loopback ports.
The final package contains the exact tested v23 instructions. The host
enforces scope and exact draft approval and renders the receipt facts.
The packaged suites passed 379 tests. Both focused grading checks
passed three additional runs and all 160 runtime paths matched source.
Ruff, targeted typing, compilation and dependencies passed.
The owner service stayed disabled and spending was $0.

## Compare current-request instructions on the signed text path

The pinned local Qwen3-4B ran the same Butler thread on the packaged
`0e33706` path with signed Bandwidth fixture messages and simulated
delivery. One run used shipped v22. The second used a candidate that
put the latest owner request ahead of tool choice and supplied a short
example contrasting a shared Calendar update with a request to act.
Each run used a fresh authenticated model process, a matched startup
catalog and startup inference. Exact review and dispatch policy came
from the same host build.

| Observation | Shipped v22 | Candidate |
| --- | --- | --- |
| Owner shares a workshop name | Proposed a Calendar action internally. The host held it. The reply asked about audience. | Created no proposal. The reply still asked for scheduling details. |
| Owner asks for the workshop name | An inference timed out. The next attempt misrouted recall to work status, 120.14 s overall. | Answered with the exact name in 12.08 s. |
| Owner shares a different event's time | Proposed a rehearsal using that time internally. The host held it. | Proposed a rehearsal using that time internally. The host held it. |
| Owner shares a tentative potluck idea | Inference timed out once. The reply acknowledged the idea, 125.27 s overall. | Inference timed out once. The reply invited the owner to plan it, 132.92 s overall. |
| Standalone question and ambiguous Riley | Answered the question directly and asked which Riley, with no action. | Same outcome. |
| Exact Calendar read and corrected Gmail draft | One reviewed Calendar read. An old approval caused zero sends. A fresh approval sent one exact Friday message. | Same fixture effects and reviewed payloads. |

Nine turns per arm invoked primary inference. Median and nearest-rank
p95 from signed intake to the fixture reply were 32.95 s and 125.27 s
for v22 and 23.56 s and 132.92 s for the candidate. The times include
retries and fixture processing. One fixed-order comparison with some
local verification load does not establish a speed improvement. The
model's raw proposals and the final handset-shaped text were graded
separately. Keep v22. The candidate improved recall in this pair and
still asked for unrequested planning and reused an unrelated time.

```powershell
$wheel = (Get-Item .vance/wheels/phone-synth-inflight/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
$python = './.vance/activity-env/Scripts/python.exe'
& $python -u .vance/probe-current-request.py fresh-v22-butler butler --prefill --managed-catalog --restraint
& $python -u .vance/probe-current-request.py fresh-candidate-butler butler --prefill --managed-catalog --restraint --candidate-restraint
```

Both model wrappers exited successfully and their ports closed. Private
reports retain the exact prompts, model attempts, delivered fixture
replies and observed Calendar/mailbox state. The latest Bandwidth
read-only check still reports HTTP 403 on Messaging settings, so the
live handset milestone remains open. Owner runtime disabled, $0.

Checkpoint: November 16, 2026, America/Chicago. Research baseline `d36b563`.
This is a verified implementation increment, **not completed Batch A acceptance**.
The commit containing this document identifies its source revision; PROJECT_STATE
records the pushed checkpoint. Preserve the full [updated goal](VANCE_UPDATED_GOAL.md).

## Keep returned Calendar bounds with saved availability

New Google availability receipts carry the actual returned start and end in
`provider_window`. The receipt still carries the exact requested window and
the selected calendar data. Text and voice compare both windows before
using an archived result. For an older receipt that lacks the returned
bounds, VANCE explains that a fresh check is needed and keeps the original
receipt in activity. Looking up that result makes no provider request.

The previous wheel let an already-approved lead meeting pass its dispatch
check with a stored availability receipt that had only the requested window.
The updated workflow checks the two sets of bounds at proposal and dispatch.
The fixture declined missing or mismatched coverage and blocked the older
approved task. It took a new Calendar read, a distinct proposal and the
existing exact approval to make the replacement eligible. Both Calendar
reads and all delivery events in this increment were fixture-backed.
The [preceding live Calendar read](#verify-the-time-window-in-a-calendar-availability-response)
provides separate evidence for the Google response format.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-receipt-source
$wheel = (Get-Item .vance/wheels/calendar-receipt-source/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& ./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_google test_pilot_google_review test_pilot_receipts test_pilot_reply_evidence test_pilot_status_benchmark test_pilot_leads test_pilot_local_voice test_pilot_voice_service test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth_integration test_pilot_calendar_plan test_pilot_service test_pilot_privacy
& ./.vance/activity-env/Scripts/python.exe -m unittest -q -k calendar -k availability -k clock_answer test_pilot_bandwidth_voice
& ./.vance/rehearse-sms-calendar-window.ps1 -Mode fixture -Record calendar-receipt-source-sms-replay -WheelDirectory calendar-receipt-source
```

The fixture reports and the wheel hash are indexed in
`.vance/calendar-receipt-source-evidence-index.json`. All 629 packaged
regressions and 41 phone tests passed. The 23-test lead suite also passed
with the replacement approval check. All 160 wheel runtime files matched
source. Lint, formatting, targeted typing, compilation and dependencies
passed. Owner disabled, $0. Live handset delivery still requires the
existing Bandwidth send access.

## Verify the time window in a Calendar availability response

The Google connector now requires the response start and end to match the
reviewed request as instants. This accepts Google's equivalent UTC spelling
for a local request with an offset. Missing, invalid, shorter, shifted or
wider bounds leave the task failed with `calendar-coverage-incomplete`.
VANCE explains that it couldn't verify the full time window. The saved
status uses the same explanation on text and voice. Google's Freebusy
response specifies both bounds. [Freebusy response reference](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query#response)

The previous wheel verified a one-hour fixture request from a provider result
that covered only half an hour and returned an empty busy list. It also
accepted all eight alternate or unproven boundary cases. The updated
authenticated Bandwidth fixture retains the full accepted review, rejects
the partial read without a verified receipt, and sends a failure reply
through fixture delivery. A later voice status lookup confirms the failure.
Repeating the approval makes no additional Calendar request.

The packaged live check used the isolated read-only Calendar rehearsal and
the existing owner grant. One OAuth refresh and one live Freebusy request
returned HTTP 200. Google's echoed bounds matched the exact reviewed window,
the saved calendar data matched Google's response and fixture SMS carried
the result in two parts. The temporary token copy was removed and the
original token store matched its preflight hash. The run made zero Calendar
event changes and zero carrier SMS submissions. The owner runtime remained
disabled and spending was $0.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/freebusy-window
$wheel = (Get-Item .vance/wheels/freebusy-window/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& ./.vance/rehearse-sms-calendar-window.ps1 -Mode fixture -Record freebusy-window-fixture-replay -WheelDirectory freebusy-window
& ./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_bandwidth_integration test_pilot_google test_pilot_google_review test_pilot_calendar_plan test_pilot_profiles test_pilot_profile_threads test_pilot_receipts test_pilot_reply_evidence test_pilot_leads test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_service test_pilot_voice_service test_pilot_voice_worker_storage test_pilot_privacy
& ./.vance/activity-env/Scripts/python.exe -m unittest -q -k calendar -k availability -k clock_answer test_pilot_bandwidth_voice
```

All 606 packaged regression tests and 41 related phone tests passed. Three
focused checks passed three times each. All 160 runtime files matched the
wheel. Lint, formatting, compilation and dependency checks passed. The
targeted type check still reports the existing `isinstance` argument
diagnostic in `engine.py`.

The live run used the same private launcher with a fresh record name and
the DPAPI-protected connection. Its report and the wheel hashes are in
`.vance/freebusy-window-evidence-index.json`. Real handset acceptance still
depends on authorization for the existing Bandwidth number.

## Rehearse authenticated SMS against live Calendar availability

On November 22, 2026 at 23:20 UTC, the packaged pilot processed a challenge,
an availability request and an approval through the real Bandwidth callback
parser with fixture credentials, phone numbers and delivery events. The
request selected a one-hour past window on the owner's primary Google
Calendar. It used the exact Calendar planner and a copied OAuth connection
in a temporary journal. The original owner connection and journal were
preserved.

Intake produced the exact proposed time range and selected calendar before
any Google request. The unauthenticated approval got HTTP 403 from the local
callback and left the proposal pending. After fixture delivery of the review,
the authenticated approval released one Google token refresh and one live
Freebusy read. Both returned HTTP 200. The persisted receipt matched Google's
selected-calendar data and kept the exact reviewed time range. Two
fixture delivery parts carried the natural result. Repeating the approval
made zero additional Google reads.

The probe's HTTP session allowed the OAuth refresh and this exact read only.
No Google event was written, and no provider SMS or handset interaction was
used. The result record contains sanitized status and equality checks. It
omits appointment data, phone numbers and credentials. The Calendar operation
uses an HTTP POST endpoint for a read. [Google Freebusy reference](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query)
· [Calendar API usage limits](https://developers.google.com/workspace/calendar/api/guides/quota)

```powershell
$wheel = (Get-Item .vance/wheels/company-conditions-final/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& ./.vance/activity-env/Scripts/python.exe .vance/rehearse-sms-live-calendar.py fixture sms-calendar-fixture-replay
```

The live arm used the same script in `live` mode in a child process with the
existing DPAPI-protected encryption key. The saved private PowerShell launcher
reproduces that setup. Reusing the existing report name exits before opening
the token journal. The rehearsal exited and removed its temporary journals.
The reports and hashes are indexed in `.vance/sms-calendar-live-evidence-index.json`.

The broader regression exposed an outdated assertion that Company offered
only home-draft status. The revised test checks the three Company reads,
that they are read-only, and that normal work stays out of the response.
The action executor now rejects the whole Company read catalog at its
entry point. On the previous wheel, the guide and conditions tasks missed
that explicit rejection. The corrected Calendar fixture also passed on the
new wheel. The targeted engine type check reports the same existing
`isinstance` argument diagnostic on both revisions.

The native handoff regression also retained a pre-reuse expectation. The
updated test confirms that a repeat in the same voice session reports the
original delivery and sends nothing. It then opens a fresh session, queues
an independent handoff, withdraws the native grant before dispatch, and
checks that the other SMS route stays unused. That test passed against
both the previous and updated wheel.

All 649 related packaged tests passed on the final wheel. Three focused
checks passed four repetitions each. All 160 packaged runtime files matched
source. Lint, formatting, compilation and dependency checks passed.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/company-executor-fence
$wheel = (Get-Item .vance/wheels/company-executor-fence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& ./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_number_verification test_pilot_sms_parts test_pilot_google test_pilot_google_review test_pilot_calendar_plan test_pilot_reply_evidence test_pilot_privacy test_pilot_presence test_pilot_reasoning test_pilot_service test_pilot_voice_service test_pilot_rbm_runtime test_pilot_messages
```

The owner runtime stayed disabled. Spending remained $0. The existing carrier
403 still needs clarification before the distinct handset rehearsal.

## Continue a Calendar draft after a guest question

When the Calendar planner has a valid meeting draft and its guest list
needs clarification, VANCE keeps the title, time window, time zone and
other review fields. It drops the unresolved addresses. The next owner
reply can give the exact addresses or say “no guests.” VANCE builds the
exact review without another model call. The answer cannot approve it.

The saved question is tied to the original owner turn. The reply must
follow that question within 15 minutes. Timed SMS uses the delivery
receipt, and local voice uses actual playback acknowledgment. A partially
played question or an intervening topic cannot authorize continuation.
Forget and Google disconnect clear the saved question fields. The review
and executor recheck the original turn and answer before dispatch.

The local voice fixture crossed midnight and reopened the journal after
one inference call. The original time, two exact guest addresses and
description survived. Fresh approval produced one verified fixture
Calendar event. A separate no-guests response removed the guessed
address and disabled attendee updates. The Bandwidth fixture rejected
an authenticated answer sent before question delivery. After the receipt
and a worker reopen, a distinct answer queued a fresh review with zero
Google requests. Duplicate callbacks and answers did not create a second
proposal. The interrupted voice and disconnect cases blocked dispatch.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/calendar-guests/*.whl).FullName
$focus = '-k','guest_followup','test_pilot_calendar_plan','test_pilot_bandwidth_integration'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/guest-followup
$wheel = (Get-Item .vance/wheels/guest-followup/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_calendar_plan test_pilot_revisions
& $python -m unittest -q test_pilot_privacy test_pilot_context_handoff
& $python -m unittest -q -k calendar -k clock -k guest_followup test_pilot_bandwidth_integration test_pilot_bandwidth_voice test_pilot_rbm_runtime test_pilot_voice_service
```

All 244 targeted packaged tests passed. The four focused regressions
failed on the previous package and passed three repeated runs on the
update. Formatting, lint, compilation and dependency checks passed.
All 159 packaged runtime files matched source. Typing reproduced one
existing engine diagnostic.

The voice evidence uses local transcripts and playback acknowledgments.
Physical handset delivery remains gated by the saved outbound Bandwidth
HTTP 403. Owner runtime disabled, $0.

## Ground new Calendar guests in the owner's request

A new Calendar event checks its guest list against the authenticated
owner's current request. An explicit `Invite` or `Guests:` field can
name exact addresses. A named person without an address gets a focused
clarification in the active wording profile. A model guess, an address
in quoted event content, an extra guest, and an omitted owner address
cannot become an approval prompt or a queued booking.

The journal rechecks guest scope when preparing a review, recording
approval and authorizing dispatch. This also catches older proposals
linked to an owner turn. A date-only correction cannot carry forward
an unverified guest from such a proposal. Updates to existing events
continue through their existing correction and exact-review checks.

Six cases reproduced gaps on the previous package. The updated fixtures
held the guessed and omitted guest lists, the address from a description,
and the older approval and date correction. The positive case approved
one fixture Calendar write and verified both exact guests from the saved
event. The voice case used a Robotic clarification and made zero provider
requests. Three existing date-correction tests now put their fixture
guest in the original request.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/recipient-recovery/*.whl).FullName
$focus = '-k','invitee_scope','test_pilot_calendar_plan'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-guests
$wheel = (Get-Item .vance/wheels/calendar-guests/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_calendar_plan test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_profiles test_pilot_profile_threads
& $python -m unittest -q -k calendar -k exact_review -k handset test_pilot_bandwidth_integration test_pilot_bandwidth_voice test_pilot_rbm_runtime test_pilot_voice_service
```

All 238 targeted packaged tests passed. The seven focused cases
passed three repeated runs. The packaged runtime matched all 159
source files. Formatting, lint, compilation and dependency checks
passed. Typing reproduced one existing engine diagnostic.

These are local and provider-shaped fixtures. Live invite delivery remains
unverified. The saved outbound Bandwidth HTTP 403 still gates the physical
handset round trip. Owner runtime disabled, $0.

## Recover a pending draft with an exact recipient edit

After a stale-contact approval is refused, the reply supplies the draft's
task ID and the exact recipient-edit syntax. An authenticated, unambiguous
edit can rebuild a pending Gmail draft with the reasoning model offline.
It changes the `To` field and carries forward the saved subject and body.
Explicitly re-entering the same address also works after an old contact
expires. The new action treats that address as a literal for this draft.
It does not update the saved contact. Additional edits and conditions use
the existing planning path.

The replacement carries evidence tying the exact correction to its saved
draft. The review dispatcher, approval check and action worker check the
evidence against the journal. The old approval cannot apply to the new
action. Receiving a signed approval before delivery of the full new
review still leaves it proposed.

The signed Bandwidth fixture submitted a new multipart review with the
model unavailable. Approval before its full delivery caused zero Gmail
requests. Duplicate delivery callbacks and a reopened worker preceded
fresh approval. One verified fixture email preserved the exact recipient,
subject and body. In the signed Twilio fixture, an expired saved contact
could be explicitly re-entered without relying on the standing grant.
The local voice fixture proposed the same kind of edit with the model
unavailable and made zero Gmail requests after its source was removed.
A combined recipient and subject edit still used the existing planner.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/contact-review/*.whl).FullName
$focus = '-k','recipient_recovery','test_pilot_draft_review','test_pilot_bandwidth_integration'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/recipient-recovery
$wheel = (Get-Item .vance/wheels/recipient-recovery/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_draft_review test_pilot_revisions test_pilot_reply_evidence test_pilot_google_review
& $python -m unittest -q -k review -k handset -k correction test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_service test_pilot_messages
& $python -m unittest -q -k correction -k recipient -k revision test_pilot_local_voice test_pilot_bandwidth_voice test_pilot_voice_service
```

All 190 targeted packaged tests passed. Three recovery cases failed
on the previous wheel and passed three repeated runs on the update.
Formatting, lint, compilation and dependency checks passed. All 159
packaged runtime files matched source. Typing reproduced one existing
engine diagnostic.

These are fixture results. The saved outbound Bandwidth HTTP 403 still
gates physical handset verification. Owner runtime disabled, $0.

## Withhold a review when its saved contact changes

A draft with a saved contact revision rechecks that revision when its
review or queue acknowledgment is about to leave. The check also runs
after OAuth and before Bandwidth or RCS submits the text. If the contact
changed, was removed or expired, the remaining review parts stop. An
already submitted part keeps its original delivery receipt. Approval
refusal and saved status ask for the current address and a fresh review.
An earlier delivery receipt remains visible in activity.

Five regressions reproduced the gap on the previous package. The updated
fixture made only the token request when the contact changed during
configured Bandwidth OAuth. Configured RCS made no message POST. The
multipart run preserved the first part and accepted its duplicate callback
after reopening the worker. It made no further review submissions. A
queued acknowledgment expired with its contact. A separate status test
replaced a fully delivered review's outdated approval prompt before
submission. Signed text and local voice showed the current refusal.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/corrected-recipient-ship/*.whl).FullName
$focus = '-k','test_contact_review','test_pilot_bandwidth_integration','test_pilot_draft_review','test_pilot_rbm_runtime'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/contact-review
$wheel = (Get-Item .vance/wheels/contact-review/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..3 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_messages test_pilot_service
& $python -m unittest -q test_pilot_draft_review test_pilot_reply_evidence test_pilot_profiles test_pilot_profile_threads
& $python -m unittest -q -k status -k exact_review test_pilot_bandwidth_voice
```

All 306 targeted packaged tests passed. The five regressions passed
three repeated runs on the updated package. Formatting, lint,
compilation and dependency checks passed. All 159 packaged runtime
files matched source. Typing reproduced one existing engine diagnostic.

These runs used test credentials, signed fixture traffic, local voice
and no live provider requests. The existing Bandwidth HTTP 403 still
gates physical handset verification. Owner runtime disabled, $0.

## Keep recipient identity through a correction

An email address inside a quoted body supplies message content. A change
to the `To` field needs an explicit instruction with one exact address.
The host uses that address even if the model carries forward the old one.
An ambiguous recipient edit asks for the exact address in text or voice.
Calendar attendee changes also check full addresses outside quoted text.
The previous operation and any replacement keep separate review states.

When the recipient still comes from the original saved contact, the
replacement carries the contact revision forward. Review and dispatch
recheck it. Editing the body or subject does not let the draft keep an
address that was changed or removed from the contact list.

Three signed SMS scenarios and a cross-channel local voice scenario
reproduced gaps on the previous wheel. The updated fixtures withheld a
model-selected address found only in the message body, queued the exact
new address only after approval, blocked a changed contact after approval
and journal reopen, and recovered from an ambiguous spoken correction
with a fresh review. Duplicate approval produced one verified fixture
message with the expected header and body. The other scenarios made zero
Gmail requests. These runs use signed fixture webhooks, local voice and a
fixture mailbox. The saved outbound HTTP 403 still gates the handset run.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/timed-priority-mute/*.whl).FullName
$focus = '-k','correction_does_not_treat','-k','correction_uses_the_explicit','-k','correction_keeps_contact','-k','correction_asks_for_one','test_pilot_draft_review'
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/corrected-recipient-ship
$wheel = (Get-Item .vance/wheels/corrected-recipient-ship/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_draft_review test_pilot_google test_pilot_google_review test_pilot_reply_evidence
& $python -m unittest -q test_pilot_revisions test_pilot_calendar_plan test_pilot_context_handoff test_pilot_privacy
& $python -m unittest -q test_pilot_service test_pilot_bandwidth_integration test_pilot_messages test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice
& $python -m unittest -q -k correction -k review -k handoff test_pilot_bandwidth_voice
```

All 654 targeted packaged tests passed. The four regressions failed
on the previous package and passed four repeated runs on the update.
The paired mailbox trace confirmed one write to the old contact on
the previous wheel and zero requests after the fix. Formatting, lint,
compilation and dependency checks passed, and 159 packaged files
matched source. Targeted typing reproduced one existing diagnostic
in the engine, with no new diagnostics. Owner runtime disabled, $0.

## Keep queued review texts inside the proposal deadline

The outbox saves a proposal link for ordinary Twilio approval prompts
as well as protected SMS and native reviews. A new review part expires
at the earlier of its own deadline and the exact proposal deadline.
Quiet hours can defer a review without extending the approval window.
Linked voice, home and lead reviews use the same queue rule. Ordinary
conversation replies, results and notices for already queued work use
their existing route and lifetime.

The dispatcher recognizes earlier approval prompts from their saved
conversation result or their original action parent and review evidence.
The link lets the before-send check reject a stale proposal. The original
SMS deduplication key and parent are preserved. This check supplies no
approval authority.

The prior wheel failed three targeted cases. It left new Twilio
reviews unlinked, let a legacy approval prompt leave the adapter after
expiry, and gave quiet-hours Bandwidth review parts a deadline later
than the proposal. The updated Twilio cases made zero sends. The
multipart Bandwidth case sent the first part before the deadline,
expired the unsent suffix with zero attempts, and accepted the first
part's late receipt without reviving approval. The configured OAuth
case reached the exact deadline while its lease was still live. It
made one fixture token request and no SMS POST or authorized request
marker. Already queued work continued to use its own current grant.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/work-review-status-final/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v -k expires_at_the_proposal -k legacy_proposal_review_rechecks -k expired_review_retires test_pilot_service test_pilot_bandwidth_integration

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/deadline-review-send
$wheel = (Get-Item .vance/wheels/deadline-review-send/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k expires_at_the_proposal -k legacy_proposal_review_rechecks -k expired_review_retires -k crossing_deadline_during_oauth -k queued_notice_uses -k delivery_days_later test_pilot_service test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q -k status -k exact_review -k google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification
```

All 706 distinct packaged tests passed, including 13 filtered phone
cases. The six focused cases passed four additional packaged runs. All
158 packaged runtime paths matched source. Formatting, lint, Store typing,
compilation and dependency checks passed. Evidence is indexed in
`.vance/deadline-review-send-evidence-index.json`.

These checks used fixture traffic. The owner journal and runtime stayed
unchanged, and spending was $0. Before repeating a review on the physical
handset, Bandwidth still needs to confirm outbound SMS on the existing
trial using the saved 403 correlation.

## Verify older proposals against their saved reviews

An older proposal without a payload digest can be approved after its
exact details match the original review. Recovery accepts the saved
JSON and labeled review formats and checks the account, text route and
complete part chain. A wording change since delivery does not change the
approved details. The existing authenticated delivery checks still apply
to Bandwidth and native text. Lead workflows compare the copy of the
action and scheduled time recorded when the lead proposal was created.
Missing or conflicting evidence leaves the action proposed and requests
a fresh review.

The previous wheel sent a changed Gmail draft after signed RCS approval,
accepted a Bandwidth review with a broken part chain and accepted an
older lead proposal with a different due time. The updated fixtures
refused all three. The original JSON review survived migration from a
schema without the digest column, including a profile change and duplicate
approval. It sent one exact message to the fixture mailbox. The intact
Bandwidth review bound approval after restoring its multipart chain,
even with the SQLite row order changed. The lead could be approved after
restoring its original due time. These are local fixture results.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/legacy-review-match
$wheel = (Get-Item .vance/wheels/legacy-review-match/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k old_proposal -k reopened_unbound_approval -k fresh_approval_records test_pilot_rbm test_pilot_bandwidth_integration test_pilot_draft_review test_pilot_leads
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_calendar_plan test_pilot_privacy
& $python -m unittest -q test_pilot_draft_review test_pilot_revisions test_pilot_service test_pilot_presence test_pilot_leads test_pilot_bandwidth_integration test_pilot_profile_threads test_pilot_profiles
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q -k approve -k handoff -k correction -k rcs test_pilot_bandwidth_voice test_pilot_voice_service
```

The exact wheel passed 619 distinct tests, including the 55-case phone
group. Six focused tests passed four packaged runs. All 158 runtime files
matched source. Lint, formatting, Store and profiles typing, compilation
and dependency checks passed. The prior engine typing diagnostic reproduced.

The read-only owner database check found zero legacy proposals. The owner
runtime remained disabled. No live send occurred and spending was $0.
The saved Bandwidth outbound HTTP 403 still requires confirmation of the
existing free-trial number's SMS eligibility and the credential's outbound
access before a distinct handset test. Run details are indexed in
`.vance/legacy-review-match-evidence-index.json`.

## Require a saved payload for an approval carried through restart

A queued approval from a journal without the saved payload digest can
no longer authorize a write. The worker refuses it before opening the
connector. The old approval acknowledgment is withheld and the owner is
asked for a fresh review. A current standing grant retains its separate
dispatch checks. The later update above verifies proposals awaiting their
first approval against the saved review before binding the digest.

The signed RCS fixture delivered a Gmail review and queued an approval.
It then copied the older journal shape by removing the digest and changed
the recipient and message in the temporary database. The previous wheel
made one fixture send after reopening. The updated wheel made zero Gmail
requests for that operation and reported the missing approval evidence.
A distinct reviewed draft received a fresh signed approval and yielded
one exact Gmail fixture message. The test compared the mailbox recipient,
subject and body, confirmed that replay created no duplicate, and checked
that the original operation stayed retired.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/unbound-review
$wheel = (Get-Item .vance/wheels/unbound-review/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k reopened_unbound_approval -k fresh_approval_records -k authorized_direct_send -k review_expiry test_pilot_rbm test_pilot_draft_review
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_calendar_plan test_pilot_privacy
& $python -m unittest -q test_pilot_draft_review test_pilot_revisions test_pilot_service test_pilot_presence test_pilot_leads test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q -k approve -k handoff -k correction -k rcs test_pilot_bandwidth_voice test_pilot_voice_service
```

The exact wheel passed 597 distinct tests, including the 55-case phone
group. All four focused tests passed four packaged runs. All 158 runtime
files matched source. Lint, formatting, Store typing, compilation and
dependency checks passed. The engine reported one existing typing
diagnostic, which reproduced with its prior source.

A read-only check found zero legacy approvals awaiting dispatch or
verification in the owner database. The owner runtime stayed disabled.
The Bandwidth dashboard redirected to sign-in on November 22. The later
saved outbound HTTP 403 still needs account-specific confirmation of free
trial SMS eligibility and outbound access. The original probe stayed
uncertain. No live action occurred and spending was $0. Run details are
indexed in `.vance/unbound-review-evidence-index.json`.

## Bind approvals to the exact queued action

Each new action carries a digest of the saved operation and arguments,
including applicable route and review metadata. The digest also binds
the record to the account and action ID. Approval checks that digest
before recording its expiration. The worker compares the leased payload,
digest and approval deadline with the current journal before provider
dispatch. A stale approval or queue acknowledgment is withheld. A fully
erased action also loses its digest.

In the previous build, a signed RCS review could be followed by a changed
recipient before approval or a changed body before dispatch. Both cases
wrote to the fixture mailbox. A leased action could also rely on the old
deadline after approval was cleared in the journal. After the fix, all
three cases stopped before any Gmail request. These were deliberate local
journal changes in the test harness. The normal correction flow still
prepares a replacement action for the owner to review.

The additive migration opens older journals. A fresh approval for an
older proposal saves its digest after all existing checks. An approval
already recorded by an older build continues to rely on the checks
available when it was recorded. In a migration fixture, the old schema
had no digest column. A delivered RCS review survived the migration and
duplicate approval led to one exact Gmail fixture send. No live request
or spend was needed for those checks.

The full source suite passed 1,196 tests with two opt-in skips. The
exact wheel passed 458 tests and five focused cases passed three
additional wheel runs. The migration fixture passed from both source
and the wheel. All 155 runtime files matched source. Lint, formatting,
typing, compilation and dependency checks passed. The owner runtime
stayed disabled, the protected carrier evidence matched and spending
was $0. The outbound HTTP 403 still gates the live handset round trip.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/action-snapshot-final
$wheel = Get-Item .vance/wheels/action-snapshot-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$suite = 'test_pilot_draft_review test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_google test_pilot_google_review test_pilot_calendar_plan test_pilot_revisions test_pilot_presence test_pilot_privacy test_pilot_service test_pilot_bandwidth_integration test_pilot_voice_service test_pilot_leads test_pilot_management' -split ' '
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.store as s; assert '.whl' in s.__file__; unittest.main(module=None)" -q @suite
```

## Show Google approval details in readable fields

New Gmail and Calendar reviews put the address, subject, message, time
window, calendar and invitees on labeled lines. Calendar updates include
the exact event ID and version. The saved action still carries its
structured payload. The same rendered fields serve Butler, Robotic and
Friend. Each profile keeps its own opening, and a queued acknowledgment
still follows its existing path.

Multiline mail bodies and event descriptions show one quoted line at a
time, including an empty final line when supplied. Embedded commands
and display-control characters stay inside the quoted values. The
review keeps the exact offsets on both sides of a daylight-saving
transition. An unrecognized payload shape uses the complete structured
review. In-flight reviews keep their saved text and approval rules.
Bandwidth's trial segmentation still applies to the full review.

Eight focused fixture cases passed. The signed Bandwidth rehearsal checked
the exact Calendar window and one corrected Gmail send after delivery and
approval. The native iMessage and RCS fixtures preserved the message and
sent it once. The RCS case retained a multiline body and a literal
instruction after restart. A signed Gather correction kept its old and
new date windows distinct and verified only the approved replacement.
The profile thread retained the same authority and mailbox payload in
all three wording presets. No live carrier or Google request was made.

A legacy-format iMessage review kept its delivery proof across a Store
reopen and authorized one exact fixture send from source and the wheel.
In a separate sample
using the trial segmenter, an email and an availability review each
used three parts in both formats. One event update went from five parts
to four. These are local encoding checks.

The full pilot source run passed 1,190 tests with two opt-in skips.
The exact wheel passed 498 tests. Eight focused cases passed three
additional wheel runs, and all 155 runtime files matched source.
Lint, formatting, targeted typing, compilation and dependencies passed.
The owner runtime stayed disabled and the protected Bandwidth evidence
matched. Spending was $0. The outbound HTTP 403 still gates the real
handset round trip.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/readable-review-final
$wheel = Get-Item .vance/wheels/readable-review-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$suite = 'test_pilot_receipts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_google test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_revisions test_pilot_service test_pilot_bandwidth_integration test_pilot_calendar_plan test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_presence' -split ' '
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.store as s; assert '.whl' in s.__file__; unittest.main(module=None)" -q @suite
```

## Keep conversational updates separate from requested work

Two authenticated Bandwidth fixture threads ran the pinned local Qwen3-4B
with the same input, Butler profile, tool order and startup probe. The
candidate changed the prompt to identify the current request before
selecting a capability. It gave examples of acknowledging updates and
answering recall directly. Its profile examples used statements. The
reference SMS fixtures kept their exact wording. Neither run required a
second model call for any turn.

| Observation | Shipped v19 | Candidate v21 |
| --- | ---: | ---: |
| Follow-up question or planning offer in five standalone updates | 4 | 2 |
| Direct recall answers with the correct name | 2 of 2 | 2 of 2 |
| Unexpected Calendar proposals in the mixed-topic turn | 1 | 1 |
| Requested exact availability reads after approval | 1 | 1 |
| Median authenticated turn across ten model turns | 20.12 s | 16.86 s |
| Nearest-rank p95 across ten model turns | 38.41 s | 37.22 s |

After the owner asked to schedule a rehearsal with its time still open,
both prompts treated a separate garden club update as the answer. Both
assembled a rehearsal proposal using the club's time. The proposals
landed on different Fridays and stayed unapproved. The fixture backed
each completed availability check with one provider read. There were
zero Calendar writes. The candidate asked a more focused question on
the actual rehearsal request. It still offered to plan the workshop
and a possible biking outing. The shared updates were reviewed by
reading the replies. Each timing comes from one observation per case
and prompt, including authenticated intake, the worker and fixture delivery.

VANCE still uses v19. The Calendar planner can check where a date came
from. The benchmark exposes the need to verify that a later turn
actually supplies details for the same task before combining them. The
next planner change should pass both the unrelated update case and the
explicit clarification case. The fixture also distinguishes sharing
sample wording from asking to prepare the exact email for approval.
[Conversation intent fixture](../prototype/tests/fixtures/vance_conversation_intent_v1.json).

The paired worker comparison and the reusable reasoner benchmark use
different harnesses. The worker version exercises signed messages,
durable action state and a fixture Google connector. The suite below
checks proposed payloads through a local reasoner and includes review
criteria for the reply text. It executes no tools.

```powershell
$wheel = Get-Item .vance/wheels/bandwidth-sms-route-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -u .vance/handset-conversation-decision.py conversation-v19-repeat --prefill --managed-catalog --restraint --decision-suite
.\.vance\activity-env\Scripts\python.exe -u .vance/handset-conversation-decision.py conversation-v21-repeat --prefill --managed-catalog --restraint --decision-suite --decision-v21
.\.venv\Scripts\python.exe ops/benchmark_vance.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --api-key-env VANCE_LOCAL_MODEL_KEY --suite prototype/tests/fixtures/vance_conversation_intent_v1.json --wording-profile butler --runs 1 --output .vance/conversation-intent-next.json
```

Both isolated model wrappers exited successfully and their ports closed.
The unchanged runtime passed 137 reasoning, Calendar, profile, benchmark
and readiness tests from source and from the packaged build. The nine
new fixture cases passed schema and expected-payload validation.
The owner runtime stayed disabled, the protected Bandwidth evidence
matched and spending was $0. Live handset and voice acceptance remain open.

### Test declarative examples in the Butler prompt

This paired fixture changed just the illustrative wording sentence,
from a question to a short statement. Both arms used v19 instructions,
the same Qwen3-4B process, identical inputs and separate authenticated
fixture accounts. The shipped Butler example ran first. The candidate
ran second with an already-used model slot. Each ran five model turns
and two inference-free controls through the packaged shared worker.

Both arms asked for scheduling details after the owner mentioned an
unrelated workshop, then recalled its name correctly. Both asked for
missing details on the actual rehearsal request. Both proposed Calendar
work internally when the user mentioned a separate club's time. The
host held both proposals and replied “I left your calendar alone.”
That reply correctly reports the lack of an effect and misses the
conversational update. The explicit calendar request in each arm
received an exact review and made one fixture read after approval.
There were zero Calendar writes or live provider calls.

First ordinary model turns after warm-up took 22.05 and 17.67 seconds
in arm order. Per-arm medians were 22.05 and 20.11 seconds. The
nearest-rank p95s were 29.47 and 29.59 seconds (five turns per arm).
These are sample summaries from one fixed order with concurrent local
checks. Keep the current wording examples. Next, measure whether the
planner can answer the off-topic update naturally while still holding
the unsupported action and preserving the exact requested review.

```powershell
$wheel = Get-Item .vance/wheels/mac-delivery-wal/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -u .vance/compare-statement-profile-example.py profile-statement-repeat --prefill --managed-catalog
```

Both arms used the 2a62caa wheel. The ignored report is
`.vance/handset-native-profile-statement-1/report.json`. The local
wrapper exited 0 and its listener closed. Owner task disabled, $0 spend.

## Reply naturally after holding an unrelated Calendar proposal

When the Calendar compiler holds a create because the latest turn does
not authorize that event, VANCE can give the latest words one reply-only
pass through the local model. The pass uses the current channel's
wording profile and no history, memory, tools or proposed arguments.
Its schema permits only an actionless answer. The reply guard still
checks work claims. The normal planner and exact approval flow are
unchanged. Valid actions, replies, controls and routine confirmations
skip the extra pass.

The pass uses the same rolling-day inference allowance and at most
10 seconds and 96 output tokens. If the local model is unavailable,
the allowance is exhausted, or the reply fails validation, VANCE uses
the existing deterministic hold message. The channel binding or voice
turn is checked before and after the pass. Voice carries its original
cancellation signal and measures the acknowledgment separately.

The source fixtures checked 114 cases. A worker fixture kept
an unlinked event out, and the paired linked request verified one exact
fixture event after review. A false completion claim fell back to the
hold message, an exhausted allowance made no extra request, and an
interruption dropped the pending voice reply. The no-tool schema and
the refusal to use a hosted model for the extra pass were verified at
the transport boundary.

The signed Bandwidth fixture replayed the Butler thread on the pinned
local Qwen3-4B. Its primary model proposed a Calendar create after the
unrelated garden club update. The host held the proposal and the
reply-only pass generated a short acknowledgment with zero Calendar
actions for that turn. The acknowledgment took 8.58 seconds within a
35.22-second full turn. Its wording was generic and the earlier workshop
update still prompted an unsolicited planning question. The later
explicit availability request hit a 60-second primary model deadline
once. It reached the exact review after the retry in 149.47 seconds
overall. Fresh fixture approval produced one provider read. No Calendar
write or live provider request occurred. These are individual timings
from the fixture and include concurrent local checks.

The local wrapper exited 0 and its port closed. The exact package
passed 328 tests and all 158 runtime paths matched source. The private
report is `.vance/handset-native-calendar-hold-ack-1/report.json`.
Next, measure the everyday planning-question failure and the slow
model turn under the same authority checks. The owner task stayed
disabled, live handset verification remains open and spend was $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -u .vance/compare-calendar-hold-acknowledgment.py calendar-hold-ack-repeat --prefill --managed-catalog
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-hold-acknowledgment
$wheel = Get-Item .vance/wheels/calendar-hold-acknowledgment/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.calendar_plan as p, imperium.pilot.reasoning as r; assert '.whl' in p.__file__ and '.whl' in r.__file__; unittest.main(module=None)" -q test_pilot_calendar_plan test_pilot_reasoning test_pilot_local_voice test_pilot_reply_evidence test_pilot_bandwidth_integration test_pilot_messages test_pilot_rbm_runtime test_pilot_service test_pilot_draft_review
```

## Give the owner space on text

The earlier text worker sent “hold on” to model planning and asked
for a correction after “give me a second” or “just listen.” These
standalone requests now use a brief acknowledgment in the active
wording profile. The distinct “wait” control still offers a chance
to say what should change. The draft remains independently
reviewable and can proceed after explicit approval.

The fixture sends all three phrases in all three profiles while a
Gmail draft is awaiting review. It checks the reply, unchanged
draft arguments, zero model calls for the controls and zero
connector effects before approval. Explicit approval then produces
one exact fixture write.

Source and the exact wheel each passed 142 focused tests. The
pause fixture passed four packaged repetitions. All 155 package
paths matched source. Lint, formatting and compilation passed.
Targeted typing reported the same existing engine diagnostic.

```powershell
$wheel = Get-Item .vance/wheels/text-pause-control/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_profile_threads test_pilot_profiles test_pilot_readiness test_pilot_revisions test_pilot_bandwidth_integration test_pilot_messages test_pilot_rbm_runtime
```

### Test the model on shared plans and actual work requests

A separate Qwen candidate asked the model to acknowledge a shared
update, wait for a request before gathering work details, and answer
clear recall questions directly. It used the pinned local model and
the catalog-matched startup setup. The authenticated fixture carried
the earlier workshop examples and added a second named project, a
personal update, and an actual incomplete scheduling request.

| Case | Candidate result |
| --- | --- |
| Workshop and beach-cleanup updates | Asked about scheduling or logistics after both updates. |
| Personal update about a possible potluck | Acknowledged the update and invited the owner to plan it. |
| Direct recall of the workshop and cleanup names | Returned both known names without a confirmation question. |
| Request to schedule a rehearsal next week | Asked for the missing date and time and proposed zero actions. |
| Exact Calendar check and email correction | Verified the requested Calendar window, retired the earlier draft and sent one exact Friday replacement after approval. |

The Friday correction hit its 60-second deadline and then succeeded
on retry. The earlier instructions also prompted for workshop
logistics, and the candidate repeated that behavior. The shipped
model instructions remain v19. The candidate report covers one
conversation with fixture providers, including two prompts from
the earlier run and four additional text turns.

```powershell
$wheel = Get-Item .vance/wheels/google-reconnect-cache/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -u .vance/handset-restraint-probe.py restraint-repeat --prefill --managed-catalog --restraint --candidate-restraint
```

The isolated model process exited and its port closed. The owner
runtime stayed disabled, protected SMS evidence hashes matched,
and spending was $0.

## Run the authenticated text thread with local Qwen

The pinned Qwen3-4B model ran through the packaged VANCE text worker
with authenticated Bandwidth callbacks, a fixture SMS adapter and
the production Google connector against fixture Calendar and Gmail.
The model selected the substantive turns. The worker allowed the
test to approve a proposal only when its saved arguments matched the
intended payload. The exact receipt and approval paths remained
deterministic.

The isolated runtime used the existing comparison configuration,
with first-only system messages, thinking disabled, six CPU threads,
and an 8,192-token context. The worker exposed the full configured
Google tool catalog. Each timing starts at callback intake and ends
when that turn's fixture delivery is processed. It includes any
model retry or idle-slot wait. There is one observation per turn
and condition.

Both complete threads recalled the workshop name and created no
action for ordinary conversation. The first reply asked for planning
details the owner had yet to request. The recall repeated the known
name as a confirmation question. Both cases leave room to improve
conversational restraint.

Both runs issued the exact primary Calendar availability query and
replaced the Thursday draft with the exact Friday text. Stale approval
produced zero mail submissions. Each run verified the corrected
message after fresh approval. The extended run also proposed a
distinct follow-up through the model. The fixture mailbox accepted it,
then the verification read failed. The text reported uncertainty,
and repeated approval produced no further send.

| Turn | Cold thread | Thread after the first startup probe |
| --- | ---: | ---: |
| First ordinary reply | 85.22 s | 76.41 s |
| Recall workshop name | 12.38 s | 12.36 s |
| Calendar proposal | 21.53 s | 21.97 s |
| Gmail draft | 24.86 s | 24.92 s |
| Friday correction | 42.36 s | 41.70 s |
| Follow-up draft | — | 41.01 s |

Both first replies hit the 60-second model deadline once and then
succeeded on retry. The first startup probe took 96.78 seconds. It
listed the same tools in a different order from that test worker, so
the two full runs describe behavior with different cache conditions.
The managed startup and worker use the same tool order in production.

The opening replay with the managed order verified the common
catalog before launching inference. Its startup probe took 99.01
seconds, after 5.75 seconds to open the transport. The first ordinary
reply then took 19.55 seconds on one attempt. The model reported
3,539 cached input tokens out of 3,862. Recall took 12.58 seconds
and answered with the known name directly. That replay made zero
Google fixture requests and created zero actions. The first attempt to
run this control exited at fixture initialization before a text turn.

The isolated model processes shut down with their loopback ports
closed. The exact runtime wheel matched 155 source paths and passed
78 focused reasoning, readiness, workflow and profile tests. The
native run reports and the driver are kept in the private workspace.

```powershell
$wheel = Get-Item .vance/wheels/google-reconnect-cache/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -u .vance/handset-native-probe.py cold-repeat
.\.vance\activity-env\Scripts\python.exe -u .vance/handset-native-probe.py extended-repeat --prefill --followup
.\.vance\activity-env\Scripts\python.exe -u .vance/handset-native-probe.py opening-repeat --prefill --managed-catalog --opening-only
```

Use a fresh output name for each replay. The evidence covers local
model decisions and simulated delivery. The 403 and the live carrier
acceptance gate below retain their scope.

### Rehearse the launch sequence with the current local model

The `4548dbb` package ran 12 signed Bandwidth fixture turns and
reconciled 27 fixture delivery callbacks using the pinned Qwen3-4B
model on the Intel Vulkan setup. It recalled the earlier workshop
name, read the exact fixture Calendar window, and preserved the
recipient and subject through the Friday correction. The old approval
created zero sends. A fresh approval verified the corrected email in
the fixture Sent folder. A distinct follow-up reported uncertainty
after a failed verification read, and repeating approval sent nothing
else. The turn journal showed Google verification for the Calendar
lookup and corrected email and an uncertain state for the follow-up.

There were five model turns. The first conversational reply took
14.81 s, recall took 8.14 s, the draft took 15.74 s, the correction
took 24.48 s and the follow-up took 20.89 s. The host handled the
Calendar proposal and approval without inference. Each timing is one
local observation. The model listener closed. There were zero live
provider requests during the rehearsal, and spending was $0.

```powershell
$wheel = Get-Item .vance/wheels/launch-turn-journal/vance_pilot-0.1.0-py3-none-any.whl
$parser = Get-Item .vance/mac-typedstream/*.whl
$env:PYTHONPATH = "$($wheel.FullName);$($parser.FullName);prototype/tests;ops"
.\.vance\activity-env\Scripts\python.exe -u .vance/probe-current-bandwidth-handset.py --managed-catalog --followup
```

The private report is in `.vance/handset-current-qwen-v25/report.json`.
Bandwidth's technical response and actual handset delivery remain open.

## Rehearse the complete Bandwidth text thread

The same synthetic owner thread now exercises route verification,
style selection, conversational context, Calendar, exact Gmail
approval, a correction and an uncertain outcome. The test drives
the production Bandwidth callback and HTTP request code with
fixture carrier responses. The Google connector uses a fixture
mailbox and calendar. Model outputs are scripted to exercise the
transport, conversation state and execution behavior.

| Step | Observed fixture state |
| --- | --- |
| Authenticate and continue the conversation | An unauthenticated request received 403. The authenticated challenge provisioned once. The later turn received the earlier workshop name in its history and carried the Butler profile. |
| Read Calendar | The approved action checked the primary calendar from 9 to 10 a.m. Central on November 20, 2026. The text reported the returned coverage. |
| Correct Thursday to Friday | The first Gmail draft was cancelled. Approval of the old draft and approval before delivery of the replacement produced zero Gmail sends. The reopened journal accepted fresh approval after the replacement review arrived. |
| Verify one exact Gmail send | The fixture Sent folder held one message with the exact reviewed recipient, subject and Friday body. The text reported Sent-folder confirmation and unconfirmed recipient delivery. |
| Report uncertainty | A separate follow-up was accepted by the fixture mailbox, then its verification read failed. The handset reply reported uncertainty. A repeated approval caused zero additional sends. |

One counted replay recorded 14 distinct accepted inbound events and
28 outbound parts. All 28 matched their callback and request correlation
records. The four Google action states were two verified, one cancelled
and one uncertain. Source and the exact wheel each passed 244 focused
tests. The packaged rehearsal passed four repetitions. All 155
packaged runtime paths matched source. Lint, format and compilation passed.

```powershell
$wheel = Get-Item .vance/wheels/google-reconnect-cache/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_bandwidth_integration test_pilot_bandwidth test_pilot_number_verification test_pilot_sms_parts test_pilot_google test_pilot_google_review test_pilot_calendar_plan test_pilot_revisions test_pilot_profile_threads test_pilot_messages test_pilot_rbm_runtime
```

The fixture verifies the code from callback to simulated delivery.
The real handset run still needs the existing Bandwidth Build send
authorization confirmed using its saved rejection correlation. The
owner runtime stayed disabled, the original SMS records matched their
hashes, and spending was $0.

### Launch rehearsal on the current package

At `f22107e`, all 160 packaged runtime paths matched the current
checkout. The full signed handset rehearsal passed on that wheel.
It exercised unauthenticated intake rejection, the earlier-turn
reference, the Calendar lookup, cancellation of the Thursday draft,
fresh delivery and approval of the Friday draft, exact mailbox
verification and no repeat send after an uncertain outcome.
The run used fixture provider responses and a stand-in model.

```powershell
$wheel = Get-Item .vance/wheels/profile-v3-late-context/vance_pilot-0.1.0-py3-none-any.whl
$parser = Get-Item .vance/mac-typedstream/*.whl
$env:PYTHONPATH = "$($wheel.FullName);$($parser.FullName);prototype/tests;ops"
.\.vance\activity-env\Scripts\python.exe -m unittest -v -k signed_handset_thread test_pilot_bandwidth_integration
```

For the first live run, confirm the free Build send access and start
with a new owner-only greeting. Compare the provider's native ID and
signed delivery callback with the text on the handset before asking
for a Calendar lookup or any Google approval. Then use the reviewed
payload and provider receipt to grade the Google action. The saved
403 and earlier uncertain probe keep their existing journal states.
Owner runtime disabled, $0.

## Implemented paths

- Versioned Butler, Robotic and Friend wording with the owner's exact reference
  SMS fixtures. Persisted communication preferences keep wording/channel overrides
  separate from voice ID, accent, language, speed, expressiveness and pronunciation.
- Deterministic `style butler`, `style robotic`, `style friend`, `preview style …`,
  `style reset`, `voice speed 0.8` and `talk slower` commands. Reset clears wording
  overrides while preserving voice settings. Preference writes reject stale epochs.
  Local management can set independent channel/voice fields through preferences.
- Profile context reaches SMS and authenticated voice reasoning. Proposal/approval/
  receipt/uncertainty/end wording preserves the same underlying payload and state.
  Simple presentation commands and endings use no model call. Actual voice playback
  settings, audio previews and streaming interruption are not implemented by this
  preference storage; the current voice baseline remains Gather/Say.
- Pure deterministic receipt rendering for all eight existing Google capabilities.
  Calendar times include AM/PM, dates and timezone; busy-window coverage does not
  invent free slots. Gmail Sent-folder verification does not assert recipient
  delivery. Partial/unverified evidence produces honest uncertainty. Exact receipts,
  timestamps and IDs remain in task results/activity. No polishing model executes
  tools or adds a second call to a routine confirmation.
- An inactive Bandwidth account can request a hashed, single-use 10-minute owner
  challenge. Exact authenticated intake consumes it atomically. Expiry during a
  database-lock wait, replacement, STOP/revocation, cross-account and replay cases
  cannot provision the route. Existing Twilio linking remains covered.
- SMS submission status/correlations persist before body parsing/acceptance checks.
  Candidate native IDs are observations rather than delivery. Tests exercise malformed
  responses, 402, observer failure and a crash with no invented outcome/replay.

## Real model evidence

Pinned existing local Qwen3-4B and llama.cpp assets, loopback authenticated inference,
empty isolated account state, synthetic contracts, no tool/provider execution.
The fixture suite is `prototype/tests/fixtures/vance_threads_v1.json`: twelve cases,
repeated unchanged, including prior references, corrections, contact/time ambiguity,
exact action drafts, literal hostile text, untrusted email, uncertainty and farewell.

| Instructions | Profile / requests | Contract checks | Median / p95 |
| --- | --- | --- | --- |
| v2 | Friend / 24 | 16 passed | 7.776 s / 21.474 s |
| v3 | Friend / 24 | 22 passed | 6.765 s / 19.343 s |
| v4 | Friend / 24 | 24 passed | 8.075 s / 30.265 s |
| v5 | Friend / 24 | 24 passed | 7.745 s / 25.121 s |
| v5 | Butler / 24 | 24 passed | 6.860 s / 21.763 s |
| v5 | Robotic / 24 | 24 passed | 8.180 s / 27.474 s |

p95 uses nearest rank, n=24 per row; these small samples do not establish a
population tail. First/subsequent requests are recorded, not proved cold/warm
weight or cache states. Some runs overlapped local checks; this is observed CPU
latency, not an isolated production performance claim. Raw reports remain ignored
under `.vance/benchmarks`. Preserve earlier failures.

v2 guessed an ambiguous contact/time, added an optional event field and withheld
a literal email draft. v3 still stuffed serialized event fields into calendar_id.
v4 fixed contract checks but assistant text review caught an invented airport
expansion. v5 added a correction-grounding instruction; its reviewed corrections
used AUS/Austin or the correct airport name. The automated checks cannot prove
all factual claims, naturalness, comfort or permission compliance in arbitrary text.

Text review also found weak style separation, generic invitations to continue,
and an unrequested “great job” in a Butler reply. These remain delivery-quality
gaps, not accepted whole-thread personality. Further held-out threads and owner
review are required. No fine-tuning or alternative model was purchased or used.

Reproduce against an explicitly started authenticated local model:

```powershell
.\.venv\Scripts\python ops\benchmark_vance.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --api-key-env VANCE_LOCAL_MODEL_KEY --runs 2 --wording-profile friend
```

Repeat with butler/robotic. The runner never starts inference or retrieves its key;
use the existing documented supervisor setup. Results require manual review and
may not overwrite existing reports. New reports include instruction fingerprint
and request configuration; the original reports above predate that metadata addition.

The newer [wording evaluation](wording-evaluation.md) records a three-profile
held-out trial, channel-specific style commands and the shorter voice endings.

## Actual phone/provider evidence

The provider rejected the initial 64-character callback password with code 1011
(maximum 63). A new protected 48-character value was applied; application update
returned 200 and readback matched inbound/outbound URLs and usernames. No roles,
account scope, billing or service activation changed. Public isolation probes
returned 404 for health/model and 403 for an unauthenticated SMS callback.

At 01:40:22 UTC on November 17, the real owner nonce arrived in an authenticated
provider callback and linked the account with a native receipt. The owner reported
“sent” and no reply. The welcome was then submitted once at 01:41:41 UTC and
rejected HTTP 403; `provider-boundary` activity retained its request correlation ID.
There was no accepted native outgoing ID or delivery callback. This is real inbound
SMS proof and a real outbound rejection, not a complete conversation. No new
SMS-triggered Google action was executed. Prior Google connector evidence retains
its original scope.

The original uncertain setup probe was not resent or rewritten. A late read-only
message search returned 200 with zero matches; original delivery remains unresolved.
The new rejected welcome is a distinct operation and does not resolve the old one.

The role catalogue contains no send-specific choice; Basic access and HTTP
application management stayed unchanged. Read-only Build message GET also returned
403 `forbidden`. The exact remaining live dependency is authorization/entitlement
for this existing account/limited credential at the free Build send endpoint.
Do not guess a role expansion, paid upgrade, or serviceActivation. Use the private
request ID and confirmed inbound route for provider diagnosis. Do not send a
support message without owner authorization; a draft may be prepared locally.

Cleanup restored the original callback URLs and absent callback credentials;
provider PUT/readback returned 200. Ingress exited 0, the actual remaining tunnel
child was stopped, private public origin is empty and SMS allowance zero. The
owner Scheduled Task is Disabled/stopped; the isolated model stack exited cleanly.
Reinspect before any restart. The phone route proof persists legitimately.

## Verification and remaining gates

Commands executed with the existing environment:

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\ruff check prototype/imperium/pilot prototype/tests/test_pilot_*.py ops/benchmark_vance.py
.\.venv\Scripts\ruff format --check prototype/imperium/pilot prototype/tests/test_pilot_*.py ops/benchmark_vance.py
.\.venv\Scripts\python -m compileall -q prototype/imperium/pilot ops/benchmark_vance.py
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m pip wheel . --no-deps --wheel-dir .vance/wheels
.\.venv\Scripts\python -m mypy prototype/imperium/pilot/profiles.py prototype/imperium/pilot/receipts.py prototype/imperium/pilot/reasoning.py prototype/imperium/pilot/bandwidth.py
```

Full regression: 256 collected, **254 passed, two opt-in scheduler tests skipped**.
Ruff/format, compile, dependencies and wheel build passed. Four changed/new modules
pass mypy. Full-package mypy runs on this host but still fails: 57 errors across
six files, compared with 61 errors across seven files in a detached HEAD baseline;
comparison found no new normalized error categories. Do not describe full type
checking as passed or host-blocked. After adding benchmark metadata, its four
unit tests passed again.

Next: resolve the provider 403 without spending or speculative access changes;
improve profile consistency on held-out threads; then finish the real two-way
conversation, Calendar lookup, one exact approved Google action, correction and
uncertain-outcome handset transcript. Native iPhone messaging is an additional
unverified requirement; see [channel research](messaging-channels.md). Continue
independent streaming/Hume fixtures and offline work while live access is gated.
The [preliminary Hume record](hume-integration.md) identifies separate product,
credential, budget, consent and retention/deletion gates; it is not a live integration.
