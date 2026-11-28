# Studio: owner-entered lead workflow journal

The durable [lead workflow core](lead-workflows.md) already provides explicit
owner-local configuration, intake, discovery, qualification, reviewed actions
and synchronization. The general Studio Activity projection shows only
owner-linked action tasks, not the local lead intake journal. This slice
makes the latter inspectable without creating new workflow authority.

## Owner-visible contract

From normal authenticated owner-local Studio, navigate to Activity and choose
**Lead workflows → Inspect**. Nothing is automatically fetched on readiness.
Refresh explicitly checks the bounded saved local journal again. The journal
projection is read-only and does not configure a workflow, resolve a recipient,
requalify old leads, sync, draft, approve an outgoing action, execute, retry,
send or consult a provider. A separate **Add owner lead** control now supports
explicit new local intake for an enabled owner-input workflow, described below.

The closed projection includes up to eight first workflow configurations
(sorted exact local workflow IDs), and twenty newest owner-entered lead
records among those workflows. It shows the configuration's saved revision,
enabled/disabled/expired and owner-intake availability, masked lead ID,
last saved qualification and stage, exact UTC updated time, and latest
exact current-account/current-epoch linked action metadata when valid:
follow-up/meeting, masked task ID, local broker state/issuing phase,
original scheduled due timestamp, and whether the workflow revision matches
the present configuration. This is a *local journal snapshot*, not a provider
check, new receipt, delivery, attendance, realized revenue, active approval,
or proof an action remains dispatchable. A stale/malformed link is shown
as unavailable, not guessed; old workflow revision is explicitly labelled.
Saved qualification/stage are not silently re-evaluated or treated as current.

Owner-entered records only: no Gmail-imported records, source event IDs,
full lead/task IDs, name, company, email, service, need, estimate, subject,
message body, outgoing payload, raw evidence, recipient allowlist, grant or
credential is returned. No raw contact/third-party fields are rendered or
logged. Partial/malformed/omitted bounds are labelled rather than implying a
total lead count. Empty or unconfigured state remains truthful. The existing
owner-local `lead-configure`, `lead-intake`, `lead-list` and reviewed
management tools remain authoritative for exact fields and changes.

## Scope and transport

The real local WebSocket has a single explicit closed request:

`{type:"studio-lead-queue", request:<24 lowercase hex>, scope:<int>, generation:<int>}`

The response echoes the request/scope/generation and returns a bounded
projection or null. The host admits only an active normal owner-local
session, matching account epoch, exact context generation and current
idle turn, not crew, carrier, private Company, muted, owner-offline,
expired or ended sessions. Both the source snapshot and fresh final
session/context check use read-only SQLite transactions; another account,
blocked privacy item, malformed evidence, foreign/stale task link or
changed epoch cannot be shown. The host never creates lead tables for an
unconfigured account or changes the underlying records/actions.

The browser mirrors those idle/normal/private guards, validates every
closed field, tracks a fresh nonce, consumes at most one response, ignores
late/wrong nonce/scope/generation and expired responses, clears visible
results on refresh/turn/scope/stop/mute/visibility loss/end, and keeps the
general Activity/connection/draft/reminder flows unchanged. Inspector buttons
only open, refresh or close the read-only projection. No receipt or projected
lead carries a clickable action.

## Add a new owner-entered lead

Open Activity → Lead workflows → Inspect. An enabled, unexpired configured
workflow permitting owner intake exposes **Add owner lead**. Enter at least
one of name, email and one-line need/note; no contact is inferred or resolved.
The first click, **Review fields**, only checks the exact fields and current
workflow revision. The review shows the submitted literal values (email
normalized using the same lead-core rule) and explains that these facts will
be **stored locally, not sent**. **Save local lead** is the only mutation.
Cancel leaves the journal unchanged. After success, Refresh queue displays a
masked lead identifier and saved qualification, not the contact values.

