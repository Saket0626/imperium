# Native messaging direction

Owner update, November 16, 2026: prefer a native rich messaging experience on
iPhone; investigate iMessage and RCS rather than treating SMS as the final channel.
SMS remains an acceptable fallback, including Android. The same VANCE identity,
context, preferences, exact approvals and action receipts must carry across them.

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
