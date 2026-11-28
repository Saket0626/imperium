# Native messaging direction

## Optional zero-cost private app fallback while native routes are gated

The [Telegram owner-local fallback](telegram-owner-launch.md) is a separate
explicit private bot route over outbound-only authenticated long polling.
It shares the existing conversation, reviewed actions and exact receipts,
with a bounded route-only worker, protected pairing and durable cursor/send
proof. Actual disposable transport and Gmail fixture acceptance passed;
no real bot, message, device delivery or provider effect. This is not the
dedicated SMS number or iMessage/RCS and does not satisfy native handset
acceptance. The original Bandwidth uncertain SMS and 403 remain unchanged.

### Telegram → private local Studio → Telegram continuity fixture

The shared owner identity was exercised across actual disposable Telegram-shaped
HTTP and an authenticated BrowserVoiceLab WebSocket, using one Pilot and
SQLite journal and a scripted reasoner. The Telegram API accepted an exact
private reply; the task retained delivery `unknown`. The same owner's next
local turn saw that prior conversation and reply. An exact text-only local
display was saved with `heard=0`, even when a forged completed speech ACK
preceded the legitimate display ACK. A subsequent interrupted speech turn
retained only its acknowledged prefix; a late complete ACK did not restore
the unheard suffix. The Company private exchange used a different retrieval
context and its stored reply did not bleed into the normal owner conversation.

After exiting Company, the next authenticated Telegram turn saw the original
conversation, exact displayed local reply and acknowledged speech prefix,
but not the private exchange or unplayed tail. Two unrelated chat/sender
updates, including an approval-shaped message, were filtered. The exact
native reply-to relationship settled the earlier Telegram API acceptance;
the new outbound reply remained accepted with delivery unknown. Exactly two
fixture `sendMessage` requests targeted the admitted private chat, explicitly
without paid broadcast. No action proposal, approval, Google dispatch or SMS
dispatch occurred. The HTTP transport was restricted to loopback; the
disposable Studio connection and server were closed with cleanup verified.

Run from source with the existing activity environment:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
& .vance/activity-env/Scripts/python.exe -m unittest -v test_pilot_telegram_studio_continuity
```

The test passed its initial run and all three additional independent runs
(1.433–1.950 s individual test runtime). Ruff checks and formatting passed.
The sanitized local record is `.vance/telegram-studio-continuity-20261127.json`.
This validates projected context and exact transport/acknowledgment semantics;
it is not a real browser render, physical hearing, handset delivery, live
Telegram consent, carrier acceptance, or base-model quality evaluation.

## Settle early RCS receipts after the send attempt

A signed delivery or expiry receipt can arrive after the final send
check and before the HTTP result. The configured RCS worker holds
that receipt in the journal with the current attempt. When the
attempt ends, a definite provider rejection leaves the task failed.
An accepted or uncertain submission can settle from the original
matching receipt. Approval timing uses the time delivery settled.
The worker can recover held receipts after a lost lease. If erasure
retired the lease while a request was running, the HTTP result can
still settle the original attempt. The worker makes no replay.

In the prior build, a signed receipt during a fixture POST marked the
review delivered before a 403 and let a signed approval queue its
Gmail action. The same race could mark a reply delivered during local
erasure. The updated build preserved the rejection in both cases,
and the Gmail action remained proposed. An HTTP rejection already in
the journal also stayed failed after worker recovery. Separate cases
preserved legitimate delivery after a successful response or an
interrupted worker, and processed duplicate expiry plus later
delivery in order. Each case used one original fixture POST.

Run the configured worker and callback ingress from the same release.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/rcs-held-terminal
$wheel = (Get-Item .vance/wheels/rcs-held-terminal/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -v -k delivery_during -k delivery_waits_for_worker -k rejection_remains_terminal -k erasure_during_rejected_post -k held_receipt_order test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_service
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_context_handoff test_pilot_sms_parts test_pilot_google test_pilot_google_review
& $python -m unittest -q -k handoff -k private -k rcs test_pilot_bandwidth_voice
```

The wheel passed 494 distinct tests, including 36 phone cases. All
seven focused cases passed four final runs after the approval fixture
was given a clock strictly after delivery. All 158 packaged runtime
files matched source. Lint, formatting, targeted typing, compilation
and dependency checks passed.

These are local fixtures with signed callbacks and intercepted HTTP.
The owner runtime stayed disabled and spending was $0. The live RCS
gate still needs the approved agent, accepted tester and iPhone
delivery evidence. Bandwidth's outbound HTTP 403 remains open.
Evidence is indexed in `.vance/rcs-held-terminal-evidence-index.json`.

## Require the final RCS send check before applying delivery

The configured RCS worker reserves its message UUID before any
required OAuth refresh. After OAuth, the final request check revalidates
the exact route, reserved task, account policy and current context.
It records authorization in the same transaction. Signed receipts for
a reservation that never reached that check cannot settle delivery or
unlock its review. The flag survives a worker crash and journal reopen.
The existing receipt behavior remains available for older rows and
directly injected transports without this request check.