The authenticated host creates one server-held short-lived preview (up to
120 seconds) bound to the local session, exact normal scope, idle turn
generation, owner account epoch, current workflow ID, revision and exact
configuration fingerprint, normalized fields and random local event ID.
Only the exact digest and preview request may be confirmed. The confirmation
consumes the slot even if rejected, and rechecks those bindings inside the
same SQLite write transaction as the existing validated lead record and
activity entry. A duplicate event never updates an earlier record. The new
record uses owner provenance and saved workflow qualification rules. The
legacy CLI retains its prior intake/repeat/sync contract; this new Studio
route neither synchronizes old work nor creates actions, grants or recipients.
After commit, a fresh read checks the exact row and audit marker before
reporting a generic saved/qualification result. If delivery or verification
of the result is unconfirmed, inspect the queue before another attempt; the
system does not automatically retry. Configuration drift, expiry, scope/turn
change, Stop, private context, mute, end and visibility loss retire the
review. The scope is normal authenticated owner-local Studio only, not private
Company, offline, crew, carrier or other accounts.

Contact fields appear only in the explicit local entry/review and existing
owner lead record. No raw contact appears in conversational history, durable
Activity details, model input, task arguments, browser storage or routine
logs. Qualification is a local rules result, not a provider verification or
external send. New intake does not configure workflows. New records explicitly
mark their verified owner provenance with `channel: studio`.

The actual disposable browser run passed first try:
`.vance/studio-lead-intake-browser-20261128/report.json` (3.90s). It recorded
exactly one explicitly confirmed synthetic lead, zero model/provider calls,
zero external actions or spend, no changed task/grant counts, and rejected
duplicate confirmation. Explicit review/cancel and stale frame, normalized
literal exact save and masked queue refresh, config drift/disabled workflow,
private turn and end were exercised. Desktop and 390px screenshots were
visually inspected; no horizontal overflow. The owned Windows Chrome job
closed from 16 active processes to zero (root exit code 0). Five focused
source tests passed, including exact row/Activity readback and no sync; the
51-test lead/management/queue source regression passed during integration,
and deterministic V8 intake and existing queue DOM/wire checks passed.
The refreshed pre-existing queue browser fixture also passed after adding
intake controls (`.vance/studio-lead-queue-current-20261128/report.json`,
2.36s): masked journal, saved revision refresh, private late-frame rejection,
normal rejoin/end, offline hidden and mobile overflow checks; the existing
action was unchanged and no provider/model call or spend occurred. The exact
owned Windows Chrome job closed from 11 active processes to zero, root exit 0.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_studio_lead_intake test_pilot_leads test_pilot_management test_pilot_studio_lead_queue -q
    .\.venv\Scripts\python.exe ops/test_voice_studio_lead_intake.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-lead-intake-browser-run>

## Correct or remove an eligible local lead

In the same explicit masked journal, **Manage local lead** is available only
for a valid Studio-format owner record with no linked action history. This
includes the exact reviewed owner-local source event and current record/audit;
earlier Studio-format records with the original local-owner Evidence format
are eligible only when the exact original audit also matches (an independently
proven creation channel is not claimed for these legacy rows). Imported or
arbitrary CLI-format leads are not exposed. Any historical action link, even
failed or cancelled, makes this control unavailable. Surviving matching broker
tasks or action audit history also block it, including incomplete links.

Selecting the masked row first opens its exact private current values, never a
contact inferred from a name or a model. Editing name/email/need and choosing
**Review correction** displays the old and normalized replacement fields before
**Save correction**. Existing record ID, source event and initial provenance
are preserved; the current fields, digest, qualification under the saved
rules and explicit correction evidence are updated. Alternatively **Review
removal** displays the exact currently saved fields and a separate **Remove
local lead** confirmation. Cancel, preview or opening a row alone never
changes it. Owner privacy correction/removal can be performed while the valid
workflow is disabled or expired; no workflow is enabled by these controls.

