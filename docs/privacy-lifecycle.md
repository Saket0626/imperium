# Local privacy lifecycle increment

## Keep an issued Google failure recoverable during Company deletion

`Company clear` now holds the home draft when a failed send reached the
issuing stage and its outcome is still unconfirmed. `Company erase`
fences dispatch, removes the draft and conversation copies, and reports
erasure pending while it keeps the original recovery payload. Once
owner reconciliation verifies the outcome, resuming erasure removes the
remaining scoped content and keeps the operation ID blocked from replay.

The previous package cleared the draft and reported full erasure in two
fixtures where Gmail accepted the message and the adapter received a
conflicting HTTP result. The updated fixtures held the draft and resumed
an incomplete erasure after Google disconnect and restart. Reconciliation
used only mailbox GETs and established one message to the exact address.
The separate personal fact survived. A different account's no-send
record could not release the hold. A same-account terminal `not-submitted`
record let clear and erase finish with Google disconnected and zero
provider requests. These were local fixtures, and external mailbox copies
remain outside the erasure scope.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/home-copy-failed-issued/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v -k failed_issued_home -k accept_issued_failure -k unknown_effect_blocks_full_erasure -k google_unsent_erasure test_pilot_privacy

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/issued-home-erasure
$wheel = (Get-Item .vance/wheels/issued-home-erasure/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k failed_issued_home -k accept_issued_failure -k unknown_effect_blocks_full_erasure -k google_unsent_erasure test_pilot_privacy
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_calendar_plan test_pilot_receipts
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q -k status -k exact_review -k google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification test_pilot_readiness
```

All 825 distinct packaged tests passed, including 190 privacy and
recovery cases and 13 filtered phone cases. The six focused cases
passed four packaged runs. Ruff, targeted typing, compilation, package
integrity and dependency checks passed. The owner runtime stayed
disabled and spending was $0.
The saved outbound Bandwidth HTTP 403 still needs a provider determination
on SMS eligibility for the existing trial before another live send.

## Erase a Google write refused before transport

Company erasure can now resolve an uncertain Google write using the
connector's terminal `not-submitted` record. The erasure job reads that
proof for the same account and operation from the local connector journal.
It works after Google disconnects, without loading OAuth credentials or
making a provider request. The cleanup keeps an opaque replay tombstone.
The recipient, subject and body are removed from VANCE's local scope.

In the local erasure fixture, erasure begins after the connector reserves
the approved Gmail write. The action stays unresolved until the final
authorization check records that transport never started. The previous
wheel retained that unresolved payload after the owner reopened the
journal and disconnected Google. The updated fixture removes the scoped
content, including the saved draft. It preserves a separate context's fact.
An injected failure in connector cleanup leaves the job pending. A second
reopen and resume complete it, and the old ID refuses execution after a
new Google connection.

A timeout after the connector entered transport still retains the original
operation for reconciliation, even when the fixture mailbox contains no
acceptance. A terminal proof from a different account leaves it unresolved.
These are local journal and fixture transport checks. External mail copies
remain outside local erasure. The owner task is disabled and spending was $0.

The final wheel passed 654 distinct tests, including 37 phone cases.
The new recovery and timeout cases and the existing accepted-mail control
passed four additional packaged runs. All 158 runtime files matched
source. Lint, formatting, targeted typing, compilation and dependencies
passed. The package and evidence hashes are indexed in
`.vance/google-unsent-erasure-evidence-index.json`.

```powershell
$python = './.venv/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/google-unsent-proof/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v -k google_unsent_erasure test_pilot_privacy
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-unsent-erasure
$wheel = (Get-Item .vance/wheels/google-unsent-erasure/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_management
& $python -m unittest -q test_pilot_calendar_plan test_pilot_receipts test_pilot_revisions test_pilot_service test_pilot_adversarial test_pilot_draft_review test_pilot_context_handoff
& $python -m unittest -q test_pilot_voice_service test_pilot_rbm_runtime test_pilot_bandwidth_integration test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q -k correction -k clock -k streamed_calendar -k pending_google_disconnect -k private -k handoff test_pilot_bandwidth_voice
```

## Erase an RCS reply that never reached the send check

A configured RCS message keeps its reserved state until the final
request check commits. A timeout or expired worker lease while the
message is still reserved records a failure to start the send. If
Company erasure or Google disconnect arrives during reservation, it
cancels the send. Local erasure can remove reserved content without
waiting for a receipt. A request that passed the final check and has
an unresolved outcome still needs reconciliation on its original
message ID.

The previous build left five fixture cases uncertain even though the
RCS request never reached the network. The updated build handled the
worker interruption, setup timeout, Google disconnection, signed
erasure during request preparation, and a saved uncertain reservation.
An upgrade replay used the prior package to save a blocked erasure job.
The current package completed that same job, verified that the private
reply bytes were gone from VANCE's journal, and found no task to replay.
When a fixture POST had occurred, a timeout still left the outcome
uncertain and erasure waited for the matching signed receipt. Both
post-send cases made one original fixture POST each.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/rcs-unsent-recovery
$wheel = (Get-Item .vance/wheels/rcs-unsent-recovery/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -v -k rcs_erasure -k failure_before_final_request -k disconnect_before_final_request -k timeout_after_final_request -k crash_before_request_authority test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_service
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_context_handoff test_pilot_sms_parts test_pilot_google test_pilot_google_review
& $python -m unittest -q -k handoff -k private -k rcs test_pilot_bandwidth_voice
```

The wheel passed 490 distinct tests, including 36 phone cases. All
seven focused cases passed four packaged runs. All 158 packaged
runtime files matched source. Lint, formatting, targeted typing,
compilation and dependency checks passed.

These are local transport and journal fixtures. The owner runtime
stayed disabled and spending was $0. Live RCS still needs an approved
agent, an accepted tester and iPhone delivery evidence. Local evidence
is indexed in `.vance/rcs-unsent-recovery-evidence-index.json`.

## Complete local erasure after a bound iMessage delivery

When Company erasure starts with an accepted iMessage still awaiting
delivery, it fences the task and retains the original dispatch ID, Apple
GUID and acceptance record. The Mac receipt watcher can continue reading
delivery evidence for that exact operation while it is uncertain. It verifies
the saved acceptance and retains the original account, chat and grant checks.
Once the matching delivery mark commits, `company-erasure-resume` can
clear the scoped payload and native ID from VANCE's journal.

The previous wheel skipped the operation after erasure changed its state
to uncertain, even with the exact delivery mark committed. The updated
fixture reopened VANCE's journal, verified that a different GUID and a
GUID without its matching acceptance record both left erasure pending,
then reconciled the original GUID. Resuming the same erasure removed
the text from the local database file. The fixture made one original
submission and zero retries. The selected Messages database retained its
copy. This used synthetic Messages and transport data on Windows.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/imessage-erasure-receipt
$wheel = (Get-Item .vance/wheels/imessage-erasure-receipt/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -v -k reconcile_after_company_erasure test_pilot_mac_messages
& $python -m unittest -q test_pilot_mac_messages test_pilot_mac_attributed_text test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_context_handoff
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_service
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_google test_pilot_google_review
```

The source passed 27 Mac reader and archive tests. The exact wheel
passed 445 distinct tests. The erasure regression passed four packaged
runs. All 158 packaged runtime files matched source. Lint, formatting,
targeted typing, compilation and dependency checks passed.

The owner runtime stayed disabled and spending was $0. The live
iMessage path still needs trusted send-to-GUID evidence on the approved
Mac and an iPhone observation. Bandwidth outbound authorization remains
open. Local evidence is indexed in `.vance/imessage-erasure-receipt-evidence-index.json`.

## Keep a saved home draft local until Gmail can review it

`HOME REVIEW` checks the current simulated link, account epoch and
local Gmail connection before creating an exact proposal. Gmail needs
both send access and read access to verify the sent message. A revoked
or incomplete grant keeps the draft on the device. An unfinished
credential publication gives the owner a retry prompt. These checks
read local state and make no provider request.

The prior wheel opened reviews with a revoked or read-only grant and
raised a connection-changing error during publication. The updated
fixture kept each draft local. Finishing publication created no task.
A new `HOME REVIEW` on the same current-epoch draft opened one exact
proposal despite a standing grant. A fresh approval then verified one
fixture message with the expected sender, recipient, subject and body.
Repeating review caused no second send. A separate revoked draft kept
its exact contents after reconnect. Review required a fresh draft under
the new account epoch.

```powershell
$wheel = Get-Item .vance/wheels/home-gmail-review/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v -k home_review test_pilot_privacy
```

The source suite passed 90 tests and the exact wheel passed 420 distinct
tests. The three focused cases passed three repeats. All 158 runtime
files matched source. Targeted typing, lint, compilation and dependency
checks passed. These are local credential and provider fixtures. The
owner task stayed disabled and spending was $0. The original uncertain
SMS and Bandwidth outbound `403` stay in the journal. Test and package
evidence is indexed in `.vance/home-gmail-review-evidence-index.json`.

## Repair retired replies when the journal opens

An older account journal could still hold reply copies after a
completed reconnect. The credential store had already moved past its
revocation marker, so the worker's disconnect synchronization skipped
those records. The previous package also left copies in a journal
opened while a legacy connection publication was pending.

Opening the journal now uses its own recorded disconnect and pending
publication markers to clear the retired copies. The repair uses the
existing account epoch and runs in the same SQLite transaction as the
schema checks. The completed disconnect retains its original provider
revision while its cleanup version advances. An interrupted publication
stays fenced until recovery matches the saved credential's publication
identifier. The repair itself reads only the main journal.

In fixtures a fresh reply from the current epoch still submitted once
with its exact text. A pending legacy publication kept Calendar access
closed until the normal recovery verified it. When SQLite rejected a
cleanup write, the transaction rolled back and retained the old marker.
The next open removed the copy and advanced the marker.

Source and the exact wheel each passed 310 focused tests. The three
startup cases passed four packaged repetitions each. All 155 package
paths matched source. Lint, formatting, targeted typing, compilation
and dependency checks passed.

```powershell
$wheel = Get-Item .vance/wheels/google-reconnect-cache/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_privacy test_pilot_management test_pilot_google test_pilot_google_review test_pilot_receipts test_pilot_presence test_pilot_adversarial test_pilot_rbm_runtime test_pilot_bandwidth_integration test_pilot_messages test_pilot_local_voice test_pilot_voice_service test_pilot_context_handoff
```

These are local journal and transport fixtures. The owner task stayed
disabled, the original protected SMS evidence hashes matched, and
spending was $0.

## Clear ordinary reply copies from the retired Google context

The earlier cleanup cleared a fixture Calendar read and its visible
history. A later reply rephrased an imported Calendar memory, and the
next turn could see that paraphrase in history. Both turn results and
their outgoing text rows still held copies after disconnect. The same
copies survived reopening a database whose disconnect had already
been marked complete by the previous package.

Disconnect now removes the rendered reply from each ordinary
conversation in the retired account epoch and removes the matching
text bodies. The retired scope covers replies whose old rows lack
per-reply source attribution. The cleanup keeps the source prompt,
action arguments, presentation metadata and delivery IDs. Company
turns retain their existing separate scope. A still-disconnected
account can upgrade the cleanup marker without changing its epoch or
clearing fresh local replies from the current epoch.

The fixtures use a real Calendar connector against local HTTP data
and a synthetic reasoner that receives an imported memory. They
exercise a paraphrase and follow-up, one submitted text and one
cancelled text, plus a separate account and Company thread. The
matching SMS delivery ID still reconciles. An independent configured
RCS fixture keeps the exact native ID and reconciles matching signed
delivery after clearing its body. Duplicate callbacks keep the
verified state without another submission.

Source and the exact wheel each passed 273 focused tests. The three
boundary cases passed four packaged repetitions each. All 155
package paths matched source. Lint, formatting, targeted typing,
compilation and dependency checks passed.

```powershell
$wheel = Get-Item .vance/wheels/google-conversation-copies/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_privacy test_pilot_google test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_bandwidth_integration test_pilot_local_voice test_pilot_voice_service test_pilot_context_handoff test_pilot_revisions
```

This is local journal and transport fixture evidence. The owner runtime
stayed disabled, the protected SMS evidence hashes matched, and
spending was $0.

## Recheck queued text at transport submission

The previous package released a cached Calendar reply when its SMS
adapter finished setup after Google disconnected. It also passed a
native reply through an endpoint prepared after revocation. A third
fixture reached Bandwidth's message POST after a disconnect during
OAuth. In all three cases the token-store marker was already committed
and the account journal still had the old epoch.

The direct SMS worker now rechecks its lease and the local disconnect
marker after adapter setup. The native iMessage/RCS contract checks
the same marker when reserving the prepared endpoint. The configured
Bandwidth client also rechecks the reserved operation after OAuth and
before the message POST. The check reads local metadata and does not
access Google credentials or contact Google.

The fixtures confirm that the three old bodies stayed local and the
worker applied cleanup. A fresh local reply reached the Bandwidth
fixture once after cleanup, with its exact outgoing text and native
submission ID. A temporarily unreadable marker releases the issuing
reservation and schedules a bounded retry. The test confirms a later
check must pass before the reply can submit.

The source suite passed 1,077 tests and skipped two opt-in cases.
All four boundary cases passed four repetitions on the exact wheel.
The first packaged run hit a Windows SQLite file lock during voice
fixture teardown. The case passed in isolation and all 308 packaged
tests passed on rerun. The two targeted typing diagnostics match the
previous source. Ruff, formatting, compilation and dependency checks
passed. All 155 wheel paths matched source.

These are local transport boundaries. A request already handed to a
provider still needs receipt reconciliation. The native endpoint test
covers reservation. A later [RCS SDK fixture](messaging-channels.md#recheck-rcs-authority-after-oauth)
covers credential refresh and HTTP preparation. The owner runtime
stayed disabled, both protected SMS evidence hashes matched,
and spending was $0. [Live acceptance gates](PILOT_ACCEPTANCE.md#active-acceptance-gates)
remain open.

```powershell
$wheel = Get-Item .vance/wheels/text-disconnect-fence/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_privacy test_pilot_messages test_pilot_bandwidth_integration test_pilot_bandwidth test_pilot_rbm_runtime test_pilot_profile_threads test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_revisions test_pilot_voice_contention test_pilot_context_handoff test_pilot_voice_analysis
```

## Fence ordinary voice replies during a pending Google disconnect

The local token store can record a disconnect before the main
conversation journal finishes applying it. The old package
released an ordinary model reply in that window on both phone
paths. A reply in synthesis sent audio, a reply already
playing sent more packets, and the cached Gather/Say response
included the old text. The existing status path already had
a pending-marker check.

Voice now checks the local marker and the applied cache-cleanup
record before releasing a reply. The check uses read-only metadata
and the same account journal snapshot as session validation.
The phone stream can discard pending playback or send a clear
for audio it has already queued. Gather/Say can discard the stale
cache. A late browser playback acknowledgment cannot add the
reply to history. Starting a fresh local session applies the
pending disconnect before it captures the account epoch.

The signed fixtures revoke only the fixture token store, so the
main account epoch stays unchanged while the stale media is
blocked. This exercises the gap directly. The focused source
checks also preserve the status-specific behavior and verify that
a fresh local-only conversation can continue after cleanup.
Carrier playback after VANCE has already submitted audio still
needs handset evidence.

Six focused source checks, five final packaged boundary checks
and the 213-test packaged suite passed. All 155 package paths
matched source. The prior and current wheels also ran the same
signed Calendar conversation with a healthy fixture connector.
Each verified exactly one Friday write after fresh approval and
produced matching follow-up text. Lint, formatting, compilation
and dependency checks passed. The two typing diagnostics match
the prior source. Owner disabled and $0.

```powershell
$wheel = Get-Item .vance/wheels/voice-disconnect-fence-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_privacy test_pilot_revisions test_pilot_voice_contention test_pilot_context_handoff test_pilot_voice_analysis -q
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --model .vance/assets/vosk-model-small-en-us-0.15 --source wheel --analysis off --acknowledged-correction .vance/interruption-baseline-waveforms.json --resume-during-reply
```

## Earlier privacy lifecycle checkpoint

Implementation checkpoint `e0d510f86bb6ad8cfbcba9f06932cc908f38f0cd` was
committed/pushed to `main` and matched against its remote ref.

This increment addresses requirement16 and the company retention gap. It does
not claim full account deletion, backup destruction, separate crew authentication,
provider-side message deletion or completed Batch C acceptance. All implementation
verification uses synthetic local data; the owner's real connection, content,
credentials and original uncertain SMS journal are untouched.

## Managed carrier reply storage

Managed Twilio and Bandwidth journals now retain the ready turn and
transport identifiers. Result callbacks load the reply from the
account's assistant journal, or refresh the bound task status. The
same call, turn and context checks authorize playback after the read.
A managed restart securely clears reply strings from the previous
carrier cache and can still serve a current ready turn from the
assistant journal.

Company erasure also clears legacy payloads for the selected call and
sequence in the account's configured local carrier journals. That step
uses saved bindings and can run through local management with the voice
service offline. A locked SQLite journal leaves cleanup pending. The
existing erasure fence blocks playback during cleanup, and resume
compacts the matching journals and preserves unrelated rows.

The synthetic Twilio fixture checked the signed reply, both SQLite
stores, an actual held reader, retry after release and the unselected
row. The restart fixture served the saved answer with one model call
across both runtimes. The Bandwidth fixture checked the same cache
boundary before a signed result. Provider audio and external
provider logs, backups and filesystem snapshots have separate scope.

The full pilot passed 931 tests, with two opt-in scheduler skips.
The wheel passed 103 focused checks, and all 150 packaged paths
matched source. Lint, formatting, targeted typing, compilation and
dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m mypy prototype/imperium/pilot/privacy.py prototype/imperium/pilot/voice.py prototype/imperium/pilot/voice_service.py
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-reply-privacy
.\.venv\Scripts\python.exe .vance/check-phone-reply-privacy-wheel.py
```

## Owner controls

While company is enabled, **`Company erase`** requests scoped local content
erasure. It is stronger than `Company clear`, which remains a retrieval-level
control. Erasure explicitly cancels undispatched work in that company context;
speaking/priority-mute controls continue to leave external work separate.
Authenticated owner SMS fences old dispatch in its intake transaction, before
the worker can wait behind other work. Voice explains how to use authenticated
text or local controls and never erases from a transcript, following the existing
voice-to-exact-text approval boundary. Imported text, an assistant reply, a model
action or retained memory cannot authorize erasure.

Local owner management also supports:

```powershell
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.local.json company-erase aarav habitat
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.local.json status aarav
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.local.json company-erasure-resume aarav <job-id>
```

The commands above are product instructions, not commands executed against the
owner's state during development. Local controls retain the existing private
configuration/OS-user trust boundary. The activity view exposes opaque erasure
job IDs, state and unresolved task IDs; resume does not require remembering a
deleted context label. A job belonging to another account is refused.

## Copies and scope

| Location | Scoped company erasure |
| --- | --- |
| Conversation messages and explicit company facts | Delete the selected context's rows. Other accounts/contexts and ordinary work remain. |
| Home drafts | Delete local draft payloads; linked operation IDs are captured before deletion. |
| Conversation task arguments/results and SMS bodies | Replace selected content with deletion metadata; cancel undispatched work and remove its approvals. |
| Descendant task/outbox copies and schedules | Include descendants, disable matching schedules and remove their arguments. |
| Legacy replacements of private home reviews | Follow the exact correction links into replacement payloads, review and reconciliation tasks, copied text turns, and voice reply caches. |
| Activity details | Remove selected tasks' detailed payloads; retain state/usage metadata. |
| Local/phone voice reply caches | Clear cached reply text and invalidate old turns/playback acknowledgments. |
| Context labels | Replace old labels with an opaque scope ID; retain no selected label in these current database records. |
| Encrypted Google mutation receipts | Remove selected receipt payloads and retain permanent operation erasure markers. No Google API call. |
| Current SQLite freed pages and WAL | Checkpoint/truncate and compact. Busy readers produce a resumable cleanup state; they are not forcibly stopped. |
| Deduplication/event IDs, fingerprints, task states, usage and erasure metadata | Retain bounded non-content records to refuse duplicate callbacks/dispatch and explain deletion state. |
| General assistant preferences, Google connection/grant, other contexts/accounts | Outside this scoped erasure. |
| Already sent provider messages/events, provider logs, downloads, exports, OS snapshots and independent backups | Outside this scoped erasure; no deletion claim. |

Successful cleanup is verified against logical rows and current database/WAL
files. It is not a claim about physical SSD remapping, historical filesystem
snapshots or independently copied data. No vector index is introduced. Raw audio
and Hume scores remain outside durable personal memory by default.

## Durable state and uncertain effects

An erasure first commits a permanent account/item fence. Pending approval,
dispatch, SMS, memory writes, channel proposals, stale model results, cached
phone turns and later provider-receipt writes cannot recreate erased content.
The main journal records provider operation IDs before its payload is removed.
Separate main/provider databases are coordinated through the durable job, not
represented as a single atomic transaction.

The selected company context cannot reopen while its erasure is unfinished;
other contexts and ordinary assistant work remain available. Resume uses the
original fenced scope. Resuming an already completed job does not erase data
entered after completion. A restart before the worker runs can resume the
requested scope by opaque job ID, without retaining its label after cleanup.

### Erasure of older home correction copies

In three isolated CLI trials, the `a190f8d` package reported a completed
erasure while a replacement of a private home review retained its email
payload and text notice. The original task tree did not include the
replacement. The updated collector follows the saved correction target,
replacement and related turns inside the account. It excludes ambiguity
holds because those rows can point to unrelated work.

Resuming the old job uses its saved scope, including when a new session
has reused the context name. In the three upgrade trials the new package
removed the old text, arguments and fixture marker from current SQLite
files. The new draft and fact survived, and a duplicate resume stayed
complete. The upgrade trials used the actual owner-management CLI with
isolated databases and zero external requests.

A separate test fenced a two-revision chain at authenticated text intake
and reopened the database before running cleanup. It removed the old
notice, text and cached spoken reply, while keeping the final uncertain
Gmail operation's recovery payload. The production connector then
verified one fixture mailbox copy using GETs. Resuming erased the local
encrypted receipt and recovery payload. The independent mailbox still
contained exactly one email. A separate account and another Company
context kept their own data.

The first collector scanned the task journal for each selected turn.
The final collector builds the account's copy links once before walking
them. On the matched 3,000-turn packaged fixture, the collection step
took 19.59 seconds in the first build and 109 ms in the final build.
Both selected the same 6,000 event IDs and 3,000 task IDs. These are
single local samples of collection, with commit and compaction outside
the timed interval. The full pilot passed 976 tests with two scheduler
skips. The final wheel passed 112 tests and matched all 150 package
paths. Lint, format, targeted typing, compilation and dependency checks
passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_privacy -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-erasure
.\.venv\Scripts\python.exe .vance/check-home-erasure-wheel.py
.\.venv\Scripts\python.exe .vance/probe-home-erasure-upgrade.py
```

The next Batch C check is a participant rehearsal with a private voice
session, deliberate link loss and a saved draft. Compare the journal
before reconnect, after recovery and after any explicitly approved send.

| State | Meaning and exact next step |
| --- | --- |
| `requested` | Authenticated text intake committed the dispatch fence; local content cleanup is queued. No erasure completion is claimed. |
| `awaiting-reconciliation` | Retrieval is cleared, company is off and retries are fenced. An already issuing/uncertain external action retains its recovery payload. Resolve the listed task using the existing read-only reconcile control or matching delivery callback, then resume this erasure. No automatic resend/reconcile. |
| `provider-purge-pending` | Main content is removed/fenced; the local encrypted journal needs its existing local key/access or a retry after a database failure. Resume by job ID once available. No provider credential or network request is required for local purge. |
| `storage-cleanup-pending` | Logical content is removed, but SQLite storage cleanup could not finish. Let the blocking reader finish and resume. |
| `complete` | Scoped content is removed from the current supported local stores; deduplication metadata remains. The exclusions above still apply. |

An uncertain operation is never called cancelled or erased in full. If it was
accepted externally, that effect can remain after local erasure. An actual Google
connector test accepted exactly one synthetic email, lost its response, performed
GET-only reconciliation, then erased local content. Send count stayed one.
An SMS status callback can resolve uncertainty without queueing another audit or
outbound reply into the erased context. Repeated/out-of-order callbacks cannot
restore a completed erasure. Provider erasure markers survive process restart
and reconnection; reusing the old operation ID is refused before a business request.

## Google disconnect is a separate operation

The existing `google-revoke` command revokes the local grant before its existing
best-effort provider revocation request. Local token revocation, including a
resource 401 or a confirmed `invalid_grant` on token refresh, notifies the
account Store. A persistent connection-revision marker makes this cleanup
idempotent. On subsequent SMS/voice
turns a local status check repairs a missed notification without a provider call.

Disconnect increments the existing account permission epoch, removes Google
standing grants, cancels pending old work/responses and invalidates voice sessions.
Already issuing work remains uncertain. It clears ordinary work conversation
retrieval, known provider-sourced memories, imported Gmail lead records/actions
and cached read-result payloads. The cache cleanup follows the saved IDs to
Google-backed briefings, saved read-status replies and their SMS or native text
parts. It also clears [ordinary reply copies](#clear-ordinary-reply-copies-from-the-retired-google-context)
from the retired account epoch. The same transaction clears the rendered bodies
and retains delivery identifiers. It clears revision focus so old imported context cannot enter the
next correction. The model's available operations exclude Google while the
locally configured connection is absent or revoked.

Explicit owner-saved facts/company contexts and owner-intake lead records remain
user-selected data. The current implementation has no automatic extraction into
those explicit company facts. Historical audit records outside the tracked
Google read lineage and encrypted mutation journals can remain after disconnect.
The old account epoch fences those records from fresh conversation retrieval.
Preserving mutation identity prevents reconnect from causing duplicate effects.
Account-wide audit retention and physical purge remain separate.

### Retire cached read replies at disconnect

The text worker checks the local revocation marker before dispatch, including
when the revocation notification was missed. This check reads the revision
without opening credentials or contacting Google. A still-revoked account on
an older Store schema can clean previously cancelled copies in old account
epochs and keep its current permission epoch.

Three regression cases failed on the previous code. A direct Calendar reply
sent after a missed revocation notification. Calendar and Gmail read replies,
a saved status reply and a briefing retained their imported content after
revocation. An older disconnected Store retained its cancelled text copy.
The updated tests exercise the real Google connector with fixture HTTP, a
separate account, preserved owner text, reconnect and repeat notifications.

A scheduled Calendar fixture through the signed Bandwidth routes produced
seven text parts. The worker submitted one before revocation and cancelled the
remaining six. The prior wheel kept all seven stored message bodies. Updated
source and wheel cleared all seven. A signed callback after database reopen
still verified the first part and a duplicate caused no second send. This
used one fixture Google GET, one fixture SMS submission and $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_privacy test_pilot_google test_pilot_calendar_plan -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-disconnect-cache
```

The owner grant stayed intact. The live handset workflow still needs
outbound Bandwidth authorization and independent handset and callback proof.

### Recheck rendered status at streaming submission

An explicit Bandwidth status request keeps the exact task or home draft
selected by the original turn. The host refreshes that binding after
synthesis. If the saved result changed, it renders the new wording once
without another model call or provider request. Before each audio chunk,
it compares the current owner-scoped evidence and message against the
rendered version. A busy read gets a short retry window. When the binding
cannot be confirmed, the host withholds the chunk and clears remaining
playback if it already submitted part of the clip.

An unapplied Google disconnect marker also blocks submission. The
playback loop reads the marker without opening credentials or waiting
for a writer. The later normal disconnect cleanup still expires the
session and clears saved data. The carrier session keeps no duplicate
assistant reply in its journal because this transport provides no
playback acknowledgment.

The previous wheel submitted proposal audio after verification, submitted a
cached receipt after disconnect during synthesis, and let all 25 fixture
chunks through without issuing a clear after disconnect during playback.
In source and the rebuilt wheel, each of the three scenarios passed twice.
The completion scenario submitted the verified wording. The disconnect
scenarios withheld pre-playback audio or issued one clear for the active
clip. The fixture uses a real loopback WebSocket, synthetic audio and a
seeded local receipt. It does not measure whether the carrier heard or
cleared audio physically, and it makes no connector writes.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_local_voice test_pilot_voice_service test_pilot_google
.\.venv\Scripts\python.exe .vance/probe-voice-status-playback.py source 2
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-status-playback
$env:PYTHONPATH = '.vance/wheels/voice-status-playback/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-voice-status-playback.py wheel 2
```

## Verification and remaining acceptance

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_privacy.py' -q
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\ruff check prototype/imperium/pilot prototype/tests/test_pilot_privacy.py
.\.venv\Scripts\ruff format --check prototype/imperium/pilot prototype/tests/test_pilot_privacy.py
.\.venv\Scripts\mypy prototype/imperium/pilot/privacy.py prototype/imperium/pilot/presence.py prototype/imperium/pilot/reasoning.py prototype/imperium/pilot/voice_conversation.py prototype/imperium/pilot/local_voice.py
.\.venv\Scripts\python -m compileall -q prototype/imperium/pilot
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m pip wheel --no-deps --wheel-dir .vance/privacy-wheel .
```

Twenty-three new tests inspect real Store rows and file bytes, actual encrypted token
rows, fixture inbox state, exact recipients/payloads, GET-only recovery, a real
connector401, stale model/voice/lease responses, pending approvals, cross-account
job access, imported versus owner lead records, restart/reconnect, late provider
finish, SMS callbacks and resumable journal/storage cleanup. The browser contract
test covers clearing the pane/playback for `Company erase`. These are synthetic local
application/connector/JS-VM checks, not new live Google, handset, microphone or
human crew evidence. Busy cleanup is injected; no real user process is stopped.

No model inference or Hume request is needed for this increment. The owner task
stays Disabled, public ingress absent, SMS allowance0 and spend$0. All Batches
A–C remain open. Broader retention/deletion UX, private crew authentication,
optional check-ins and human voice/comfort evaluation remain outstanding. Live
handset/action/call still needs the recorded Bandwidth403 authorization dependency
resolved within approved resources. Native iPhone transport remains unverified.

Frozen results: **362 collected,360 passed,two existing scheduler skips**,104.147 s.
All23 new privacy scenarios pass;11 JS VM groups pass. Lint/format, five-module
mypy, compile, dependency check and isolated wheel/source checks pass. Whole-package
mypy retains the same normalized57 existing diagnostics in six files. The wheel
SHA256 is `21b9e57a194f93af6bb84db0a79da9866024026ff750237319b87f4d1a1b5ec5`;
thirteen packaged source/asset files match working-tree bytes. Private ignored
evidence: `.vance/privacy-tests-final-frozen.txt`, `privacy-mypy-frozen.txt`,
`privacy-wheel-frozen.txt`, the wheel and privacy evidence index. Earlier intermediate
test/build outputs remain separate. No new model-quality or human-listening result
is claimed. The original uncertain SMS file matches its prior evidence-index hash.
