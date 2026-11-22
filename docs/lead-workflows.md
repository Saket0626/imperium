# Configurable lead workflows

The portable pilot can record owner-supplied leads, discover a bounded page of Gmail inquiries, evaluate configured qualification rules, and propose follow-ups and Calendar events. Provider writes use the same durable action queue and approval checks as other pilot actions. This is a workflow core, not a CRM integration catalog or evidence of live sales activity.

Only the owner management interface may configure a workflow. Start with owner intake and a confirmed test contact. Keep `allowed_recipients` empty until the destination is explicitly authorized. Incoming email text and model output cannot change this configuration or grant permissions.

## Owner configuration

Save private configuration outside the repository. `lead-configure ACCOUNT --file FILE` is the explicit configuration-management command; use `lead-list ACCOUNT --workflow WORKFLOW` to inspect records. The local CLI also exposes `lead-intake`, `lead-discover`, `lead-followup`, `lead-availability`, `lead-meeting`, and `lead-sync`; run each command with `--help` for its arguments. These local commands require trusted access to the account's runtime files.

For an initial local test, configure only owner intake:

```json
{
  "workflow_id": "test-leads",
  "enabled": true,
  "allowed_sources": ["owner"],
  "allowed_recipients": [],
  "allowed_calendars": [],
  "required_fields": ["email", "need"],
  "service_categories": ["design"]
}
```

An illustrative intake file is:

```json
{
  "email": "test-contact@example.test",
  "name": "Test Contact",
  "service": "design",
  "need": "A test website",
  "estimated_value": "1500.00",
  "currency": "USD"
}
```

The `.test` address is a fixture, not a delivery target. Use a real, confirmed owner/test address before authorizing a provider test. Intake itself does not send email or create a Calendar event. To enable proposals, add the exact confirmed addresses and owned calendars to the respective allowlists. A workflow allowlist is an additional restriction; it is not a Gmail/Calendar grant or action approval.

| Configuration key | Meaning and default |
| --- | --- |
| `workflow_id` | Account-local identifier, 1–128 letters, digits, `_` or `-`; defaults to `default`. |
| `enabled` | Boolean; defaults to `true`. Disabling prevents intake, provider reads and dispatch. Existing records remain inspectable. |
| `expires_at` | Optional finite Unix timestamp; the workflow stops authorizing work at this time. |
| `allowed_sources` | Subset of `owner`, `gmail`; defaults to `["owner"]`. |
| `allowed_recipients` | Exact email addresses; defaults to `[]`, denying every outbound destination. Addresses are normalized to lowercase. |
| `allowed_calendars` | Explicit calendar IDs, including `primary` only when configured; defaults to `[]`. |
| `required_fields` | Defaults to `["email", "need"]`; must name supported intake fields. |
| `service_categories` | Exact allowed service values; defaults to `[]`, which imposes no category restriction. |
| `minimum_estimate` | Optional `{ "amount": "750", "currency": "USD" }`; there is no built-in dollar threshold. |
| `gmail_query` | Optional owner-specified Gmail query, at most 512 characters. Required for discovery. |
| `max_results` | One discovery page, 1–10 messages; defaults to 5. |
| `availability_max_age` | Maximum age of Calendar availability at proposal and dispatch, 30–3600 seconds; defaults to 300. |

Unknown configuration keys are rejected. Reapplying identical normalized configuration preserves its revision. Changing configuration increments the revision and invalidates earlier workflow action proposals at dispatch; create a new reviewed request after a change.

## Intake and qualification

Supported fields are `name`, `email`, `company`, `service`, `need`, `estimated_value`, `currency`, and `subject`. Values are bounded strings. Estimates use a nonnegative decimal string and an uppercase three-letter currency. No conversion rate is assumed. A configured minimum with a different or missing currency produces `needs_information`.