The host resolves only a unique compatible row in the current bounded masked
queue; ambiguous masks/timestamps fail closed. The single-use review is bound
to the exact session, account epoch, scope, turn, workflow revision and config
fingerprint, lead identity, full prior row fingerprint, operation and literal
replacement data. Both review stages and confirmation expire or retire on
scope/turn/mute/end/visibility changes. The `BEGIN IMMEDIATE` confirmation
checks current authorization, exact row/config and absence of any action
history before mutation; no external work, sync or model is invoked. A fresh
read verifies the exact committed local result and generic audit before success.
Old CLI proposals and synchronizations recheck the saved lead digest, preventing
an old recipient payload or stale qualification from racing a correction.

Removal deletes the active local lead row with SQLite secure deletion enabled
and retains a non-content tombstone keyed to the exact lead identity, so an
old event cannot reintroduce the row through CLI intake. Generic intake and
lifecycle audits remain; neither stores the contact values. No provider state,
action evidence or linked record is deleted or retracted. The result is **active
local journal removal**, not forensic erasure or deletion of independently held
backups/external information. Editing or deleting linked leads remains outside
this slice; such records require separate lifecycle and evidence-retention
design. Unconfirmed outcomes are inspected, not automatically retried.

Actual disposable Chromium first-run acceptance:
`.vance/studio-lead-lifecycle-browser-20261128/report.json` (5.43s). Five stages
verified exact literal old/new preview and cancel, one normalized correction
and rejected duplicate confirm, configuration drift/private turn/end review
retirement, explicit disabled-workflow removal and masked refresh, and final
unchanged linked cancelled task/legacy row with old-event replay refusal. One
synthetic corrected/removed row only, no raw contact in the final live SQL
dump, no additional action/task/grant, no model/provider calls or spend. Both
desktop and 390px correction screenshots plus the distinct removal review were
visually inspected; no horizontal overflow. The owned Windows Chrome job
closed from 11 active processes to zero (root exit code 0).
58 combined source tests passed (10.35s), including exact stale CLI proposal
and sync, tombstoned event replay, config drift, incomplete historical link,
legacy evidence and zero-provider checks. Deterministic V8 lifecycle/intake/
queue DOM and wire regressions passed; historical reports are unchanged.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_studio_lead_lifecycle test_pilot_studio_lead_intake test_pilot_studio_lead_queue test_pilot_leads test_pilot_management -q
    .\.venv\Scripts\python.exe ops/test_voice_studio_lead_lifecycle.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-lead-lifecycle-browser-run>

## Prepare a local follow-up draft for manual copy

**Prepare follow-up draft** is a separate local owner control on an eligible
qualified, never-linked Studio-format record whose current active workflow
permits owner intake and explicitly allowlists its exact normalized saved
email. The current saved qualification and independently re-evaluated rules
must both agree. A configured Gmail connection, OAuth grant, token, connector
or model is **not** required. Existing normal authenticated Studio session
and account/epoch/privacy boundaries still apply; private Company, crew,
carrier and dedicated offline sessions do not expose this lead journal.

Opening the explicit row verifies and reveals the exact saved recipient, not
a contact inferred from text. Enter the literal subject and message yourself.
**Review draft** shows the exact To, Subject and message body, including line
breaks. Nothing is written, sent or saved at this point. **Copy draft** sends
only the current review request/digest to the host for a one-use release,
then invokes the local clipboard API with exactly the reviewed three-part
text. A changed record, configuration, account epoch, expired or stale scope/
generation, new linked work, cancellation or mismatched response cannot
release or replay the draft. No broker `action`, review, grant, schedule, SMS,
model call, provider request or persisted draft is created. The existing
`LeadWorkflow._propose` is deliberately not used: it may queue already
permitted work and create SMS outbox messages. Any future pending-send proposal
needs separate exact approval provenance and a no-outbox transaction contract.

The browser checks the explicit current panel, exact request/phase and echoed
literal text before invoking clipboard access. If unavailable or denied, it
shows the already released exact selectable literal text for manual copying,
with no automatic retry, mailto link or provider action. After successful copy,
VANCE states that nothing was sent or saved **in VANCE**; the OS clipboard and
clipboard history may retain what the owner explicitly copied independently
of panel clearing. A context change after a clipboard request has already
started cannot retract that browser operation; stale completion never
reopens the panel or claims a copy result. New turn, Stop, queue close or
refresh, configuration drift, private scope, mute, hidden document and end
clear the unpersisted fields/review. The user controls manual copying.

