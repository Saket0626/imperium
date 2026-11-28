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
external send. This slice does not configure workflows or provide new
editing/deletion controls for saved owner records; that lifecycle remains a
separate product gap.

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

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_studio_lead_intake test_pilot_leads test_pilot_management test_pilot_studio_lead_queue -q
    .\.venv\Scripts\python.exe ops/test_voice_studio_lead_intake.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-lead-intake-browser-run>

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
