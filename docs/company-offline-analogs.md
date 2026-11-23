# Company and offline analog increment

## Restore a verified home send after worker loss

If the worker stops after Gmail verification has been durably saved, the
next worker can restore the original receipt from the encrypted journal.
The operation ID must belong to the same draft, exact payload, account
epoch and connected Google identity. The receipt keeps its original
observation time. Recovery issues no provider request, approval or
notification. The simulated link still needs explicit confirmation.
`HOME STATUS` can report the Sent-folder evidence while recipient delivery
remains unconfirmed.

Matched child processes exited with code 23 after a fixture Gmail request.
The previous package left a saved verified receipt uncertain. The updated
package restored it. A child that exited just after the accepted message
ID was saved remained uncertain, because it had skipped the verification
read. All three arms made exactly one fixture send before exit and zero
provider requests after restart and a simulated three-day reconnect.

The detached torn-WAL tests exercise the same boundary against an actual
loopback HTTP mailbox. A different connected Google subject prevents
restoration. With the original identity, the verified receipt restored
once and kept the recipient, subject, body, and original timestamp. The
accepted-only case waited for an explicit read-only verification of the
saved Gmail message ID. It made one GET and no repeat send.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/home-no-send-recovery/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k restores_saved_verification test_pilot_presence
& $python -u .vance/probe-home-verified-recovery.py baseline verified .vance/NEW-home-verified-baseline.json
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-verified-recovery
$wheel = (Get-Item .vance/wheels/home-verified-recovery/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-home-verified-recovery.py candidate verified .vance/NEW-home-verified-candidate.json
& $python -u .vance/probe-home-verified-recovery.py candidate submitted .vance/NEW-home-accepted-only.json
& $python -m unittest -q -k restores_saved_verification -k only_acceptance_survives -k home_send_recovers -k restart_recovers_ -k abrupt_worker_restart test_pilot_presence
& $python -m unittest -q test_pilot_presence test_pilot_company_controls test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_context_handoff test_pilot_privacy
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages
& $python -m unittest -q -k home -k priority_mute test_pilot_bandwidth_voice
```

The process and storage faults were simulated with fixture provider state.
Physical outage, live carrier and participant evidence remain open. Owner
runtime disabled, $0.

The package passed 578 related checks and three signed phone checks.
Eight focused checks passed three times. All 160 runtime files matched
source. Lint, formatting, targeted typing, compilation and dependency
checks passed.

## Recover proof that a home message stopped before dispatch

On worker start, VANCE can recover a terminal no-submit record from the
encrypted Google journal. The draft, operation, exact payload, active
account epoch and connected Google identity must match. Recovery uses
local reads and clears the old approval. If the journal is busy, identity
differs or proof is unavailable, the old attempt remains uncertain. The
simulated link still needs explicit confirmation. `HOME STATUS` reports
the confirmed no-send outcome and points to a new review after reconnect.

In the isolated child-process replay, the real connector committed the
no-submit record after the final host deadline check refused the request.
The child then exited with code 23 before settling the main task. The
previous package reported the outcome as uncertain even though the proof
survived. The updated package recovered the refusal and kept the draft.
A simulated three-day gap and reconnect produced zero sends in either
arm. Only a fresh exact review and approval produced one verified fixture
message with the exact recipient, subject and body.

The torn-WAL test exercises the same boundary by dropping the last task
commit in a detached copy. It also checks a busy credential journal, a
different Google subject and repeated startup. The recorded refusal is
applied once. A separate existing process-loss test keeps an already
issued write uncertain and never replays it. These are process-loss and
storage fault simulations. Physical power-loss and participant evidence
remain open. Owner runtime disabled, $0.

The package passed 576 related checks and three signed phone checks.
Six focused checks passed three times. All 160 runtime files matched
source. Lint, formatting, targeted typing, compilation and dependency
checks passed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/google-read-notice-proof/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k restart_recovers_definite_no_send test_pilot_presence
& $python -u .vance/probe-home-no-send-recovery.py baseline .vance/NEW-home-no-send-baseline.json
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-no-send-recovery
$wheel = (Get-Item .vance/wheels/home-no-send-recovery/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-home-no-send-recovery.py candidate .vance/NEW-home-no-send-candidate.json
& $python -m unittest -q -k restart_recovers_ -k abrupt_worker_restart -k restart_retires_approval -k torn_receipt_commit test_pilot_presence
& $python -m unittest -q test_pilot_presence test_pilot_company_controls test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_context_handoff test_pilot_privacy
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages
& $python -m unittest -q -k home -k priority_mute test_pilot_bandwidth_voice
```

## Ask about current conditions in the rehearsal

In Company, “Has the simulated link been confirmed yet?” can read the current
saved link. `Company status` still works with the model down. The saved setting
can be online, offline or unconfirmed. It describes the rehearsal link, and
after an abrupt worker restart a prior online setting needs a fresh confirmation.

The same read-only contract handles questions about live weather and sensors.
The host reports that this rehearsal has no live readings. Straightforward
requests for current or latest readings take the local path even when the model
is unavailable. `Company guide link` continues to explain the reconnect
procedure. Questions about an actual saved home draft use the journal lookup.

Successful reads record the scope, source, contract version and observation time
in the text task or voice reply metadata. A link change retires an older reply
before dispatch even if the model already finished. The tests also check that
an in-flight response is retired when the link drops, a restart returns the
unconfirmed state, and a saved draft stays queued with zero send attempts.

The paired Qwen3-4B comparison exercised an unconfirmed link, link loss,
reconnection, outside temperature, a sensor reading, reconnect instructions
and a saved draft outcome. The prior wheel sent one live-link question to
the draft status tool and answered another with an unsupported claim that
the rehearsal was paused. The first tool-only arm answered the three saved
link questions but bypassed the environment lookup twice. The prompt replay
still exposed an internal tool name for the sensor question. Those reports
are retained. The final host path handles those explicit current-reading
requests before inference.

The final packaged replay passed all seven cases. Qwen selected the host
lookup for all three link states, the reconnect guide and saved draft status.
The temperature and pressure questions took 110 ms and 93 ms respectively
from fixture setup through reply, with zero model calls. The replay made
zero provider attempts or action proposals. Its loopback listener closed.
All 447 related packaged tests passed. All 160 runtime files in the wheel
matched source. Lint, formatting, targeted typing, compilation and dependency
checks passed.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/company-conditions-final
$prior = (Get-Item .vance/wheels/company-guide-final/*.whl).FullName
$wheel = (Get-Item .vance/wheels/company-conditions-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& ./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_presence test_pilot_reasoning test_pilot_company_controls test_pilot_privacy test_pilot_local_voice test_pilot_voice_service test_pilot_voice_worker_storage test_pilot_context_handoff test_pilot_google test_pilot_bandwidth_integration
& ./.vance/activity-env/Scripts/python.exe .vance/probe-company-conditions.py .vance/NEW-company-condition-replay $prior $wheel
```

Use these questions during the [participant rehearsal](drycrew-contact-loss.md#run-a-participant-rehearsal).
The comparison uses an isolated local simulator, so device audio and actual loss
of contact still need participant evidence. Owner runtime disabled, $0.

## Read the offline crew guide

In an authenticated session, use `Company on habitat` or `Company on drycrew`
and then `Company guide`. Follow it with `link`, `messages home`, `privacy`,
or `human channel`. The commands work in text and in a local voice session
with the simulated link offline and the reasoning model unavailable. With the
local model running, natural questions can select a topic. `Company status`
still checks the current simulated link. `HOME STATUS <id>` checks a saved
draft, and the guide describes how to use these controls.

The pilot bundles `vance-crew-guide-v3`. Its passages cover the rehearsal's
own procedures and can be checked against section links in `company-inspect`.
Each successful read records the topic, guide version and source in the text
task's presentation or the local voice reply's timing metadata. The same
passage serves both paths. The model chooses from a closed topic list and
has no authority to change a draft or carry out a procedure through this tool.
Priority mute and context switches fence the guide the same way they fence
other Company replies.

After a simulated three-day gap and journal reopen, the packaged tests read
all four topics with the model off, kept the draft queued, and made zero send
attempts on reconnect. An authenticated loopback browser socket checked the
human channel passage and retired it when the account switched contexts. The
test accepts the existing `waiting` event when the previous turn is finishing.

Local Qwen3-4B on Vulkan selected 6 of 8 expected topics on the first run.
A shared-terminal question selected the home-draft entry, and a question about
where to save a note returned ordinary chat. With the clearer tool descriptions,
the same eight questions all selected the expected topic. The current-temperature
question returned a generic fallback on that run. Both reports are preserved.
No case created an action or attempted a provider call. This is a small local
test of topic selection, with the link set offline and synthetic accounts.
The final model arm took 32.829 seconds for its first reply and 3.750 seconds
for the median of its eight later text replies. The explicit guide commands
exercise the local path with zero model calls.

All 443 related packaged tests and both browser JavaScript contracts passed.
All 160 packaged runtime files matched source and all four source sections
resolved. Lint, formatting, targeted typing, compilation and dependency checks
passed. The earlier regression run also reproduced a Windows journal cleanup
race on the previous wheel. After waiting for the listening-only lab to go idle,
that test passed 12 times against the previous wheel.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/company-guide-final
$wheel = (Get-Item .vance/wheels/company-guide-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& ./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_presence test_pilot_reasoning test_pilot_company_controls test_pilot_privacy test_pilot_local_voice test_pilot_voice_service test_pilot_voice_worker_storage test_pilot_context_handoff test_pilot_google test_pilot_bandwidth_integration
& ./.vance/activity-env/Scripts/python.exe .vance/probe-company-guide.py .vance/company-guide-qwen-replay $wheel
```

Use the guide during step 4 of the [two-participant rehearsal](drycrew-contact-loss.md#run-a-participant-rehearsal).
Participant comfort, actual device audio and physical outage recovery remain open.
Owner runtime disabled, $0.

## Recheck Company context before submitting a reserved text

Bandwidth SMS and configured RCS recheck the saved conversation scope
in the final provider submission guard. A text reserved for an
earlier context loses authority when the owner switches contexts.
Going offline and back online also makes a check-in reserved before
that transition ineligible. The original schedule keeps its next slot
and policy. An already accepted carrier message still follows its
delivery receipt path.

The prior wheel submitted a private-context reply in a Bandwidth
fixture after a signed change to dry crew arrived during OAuth. It
also submitted a check-in in a configured RCS fixture after signed
offline and online controls arrived inside the send boundary. The
new wheel made zero message POSTs for these operations. Both tasks
recorded the refusal with no provider receipt. Reopening the RCS
journal and ticking the worker again produced no new send for that
slot. The saved cadence and its next occurrence were preserved.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/reserved-company-context
$wheel = (Get-Item .vance/wheels/reserved-company-context/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k cannot_leave_old_context test_pilot_bandwidth_integration test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_context_handoff test_pilot_company_controls
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_service test_pilot_revisions test_pilot_voice_service test_pilot_local_voice
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_calendar_plan test_pilot_policy
& $python -m unittest -q -k handoff -k private test_pilot_bandwidth_voice
```

The exact wheel passed 591 distinct tests, including 16 phone handoff
and privacy cases. The two regressions passed four packaged runs. All
158 packaged runtime files matched source. Lint, formatting, targeted
typing, compilation and dependency checks passed.

The owner runtime stayed disabled and spending was $0. The fixture
results establish the reserved-text boundary locally. The next crew
acceptance evidence needs separate participants, a private session,
physical audio and an independent human channel. The live handset
still needs the existing Bandwidth Build outbound authorization.
Local evidence is indexed in
`.vance/reserved-company-context-evidence-index.json`.

The [worker restart rehearsal](home-link-recovery.md#worker-restart-with-a-saved-online-link)
verifies that an old online state cannot authorize a home send after
the worker stops. Saved drafts survive and remain available for fresh
review. An operation already issuing stays attached for verification.
A local draft request already accepted in the same context can finish
saving after restart.

The [messages-home recovery record](home-link-recovery.md) covers the later
dispatch fence. Simulated link loss retires unissued approvals at intake, and
reconnect requires a fresh review for those drafts. Work that reached issuing
stays attached to its original operation for verification.

The [private launch link rehearsal](drycrew-contact-loss.md#single-use-private-launch-links)
exercises an operator handing a shared device between separate local accounts.
Each restart issues a new one-use link for its selected account.

The [local fallback](#local-fallback-during-model-loss) also works without
starting an inference service. The offline link and model availability
remain separate.

[Private Windows crew profiles](#private-windows-crew-profiles) use a
dedicated database and the person's Windows sign-in. They can hold
local facts and drafts without a linked phone.

Newer [company preferences](company-preferences.md) add explicit optional check-in
times and on/facts/off recall. The default remains no check-ins.

Newer privacy increment: [scoped content erasure and Google disconnect](privacy-lifecycle.md)
adds `Company erase` and resumable local cleanup. The original `Company clear`
and evidence below remain the earlier retrieval-level checkpoint.

This is a component increment toward Batch C, not Batch C acceptance. Company
uses the current SMS/phone/browser assistant, wording profiles, local Qwen adapter,
Store and reviewed action executor. The older desktop Companion is preserved.
No new provider, credential, live send, microphone recording or spending occurred.

Implementation checkpoint: `47190362fe1605ec488145323044cda66d7ab4e9`,
committed/pushed to `main` and matched against the remote ref. This records an
increment, with the acceptance limits below still open.

## Try it locally

Use the existing [voice lab](local-voice-lab.md) with its isolated fixture account:

```powershell
./ops/vance-voice-lab.ps1 -FixtureAccount -Minutes 15
```

Type `Company on personal`, `Company on habitat` or `Company on drycrew`.
The suffix names a retrieval context within the authenticated account. Company
is off until explicitly enabled. `Company off` returns to ordinary assistant work.
The setting carries across authenticated SMS and voice. The existing owner runtime
remains disabled; these commands have not been verified on the real handset.

| Command | Behavior |
| --- | --- |
| `Remember garden: orchids` | Save/correct that explicit fact in this company context, with source turn and update time. No implicit fact extraction. |
| `Forget garden` | Delete that scoped fact, clear this context's conversation retrieval and invalidate other pending responses. Drafts and work journals remain separate. |
| `Company clear` | Delete this context's facts, conversation rows and local home drafts; turn company off. Refuse while a home review has pending/uncertain work. |
| `Short routine` / `Short game` | Optional, deterministic nonclinical grounding/word-chain starters, also available without a model. |
| `Just listen` / `Give me a second` / `Bye` | Brief acknowledgment, no follow-up question or scheduled check-in. |
| `Wait` | Pause the voice reply and ask what should change. Existing approvals and external task state are separate. |
| `Contact a person` / `I'd rather talk to a real person now` | Explain human-contact options; never claim to connect or call someone. |
| `Priority mute` / `Human channel` | Pause company responses; invalidate prior company generation. Existing external work is separate. |
| `Resume company` | Resume company; browser speech/microphone require explicit human toggles after priority mute. |
| `Company offline` / `Company online` | Set the **analog** link state, not an actual carrier/network check. No reconnect dispatch. Other assistant work is unchanged. |
| `Company status` | Report scoped availability, pause/link state and bundled knowledge version. |
| `HOME RECHECK <draft ID>` | In the original private Company context, text or say a fresh check after confirming the simulated link. In browser voice, say “Check Gmail again” after hearing the unconfirmed status. VANCE checks the original Gmail operation. |

The browser's **Human channel · mute** button clears synthesis and stops the mic
locally before waiting for the server. It also sends the pause command when
connected. Context changes from SMS notify the browser through its existing
one-second receive polling loop; they stop playback/mic and clear the pane.
Those are control/transport observations, not measured acoustic stop times.
Required human dive/mission communications must remain independent of this lab.

Direct requests for a person get this guidance with or without a model.
Quotations, hypothetical questions and statements declining contact stay in
ordinary conversation. The [participant rehearsal](drycrew-contact-loss.md#run-a-participant-rehearsal)
records whether people felt heard and retained control, alongside separate
checks for privacy, draft recovery and the independent human channel.

### Check pause and human-contact requests

The prior wheel sent human-contact guidance for a statement declining
contact, a quoted line and a hypothetical question. Those replies now
use the ordinary conversation path. A direct request still gets human
options during an outage. It issues no contact request and leaves the
option to mute with the participant.

The prior browser sent a typed Wait before stopping speech that had
queued but had yet to start. The browser now cancels that reply before
it sends Wait. The next reply asks what should change using the
channel's wording profile. Just listen, Hold on and standalone
endings can finish without a question. The Store regression checks
that a pending exact approval keeps the same state throughout.

Three native Chrome runs used the packaged lab, an authenticated
WebSocket and a controlled speech queue. Each cancelled before sending
Wait, ignored the old playback events and kept the unplayed reply out
of saved conversation history. Synthetic playback events established
the ordering. Device audio and participant ratings remain open.
The source passed 224 tests, the exact package passed 421 and all
eight browser suites passed. The package matched 158 source paths.
Targeted typing retained the existing engine diagnostic.
The [local evidence index](../.vance/companion-wait-evidence-index.json)
records the wheel hash and fixture runs.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_presence.PresenceTests.test_only_direct_human_contact_requests_bypass_company_conversation test_pilot_presence.PresenceTests.test_company_wait_asks_what_to_change_and_leaves_approved_work_separate
node ops/test_voice_lab.mjs
```

## Local fallback during model loss

### See the simulated link and model readiness

The voice lab shows the simulated link alongside
the local model's readiness. Microphone status stays independent. The
link can be unknown, offline or online. The Windows launcher starts the
lab after it can identify the isolated supervisor, even while the model
is unavailable. When a fresh inference proof matches that supervisor and
the per-launch key, the browser reports readiness. An expired or missing
proof returns the panel to the local routine and game message. A manual
local endpoint without a supervisor proof is marked unverified.

The browser refreshes from local state about once a second, including
while idle. The update triggers no model request and never authorizes
work. Company off, human-channel mute and session close hide it. Restoring
the simulated link leaves the existing requirements for home-draft
review and dispatch in force.

The previous wheel rejected the new status subscription. Three Chrome
runs against the new wheel used a synthetic microphone and a synthetic
readiness proof. Recognition became available with the model unavailable.
The browser then showed offline conversation readiness, expiry, link
restore and priority mute. The nine idle status transitions took
1.002–1.016 seconds. There were zero model requests or outbound tasks.
The actual Windows launcher opened the isolated no-model session in
1.625 seconds and the isolated managed failure session in 2.172 seconds.
Both served a local routine and cleaned up the session on exit. Managed
failure was simulated with absent model assets. The source passed 219
tests. The exact wheel passed 366 tests and matched 158 source paths.
Eight browser contract suites passed. Physical power loss, carrier
delivery and participant audio evidence remain open.

```powershell
./ops/vance-voice-lab.ps1 -FixtureAccount -NoModel -Minutes 15
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_local_voice.LocalVoiceTests.test_idle_company_status_reads_proof_and_link_without_turns_or_requests
```

See `.vance/analog-availability-evidence-index.json` for the packaged
run, native samples and remaining acceptance gates.

### Earlier fallback and draft recovery checks

The local voice lab accepts `--no-model`. The Windows launcher exposes
the same mode through `-NoModel`. With `-FixtureAccount` it opens an
isolated local account without reading the owner configuration or
starting the model supervisor. Local text, installed browser speech,
and prepared offline recognition remain available. Company status
shows when open conversation is unavailable. Routines, games, local
drafts, priority mute and human-contact instructions remain available.

```powershell
./ops/vance-voice-lab.ps1 -FixtureAccount -NoModel -Minutes 15
```

An opt-in Company turn that encounters a model connection loss, a
temporary busy response or a deadline gives a short local answer
describing what still works. Company also offers this answer if
the model's readiness is unverified. The answer remains bound to the
current account and turn. A superseded or stopped turn publishes no
late fallback. Model recovery takes effect on the next user turn.
It creates no model retry for the old conversation and grants no
authority over the home draft queue.

Three prior-source regressions reproduced an outage escaping the
Company response, an absent model raising an attribute error and a
stopped turn reporting the transport failure. Three real loopback
WebSocket/SSE rehearsals exercised the current CLI with a model
fixture. Each received one HTTP 503 and one socket disconnect. Each
returned two fallback replies, served two short routine requests, and resumed
scoped conversation on a new turn. The local draft survived a
simulated link restore without any outbound task.

The actual Windows launcher reached its no-model session in 1.297
seconds in one run. It produced one local draft, zero inference
requests and zero outbound tasks, then removed the launch file and
released the listener. The initial test driver had to account for an
asynchronous recognizer-ready event. This measures local software
behavior. Physical network/power loss, real participants, acoustic
behavior and live handset acceptance remain open.

The first full run exposed one assertion tied to the older Company
“still starting” wording. The readiness test now checks the local
fallback and the word game while retaining the zero-inference
assertion. The ordinary assistant startup check still applies.
The final full pilot passed 831 tests with two scheduler skips.
The packaged run matched 143 paths to the source and passed
171 checks. Targeted typing, formatting, lint, compilation,
dependency checks and launcher syntax passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_presence test_pilot_local_voice test_pilot_reasoning test_pilot_company_controls test_pilot_privacy test_pilot_readiness -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-company-fallback
```

## Private Windows crew profiles

Run the lab from the crew member's own Windows sign-in.

```powershell
./ops/vance-voice-lab.ps1 -CrewProfile habitat -CrewTimezone America/Chicago -NoModel -Minutes 15
```

The account ID is `crew-habitat`. Its SQLite state and one-use launch
files live under that Windows user's local application data, outside
the repository and the owner's pilot database. The timezone is used
on creation. The same profile name opens the existing local state on
later launches. If a local model is already configured, omit
`-NoModel` and use the appropriate local configuration. Use separate
Windows users on a shared machine to separate access to profile files.

The launcher creates directories with protected access rules for the
current Windows user and SYSTEM. It refuses to open profiles with
unexpected directory access rules or redirected database paths. The
data remains local SQLite. Windows administrators and anyone sharing
the same Windows sign-in need to be treated as trusted.
[Microsoft directory access control](https://learn.microsoft.com/en-us/dotnet/api/system.io.filesystemaclextensions.createdirectory).

The [separate operator console](drycrew-contact-loss.md#separate-operator-console)
can mute the active local profile from another process under that sign-in.

Use `Company on habitat`, `Company offline`, `Company status` and
`HOME QUEUE` to rehearse. `Company clear` clears the selected
context's local facts, history and unreviewed drafts. Keep the
private `lab.json` next to the run's former launch file to inspect
saved drafts using the existing `company-inspect` command. Local
profiles have no carrier route, check-in schedule, action grant or
home-draft send review. Reconnecting leaves drafts in the local
journal. Sending still requires a separate connected account with
its exact review and approval path.

Three rehearsal sequences each opened two actual profiles and then
reopened the first. The nine PowerShell launches verified 36 path ACLs
covering profile directories, SQLite files and the runtime directory
and launch file. A directory with inherited rules was refused before
it acquired a database. Each profile retained its own saved facts.
The first profile recovered its exact draft and mute state after
restart. The second could inspect only its own database content.
Changing the first profile's simulated link to online queued no work.
An existing synthetic fixture launch also passed. The full pilot
passed 833 tests with two scheduler skips in 497.129 seconds.
The wheel matched 143 paths and passed 141 checks. Targeted typing
retained the existing service route annotation diagnostic. Lint,
formatting, compilation, dependencies and launcher syntax passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_local_voice.LocalCrewTests -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-crew-profile
```

The access-rule rehearsal used one Windows sign-in and isolated
profile names. A complete crew acceptance test still needs separate
Windows sign-ins, participants, physical device audio and the
independent human channel. Physical power loss and fleet deployment
remain open.

## Messages home

### Private browser draft editor

Open **Home drafts** in an active Company browser session. Enter the
recipient email, subject and message, then save. Open a saved draft to
read or correct it. You can ask VANCE for help wording the message in
the conversation and put the wording you choose into the editor. The
editor itself sends no draft text to the conversation or model.

The browser and host bind draft access to the current private session,
account and Company context. Closing the pane, switching contexts,
priority mute and disconnect clear the visible fields. A stale editor
cannot overwrite a newer version. Once a draft enters review, the
original stays frozen. The editor can save a linked copy with a new ID
and the current account epoch, even while the simulated link is offline.
The editor has no send control. A connected profile must still use
`HOME REVIEW <id>` and exact approval. A local-only crew profile keeps
the draft on the device.

If an identical draft in the same account and Company context has an
active review or an unconfirmed send, VANCE directs the owner to
activity before opening another review. It checks the exact recipient,
subject and body for linked copies, older drafts and independently
saved drafts. A changed payload follows the regular review and
approval path.

Three native Chrome runs with isolated local crew profiles saved,
changed and reopened the same draft. One run used a 420-pixel mobile
viewport. The literal recipient, subject and multiline body matched
the SQLite draft, with no draft text in chat history and no outbound
tasks. The context switch cleared the fields and list. A separate
loopback regression covered context changes while the browser was
idle. The exact-review regression confirmed that a payload in review
could not change through the editor. An initial browser run exposed
an interaction while the list was loading. The editor now waits for
that request before enabling its fields.

The full pilot passed 835 tests with two scheduler skips. Eight
browser source suites passed. The final wheel matched 143 paths and
passed 105 checks. Ruff, formatting, targeted typing, compilation
and dependency checks passed. These checks used local fixtures.
Participant use, device audio and provider delivery remain open.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_presence test_pilot_local_voice test_pilot_company_controls test_pilot_privacy -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -v
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-home-drafts
```

### Recover a copied draft after reconnect

The prior wheel opened a second identical review while the first send
was uncertain. In the updated Gmail fixture, the provider accepted one
message and the response timed out. The owner reopened the original
after revocation, reconnection and a journal restart, then saved a copy
while the simulated link was offline. Restoring the link opened no
proposal. `HOME REVIEW` held the matching copy until a read-only check
verified the original message. A fresh review then made an exact
proposal. The fixture recorded one send. A separate test held an
identical copy while review was pending and let a changed body open its
own review.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-draft-copies
$wheel = Get-Item .vance/wheels/home-draft-copies/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v -k copy_waits test_pilot_privacy
./.venv/Scripts/python.exe -m unittest -v -k matching_draft_review test_pilot_presence
```

All 422 packaged cases passed across the final test groups, including
154 messaging cases across four shards. The source suite passed 127
tests and eight browser source suites passed. The editor test confirmed
that **Save a new copy** sends the source ID and version outside chat.
The first serial messaging run reported an extra playback clear in one
Calendar correction fixture. That case passed three isolated runs on
each wheel. These runs used fixtures. The owner runtime stayed disabled
and spending was $0. Evidence is indexed in
`.vance/home-draft-copy-evidence-index.json`.

### Recover a draft edit after restart

The private editor saves the draft text, a revision and the edit's request ID
in one SQLite transaction. Returning a draft to its original wording advances
the revision. An editor holding the original revision must reopen the draft
before changing it. Existing drafts keep their content on upgrade and receive
fresh version tokens when opened.

While the draft is still editable, an exact retry of its latest committed edit
returns that saved revision. The draft, previous version, request ID and
payload must match. A replay with changed wording is rejected, and a draft
already in review stays frozen. Reopening the browser panel retrieves the
current saved draft after a lost connection.

A detached SQLite recovery fixture truncated the final commit frame of an edit.
On restart the journal recovered the previous payload and version together,
then committed the retried edit once. A separate fixture exited after the edit
committed. Its exact retry returned the saved version without advancing it.
Both exercised the actual store on isolated data. Only the SQLite copy in the
fixture was truncated.

Three authenticated WebSocket runs per build used six actual local voice CLI
processes per build. Each saved an offline draft, committed one edit, stopped the first
server with the edit receipt unread, and recovered it through a fresh launch.
The original draft ID, exact recipient and multiline body remained intact.
Restoring the simulated link preserved the draft and created zero dispatch
tasks. These runs simulate process loss and link changes.

Twenty packaged runs raced two distinct edits against the same version. One
edit committed in each run. Twenty simultaneous identical retries returned
the same saved revision to both callers and advanced the revision once.
The earlier wheel reproduced the stale version and post-commit retry failures.
The source and exact wheel each passed 148 focused checks. All 156 runtime
files in the wheel matched the source. No live provider request, account
change or spend occurred.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-draft-edit-reconnect.py
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_presence test_pilot_privacy test_pilot_local_voice test_pilot_company_controls test_pilot_context_handoff test_pilot_google_review
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/draft-revisions
$wheel = Get-Item .vance/wheels/draft-revisions/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-draft-edit-reconnect.py
.\.vance\activity-env\Scripts\python.exe .vance/probe-home-draft-edit-races.py
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_presence test_pilot_privacy test_pilot_local_voice test_pilot_company_controls test_pilot_context_handoff test_pilot_google_review
```

### Pause draft access at operator mute

The private browser editor now checks the local priority request within
its draft transaction. A request the operator has published can stop a
list, read, save or edit before the mute reaches the SQLite journal.
The browser host checks again after reading the draft and before publishing
any draft content. A priority notice sent during that request also suppresses
the draft reply.

The previous wheel accepted all four operations in the pending window,
changed a saved draft and returned its private body over a loopback
WebSocket when mute arrived after the read. The regression fixtures
exercise the actual signal file, SQLite store and authenticated loopback
WebSocket. They correlate the early stop and the journaled mute to the
same signal ID. After an explicit resume, the original draft and revision
are available and can be edited again. The local queue produced zero
dispatch tasks.

All 150 focused checks passed from source and from the exact wheel. Twenty
packaged repetitions of each race passed. The browser VM readiness and draft
contracts passed. All 156 packaged runtime files matched their source bytes.
Lint, formatting, targeted types, compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$suite = @('test_pilot_presence','test_pilot_privacy','test_pilot_local_voice','test_pilot_company_controls','test_pilot_context_handoff','test_pilot_google_review')
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/draft-priority-mute
$wheel = Get-Item .vance/wheels/draft-priority-mute/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
```

The owner pilot stays disabled. This evidence covers local transactions
and browser messages. The dry-crew acceptance run still needs real speech
and operator mute on the intended shared device, with an approved participant.

### Text commands

```text
HOME QUEUE {"to":"home@example.test","subject":"A note","body":"I miss the garden."}
HOME STATUS <draft ID returned by the queue>
HOME REVIEW <draft ID returned by the queue>
```

QUEUE saves the literal recipient, subject and body in one SQLite transaction.
Only those three JSON fields are accepted; duplicate keys, extra instructions,
ambiguous/multiple recipients and oversized payloads are rejected. Quoted text
is recipient-facing data and grants no authority. This increment supports email
drafts; it does not claim a spacecraft message transport.

Queue/restart/reconnection never creates a send task. REVIEW requires the analog
link set online, the current account permission epoch, the same account/context,
a supported Gmail contract and the unchanged exact payload. It atomically links
one proposed Gmail task and its exact SMS review. Even a standing Gmail grant
cannot bypass that new review. Repeated REVIEW returns the existing task ID,
including after a send/cancellation/uncertain outcome, instead of creating another
send. To materially revise the message, cancel/reconcile the old task and queue a
new literal draft. APPROVE and CANCEL keep their existing authenticated controls.
Bandwidth's delivered-review gate still applies. Dispatch/reconciliation reuse
the existing executor, provider journal, permission recheck and receipts.

Approve a proposed home review in the private Company session that opened it.
After leaving and returning, use HOME REVIEW again for a fresh exact review.
[Private session verification](home-link-recovery.md#keep-home-review-approval-in-its-private-session)

HOME STATUS uses the active account and Company context to read local
draft state and any saved review outcome. This works with the analog
link offline and makes no fresh provider check. It requests no approval.
Queued replies refresh against the journal before SMS dispatch or
supported voice playback. [Verification](home-link-recovery.md#live-gmail-search-and-saved-home-status)

When the Company's model is ready, ask about the saved outcome in
ordinary language. You can include the recipient's exact email address,
the subject in quotes, or the draft ID. VANCE uses the details together
and asks which draft if several match. The outage reply gives the exact
local command. [Lookup verification](home-link-recovery.md#selecting-a-saved-draft-by-recipient-or-subject)

The local activity view exposes draft state separately from the linked action's
current state and receipt. Provider-verified sent mail does not prove a recipient
read it. Inspect private facts/drafts locally, without piping them into routine logs:

```powershell
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.local.json company-inspect aarav habitat
```

## Context, authority and privacy boundaries

Company history/facts are scoped by account and named context; ordinary work
history/memory is excluded. Normal work retrieval excludes company turns and
scoped action receipts. SMS task/reply/part aliases and voice heard-prefix records
retain the same binding. A new company context, erasure or priority pause fences
late reasoning, queued company SMS, cached phone responses and playback acks.
Pausing company never proves a connected action stopped. The Company model can
select a read of an existing draft result, a guide topic or analog conditions. The
host adds the versioned company instruction as a system instruction, separately
from untrusted retained facts. No model pass can grant consent or execute work.

This is retrieval isolation, **not separate crew-member authentication or local
disk secrecy**. Existing account/channel authentication still applies; actual
crew deployment needs separately authenticated private accounts/devices.
Clear/Forget delete active retrieval copies and invalidate pending responses.
Original task arguments/results, outbox bodies, business receipts, phone-turn
journals and backups can retain audit copies. Full retention/deletion of those
copies remains an open product requirement; do not represent this as full erasure.
No separate vector index is introduced. Raw audio/expression scores remain outside
this memory path; Hume stays off.

Check-ins are off; no company schedule or engagement metric is created. Choosing
check-in frequency/quiet-hour UX and comfort/agency/feeling-heard evaluation remain
open. Nonclinical reflection and company do not provide therapy, diagnosis,
medical advice or operational flight/diving control. The bundled guide contains
local rehearsal procedures and no live telemetry. Offline model calls require
an HTTP loopback endpoint. The deterministic routine, game, guide and drafts
are available without an inference call.

## Evidence and limits

Commands:

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_presence.py' -q
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\ruff check prototype/imperium/pilot ops/benchmark_vance.py prototype/tests/test_pilot_presence.py prototype/tests/test_pilot_reasoning.py
.\.venv\Scripts\ruff format --check prototype/imperium/pilot ops/benchmark_vance.py prototype/tests/test_pilot_presence.py prototype/tests/test_pilot_reasoning.py
.\.venv\Scripts\mypy prototype/imperium/pilot/presence.py prototype/imperium/pilot/reasoning.py prototype/imperium/pilot/local_voice.py prototype/imperium/pilot/voice_conversation.py
.\.venv\Scripts\python -m compileall -q prototype/imperium/pilot ops/benchmark_vance.py
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m pip wheel --no-deps --wheel-dir .vance/presence-wheel-final .
```

New component scenarios exercise real Store transactions, the shared voice path,
an actual loopback WebSocket, separate fixture mailbox state, exact reviewed
recipient/body, duplicate intake/review, revoked permission, cross-context/account
access, stale replies/playback, explicit fact corrections/deletion, private company
and priority mute. A child process queues through production code then exits
abruptly with `os._exit`; reopening after a simulated day preserves the unsent
draft without creating an action. This demonstrates process-loss recovery, not
physical power-loss/disk guarantees. Link loss/delay are explicit analog settings,
not a carrier outage experiment. JS VM contracts include priority mute and explicit
playback resume; they are not microphone or acoustic measurements.

Frozen regression: **339 collected, 337 passed, two existing opt-in scheduler
skips**, 96.847 s. There are twenty new presence tests and one reasoning-contract
test. Ten JS VM contract groups pass. Lint/format, targeted four-module mypy,
compile, dependency check and isolated wheel build pass. Whole-package mypy still
has the same normalized 57 pre-existing diagnostics in six files. The final wheel
SHA256 is `dad2d44e1f7e7253cdfa533d81f23bab4610cbedafe2b7fc0624b1c60e86807a`.
Source/packaged files are compared separately in the private evidence index.

The isolated benchmark supervisor and all three children exited0 without forced
stops. Its stop command briefly returned `runtime-replaced`/`stop_complete:false`;
subsequent authoritative runtime status was stopped/inactive, all child exits0,
and process/listener checks found no remaining model/web/worker/tunnel service.
The owner Scheduled Task stays Disabled; ingress remains absent and SMS allowance0.

Actual existing Qwen3-4B: six synthetic company threads, two runs, **12/12 basic
contract checks**, both exact keepsake/literal checks present. Overall median
6.775 s/p95 33.823 s, n=12; first request 33.823 s, subsequent median 6.671 s/p95
8.880 s, n=11. These labels do not prove cold/warm caches. No tools ran. Reading
the replies exposed **two human-contact capability misstatements** despite green
basic checks. The raw report is preserved; those cases do not pass semantic
acceptance. Production now routes explicit human-contact requests deterministically
and rejects observed model promises to connect/send. Final host replay of all
12 recorded plans passed its bounded contracts, with two deterministic routes,
ten recorded plans and **zero new inference/provider calls**. This is not a second
model run or proof that all misleading phrasing is caught. Whole-thread style,
comfort, agency, nonclinical sensitive scenarios and blinded listening remain open.

Private ignored evidence: `.vance/benchmarks/company-qwen-v1.json`,
`company-final-host-replay.json`, `.vance/presence-tests-frozen.txt`, mypy/build
records and the presence evidence index. Public reproducible data:
`prototype/tests/fixtures/vance_company_v1.json`. The raw report records its
original contract hash; final replay records the final host hash. No private
configuration, report, phone, credential, owner content or vault is committed.

All Batches A–C remain open. Next independent gates: actual owner mic/listening,
noisy/limited-audio dry-crew trials, optional check-in/recall UX and complete audit
copy erasure. Hume needs independently verified access, consent, retention/deletion
and a $0 allowance before any upload. Handset/action/call acceptance still requires
resolving Bandwidth Build send authorization (the recorded HTTP403), then a distinct
authorized run with callback/provider/handset evidence. Preserve the original
uncertain SMS journal and never resend it blindly. Native iPhone messaging access,
human comfort ratings, actual crew privacy and operational validation are unproven.