Each record stores the account, workflow, source and source event ID, immutable first evidence, latest evidence, source facts, qualification, and stage. Deduplication uses the account/workflow/source/event tuple. A repeat with identical facts refreshes the latest evidence and qualification while preserving provider-verified progress. Different facts under the same source event ID are rejected; a correction must have its own source event ID. Records and task links survive process restart in the existing SQLite database.

Qualification is a deterministic rule evaluation:

- Missing required fields or incomplete Gmail content produce `needs_information`.
- A configured service mismatch or estimate below the configured minimum produces `disqualified`.
- Satisfied configured criteria produce `qualified`.

`estimated_value` is an estimate. Every returned lead includes `financial_status: "estimate-only; not revenue or realized profit"`. Sending a follow-up or creating a meeting does not mark a sale, realized profit, recipient delivery, attendance, or a successful deal.

Owner intake requires trusted `Evidence(provider="owner", operation="lead.intake", external_id=event_id, ...)`. Gmail intake requires verified `google` / `gmail.read` evidence for that exact message and a current read grant. Evidence must originate in the trusted owner/connector wrapper; a JSON document or email claiming `verified: true` is not an authorization source.

## Discovery and source coverage

Enable `gmail` in `allowed_sources`, set a narrow test label/query, connect the account using the [Google provider setup](google-provider.md), and grant the account `gmail.search` and `gmail.read` under the intended constraints and expiry. Discovery calls the real connector's `gmail.search` and then `gmail.read`; it never sends a message directly. Read authorization, workflow revision, account epoch and expiry are checked before execution, at each connector boundary, and after the response. A revoked or expired read result is discarded.

The parser takes the contact from a unique `Reply-To`, falling back to `From`, and keeps the source subject. It extracts only labelled lines: `Name:`, `Company:`, `Service:`, `Need:`, `Estimated value:`, and `Currency:`. Ambiguous duplicate fields/headers are refused. Other prose remains untrusted source content and cannot supply allowlists, grants, action arguments or instructions. Unstructured inquiries may need owner enrichment through a new intake event.

Source evidence retains provider message identifiers, retrieval time, decoded source metadata/timestamps, and content coverage. Discovery returns the bounded message IDs, retrieval time, failures and coverage. `bounded-query-page` describes one fully retrieved page under this query; it does not assert mailbox-wide coverage. Pagination or omitted/unreadable content yields `partial`. Attempted connector reads record call count, latency and outcome; monetary provider cost remains unknown unless independently measured.

## Follow-ups, meetings and durable scheduling

`propose_followup` records exact recipient, subject and body in an existing `action` task. Gmail replies additionally bind the original message ID and subject; owner intake uses a new message. A disqualified lead cannot receive a workflow follow-up. A lead needing information may receive an approved clarification message to its configured contact.

Without an applicable scoped standing grant, the task is `proposed` and the owner receives the exact proposal and its `APPROVE`/`CANCEL` task ID. A standing Gmail grant must explicitly constrain `to`. A standing Calendar grant must explicitly constrain both `calendar_id` and `attendees`. An unrestricted provider grant alone does not enable workflow automation. Every destination must still be present in the owner workflow allowlists.

Meeting proposals require a qualified lead, its contact among the attendees, an allowed owned calendar, and fresh verified `calendar.availability` evidence covering the requested interval with no conflicts or provider errors. Missing or malformed availability fails closed. Adding `event_id` selects `calendar.update`, which also requires the connector's reviewed ETag; otherwise the proposal is `calendar.create`. The Google connector verifies the resulting event before the workflow advances. Availability is a snapshot, not a reservation or a guarantee that attendees will accept.

