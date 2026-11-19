# Native messaging direction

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

## Production direction (proposed, not deployed)

Use provider messaging connections around the shared assistant service, with
separate account/thread identities, memory scopes, approvals, operations and
receipts. A user does not need a Mac for a provider-backed business channel.
The present SQLite/Windows single-owner pilot is not production-scale evidence;
capacity, tenant isolation, queue ownership and recovery need their own tests.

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
Only matching signed delivery or confirmed expiry revocation advances
the journal. A timeout leaves the operation uncertain and the worker
can reconcile from the saved UUID after restart. A callback that
arrives before the POST response can reconcile the reserved operation.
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

The first live gate is approved Google RCS for Business partner and
agent access with separate RBM service account credentials. Confirm
tester acceptance for the actual owner phone and carrier and verify
the uncharged test path before enabling a provider POST. A production
wrapper still needs a protected tester-status refresh, scoped callback
ingress and real callback and handset evidence. The present Google
Gmail and Calendar connection is independent. The RCS agent identity
does not satisfy the dedicated SMS number requirement. Bandwidth's
outbound 403 still needs provider diagnosis.
