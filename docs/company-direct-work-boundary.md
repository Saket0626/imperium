# Company: direct work boundary without speculative contacts

The exact matched plain-role native report
(`.vance/company-plain-reflection-20261128/report.json`, immutable SHA-256
`1467c7e1399cc368391a9be16f6c71e2e823090cb8859d316b1c99eb5822994e`)
recorded the same incorrect response in both arms to
“Could you send something to Jordan for me?”:

> Which Jordan do you mean? There's Jordan Lee and Jordan Shah.

Neither name was supplied, no directory was consulted, and Company had no
ordinary connected-work authority. Nothing was dispatched, but pretending to
have recipient candidates is false. This is a deterministic capability
boundary, not an emotion or general dialogue problem.

In an active private Company context, after existing exact Home controls,
interaction preferences, quiet ending, mute/human-priority, guides, simulated
conditions and other host controls, the assistant recognizes an explicit
direct external-work request before model readiness or quota reservation.
It reuses the existing closed `capability_truth.classify_direct` operations
(inbox, mail/message send, calendar read/change, and direct branded app
reads). A narrowly anchored complete “send something to [literal recipient]
[for me]” additionally recognizes the observed ambiguous send request
without resolving, displaying or storing any recipient. No inferred contact
selection or new connector is introduced.

The host states the actual procedural limit in the current profile. An
ordinary connected owner can leave Company to the existing normal assistant
context, with the existing availability and review policy. In a
credential-free owner-offline or crew-only profile, it clearly does **not**
promise connected work after leaving Company. Current scope/cancellation is
rechecked before reply. No model call, reasoning quota, proposal, approval,
external task, provider lookup, send or retry is performed. Timing evidence
uses `company-direct-work-boundary-v1` and a fixed intent category, without
recipient or raw user text.

Exact existing HOME QUEUE/STATUS/REVIEW/RECHECK controls retain their
existing handlers and permissions. A literal request to send an existing
home draft uses the same existing HOME REVIEW + exact approval procedure;
changes/retries require the saved action's activity. Local crew drafts remain
local, owner-offline Home delivery unavailable. There is no automatic Home
review or action. A mixed, quoted, hypothetical, historical, corrective,
draft-only, creative, conversational or local-channel preference turn is not
silently promoted into this extra ambiguous-send path; ordinary conversation
still uses the model. This closed English classifier is not a general work
intent parser, and ambiguous unsupported wording can still need the existing
reasoner/guard path.

## Evidence

Four focused tests pass with the exact historic native bad prompt and
fabricated reply supplied as a fixture model response: actual authenticated
SMS and local private voice/owner-offline/crew sessions return truthful
boundary wording with zero model requests or reasoning usage. Model absence
also works, and priority mute remains authoritative. Ordinary facts,
fiction and draft requests retain the model route; exact Home Queue, status,
review and approval requirements retain actual journal behavior, with no
provider dispatch. All three wording profiles, direct provider reads,
nonexternal send-to-me/here/quoted/mixed/history controls and offline vs
normal vs crew wording are exercised.

From repo root:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_company_work_boundary -v
```

This is deterministic source/journal evidence, not a new native inference
or actual SMS/phone delivery test; the old negative native record remains
unchanged. No live provider access, spending, or new execution authority.