Actual authenticated Chromium first-run acceptance passed all five stages
in 6.03s: `.vance/studio-lead-followup-browser-20261128/report.json`. The
disposable owner had no Google token store or connector. An explicitly
reviewed literal draft invoked one controlled synthetic clipboard write;
duplicate release was rejected. A separately denied clipboard attempt showed
the correct manual-copy fallback without a second automatic attempt. Config
disable/enable, private/end and normal rejoin, unqualified and previously
linked record exclusion, and a deliberate competing **fixture** CLI action
after review were tested; the latter's existing history remained unchanged.
The draft feature created zero broker actions/durable rows, no provider or
model calls and no spend; exact draft subject/body were absent from the live
SQL dump. The user's real OS clipboard was not touched. Desktop/390px
screenshots and the denial fallback were visually inspected, no horizontal
overflow; Windows Chrome job active 11→0, root exit code 0. Six focused
source tests and the 51-test adjacent lead suite passed during integration,
with 12 exact V8 controller/wire cases and existing queue/intake/lifecycle DOM
regressions passing.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_studio_lead_followup test_pilot_studio_lead_lifecycle test_pilot_studio_lead_intake test_pilot_studio_lead_queue test_pilot_leads -q
    .\.venv\Scripts\python.exe ops/test_voice_studio_lead_followup.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-followup-draft-browser-run>

## Verification

Six focused synthetic source tests pass: actual owner intake/action,
Gmail import omission, corrupt/bounded rows, config drift, peer account
and privacy tombstones, stale scope/generation, actual final-epoch race,
and real authenticated WebSocket valid/malformed/private request frames
with no action mutation. Thirty-six related lead/state tests passed before
the added wire test (the focused tests were rerun afterward). Deterministic
V8 production DOM/wire tests verify strict projected shape, no markup/
work controls, masked identifiers, request nonce/expiry/replay and stale/
scope/mute/end clearing. Existing provider activity, chooser and privacy
DOM tests also pass.

From the repository:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_studio_lead_queue test_pilot_studio_state test_pilot_leads -q
.\.venv\Scripts\python.exe ops/test_voice_studio_lead_queue.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-lead-queue-browser-run>
```

Actual authenticated Chromium fixture completed. The first browser run
reached the authenticated ready header but timed out because the fixture
incorrectly required an ASR-ready status string despite its intentionally
absent microphone. The original failure and owned process proof remain at
`.vance/studio-lead-queue-20261128`: root PID 26704, body failed,
Windows job active after=0, verified closure. The retry checked actual
text-ready/send-enabled status including the microphone-unavailable case;
no runtime authority or timing gate was weakened.

Retry `.vance/studio-lead-queue-retry-20261128/report.json`, SHA-256
`72cc7d4aecb74fc45a4cba0b51d9069528afebef14cced02fd3ba0a30a15ca58`,
passed every stage: actual explicit owner journal (no private fields or
work controls), refresh after disabled configuration with older revision,
responsive mobile no overflow, actual Company scope transition with
stale frame rejected, return to normal scope, end clearing and offline
hidden. It recorded the real WebSocket request/response projection and
checked the actual underlying proposed task was unchanged. Model and
provider attempts zero; no action additions or reasoning reservations.
Owned Chrome marker root PID 34844, body completed, root exited 0, job
active after=0 with verified closure. Desktop/mobile screenshots were
visually inspected. Final copy-only singular/plural refinement
("1 workflow shown", "1 owner-entered lead shown") was checked with
the focused production V8 fixture without another browser run.

A total of twelve V8 production DOM/wire suites including the new lead
inspector, provider previews, Contacts privacy, first-turn and ten-family
chooser passed on the final integrated source before the copy-only
refinement; the new lead V8 test passed again afterward. Privacy-tombstoned
lead/source rows are excluded even from candidate counters in the final
source (focused actual host tests rerun). No actual owner data, carrier,
provider, model inference, external side effects or spending was used.
