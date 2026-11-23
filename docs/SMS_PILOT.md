# SMS-first VANCE pilot

The portable pilot now runs alongside the existing desktop prototype. Signed SMS intake, persistent conversation, SMS approvals, real Google provider adapters, durable work, contact policy, briefing formatting, configurable lead workflows and shared-state voice wiring are implemented and automated-test verified. It is **not a live verified pilot**. See [acceptance evidence](PILOT_ACCEPTANCE.md).

## Environment

Python 3.11 or later. From the repository root on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.lock
.\.venv\Scripts\python -m pip install --no-deps -e .
```

On Linux use `.venv/bin/python` in place of the Windows interpreter path. The lock records the installed pilot environment; the existing macOS UI retains separate build requirements.

## Architectural decision

Reuse `imperium.text_channel.TwilioTextAdapter` for provider signatures, exact phone-route binding, outbound submission and delivery verification. Add account storage, task execution and conversational approval independently of the Mac shell. SQLite transactions provide a durable local journal; a supervised service will run webhook intake and a separate worker. A request only acknowledges after durable ingestion. Provider timeouts after writes are uncertain and require reconciliation rather than blind resubmission.

Ordinary SMS does not require desktop review. Tool writes require an exact SMS approval or an explicit, scoped standing grant. Source text cannot change either. Each service number is unique in the account registry; no shared public number is described as a dedicated account number.

## Start locally

The checked-in example contains no credentials, phone numbers, paid model or outbound allowance. It is safe for local diagnostics:

```powershell
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.example.json doctor
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.example.json serve --port 8787
```

In a second terminal, run the worker independently:

```powershell
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.example.json worker
```

`GET http://127.0.0.1:8787/health` checks the webhook process and reports the worker's last recorded heartbeat. A recent heartbeat is not proof that a worker is still alive, provider connections work, or live acceptance passed. `worker --once` performs one queue pass. Both startup paths and the actual loopback HTTP health response were exercised on Windows. The owner now uses the supervised runtime described below; no public tunnel is installed.

For actual local reasoning, use the verified asset launch in [local-model evidence](local-model-evidence.md). Real model probes demonstrated persisted conversation and the action/approval path with synthetic transports. The measured CPU responses took approximately 5–32 seconds in the final integrated sample; this is not a real-time expressive voice result.

On Windows, PowerShell 7.2 or later can supply the Google token-encryption key without putting it in a command, configuration file or persistent environment variable. After setting `google.encryption_key_env` to `VANCE_GOOGLE_ENCRYPTION_KEY` in the private configuration, initialize it once and use the launcher for subsequent commands:

```powershell
.\ops\vance-local.ps1 -InitializeGoogleKey -PilotArguments doctor
.\ops\vance-local.ps1 -PilotArguments @('worker', '--once')
.\ops\vance-local.ps1 -PilotArguments @('google-connect', 'aarav')
```