Current recovery uses the saved check to record pre-request failures
and allow local erasure without receipt reconciliation for an unsent
reservation. The fixture comparison below describes the initial
receipt-check increment. [Recovery and erasure evidence](privacy-lifecycle.md#erase-an-rcs-reply-that-never-reached-the-send-check).

The prior wheel accepted a signed receipt during OAuth, marked
the unsent review delivered and queued the fixture Gmail action from
an early approval. It also marked a message delivered after a crash
before request authorization and an expired lease. The updated fixtures
left the early action proposed, made one POST for the original review,
and required a new approval after matching delivery. The crash case
made no POST and remained uncertain after reopening and receiving the
callback. A separate case applied matching delivery during a real
fixture POST and preserved the same receipt on duplicate delivery.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/rcs-request-receipt
$wheel = (Get-Item .vance/wheels/rcs-request-receipt/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -v -k signed_delivery_during_sdk_oauth -k delivery_during_post -k crash_before_request_authority test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_privacy test_pilot_calendar_plan
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_context_handoff test_pilot_company_controls test_pilot_service test_pilot_sms_parts
& $python -m unittest -q -k handoff -k private -k rcs test_pilot_bandwidth_voice
```

The wheel passed 509 distinct tests, including 36 phone cases. All
three focused cases passed four packaged runs. All 158 packaged
runtime files matched source. Lint, formatting, targeted typing,
compilation and dependency checks passed.

The fixture exercised the Google SDK request order with an intercepted
transport and signed callbacks. The owner runtime stayed
disabled and spending was $0. Live RCS still needs an approved agent,
an accepted tester and an iPhone observation. Bandwidth's outbound
403 still gates the separate SMS round trip. Local evidence is indexed
in `.vance/rcs-request-receipt-evidence-index.json`.

## Explain what happened to an early text approval

VANCE checks every required review part in the same transaction that
decides whether to record an approval. If delivery is unconfirmed,
the reply explains why the approval was not applied. If the incoming
approval predates confirmed delivery, the reply asks the owner to
read the review and send `APPROVE` again. The earlier message stays
refused even if a receipt arrives before the worker processes it.
Butler, Robotic and Friend render the same decision without a model
call. The conversation result saves the refusal reason. Private
reviews and unavailable, expired or mismatched approvals keep the
generic response.

The previous wheel gave generic replies for early approvals on
Bandwidth SMS, RCS and the trusted iMessage relay. The current
fixtures check unfinished delivery, delayed provider timestamps,
restart, cancellation and a different native thread. Early and
wrong-thread approvals caused zero fixture Gmail writes. A fresh
approval after confirmed delivery produced one verified Gmail write
in the native fixtures. The Bandwidth fixture verified that the
fresh approval queued the action after all parts were confirmed.

Source passed 121 tests. The exact wheel passed 465 tests with one
existing skip, matched all 158 packaged runtime files, and passed all
five focused checks three times. Ruff, compilation, dependency checks
and typing for Store and profiles passed. The existing engine typing
diagnostic remains. The build, baseline failure, targeted runs and
artifact hashes are indexed in `.vance/approval-recovery-evidence-index.json`.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm test_pilot_messages test_pilot_profiles
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/approval-recovery
```

Live handset acceptance remains open. Bandwidth needs to trace the
saved HTTP 403 and confirm the included number's outbound SMS
eligibility and minimum free-trial credential access. The original
uncertain send journal remains available for matching handset or
provider evidence. The owner runtime stayed disabled and spending
was $0. See [Bandwidth read-only checks](bandwidth-provider.md#november-22-read-only-access-checks).

## Keep approvals on the thread that received the review

A native text approval must come from the same thread that received its
exact review. That thread can use a renewed grant. The existing receipt,
freshness and current-grant checks still apply. A review proposed on
voice keeps its stricter requirement for the exact saved native binding.
The worker checks the review-to-approval relationship again before a
provider write, including when it reopens an older journal.

The prior wheel accepted an owner SMS for a delivered RCS review and
an approval from a different iMessage thread. Each case executed the
fixture Gmail write. A queued fixture with a different saved approval
binding also reached Gmail after reopen. On the updated wheel, all
three stopped before a Google request. A fresh approval in the
original text thread in each intake fixture verified exactly one Gmail
send. The existing recovered RCS grant fixture still verified its
exact send and matching native receipt. These checks used local
fixtures, including the production Gmail connector against its
fixture Sent mailbox. Live handset acceptance remains open.

Source passed 195 tests. The exact wheel passed 534 tests with one
skip, including the voice-to-RCS review path. All 158 runtime files
matched source. Targeted typing retained the existing engine diagnostic
and lint, formatting, compilation and dependency checks passed. The
commands and hashes are in `.vance/native-review-route-evidence-index.json`.

```powershell
$wheel = Get-Item .vance/wheels/native-review-route/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_rbm test_pilot_messages
```

Owner update, November 16, 2026: prefer a native rich messaging experience on
iPhone; investigate iMessage and RCS rather than treating SMS as the final channel.
SMS remains an acceptable fallback, including Android. The same VANCE identity,
context, preferences, exact approvals and action receipts must carry across them.

The owner clarified that a Mac is available later, but not now. Do not request
immediate Mac access again or make personal Mac availability a prerequisite for
independent work. It can support a personal iMessage relay test, not the production
plan for hundreds of thousands of users.

iMessage and RCS are distinct transports within Apple's Messages app. iMessage
uses blue bubbles; RCS uses green bubbles and depends on carrier support. Typing,
read and delivery indicators must be reported only when the selected transport
provides actual evidence. Do not infer the transport from an iPhone destination
or bubble color alone. [Apple's comparison](https://support.apple.com/en-us/104972).

The current Bandwidth Build allowance is SMS-only. Its successful inbound owner
challenge establishes SMS routing, not iMessage or RCS support.
[Build trial contract](https://dev.bandwidth.com/docs/messaging/build-free-trial/).
Bandwidth RCS for Business requires a separate contract, agent setup and handset
activation; its documentation says even pre-launch test traffic is charged.
No such setup is authorized under the $0 budget.
[Bandwidth RCS requirements](https://www.bandwidth.com/support/en/articles/12823130-launching-rcs-for-business-with-bandwidth).

## Check one private Mac iMessage route before enabling a relay

`imessage-readiness` reads one exact direct chat from an explicitly
selected Messages SQLite file. A private binding supplies the peer's
exact phone number or iMessage email and the exact local account login
as recorded by Messages. The check matches the direct-chat GUID, local
account, iMessage service and sole participant in one read transaction.
Messages stores the account login as routing metadata. AppleScript
cannot select a particular outgoing alias within the same Apple ID.
[Messages database observations](https://github.com/openclaw/imsg/blob/main/docs/groups.md)

Keep the binding file locally outside the repository. This is a
synthetic example of the two required fields and the optional exact
native GUID for a message under review.

```json
{
  "participant": "+13125550101",
  "account_login": "E:assistant@example.test",
  "message_guid": "C7FBB45F-AB56-4CE1-8B51-A2967247389E"
}
```

```bash
vance imessage-readiness --database "$HOME/Library/Messages/chat.db" \
  --binding-file "$HOME/vance-private/imessage-binding.json"
```

If the Mac offers folder-specific privacy permission, use the selected
Messages folder. The command works independently of the pilot config and
reports only status labels. It selects routing and delivery fields, with
message bodies and attachments outside the query. An unrecognized
schema, ambiguous membership, wrong sender, mixed service or message
linked to several chats prevents a match. The underlying database layout
is implementation-specific and still needs a check on the approved Mac.
[Apple folder access guidance](https://support.apple.com/en-us/149699)

An incoming row can report `inbound-observed`. An outgoing row can report
`outbound-pending`, `outbound-sent-locally`, `outbound-delivery-marked` or
`outbound-error-recorded`. A delivery mark requires both a positive date
and a matching delivery flag. The handset result stays `unverified`.
The artificial Mac-schema fixture updates delivery flags in the WAL and
checks that the read observes the latest commit without modifying it.
Source passed 159 focused tests. The exact wheel passed 178, and all
157 runtime files matched source. The tests ran on Windows with synthetic
Messages databases. No Mac account, provider write or spending occurred.

```powershell
$wheel = Get-Item .vance/wheels/mac-imessage-readiness/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.mac_messages as native; assert '.whl' in native.__file__; unittest.main(module=None)" -q test_pilot_mac_messages test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_context_handoff test_pilot_sms_parts
```

The next personal pilot step is a read on the available Mac followed by
one approved direct iMessage test. A live adapter needs the exact native
GUID tied to its durable VANCE dispatch and actual handset evidence. The
reviewed AppleScript tool supports explicit iMessage selection, and its
post-send history lookup can match identical or synced text without
proving which operation created the row. Preserve uncertainty when that
correlation is missing. [AppleScript tool delivery contract](https://github.com/openclaw/imsg/blob/main/docs/send.md)

## Shared pilot wiring

The pilot now accepts an explicit in-process `MessagesChannel` binding for an
existing owner account. It reuses the historical route checks in
`prototype/imperium/messages_conversation.py`, then runs the shared conversation
worker, Store, exact review, Google connector and receipt renderer. A native turn
uses the same text preferences and contact rules as SMS. Its direct replies,
reviews and action results return through the bound iMessage route. Existing
scheduled notifications continue to use their configured channel.

The transport must supply a trusted inbound resolver, a local grant revision
lookup, an exact endpoint resolver and an authenticated delivery resolver.
Ingress validates the one-to-one route and grant before reading the body.
The exact grant revision is checked again at dispatch. Outbound endpoints
must attest to iMessage with fallback disabled. The journal reserves the
operation before submission. Provider acceptance alone leaves delivery unknown,
and an exact review opens approval only after matching terminal evidence.
The activity receipt identifies the local dispatch ID and transport. The
historical adapter contract supplies no separate Apple message identifier.

An authenticated voice turn can request a move to the existing native thread.
See [voice-to-text handoff](voice-text-handoff.md) for scope and evidence.

Register the channel as `Pilot(..., messages={account_id: channel})`. Feed
authenticated events through `Pilot.ingest_messages` and terminal evidence through
`Pilot.messages_delivery`. The grant lookup runs inside short Store transactions
and must use current local state. The endpoint resolver prepares a recipient
without sending. Its send callback receives the persisted dispatch ID and returns
`True` only for confirmed submission acceptance. Use a new grant revision when
access is restored. Keep delivery verification bound to the exact route and
dispatch ID.

Eight integration cases run on Windows through the built package. They use
injected model decisions, authenticated-message contracts, synthetic transport
evidence and the real Google connector against fixture HTTP state. They cover
context shared with authenticated local voice, Butler wording, Calendar
availability with an exact local-time window, a single Gmail write to the
approved address, and a correction that retires a delivered review. When the
corrected message reaches the fixture mailbox but verification fails, the
native reply reports uncertainty and the operation stays at one send. Missing
or rotated bindings, fallback-capable endpoints, foreign callbacks and replay
leave SMS attempts at zero.

The full pilot suite passed 752 tests with two existing scheduler skips.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_messages -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/shared-imessage
```

The separate historical Mac/POSIX worker suite requires POSIX file ownership
APIs and exits during setup on Windows at `os.getuid`. Its route verification
functions are exercised directly by the new shared-pilot suite. The live next
step is an approved Mac transport that supplies the four trusted resolvers, then
a one-owner, one-to-one handset run with correlated native delivery. A public
route, deployed relay and RCS integration are still open. Keep the original
uncertain SMS in its own journal.

## Admit only fresh messages from the selected Mac chat

The Mac resolver plugs into the existing `MessagesChannel` receive
path. Construct `MacMessagesInbox` with the selected database and
`MessagesRoute`, exact participant and account login, the current grant
revision, its `input_since` opt-in time and a live `authorized(route)`
lookup. Pass `resolve=inbox.resolve` when constructing the channel.
The approved local watcher supplies a single native GUID to
`Pilot.ingest_messages`. Rotate the resolver when the grant changes.

The resolver checks direction, exact sender, iMessage service, one chat
link and a fresh post-opt-in timestamp before selecting text. It checks
the route and grant again for the body read. Edited, retracted, attachment
and reaction records are held out. The SQLite read uses bounded plain
text from the selected row or its [attributed text archive](#read-text-stored-in-the-messages-archive).
The database layout and exact text storage remain to be verified on the
approved Mac.
[Timestamp format in a native reader](https://github.com/SummonIQ/iMessageExporter)
· [Observed Messages schema variants](https://github.com/Avtraang/imessage-chatdb/blob/main/README.md)

The journal records native send time independently of local arrival.
For an exact native approval, both clocks must follow review delivery.
A delayed iCloud sync can bring in an earlier command after the review
arrives. The earlier native time prevents it from approving the work.
The database fixture exercised one mixed-case GUID across the real
shared journal, reasoner interface and native receipt contract, yielding
one reply. The approval fixture verified one exact Gmail send only
after a freshly sent and received approval. A raw untimed approval
also failed on the exact native route.

Source passed 320 tests and the exact wheel passed 321. Five focused
cases passed three additional packaged runs. The previous wheel created
a receipt with its RCS send time, and the updated wheel migrated it and
stored an iMessage time in the new column. All 157 wheel files matched
source. Formatting, lint, targeted typing and dependency checks passed.
The tests used synthetic databases and transports. Spending was $0.

```powershell
$wheel = Get-Item .vance/wheels/mac-imessage-fresh-intake/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.mac_messages as native; assert '.whl' in native.__file__; unittest.main(module=None)" -q test_pilot_mac_messages test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_calendar_plan test_pilot_privacy test_pilot_company_controls test_pilot_presence test_pilot_context_handoff test_pilot_bandwidth_integration test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_and_calendar_receipt_use_the_bound_rcs_thread
```

## Read text stored in the Messages archive

The `mac-messages` extra pins the pure Python `pytypedstream` reader to
0.1.0. The packaged pilot keeps using plain text when it is present. For
a selected row with an empty or missing plain field, the same authorized
read can retrieve its `attributedBody` and extract the exact visible
string. The archive stays out of the journal. [Pinned parser release](https://pypi.org/project/pytypedstream/0.1.0/)

The parser accepts a complete typedstream archive with one attributed
string root and its expected string field. It bounds the archive to 64 KiB,
the parser to 4,096 events and the decoded body to 1,024 UTF-8 bytes.
Malformed, oversized, empty and attachment-placeholder inputs are refused.
Formatting, Unicode, line breaks and long multibyte text preserve the
original visible string. Missing parser support leaves plain-text intake
available.

The two wheels read the same eight public, synthetic archives produced
with macOS `NSArchiver` into the same selected-chat fixture. The prior
wheel admitted zero of six text-bearing records. The updated wheel got
all six exactly, including the 400-byte record and the Unicode sample.
Both the empty string and attachment-only archive stayed out. A separate
fixture routed archived text through the normal conversation worker and
receipt path. [Mac-generated fixture source](https://github.com/mgcrea/cupertino/blob/e0af4c08f6bcf05c262dbacd3e27a8b722607133/scripts/lib/typedstream.test.mjs)

Source passed 33 focused tests. The exact wheel passed 326 with the
extra available. Without the extra, 29 focused cases passed and four
decoder cases skipped. All 158 runtime paths matched source, and the
optional dependency pin is present in the wheel metadata. The verified
parser wheel SHA-256 is
`499920d4cb8bec8fd9d9cdd4c6312765eb418c398c10371ab1c9c0051104d278`.

```powershell
$parser = Get-Item .vance/mac-typedstream/pytypedstream-0.1.0-py3-none-any.whl
$wheel = Get-Item .vance/wheels/mac-attributed-intake/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $parser.FullName + ';' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.mac_attributed_text as native, typedstream; assert '.whl' in native.__file__ and '.whl' in typedstream.__file__; unittest.main(module=None)" -q test_pilot_mac_attributed_text test_pilot_mac_messages test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_calendar_plan test_pilot_privacy test_pilot_company_controls test_pilot_presence test_pilot_context_handoff test_pilot_bandwidth_integration test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_and_calendar_receipt_use_the_bound_rcs_thread
```

Install the Mac extra in the approved pilot environment when preparing
the live device check.

```bash
python -m pip install '/path/to/vance_pilot-0.1.0-py3-none-any.whl[mac-messages]'
```

The current evidence uses Windows SQLite fixtures and Mac-generated public
archive bytes. On-device watcher verification, causal native send correlation
and actual iPhone receipt remain open. The owner task stayed disabled and
spending was $0.

## Watch one private iMessage chat

The local relay can attach `MacMessagesWatcher(inbox, pilot, account_id)`
after registering `inbox.resolve` and the current grant with that account's
iMessage channel. Call `watcher.run(stop_event)` in the relay's foreground
or integrate `watcher.poll_once()` into its loop. The watcher discovers
input and submits it to the existing durable worker. It exposes no
network route and does not start the worker or enable the account.

Each poll takes a fresh read-only snapshot and returns status counts. It
selects up to 32 timestamped IDs from the exact chat and live window. The
resolver rechecks the grant, route, message type and send time before
reading any body. The sliding scan wraps after each sweep, so a late
chat link or late text field can be seen. The pilot's own journal keeps
the original ordering policy, including when an older input appears
after a newer one has been admitted. Durable receipts skip already
processed IDs before body reads, including after a watcher restart.
The pilot still checks for duplicates when committing the turn.
[SQLite WAL snapshots](https://sqlite.org/wal.html)

The Windows SQLite fixtures committed a chat link from a second WAL
connection, picked up a lower row ID after the scan wrapped, refused
older synced text, and recovered from an unavailable schema. Restart
skipped the received body and the worker produced one reply. Revoking
the grant or stopping the watcher prevented further intake. Replacing
the relay between discovery and intake kept the old page out. The
attributed-body test used the same watcher and worker path.

Source passed 40 focused tests and the exact package passed 333.
The package without the optional reader passed 36 with four archive
cases skipped. All 158 runtime paths byte-matched source.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mac-inbox-watcher
$parser = Get-Item .vance/mac-typedstream/pytypedstream-0.1.0-py3-none-any.whl
$wheel = Get-Item .vance/wheels/mac-inbox-watcher/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $parser.FullName + ';' + $wheel.FullName + ';prototype/tests;ops'
$env:OPENBLAS_NUM_THREADS = '1'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.mac_messages as native, typedstream; assert '.whl' in native.__file__ and '.whl' in typedstream.__file__; unittest.main(module=None)" -q test_pilot_mac_attributed_text test_pilot_mac_messages test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_calendar_plan test_pilot_privacy test_pilot_company_controls test_pilot_presence test_pilot_context_handoff test_pilot_bandwidth_integration test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_and_calendar_receipt_use_the_bound_rcs_thread
```

Next, check the private chat schema and live WAL on the approved Mac,
attach the trusted local sender and verify one distinct owner exchange
with a causal native ID and handset receipt. The owner task remains
disabled. No external message or action was sent in this increment and
spending was $0.

## Bind an iMessage receipt to the exact native message

A trusted local relay can create its `MessagesChannel` with
`require_native_receipt=True`. The pilot saves that requirement at the
dispatch boundary. The relay passes authenticated evidence through
`Pilot.messages_delivery`. Its verifier resolves the exact route, the
durable VANCE dispatch ID and the causally linked native message GUID.
History found by body or timestamp alone cannot establish that link.

```python
MessagesDelivery(route, dispatch_id, "accepted", "iMessage", native_guid)
MessagesDelivery(route, dispatch_id, "delivered", "iMessage", native_guid)
```

`accepted` binds the GUID once and records submission with unknown
delivery. `delivered` and `undelivered` require the same stored GUID.
The relay may publish acceptance before the send call returns or recover
the same event after restart. If a terminal event arrives first, the relay
must recover the exact acceptance record and present the terminal event
again. A transport return without matching acceptance leaves the task
uncertain. A post-dispatch error also leaves it uncertain and does not
queue another send. Existing operation-ID receipt adapters still work
for their own submissions.

The fixtures exercise a transport timeout, a worker crash after
acceptance, early and duplicate delivery, a second operation trying
to reuse the GUID, and an issued task reopening through a legacy
adapter. The Google fixture verifies one exact email after the matching
review delivery and a freshly received approval. The earlier approval
caused zero sends. This uses the existing shared worker and connector
with synthetic transport and mailbox evidence.

Source passed 213 tests and the exact wheel passed 214, including a signed
voice correction with RCS follow-up. Four native receipt cases passed
three more wheel runs. A separate replay opened a submitted legacy task
from the prior wheel and reconciled its original receipt without sending
again. All 157 package paths matched source. The two updated receipt
modules passed typing. The existing `engine.py` diagnostic matched the
previous source.

```powershell
$wheel = Get-Item .vance/wheels/imessage-native-dispatch/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.messages as native; assert '.whl' in native.__file__; unittest.main(module=None)" -q test_pilot_messages test_pilot_mac_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_context_handoff test_pilot_privacy test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_and_calendar_receipt_use_the_bound_rcs_thread
```

The approved Mac still needs a local relay that can correlate its native
GUID to a specific send, plus an exact iPhone receipt observation. The
[private Mac preflight](#check-one-private-mac-imessage-route-before-enabling-a-relay)
reads local metadata. Detailed GUID correlation comes from the relay's
trusted resolver. The owner runtime stayed disabled and spending was $0.

## Reconcile a bound iMessage reply from the Mac

`MacMessagesReceipts(inbox, store, account_id, resolve_acceptance=...)`
can supply `verify_delivery=receipts.resolve` to the same iMessage channel,
with `require_native_receipt=True`. The injected acceptance resolver
authenticates the local sender's causal association between a VANCE
operation and an Apple GUID. The Messages history reader checks terminal
delivery for GUIDs already in the journal. The AppleScript tool's
text-based history check supplies only a candidate row for plain-text
sends. [AppleScript send and receipt contract](https://github.com/openclaw/imsg/blob/main/docs/send.md)

Run both sides of the relay with `watcher.run(stop_event, receipts=receipts)`,
or call `receipts.poll_once(pilot)` from the private relay. Each page
contains at most 32 operations with a recorded native acceptance on
the exact account, route and grant. The page includes already-bound
uncertain operations that still need delivery proof for local erasure.
The reader checks a unique case-insensitive GUID, the selected
direct chat, iMessage service, outgoing sender flag, local send flag and
a positive delivery timestamp at or after its send time. Both times
must fit the grant and clock bounds. Pending, missing, ambiguous and
errored rows leave the operation submitted with delivery unknown.
A committed mark can reconcile a prior submission after restart without
invoking the sender. It supplies provider delivery evidence. The separate
handset acceptance test still requires observation on the iPhone.
[Local erasure recovery evidence](privacy-lifecycle.md#complete-local-erasure-after-a-bound-imessage-delivery).

The Windows fixture started with one issued reply and two matching text
bodies. Delivery on the other GUID left the operation unresolved.
After trusted acceptance pinned the correct GUID, a reopened relay saw
its committed WAL delivery mark and reconciled the exact operation.
An uncommitted mark, stale timestamps, foreign links, malformed or
conflicting rows, a local error and a rotated grant left it unresolved.
The fixture recorded one submission and no resend.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mac-delivery-wal
$parser = Get-Item .vance/mac-typedstream/pytypedstream-0.1.0-py3-none-any.whl
$wheel = Get-Item .vance/wheels/mac-delivery-wal/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = '.vance/zipformer-lab/deps;' + $parser.FullName + ';' + $wheel.FullName + ';prototype/tests;ops'
$env:OPENBLAS_NUM_THREADS = '1'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.mac_messages as native, typedstream; assert '.whl' in native.__file__ and '.whl' in typedstream.__file__; unittest.main(module=None)" -q test_pilot_mac_attributed_text test_pilot_mac_messages test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_calendar_plan test_pilot_privacy test_pilot_company_controls test_pilot_presence test_pilot_context_handoff test_pilot_bandwidth_integration test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_and_calendar_receipt_use_the_bound_rcs_thread
```

Source passed 43 focused tests and the exact package passed 336. Without
the optional archive reader, the package passed 39 with four skips. All
158 packaged runtime paths matched source. Next, verify the exact send-to-GUID evidence on the
approved Mac with the selected account and compare the committed
delivery result with the owner iPhone. Owner task disabled and $0 spend.

## Queued action acknowledgments

A ready SMS acknowledgment can take the next worker turn before the
action it acknowledges begins. It uses the existing signed route, queue,
provider quota and dispatch policy. Newly queued actions get the selected
wording profile and the operation label. The exact input stays in activity.
Actions that require approval still receive the full exact review.

The worker checks the account, original conversation context, current
grant or fresh approval, and the action's waiting state before issuing
the acknowledgment. A late acknowledgment is withheld after work starts,
after the grant expires or after the account changes context. Muting SMS
can postpone the acknowledgment. A rejected or delayed acknowledgment
does not gate the action on delivery.

Three regressions reproduced work running before its acknowledgment
or a stale acknowledgment being sent after the result. Source and wheel
loopback probes each held the Gmail connector at the fixture write
boundary. They observed the acknowledgment POST first with both a
simulated acceptance and HTTP 403. With SMS temporarily muted, Gmail
entered the connector before any acknowledgment. Lifting the restriction
after verification sent the result and withheld the stale acknowledgment.
Each case verified exactly one fixture email using the approved
recipient, subject and body. These probes made no live carrier or Google
requests and spent $0.

The full pilot passed 966 tests with two scheduler skips in 233.76
seconds. The earlier run exposed an acknowledgment selected ahead of
revoked work and a voice fixture that assumed the action was next.
The queue now preserves revoked-work handling and the fixture verifies
the new ordering. The wheel passed 188 checks and matched all 150
packaged paths to source. Ruff, targeted Store typing, compilation
and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe .vance/probe-text-queued-notice.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/text-queued-notice
.\.venv\Scripts\python.exe .vance/check-text-queued-notice-wheel.py
$vanceWheel = Get-ChildItem .vance/wheels/text-queued-notice/*.whl
$env:PYTHONPATH = $vanceWheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-text-queued-notice.py wheel
```

## Status texts during an active action

The managed worker can answer `STATUS <id>` or `What's the status of <id>?`
while that exact action is waiting on a connector. It uses the
authenticated incoming turn, the account's current context and a saved
action receipt or active lease. Status uses no additional inference or
provider read. Ordinary conversational turns use the foreground queue.

While the connector runs on a background thread, the worker leases one
exact status request or its outbox reply at a time. It verifies the
action's current lease, account, context and permission epoch. The
outbound reply still uses the bound transport and its normal dispatch
checks. A busy database leaves the status queued. If the action finishes
before the reply goes out, the worker refreshes it against the saved
result and withholds stale progress wording.

In three matched runs of the previous wheel, the status request stayed
queued for 1.5 seconds while Gmail was held. Three source and three wheel
runs of the change all posted the progress reply before Gmail was released.
The local request-to-outbound-POST median was 283 ms and the observed
range was 261–343 ms across six runs. Each run verified one exact Gmail
effect after approval and made only the fixture planner call for the
original request. The tests used loopback Bandwidth HTTP and a fixture
Gmail mailbox. Carrier and handset timing remain unmeasured.

The full pilot passed 968 tests with two scheduler skips in 211.74
seconds. The wheel passed 132 checks and matched all 150 packaged
paths to source. Ruff, targeted typing for the CLI, Store and status
module, compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe .vance/probe-inflight-text-status.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/inflight-text-status
.\.venv\Scripts\python.exe .vance/check-inflight-text-status-wheel.py
$vanceWheel = Get-ChildItem .vance/wheels/inflight-text-status/*.whl
$env:PYTHONPATH = $vanceWheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-inflight-text-status.py wheel
$vanceBaseline = Get-ChildItem .vance/wheels/text-queued-notice/*.whl
$env:PYTHONPATH = $vanceBaseline.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-inflight-text-status.py baseline
```

### Short status follow-ups without a task ID

While a connector is waiting, a short owner status follow-up such
as “Any update on that?” can use the recent actions linked to that
conversation. The worker binds one plausible action at authenticated
intake and answers from its lease or receipt. If multiple actions
are plausible, it asks which task the owner means. It does not
include their private details in the clarification. Other requests
retain ordinary model interpretation.

The action links come from earlier owner turns in the same normal
context. Status does not alter a proposal or approval. A follow-up
after a context switch cannot fast-track an old action. A request
that adds another instruction cannot use this status path.

The previous wheel left all three natural status requests queued
while Gmail waited. The source and wheel probes each ran two
single-action trials and one ambiguous trial. All six replies
reached the local Bandwidth fixture before Gmail was released.
Median request-to-POST time was 283 ms, with a range of 262–312 ms.
The ambiguous trials asked for clarification. Each trial verified
one approved fixture Gmail send and spent $0. The fixture counted
no additional model call for status. Actual handset timing remains open.

The full pilot passed 970 tests with two scheduler skips in 211.24
seconds. The wheel passed 153 checks and matched all 150 packaged
paths to source. Ruff, targeted typing, compilation and dependency
checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe .vance/probe-natural-inflight-status.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/natural-inflight-status
.\.venv\Scripts\python.exe .vance/check-natural-inflight-status-wheel.py
$vanceWheel = Get-ChildItem .vance/wheels/natural-inflight-status/*.whl
$env:PYTHONPATH = $vanceWheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-natural-inflight-status.py wheel
$vanceBaseline = Get-ChildItem .vance/wheels/inflight-text-status/*.whl
$env:PYTHONPATH = $vanceBaseline.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-natural-inflight-status.py baseline
```

### Conversation while a connector is waiting

The managed pilot worker has two action slots and a serial foreground
queue. It can process ordinary text and its replies while an approved
connector action is waiting. Explicit status still gets an early turn.
A second action for the same account waits. Another account can use
the remaining action slot. With both slots occupied, text remains
eligible. The pool drains during cooperative shutdown.

An action with an expired issuing lease becomes uncertain. The live
worker keeps that account's action slot fenced until the original
provider call returns. The text worker can still answer while the
call is held. The existing dispatch-time grant and exact review checks
apply to every action. The `worker --once` command executes one task
synchronously.

The prior worker failed the owner chat and second-account action cases.
The updated regression also verifies a third account receives an exact
route reply while both action slots are held, and an expired issuing
lease never frees the active account's slot for another dispatch.

In three trials of the prior wheel, both the chat reply and the second
account's Gmail action waited until the first Gmail request was released.
All six updated source and wheel trials submitted the chat reply and
verified the other account's Gmail action before release. The median
from signed intake to simulated text submission was 302 ms, with an
observed range of 133–345 ms. Each trial verified the exact recipient,
subject and body of one email in each fixture mailbox. One fixture
reasoning call generated the chat reply in each trial.

The full pilot passed 989 tests with two scheduler skips. The wheel
passed 130 checks and matched all 150 package paths to source.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_integration -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe .vance/probe-connector-work-slots.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/connector-work-slots
```

The managed pilot has one foreground text loop and a local
SQLite journal. This covers a bounded pilot. Carrier acceptance and
production capacity remain open.

## Keep reminders and briefings on the approved native route

An authenticated native schedule keeps its original route through the due
occurrence and the outgoing reminder or briefing. The worker checks that same
binding at dispatch and records a blocked send if the grant changes. A
replacement grant requires a fresh scheduling request. The worker checks
the binding before collecting Calendar data for a due briefing and again
before saving its reply.

An older occurrence can recover its binding from the saved scheduling action
in the same account. Before a legacy SMS outbox entry reaches the carrier,
the worker retires it. If every part is still unsent and the original
occurrence reply is available, the worker creates one replacement on the
original native route. If any part was submitted or could have been submitted,
it retains that evidence and retires the remaining unsent parts.

The signed fixtures exercised an RCS reminder with exact delivery of the
review, approval, database reopen, one due reply and a matching native
delivery callback. Changing the tester grant after the occurrence queued
resulted in zero attempted sends. The legacy cases verified one recovered
unsent reply and zero replays after a submitted part. The revoked briefing
case made zero Calendar requests. All five cases failed on the previous
wheel and passed four times on the new wheel.

Source and wheel each passed 238 tests. Lint, formatting, compilation and
dependency checks passed. All 155
packaged runtime paths matched source. Targeted mypy retains the same
existing engine diagnostic.

```powershell
$wheel = Get-Item .vance/wheels/scheduled-rcs/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_adversarial test_pilot_service test_pilot_policy test_pilot_bandwidth_integration test_pilot_company_controls test_pilot_context_handoff test_pilot_revisions test_pilot_leads
```

This verifies fixture callbacks and provider submissions. The owner runtime
remained disabled and spending was $0. Live native messaging, handset delivery
and approval of real transport access remain open.

## Production direction (proposed, not deployed)

Use provider messaging connections around the shared assistant service, with
separate account/thread identities, memory scopes, approvals, operations and
receipts. A user does not need a Mac for a provider-backed business channel.
The present SQLite/Windows single-owner pilot is not production-scale evidence;
capacity, tenant isolation, queue ownership and recovery need their own tests.

The [local multi-owner rehearsal](tenant-queue-rehearsal.md) now verifies
20 disposable owners, 60 signed turns, cross-account routing and history,
qualified deduplication, exact synthetic submissions and journal reopen.
It uses the normal serial worker with a scripted reasoner and no carrier
delivery. This is a bounded reliability regression, not deployment capacity.

Apple Messages for Business is a possible channel to evaluate, not a guaranteed
drop-in replacement for personal iMessage. Apple describes customer-initiated
entry points and conversation controls. A current provider integration requires
business registration, eligibility review, provider linkage and an experience
review; its guidance also requires a route to a live human on HELP. Verify fit
for a personal assistant/companion before choosing it. No account registration,
contract, provider connection or purchase has been made for this path.
Rechecked November17 against Apple's current official FAQ (version3.1, updated
July21,2026): an Apple-approved MSP is required, and deployments using only
virtual agents without live-human escalation will not be approved. This is a
specific eligibility dependency for VANCE, not an implemented capability.
[Apple's official requirements](https://register.apple.com/resources/messages/messaging-documentation/faq).
[Apple overview](https://support.apple.com/en-us/102053),
[provider onboarding and experience requirements](https://docs.aws.amazon.com/connect/latest/adminguide/apple-messages-for-business.html).

RCS sender/agent identities and personal user threads are different from a
dedicated phone number. Preserve the existing per-account number requirement
until the owner explicitly changes it; include recurring number, messaging,
compute, storage and operational costs in a later capacity/economics review.
The current $0 lab budget is not a claim that production at that scale is free.

## Check the iPhone RCS test route

Use the owner account in the existing local configuration. The first command
reads local state. The second can read Google tester and launch records and,
after matching accepted tester access, the regional device capabilities endpoint.

```powershell
.\ops\vance-local.ps1 -PilotArguments @('rcs-readiness','aarav')
.\ops\vance-local.ps1 -PilotArguments @('rcs-readiness','aarav','--check-provider')
```

The report contains sanitized states, HTTP status and a provider request ID
when available. It uses a read-only database connection and never enables
delivery or stores a new provider grant. A capability HTTP 404 leaves device
reachability unverified. A reachable device still needs a native reply and
handset evidence to establish delivery. [Google tester process](https://developers.google.com/business-communications/rcs-business-messaging/guides/build/test), [iOS business RCS eligibility](https://developers.google.com/business-communications/rcs-business-messaging/support/overview/troubleshooting#rcsrbm_carrier_availability_on_ios_devices).

On November 21 the exact wheel reported `route: unconfigured` for the real
provisioned owner. It made no RCS requests. Bandwidth used one OAuth exchange
and six GETs. The app, location association and scoped number returned HTTP
200. Account and location SMS settings and broad number details returned
HTTP 403. The local journal still records one authenticated owner challenge
and the later HTTP 403 reply, with one attempt and no native message ID.
The original uncertain setup message remains preserved. The browser reached
Bandwidth Passport sign-in, so dashboard entitlement is still unknown.
No messages, provider setting changes, new ingress or spend occurred.
[Bandwidth Build SMS requirements](https://dev.bandwidth.com/docs/messaging/build-free-trial/).

Four focused source cases and 172 tests with the exact packaged runtime passed.
All 156 runtime files compared byte for byte. The tests checked missing access,
pending or declined invitations, exact tester binding, launch restrictions,
the capability read and redirect rejection. The owner task is disabled.

Use the recorded request IDs to diagnose access to the existing Bandwidth
Build account and number before another SMS send. For RCS, get an approved
partner route and an accepted tester invite for the eligible iPhone. Then
scope the callback and correlate the accepted operation, signed callback and
observed handset reply. Google documents uncharged accepted-tester traffic.
[Google partner requirements](https://developers.google.com/business-communications/rcs-business-messaging/guides/get-started/register-partner), [Google tester process](https://developers.google.com/business-communications/rcs-business-messaging/guides/build/test).

## Google RCS tester route

Google documents uncharged RCS for Business messages to accepted test
devices. The Developer Console requires approved partner access, and
the quickstart uses an RCS-enabled Android phone. Google's iOS support
record says carrier availability on iPhone is separate. The owner's
handset, carrier and tester eligibility are unverified. Twilio and
Bandwidth document charged RCS test traffic. [Google test devices](https://developers.google.com/business-communications/rcs-business-messaging/guides/build/test)
· [Partner access](https://developers.google.com/business-communications/rcs-business-messaging/guides/get-started/register-partner)
· [iOS carrier availability](https://developers.google.com/business-communications/rcs-business-messaging/support/overview/troubleshooting#rcsrbm_carrier_availability_on_ios_devices)
· [Twilio test rates](https://help.twilio.com/articles/55716102490907).

`RbmChannel` is an in-process adapter for one explicitly bound
agent and owner phone. An authorized caller supplies a current accepted
tester snapshot and a preconfigured authenticated POST transport.
The snapshot must match the agent and owner, include a grant revision
and have an unexpired deadline. Snapshot reads are local and can run
inside Store transactions. The adapter exposes no public route, finds
no credentials and makes no enrollment, invite or launch requests.

The adapter verifies the SHA-512 HMAC over the decoded Pub/Sub payload
and checks the signed agent and sender before intake. Plain text uses
the shared conversation, exact review and Google action path. An exact,
signed unsubscribe goes through the existing account Stop even when
the tester grant has expired. Subscribe does not reopen the account.
Typing, read receipts, suggestion postbacks and attachments are outside
this text-only intake. [Webhook authentication](https://developers.google.com/business-communications/rcs-business-messaging/guides/integrate/webhooks)
· [Provider events](https://developers.google.com/business-communications/rcs-business-messaging/guides/build/events/receive-events).

The worker reserves a deterministic version 5 UUID alongside the
internal dispatch ID before POST. The provider request targets the fixed
regional agent endpoint and owner, with redirects disabled. The
accepted response needs the exact recipient and native message ID.
Matching signed callbacks distinguish delivery, confirmed expiry
revocation and unconfirmed revocation. A timeout leaves the operation
uncertain and the worker can reconcile from the saved UUID after restart.
A callback that arrives before the POST response can reconcile the reserved operation.
The route does not send SMS fallback. Company erasure keeps the
recovery UUID only while the outcome is uncertain, then drops it.
[Agent message API](https://developers.google.com/business-communications/rcs-business-messaging/reference/rest/v1/phones.agentMessages/create)
· [Delivery and retry contract](https://developers.google.com/business-communications/rcs-business-messaging/guides/learn/best-practices).

The tests use signed synthetic envelopes, an injected Google RCS
HTTP response and the real Gmail connector against fixture mailbox state.
An early approval starts no Gmail write. A matching delivery callback
followed by exact owner approval sends one email with the reviewed
recipient, subject and body. A shared voice turn continues the RCS
context and its text handoff returns through the same RCS binding.
Wrong agent, phone or signature, expired tester grants, duplicate and
conflicting callbacks, loss after dispatch, early delivery and erasure
have fixture coverage. No live traffic was sent.

Six additional loopback HTTP cases passed. They serialized the fixed
recipient, agent, text and reserved UUID through Requests into a
local server, three repeats each for Gmail review and voice handoff.
The nine RCS fixtures are in `test_pilot_rbm`. The full pilot had
815 passes and two scheduler skips. The package passed 130 checks
with the affected modules loaded from the wheel, including 12
additional RCS repetitions. Lint, pilot formatting, compilation
and dependency checks passed. The targeted type comparison retained
one existing engine diagnostic.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_rbm test_pilot_messages -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-rbm
```

The first live gate remains approved Google RCS for Business partner
and agent access, accepted tester status for the actual phone and
carrier, and approved callback ingress. The RCS agent identity does
not satisfy the dedicated SMS number requirement. Bandwidth's outbound
403 still needs provider diagnosis.

## Configured RCS worker and callback ingress

A private `rbm` config section maps the existing account ID to its
`agent` with the `@rbm.goog` suffix, `brand_id`, regional key
(`us`, `europe` or `asia`), `webhook_token_env` and
`service_account_env`. Use `VANCE_` secret names and the existing
CurrentUser DPAPI `secret_files` mapping. The worker reads a separate
RBM service-account JSON value. It uses distinct OAuth scopes for
Business Communications read calls and RCS sends. The signed ingress
only needs the webhook token. Gmail and Calendar have their own
credentials.

The configured worker reads the exact tester and agent-launch
resources. It accepts a matching `ACCEPTED` tester and an explicit
launch map with no launched or pending regions. Empty explicit maps
are allowed. Unavailable, malformed or nonmatching evidence cannot
authorize a send. The worker refreshes every 30 seconds and just
before dispatch. Evidence expires after 90 seconds. The cache is in
the shared private SQLite database. A gap or negative read ends the
grant revision, so a new eligible period cannot revive requests
bound to the former grant. The cache lookup makes no network request.
[Tester status](https://developers.google.com/business-communications/rcs-business-messaging/reference/business-communications/rest/v1/testers/get)
· [Agent launch status](https://developers.google.com/business-communications/rcs-business-messaging/reference/business-communications/rest/v1/brands.agents/getLaunch).

The explicit `ingress --channel rcs` entry point binds loopback and
only exposes the configured `POST /rcs/<account>/callback` paths.
It handles the token-authenticated verification challenge and signed
message and delivery callbacks. It returns a retryable 503 for a
valid owner message while initial tester evidence is pending. Known grant
loss follows the [recovery behavior below](#require-fresh-input-after-rcs-access-recovers).
The owner can still send a signed Stop or unsubscribe. Duplicate deliveries
and authenticated unrelated events cause no additional work. Signed
delivery updates require the reserved UUID. Sanitized HTTP status
and available correlation IDs are stored before the worker records
submission. The OAuth transport does not replay a POST after 401.
[Google callback contract](https://developers.google.com/business-communications/rcs-business-messaging/guides/integrate/webhooks).

All three loopback runs used actual Waitress ingress and separate
CLI workers with synthetic provider responses. Each verified the
challenge, received a 503 before priming tester evidence, accepted
the repeated signed inbound event, submitted one RCS operation and
reconciled one repeated signed receipt. All processes stopped and
all fixture ports closed. Nine runtime regressions also exercise
wrong and expired evidence, a launch change, signed Stop, rejected
submission recovery and the Google auth library with fake responses.
The full pilot passed 824 checks with two scheduler skips. The
packaged run passed 111 checks, including nine additional runtime
repetitions. Ruff, formatting, compilation and dependency checks
passed. Targeted typing retained two existing diagnostics.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_rbm_runtime test_pilot_rbm test_pilot_bandwidth_integration test_pilot_service -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-rbm-runtime
```

The next live check needs an approved RBM partner and unlaunched
agent, the owner's accepted tester phone and carrier, and explicit
HTTPS ingress authorization. Verify the real read-only launch and
tester responses before the first send. No account enrollment,
tester invite, public tunnel or live provider call was performed.

## RCS reconnect and receipt ordering

The tester route checks the signed Google `sendTime` for ordinary
owner text. The pilot allows up to five minutes of age and 30 seconds
of future clock skew. Stale, missing or malformed timestamps get a 200
without starting a turn, even if the tester cache is unavailable.
A fresh callback can still get a 503 during a cache gap. An exact
signed Stop or unsubscribe still takes effect while the cache is down,
including after a delay. The age check uses the signed payload field.
[Google user message](https://developers.google.com/business-communications/rcs-business-messaging/reference/rest/v1/UserMessage)
· [Callback retries](https://developers.google.com/business-communications/rcs-business-messaging/guides/integrate/webhooks#behavior_on_delivery_failure).

The worker requests a five-minute delivery window for each new RCS
reply. Only a signed receipt for the exact route and reserved UUID
changes the delivery state. A revocation failure leaves the outcome
unchanged. If revocation and delivery notifications both arrive, delivery
confirms the device received the reply. The journal retains the earlier
revocation timestamp if it arrived first. This updates the receipt only.
Pending actions still require their own current approval.
[Google message expiration](https://developers.google.com/business-communications/rcs-business-messaging/guides/build/messages/send#set_a_message_expiration)
· [AgentMessage fields](https://developers.google.com/business-communications/rcs-business-messaging/reference/rest/v1/phones.agentMessages).

Four focused assertions failed on the previous implementation. It
accepted a stale approval, asked the provider to retry malformed
timestamps, omitted the TTL, and discarded valid delivery following
a revocation. Three matched fixture runs using the prior wheel each
wrote one email after the delayed approval. The updated Gmail fixture
verified zero writes after the stale approval and one exact write
following fresh approval. It checked the actual recipient, subject
and body stored in the fixture mailbox.
Three separate Waitress and worker process runs used signed callbacks
and synthetic provider responses. They acknowledged stale input both
before and after tester priming, submitted one reply per fresh
conversation with the requested TTL, and converged on delivered across
both receipt orders. All fixture processes exited and ports closed.
The pilot suite had 825 passes and two scheduler skips. The isolated
wheel matched 143 packaged paths to source and passed 161 checks,
including three extra repeats of each freshness regression. An
initial build without isolation lacked the wheel command. The first
packaged test runner also lacked the root path for four test fixtures.
Both issues were corrected in the verification commands. The three
production modules passed targeted typing, and lint, formatting,
compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth_integration -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-rbm-freshness
```

Real delivery and expiration behavior still need accepted tester and
agent access, a compatible owner phone and scoped HTTPS ingress. The
original uncertain SMS and the later Bandwidth 403 evidence are preserved.

## Approvals follow complete native delivery proof

The RCS adapter carries the signed owner's `sendTime` into the journal.
The intake transaction rechecks the five-minute age limit and compares
it with the latest accepted RCS timestamp for the account. With confirmed
tester access, an older message arriving within that window is acknowledged
and deduplicated without changing the conversation or pending work. That
receipt cannot become admissible on replay with a newer timestamp.
STOP, unsubscribe, and terminal delivery reconciliation follow their
existing paths. [Google UserMessage fields](https://developers.google.com/business-communications/rcs-business-messaging/reference/rest/v1/UserMessage).

The worker rechecks RCS approval freshness when applying it. Both the
signed send time and the local callback arrival must follow recorded
delivery of every review part. The trusted iMessage adapter applies
the local-arrival check with its existing evidence. A fresh approval is
required if it arrived before complete delivery proof, including when
the handset had already displayed the review. Older queued RCS
approvals whose receipt lacks a signed send time also need a fresh
message. Duplicated delivery callbacks retain the original proof time.
[Google delivery event reference](https://developers.google.com/business-communications/rcs-business-messaging/reference/rest/v1/UserEvent.EventType).

The comparison used signed RCS callbacks over loopback, actual HTTP
submissions to a simulated provider, the Google connector, and a fixture
Gmail mailbox. The previous wheel made six mailbox writes from early
approvals and cancelled three reviews when older text arrived later.
Updated source and wheel each repeated all nine scenarios. They made no
write before a fresh approval and preserved each pending review. After
fresh approval, each run verified one write with the exact recipient,
subject and body. No test fell back to SMS. A database from the previous
wheel retained receipt deduplication on reopen and executed once after
fresh approval. The separate trusted iMessage fixture reproduced the
early approval bug and verified the local-arrival fix.

```powershell
$env:PYTHONPATH = '.vance;.;prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-rcs-ordering-loopback.py baseline
.\.venv\Scripts\python.exe .vance/probe-rcs-ordering-loopback.py current
.\.venv\Scripts\python.exe .vance/probe-rcs-ordering-loopback.py wheel
.\.venv\Scripts\python.exe .vance/probe-rcs-ordering-migration.py
.\.venv\Scripts\python.exe .vance/probe-rcs-ordering-wheel.py
```

The older desktop Messages worker suite stops in setup on this Windows
host because it needs POSIX ownership APIs. The shared pilot's native
contract tests ran on Windows. Live RCS still requires an approved RBM
partner and agent, an accepted compatible tester phone and authorized
HTTPS ingress under the existing budget. A trusted Mac transport and
live iMessage delivery also remain open.

## Retire tester access on a signed launch change

The configured RCS ingress now handles Google agent launch events without
waiting for the worker's next scheduled management read. After verifying the
signature, it checks the configured brand and agent, the carrier region,
the launch state and the signed event time. A new transition retires the
cached tester grant in the same transaction as the event watermark.
An in-flight management read that began before that transaction cannot create
a grant afterward. A new accepted tester and explicit unlaunched result can
establish a new grant. A callback alone never grants access.
[Google launch event contract](https://developers.google.com/business-communications/rcs-business-messaging/guides/build/events/receive-events#agent_launch_state_has_changed).

Older or duplicate events for the same carrier region leave recovered access
in place. Different regions have independent ordering. Callbacks retry during
SQLite lock failure under the existing retryable response. The later
[recovery check](#require-fresh-input-after-rcs-access-recovers) handles
messages sent through interrupted tester access. Terminal receipts for
earlier submissions still reconcile.
An exact approval already accepted under a valid account grant has its own
action journal and dispatch checks.

| Observation | Previous wheel, three runs | Updated source and wheel, three runs each |
| --- | --- | --- |
| Fresh input after a signed launch change | HTTP 200 and input entered the conversation | HTTP 503 and no conversation entry |
| Launch callback during the worker's management read | Previous source restored access in the focused regression | HTTP 503 until fresh verification |
| Exact Gmail approval received after a launch change | One fixture Gmail write in each run | Zero before fresh verification and approval, then one exact write |

The transport comparison used a real loopback Waitress ingress and separate
CLI worker processes. The Gmail comparison used real loopback HTTP callbacks,
synthetic RCS status and the production Google connector against fixture Gmail.
It checked one actual Sent item in the fixture with the reviewed recipient,
subject and body. The updated runs repeated the fresh approval and still
wrote once. No provider traffic, spending or handset delivery occurred.

```powershell
.\.venv\Scripts\python.exe .vance/probe-rbm-launch-fence.py baseline
.\.venv\Scripts\python.exe .vance/probe-rbm-launch-fence.py source
.\.venv\Scripts\python.exe .vance/probe-rbm-launch-fence.py wheel
.\.venv\Scripts\python.exe .vance/probe-rbm-launch-approval.py baseline
.\.venv\Scripts\python.exe .vance/probe-rbm-launch-approval.py source
.\.venv\Scripts\python.exe .vance/probe-rbm-launch-approval.py wheel
.\.venv\Scripts\python.exe .vance/probe-rbm-launch-fence-wheel.py
```

The probe scripts and raw results are local evidence. The owner configuration
has no RCS agent. Real acceptance still requires approved partner and agent
access, an accepted compatible handset tester, and authorized scoped HTTPS
ingress. Test-device messaging is uncharged on the documented Google route.
[Google tester requirements](https://developers.google.com/business-communications/rcs-business-messaging/guides/build/test).

## Recheck RCS authority after OAuth

The previous wheel submitted a reply after a Google disconnect, a
signed launch update or a signed STOP during RCS credential refresh.
All three happened after the worker had reserved the native message ID.
A still-valid RCS service credential was enough for the old worker to
reach the message POST.

The configured worker now rechecks the exact message reservation, the
account lease and the current tester grant as Requests prepares the
message after Google Auth refreshes its credentials. It checks the
pending local Google disconnect marker in the same authorization step.
The worker reads its lease and tester grant in one SQLite snapshot and
finishes that read before dispatch. The check preserves the SDK's
authorization header and single-attempt policy.

The tests run the configured worker, signed callback ingress, the
installed Google Auth SDK and Requests. They replace the HTTP adapter
with a fixture. Each revocation produced zero RCS POSTs. The current
route submitted one exact message, recorded a sanitized request ID,
and marked delivery from the matching signed callback. A duplicate
callback left delivery intact. The HTTP 401 control submitted once
and recorded rejection.

Source and the exact wheel each passed 191 focused tests. All five SDK
cases passed four repetitions from the wheel. All 155 packaged paths
matched source. Lint, formatting, targeted typing, compilation and
dependency checks passed. Both protected SMS evidence hashes matched.

```powershell
$wheel = Get-Item .vance/wheels/rcs-oauth-authority/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_privacy test_pilot_bandwidth_integration test_pilot_bandwidth test_pilot_profile_threads test_pilot_context_handoff test_pilot_revisions
```

The owner runtime stayed disabled and spending was $0. Live RCS
acceptance still requires approved partner and agent access, a compatible
accepted handset tester and scoped HTTPS ingress. Bandwidth remains a
separate SMS acceptance gate.

## Require fresh input after RCS access recovers

Google can retry callbacks after an unavailable response. The signed
`sendTime` comes from the original message. In VANCE's previous build, an
approval sent during a tester outage could arrive again under a new grant
and execute an old review.
[Webhook retries](https://developers.google.com/business-communications/rcs-business-messaging/guides/integrate/webhooks#message_handling)
· [Signed message timestamp](https://developers.google.com/business-communications/rcs-business-messaging/reference/rest/v1/UserMessage).

A recovered tester grant now records its first verified time. Both local
arrival and the message's signed send time must come after that boundary.
VANCE acknowledges a signed, valid message seen during a known outage and
keeps a hashed receipt so a later retry cannot act, including when the
carrier clock is ahead. The receipt keeps the text out of conversation,
does not advance the timestamp of accepted input, and survives a restart.
When tester access returns, the owner resends any request or approval from
the outage.
Initial tester verification still allows ordinary callback retries. Signed
STOP and delivery receipts still take effect under their own rules.

Existing databases retain active grant revisions. The last verified cache
timestamp supplies the conservative start time during migration. If an older
worker had already deleted a retired grant, earlier RCS receipts or persisted
native submissions identify the account's prior use. Recovery then requires
fresh input even when the old cache row is gone.

| Fixture trial | Previous wheel | Updated source and wheel |
| --- | --- | --- |
| Nine exact Gmail approvals across launch change, tester removal, and expiry | Nine writes from the delayed or retried approval | Zero writes until fresh approval, then one exact write per trial |
| Three split loopback ingress and CLI recoveries per build | Old callback entered history on each retry | No old callback entered history. Each fresh input produced one reply and one signed delivery |

The Gmail probe checked what the production connector wrote to fixture
Sent state, including exact recipient, subject and body. The nine trials
included callbacks observed during the outage, callbacks whose signed clock
was eight seconds ahead, and a delayed first delivery. Repeated fresh
approvals did not duplicate writes. These comparisons used local fixtures
with zero live traffic and zero spending.

```powershell
.\.venv\Scripts\python.exe .vance/probe-rbm-recovery-approval.py baseline
.\.venv\Scripts\python.exe .vance/probe-rbm-recovery-approval.py source source-final
.\.venv\Scripts\python.exe .vance/probe-rbm-recovery-approval.py wheel wheel-final
.\.venv\Scripts\python.exe .vance/probe-rbm-recovery-transport.py baseline
.\.venv\Scripts\python.exe .vance/probe-rbm-recovery-transport.py source source-final
.\.venv\Scripts\python.exe .vance/probe-rbm-recovery-transport.py wheel wheel-final
.\.venv\Scripts\python.exe .vance/probe-rbm-recovery-wheel.py
```

The scripts, reports and fixture state are local. Real RCS still requires
an approved agent and a compatible accepted handset tester within the
existing budget. Dedicated SMS acceptance remains a separate live check.

## Keep Google dispatch on the RCS grant that approved it

An exact native text approval records the grant that was current when the
worker accepted it. The saved proposal and exact reviewed payload keep their
original identity. Before executing the action, and at the Google connector's
authorization checks, the worker verifies that the approving grant is still
current. A queued native request with standing permission uses its original
route. A previously approved task saved by an older build also uses that
original route when the newer approval field is empty.

When the owner sends a fresh approval on a recovered grant for an available
review, the action's receipt follows that grant. The review's delivery
evidence remains on its original grant. If Gmail accepted the write before
the loss of access and the worker could not confirm the result, activity
shows the uncertain state. The connector's encrypted journal preserves the
accepted provider ID for reconciliation.

| Configured loopback case, three runs per build | Previous wheel | Updated source and wheel |
| --- | --- | --- |
| Grant retired by a signed launch callback after approval queued | One Gmail write per run | Zero Gmail writes |
| Grant retired during Google OAuth refresh | One Gmail write per run | Zero Gmail writes |
| Gmail accepted the write before the launch callback | One write per run, reported verified | One write per run, marked uncertain with no replay |
| Fresh signed approval after a recovered grant | One exact write per run, result text failed to submit | One exact write and one matching delivered RCS receipt per run |

The 12 scenarios per build use actual loopback HTTP ingress, signed RCS
messages and launch events, the configured worker and the Google connector
against a fixture mailbox. They compare the actual recipient, subject, body
and write count. Repeated approvals and receipts preserved the outcome.
Two databases written by the previous package were reopened with the exact
new wheel. The queued approval ran once with its existing grant and made
zero writes when that grant had been replaced.

Source and the exact wheel each passed 338 focused checks. All 156
packaged runtime files matched source. Lint, formatting, compilation
and dependency checks passed. Targeted mypy reported the same existing
`isinstance` argument diagnostic in the action validator on both builds.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_rbm
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/rcs-approved-action
$wheel = Get-Item .vance/wheels/rcs-approved-action/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$suite = @('test_pilot_rbm_runtime','test_pilot_rbm','test_pilot_messages','test_pilot_bandwidth','test_pilot_bandwidth_integration','test_pilot_privacy','test_pilot_google','test_pilot_google_review','test_pilot_sms_parts','test_pilot_service','test_pilot_context_handoff','test_pilot_revisions','test_pilot_company_controls','test_pilot_number_verification')
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.vance\activity-env\Scripts\python.exe .vance/probe-rcs-approved-action.py baseline
.\.vance\activity-env\Scripts\python.exe .vance/probe-rcs-approved-action.py source
.\.vance\activity-env\Scripts\python.exe .vance/probe-rcs-approved-action.py wheel
.\.vance\activity-env\Scripts\python.exe .vance/probe-rcs-approved-action-migration.py
```

The owner pilot stayed disabled. No fixture reached a live provider and
spending was $0. The next live RCS check needs an approved agent and a
compatible accepted tester handset, then one exact review, approval and
verified receipt through the authorized test route. The saved Bandwidth
HTTP 403 still gates outbound dedicated SMS.

## Keep RCS delivery uncertain when expiry revocation fails

Google sends distinct events for successful expiry revocation and
failed expiry revocation. If the signed revocation failure matches the
agent, owner and exact reserved message ID, VANCE records delivery as
uncertain. It keeps the RCS task and its original message ID for a later
receipt. A waiting caller can hear that delivery is unconfirmed and
continue by voice. The event permits neither an approval nor another
send. [Google RCS receipt and expiry events](https://developers.google.com/business-communications/rcs-business-messaging/guides/build/events/receive-events).

If the event reaches the journal while the POST still owns its lease,
the callback evidence persists and the worker can finish the POST. A
definite rejection stays failed. An accepted response, timeout or retry
suggestion leaves the task uncertain. Lease recovery also preserves the
evidence. A matching later delivery or successful revocation can settle
the original task. Duplicates and failures arriving after a terminal
receipt leave the recorded state unchanged.

The previous wheel left the configured RCS task submitted after the
signed expiry failure. The updated fixture observed an uncertain state,
one provider submission, and later delivery on the original UUID.
Other fixture cases exercised a wrong phone, duplicate events, a later
successful revocation, an interrupted worker lease, a definitive 403
and a pending Google approval. The exact approval still required a
delivery receipt and fresh authenticated input. Voice handoff gave the
unconfirmed-delivery reply without queuing a second text.

The source passed 220 tests and the exact package passed 332. All 158
runtime paths matched source. Five targeted cases passed three packaged
repetitions each. A separate packaged Company erasure check verified that
the unresolved receipt still reconciles and the expiry metadata clears
when erasure completes. The wheel and commands are recorded in
`.vance/rcs-revocation-evidence-index.json`.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_rbm test_pilot_rbm_runtime
```

These are signed webhook and provider fixtures. The local owner
readiness check still says the RCS route is unconfigured. Live iPhone
testing needs the approved RCS agent, accepted tester and compatible
handset. The owner runtime stayed disabled and spending was $0.
