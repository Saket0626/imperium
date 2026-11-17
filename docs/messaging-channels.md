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

No iMessage/RCS connector is exposed by the current connected tools. A no-cost
native route and any necessary owner hardware/account remain research tasks.
The repository already contains `prototype/imperium/messages_conversation.py`:
an authenticated, one-to-one iMessage ingress/outbound boundary with exact route,
grant and transport checks and no silent SMS fallback. Reuse that work rather
than rebuilding it. It belongs to the historical Companion runtime; connecting it
to the current pilot's shared identity, Store and executor is still required.
No live Mac/iMessage session was verified in this Windows run. Existing adapter
contracts and synthetic tests are not evidence of Apple carrier delivery.
Do not buy hardware, activate paid access, fabricate native delivery, or replay
an uncertain SMS through a second channel. Reconcile the original operation
before offering a distinct fallback dispatch under the active approval policy.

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