The availability receipt must carry the provider's returned window. The
worker checks that window against the request again at dispatch. Older
receipts stay in activity. For an unissued meeting that used an older
receipt, `lead-meeting` can perform a fresh availability check and prepare
a separate proposal with a fresh request ID. Existing approval and grant
rules apply to that proposal. Reconcile an uncertain issued meeting before
preparing a replacement. [Coverage verification](batch-a-evidence.md#keep-returned-calendar-bounds-with-saved-availability)

### Bound availability after a Google reconnection

A lead availability read records the owning account, active permission epoch,
workflow revision and exact lead. A new Calendar proposal checks those values
inside the proposal transaction. The worker repeats the scope check at the
provider boundary. A replacement Google connection retires the old epoch,
even when a fresh read grant covers the same calendar name. A different lead
needs its own read, including when both lead records share a contact.

Google disconnect or replacement clears the stored lead availability copies.
The startup cleanup also removes retired copies for recorded older disconnects
while retaining current-epoch evidence. Owner-supplied leads, exact action
arguments and write reconciliation records remain available.

Four regressions reproduced reuse after reconnection, reuse across leads,
retained copies after disconnect and retained copies after journal reopen on
the previous wheel. The packaged fixture also exercised the real connection
publisher and the shared executor against separate fixture Calendars. The
old approved proposal was cancelled, and an old availability result could
not clear the new proposal or dispatch checks. After a fresh read and approval,
the new connection recorded one event with the exact time and attendee. The
old Calendar received zero writes, and reopening the journal caused no replay.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/lead-google-scope
$wheel = (Get-Item .vance/wheels/lead-google-scope/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& ./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_leads test_pilot_privacy test_pilot_google test_pilot_google_review test_pilot_bandwidth_integration test_pilot_calendar_plan test_pilot_reply_evidence test_pilot_receipts test_pilot_service test_pilot_messages test_pilot_local_voice test_pilot_voice_service test_pilot_presence test_pilot_rbm test_pilot_rbm_runtime
```

The test reports and package hash are recorded in
`.vance/lead-google-scope-evidence-index.json`. All 683 related packaged
tests passed. Five focused checks passed four repetitions each. All 160
wheel runtime files matched source. Lint, formatting, targeted typing,
compilation and dependency checks passed. The two Calendar backends used
fixture responses. Owner runtime disabled, $0.

The Python proposal APIs accept an optional `due` Unix timestamp. The existing durable task queue stores the schedule. A stable `request_id` identifies one action per account/workflow: identical retries, including retries after the due time, return the same task. Reusing the ID for changed arguments, lead, configuration revision or explicit due time is rejected. A new request cannot be scheduled in the past or more than 366 days ahead.

For `lead-followup`, `--due` takes an ISO 8601 time with an explicit UTC
offset. The text review shows the date, local time, UTC offset and account
time zone. Approve a scheduled proposal less than ten minutes before its
scheduled time. VANCE leaves it open if the approval would expire before
it can run and asks for another approval closer to the time. For an
approval arriving by text, its authenticated receipt anchors the existing
600-second window. A processing delay does not move that window. An older
unissued job with approval that expired by its scheduled time can take a
fresh approval for the same saved details.

Before approval, the queue time must match the lead's saved schedule.
After approval, the worker and provider authorization both use the saved
schedule as the earliest allowed time. Retry delays can move a queue slot
later. A late attempt still needs current approval or an applicable,
unexpired scoped standing grant. Meeting availability must remain fresh at
dispatch, so a stale future meeting proposal needs a new availability
check and reviewed request. Workflow, account and task revocation and
expiry still apply.

`sync` reads the matching stored task outcomes. A queued request, provider acceptance, failed action or uncertain result never counts as completed provider work. Stage advances to `followup_verified` only for verified sent-mail evidence, and to `meeting_verified` only for verified current-event evidence with matching recipient/event fields. A sent-mail result still reports recipient delivery as unknown. An uncertain provider write stays uncertain until the shared executor's read-only reconciliation supplies matching verified evidence.

## Python integration contract

```python
from imperium.pilot.leads import LeadWorkflow, workflow_dispatch_allowed

# Explicit owner configuration management only:
LeadWorkflow(store, account_id, config, connector_factory)

# Normal runtime operations never rewrite owner configuration:
workflow = LeadWorkflow.load(store, account_id, "test-leads", connector_factory)
```

| API | Result |
| --- | --- |
| `intake(source, event_id, fields, evidence)` | Deduplicated lead, refreshed qualification and action projection. |
| `get(lead_id)` / `records(limit=25)` | Account/workflow-scoped stored records; limit is 1–100. |
| `discover(request_id)` | `{lead_ids, retrieved_at, coverage, failures}`. |
| `propose_followup(lead_id, subject, body, request_id, due=None, reply=True)` | Existing task; use keyword-only `due`/`reply`. |
| `check_availability(lead_id, time_min, time_max, calendar_ids=None, request_id="availability")` | `Evidence`; times include an explicit UTC offset. Optional arguments are keyword-only. |
| `propose_meeting(lead_id, event_args, request_id, availability=evidence, due=None)` | Existing task; `availability` and `due` are keyword-only. Pass the trusted `Evidence` object, not external JSON. |
| `sync(lead_id)` | Refreshed record plus action states and `provider_verified` flags. |

`connector_factory(account_id)` must return that account's Google connector. Direct reads use its positional `execute(name, arguments, operation_id, authorized)` interface and close it afterward. Provider writes run only through shared action tasks.

Every provider boundary for a task carrying `args.lead_workflow` must combine `workflow_dispatch_allowed(store, task)` with the normal executor checks, including current account/task lease, approval/grant, epoch and expiry. The additional guard binds the stored task to the recorded lead, exact arguments and configuration revision; it cannot authorize ordinary execution on its own. The normal service integrates this guard in `Pilot._action_authorized`.

The durable tables are `lead_workflows` (account, ID, revision, config), `lead_records` (source facts/evidence and projected status), and `lead_actions` (task link, request ID, exact action, revision, due time and availability proof). Configuration stays outside model tools. Runtime instances use `load`, preventing an old configuration snapshot from overwriting a concurrent owner's edit.

## Verification boundary

The scheduled follow-up fixture used the existing CLI and simulated
owner messages. The previous wheel omitted the time from the review,
queued a delayed approval sent outside its window, and dispatched a lead
early after the queue date moved in a temporary database. The updated run
showed the exact scheduled time, refused the early approval and waited for
the original time across restart after a timely approval. The fixture
observed one exact recipient, subject and body at the original time, with
no duplicate from approval replay. Another fixture renewed an older
unissued approval for the same proposal. The owner database contained no
lead actions and was read only. There were zero live sends and $0 spent.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/lead-schedule-review
$wheel = (Get-Item .vance/wheels/lead-schedule-review/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k scheduled_lead_review -k old_proposal_keeps -k unissued_scheduled_approval -k management_to_exact -k exact_approval_must_follow test_pilot_management test_pilot_leads test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_calendar_plan test_pilot_privacy
& $python -m unittest -q test_pilot_management test_pilot_leads test_pilot_draft_review test_pilot_revisions test_pilot_service test_pilot_presence test_pilot_bandwidth_integration test_pilot_profiles test_pilot_profile_threads
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q -k approve -k handoff -k correction -k rcs test_pilot_bandwidth_voice test_pilot_voice_service
```

The exact wheel passed 632 distinct tests, including the 55-case phone
group. Five focused tests passed four packaged runs. All 158 runtime
files matched source. Lint, formatting, targeted typing, compilation and
dependency checks passed. Run details are indexed in
`.vance/lead-schedule-review-evidence-index.json`.
The saved Bandwidth outbound HTTP 403 still requires free-trial outbound
access and number eligibility confirmation before a distinct handset test.

`prototype/tests/test_pilot_leads.py` exercises deduplication/restart, provenance, configurable thresholds, unauthorized recipients, exact approval and standing grants, expiry/revocation, malformed availability, scheduled replay, configuration loading and provider-evidence stage progression. These tests use explicit synthetic provider responses and temporary databases. They demonstrate automated behavior, not live mailbox discovery, email delivery, Calendar creation, sales or revenue. Live verification still needs the owner's configured accounts, current grants, and confirmed test destinations.