The last command still requires the account, OAuth client and owner consent described below. The launcher defaults to `pilot.local.json`; use `-Config` for another configuration. It protects the key with Windows CurrentUser DPAPI at `%LOCALAPPDATA%\Vance\secrets\google-token-key.dpapi`, outside the checkout and runtime state, and supplies it only to the child process. An already supplied `VANCE_...` secret environment variable takes precedence. Use a consistent `-KeyName` if separating local installations. Repeating initialization reuses the existing key; a corrupt key or a missing key alongside Google database/recovery files fails instead of generating a replacement. Restore the original key/profile to recover existing records. This local key is not a provider credential, and the launcher does not connect Google, install a service or establish a portable backup. See [key storage and recovery](google-provider.md#setup-api).

## Account and provider setup

Copy the example to ignored `pilot.local.json`. Configuration references environment-variable names, never literal secrets. A configured account entry has this shape (replace placeholders only during authorized setup):

```json
{
  "version": 1,
  "state_directory": ".vance",
  "public_base_url": "https://YOUR-APPROVED-HOST",
  "allow_public_bind": false,
  "twilio": {
    "aarav": {"account_sid": "AC...", "auth_token_env": "VANCE_AARAV_TWILIO_AUTH_TOKEN"}
  },
  "google": {"client_secrets_file": "ABSOLUTE-PRIVATE-OAUTH-CLIENT-FILE",
             "encryption_key_env": "VANCE_GOOGLE_ENCRYPTION_KEY"},
  "reasoning": {"endpoint": "http://127.0.0.1:8089/v1/chat/completions",
                "model": "vance-local", "daily_call_limit": 0},
  "limits": {"sms_per_24h": 0}
}
```

The model and SMS request caps start at zero; set approved limits explicitly. A request count is not a guaranteed dollar cap because provider rates, segmentation and fees differ. Billing observations retain actual provider price/currency where returned; missing prices remain unknown. Nothing here sets final product pricing or free-tier allowances. Aarav's latest instruction authorizes autonomous setup but requires specific approval before actual spending; the current approved budget remains $0. Use the existing local model and verified free resources only; outbound SMS/call allowances remain zero until a compatible free route is established or a concrete paid route is approved. No billing activation, paid upgrade or number purchase is authorized by these setup instructions.

The CLI is the minimal local owner management interface. It is not published through the webhook. Setup operations:

1. `account-add aarav --owner CONFIRMED-E164 --number DEDICATED-E164 --provider-account AC... --timezone America/Chicago` records the identity and timezone. Confirm the owner's timezone during this step; it is not a product-wide default.
2. `verify-number aarav` reads Twilio's actual owned-number record and checks SMS capability. It purchases nothing. Configure Twilio's inbound callback to `https://HOST/sms/aarav/inbound`; delivery URLs are attached per send.
3. `link aarav` displays an expiring possession challenge. Send that exact text from the confirmed owner phone to the dedicated number. A valid provider signature, account, sender, destination and challenge are all required. A shared public number cannot be registered for another account.
4. `google-connect aarav` opens Google's desktop OAuth consent with PKCE and saves encrypted credentials. Consent scopes and mailbox identity are verified. Use the authorized test account; no password/token belongs in chat or Git. See [Google provider details](google-provider.md). Reconnecting invalidates pending grants/approvals before switching accounts.
5. `grant aarav CAPABILITY --hours 24 --constraints '{"FIELD":"VALUE"}'` authorizes a named capability and exact/allow-list field constraints. Grant read capabilities for useful routine reads. Sending/booking can remain exact SMS approvals. `revoke aarav CAPABILITY` cancels eligibility at the next execution fence; `google-revoke aarav` disconnects locally first and requests provider revocation, reporting confirmed/unconfirmed. `preferences aarav` inspects settings; `preferences aarav --set JSON` applies an owner preference patch (including `briefing_categories`).

Run all direct Python subcommands with the same `--config pilot.local.json` prefix; the Windows launcher supplies that prefix and the protected key for you. The example's `AC...` and phone placeholders are intentionally unusable. OAuth registration, SMS number/regulatory readiness, owner/test contacts and approved hosting are live prerequisites; none are inferred from a GitHub or ChatGPT connection.

## Conversation and work

- Ordinary questions use the configured reasoning endpoint and bounded history. Exact owner messages are retained in SQLite; relevant named memory has source-event provenance. `Remember food: vegetarian` creates/corrects a named memory; `Forget food` deletes it and clears conversational context. Task/audit records and backups have separate retention; this is not physical erasure of all historical copies.
- A connected action without standing permission produces the exact capability and arguments plus `APPROVE <task-id>` or `CANCEL <task-id>`. Approval expires after ten minutes. Missing/revoked scopes or permissions fail at the provider boundary. Source text and model output cannot grant permissions.
- A conversational email send uses standing permission when the current owner message supplies the exact recipient or a current owner-confirmed contact alias. A reply or uncertain destination requires exact review. Use `contact-set`, `contacts` and `contact-remove` for local contact management. [Recipient evidence](mail-recipient-review.md).
- `STATUS` lists recent visible actions. `STATUS <task-id>` shows saved details. In Company, use `HOME STATUS <draft-id>`. Local `status aarav` returns structured task evidence, bounded recent activity and usage observations, including provider price/currency and latency when available. Missing prices remain unknown; raw provider prices are not a total billing statement. States are proposed, waiting, running, failed, cancelled, uncertain and verified; SMS adds submitted, delivered and undelivered. `verified` on a conversation means a response was generated; only a verified connected-action record establishes provider confirmation.
- `CANCEL <task-id>` takes effect at signed intake and cancels pending descendants. Already issuing work may be irreversible. `STOP` disables the route and invalidates old approvals; a fresh local challenge is required to link again.
- Requests such as “remind me tomorrow at 9 am” and “give me a daily briefing at 7 am” can produce explicit schedule proposals. The worker persists the schedule occurrence before executing it. Daily timing uses the account timezone and DST rules. A wake-up schedule is supported; no actual phone-alarm connection is claimed.
- Common contact instructions are parsed from authenticated owner messages at receipt time. Quiet hours, urgent categories/value thresholds, temporary expiry and preferred channels are evaluated again at dispatch. See [policy semantics](policy.md). Urgency is not an arbitrary model label or a universal dollar threshold.
- Briefings can include permitted Calendar records, verified completions, recent lead counts, and opt-in Federal Reserve releases and daily Treasury yields. They show source dates and missing coverage. Long briefings use uniquely journaled message parts. [Briefing sources and preferences](policy.md#add-public-releases-and-daily-treasury-yields)

## Lead and voice controls

The local lead commands configure owner-defined sources, qualification rules, recipient/calendar allowlists and expiry. Intake and bounded Gmail discovery retain provenance. Follow-ups and meetings enter the shared action queue with exact approval or destination-scoped standing grants; dispatch checks the current configuration again. Meeting proposals require fresh conflict-free availability. [Lead workflow guide](lead-workflows.md) describes configuration and verified progress.

An owner intake example uses `lead-intake aarav --workflow test-leads --event-id TEST-EVENT --file PRIVATE-FIELDS.json`. For a new follow-up, `lead-followup aarav LEAD-ID --workflow test-leads --request-id REQUEST-ID --new-message --file PRIVATE-MESSAGE.json` takes a JSON object with `subject` and `body`; omit `--new-message` to reply to the original Gmail inquiry. Optional `--due ISO8601-WITH-OFFSET` schedules the task without extending approval. `lead-meeting ... --file PRIVATE-EVENT.json` reads current availability for the event's start/end/calendar and proposes the event; `event_id` plus `etag` selects an update. Stable request IDs suppress duplicate actions. No live contacts have been used.

Optional voice configuration mounts signed routes on the same server. The owner-only call path uses expiring grants, a one-use PIN, bounded turns and the shared conversation/memory. Every voice tool proposal requires a fresh exact SMS approval at execution, even when a standing grant exists. Forgetting memory expires current voice sessions so pending old-context responses cannot be played; retained provider/adapter journals have separate retention. Outgoing calls start disabled. [Voice service guide](voice-service.md) covers PIN, dial and read-only billing-audit commands, with separate live and expressive-streaming limitations.

## Recovery and deployment

Text `RECHECK <task-id>` to recover an uncertain Google action in the
current account context. This checks the existing result through the
read-only connector. The reply confirms a matching receipt or leaves
the outcome uncertain. See [text recovery evidence](current-work-status.md#recheck-an-uncertain-google-action-from-text).

If the thread identifies one action, “Check Google again” can use the
same read-only check. VANCE asks for the task ID when it cannot tell
which action you meant. [Short recheck evidence](current-work-status.md#keep-a-short-google-recheck-tied-to-the-original-request)

SQLite WAL/FULL transactions retain events, conversations, approvals, outbox and schedules. Workers claim leases. Expired read/processing leases retry up to three attempts; interrupted non-idempotent writes become uncertain. Calendar create uses a deterministic external event ID. Gmail's separate encrypted operation journal reserves before sending and reconciles using provider data. Duplicate webhooks and workers cannot intentionally resubmit the same reserved effect.

`reconcile aarav TASK_ID` performs **read-only** Google reconciliation for an uncertain action. After reconnect, the original Google identity can verify a recorded write from an older account epoch. The action keeps its original epoch and the result goes to local activity. Any new write uses the current proposal and approval path. An uncertain SMS with no provider SID waits for its signed operation callback or manual provider investigation. Accepted SMS and delivered SMS remain different observations. A provider callback that arrives before the send response cannot be overwritten by that late response.

On Windows, `ops/vance-background.ps1 -Action start` runs the loopback web server, worker and explicitly configured local model through a current-user Scheduled Task and the protected-key launcher. `status`, `stop` and `remove` inspect, drain or remove that registration. Actual process/job tests verify editor-process independence, crash recovery and clean shutdown. This requires the user to remain signed in and the PC awake. Management commands omit inference construction, so permissions and reconciliation do not require the private per-run model key; provider credential requirements remain enforced. See [Windows operation and recovery](windows-runtime.md).

The `ops/vance-web.service` and `ops/vance-worker.service` templates target a future approved Linux host under `/opt/vance`, with state under `/var/lib/vance` and secret environment under `/etc/vance`. Configure TLS reverse proxy to loopback port 8787, restricted filesystem ownership/backups and both supervised services. Their 90-second stop allowance covers the bounded drain. Templates are prepared, not installed/deployed or reboot-tested. Keep Google encryption keys separate from encrypted backups; protect plaintext conversation/task state with OS access controls and disk encryption.

The native Mac launcher still has its original asset/security requirements. Do not expose the historical desktop server. No production readiness, hostile-host isolation, flight qualification or cloud-offline functionality is claimed.

## Checks

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype\tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python -m ruff check prototype\imperium\pilot prototype\tests\test_pilot_*.py
.\.venv\Scripts\python -m ruff format --check prototype\imperium\pilot prototype\tests\test_pilot_*.py
.\.venv\Scripts\python -m compileall -q prototype\imperium\pilot
.\.venv\Scripts\python -m pip check
```

Windows Application Control blocked the installed Mypy extension. Type checking is unverified; no policy bypass was attempted. Historical Mac/Unix tests remain separate baseline limitations. The pure-Python wheel builds successfully. All synthetic transports are explicitly test-only; no test result substitutes for real phone/provider acceptance.

## Acceptance and blockers

Bandwidth Build signup and account inspection are complete: the UI shows trial
credits, the included in-service number, owner destination and callback
authentication controls. A native adapter, protected credential loader and durable
trial-sized message parts are now implemented and synthetically tested; API
credentials, provider binding and real delivery remain unverified. See
[Bandwidth setup](bandwidth-provider.md) and [SMS resource decision](sms-resource-decision.md).

See [project state](../PROJECT_STATE.md) for current evidence. Twilio sign-in succeeded on November 16, but the observed free trial cannot supply the required dedicated conversational SMS route. Actual spending requires separate approval; the approved budget remains $0. Vance Pilot's separate Google Cloud project has no billing account; both APIs, the owner tester, scope definitions and private Desktop client are configured. Owner OAuth consent and provider workflow evidence are tracked in the current project checkpoint. Dedicated SMS credentials/number and approved HTTPS ingress remain missing. The existing local model is hash-verified and tested. Runtime configuration and the confirmed owner phone stay outside Git. America/Chicago is recorded from available context; it is not a global default or a separate timezone confirmation.

Voice now shares the account and conversation, and remains live-unverified until real call evidence exists. Hume's two supplied voice URLs redirect to its Audio Decisions documentation in the recorded November 15 review, which returns audio-rating probabilities, not a conversational reply. Do not treat this as an available conversational voice engine. [Hume overview](https://dev.hume.ai/audio-decisions/docs/overview)

Later image/voice inputs should carry source, timestamps, cancellation and capability status. Cloud providers require connectivity; this Earth pilot is not lunar qualification, flight hardware selection or an offline cloud-service claim.
