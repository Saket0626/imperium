# VANCE project state

## Goal and order

Build one continuously available assistant for Aarav across personal life, business and school. First deliver real SMS → authenticated owner/account → persistent context/reasoning → authorized Gmail/Calendar action → provider evidence → useful SMS. Then durable background work, contact policy, briefings and shared-state voice. Preserve the longer-term local/lunar interface ambition without claiming flight readiness or offline cloud access.

1. Establish checkout, branch, dependencies and baseline.
2. Implement portable SMS service, identity, context and durable execution.
3. Connect Gmail and Calendar with execution-time permissions and verification.
4. Add schedules, reminders, contact policy and grounded briefings.
5. Progress voice boundaries and operations; run acceptance.
6. Commit/push each verified logical change and maintain vault continuity.

## Current checkpoint — 2026-11-16: free resources only

- Windows background supervision is implemented and verified with real processes. A current-user Scheduled Task runs the DPAPI launcher, loopback web server and durable worker outside the editor's process tree. Thirteen process/socket tests cover crash/restart/stop, ownership and exclusive Windows binding; two opt-in Windows tests verify actual scheduler/DPAPI operation, survival after the launcher's kill-on-close job ends, duplicate start and early stop. Clean test shutdown produced task result 0, child exits 0 and no forced termination. The last full default run passed 179 tests and skipped the two opt-in scheduler tests; after the final port-ownership correction, the affected thirteen-test runtime suite passed and the scheduler tests were rerun separately. Ruff, formatting, compilation, dependency checks and wheel build pass. Disposable test registrations were removed. See [Windows operation](docs/windows-runtime.md).
- The owner configuration is now installed and running locally on `127.0.0.1:8787`, with matching web instance and a heartbeat from the current worker. Initial startup found an old example-config Vance listener on that port and correctly stayed unready. Its live process handle, command, executable, owner and start time were checked before stopping that exact leftover test server. Exclusive binding now prevents shared-port ambiguity. The local model remains separate, no task runs at logon, and the PC must be awake with the owner signed in. Account/task/schedule tables remain empty until genuine SMS provisioning; no provider action is triggered by background startup.
- The owner now requests substantial model-based batches: use deeper reasoning for uncertain integration/architecture work and faster models for clearly scoped implementation. Finish, verify, commit/push and document each coherent batch before pausing for a recommended model switch. Avoid small switches, unnecessary repeated checks or weakened verification. Current Astra Max batch covers Windows runtime and Google workflow verification.
- Aarav's latest instruction authorizes autonomous project work and requires approval before actual spending. The currently approved budget is still $0: no upgrade, payment method, billing activation, auto-recharge, number purchase or paid hosting/model service is approved. Use existing local resources and verified free allowances. This clarifies the earlier no-spending restriction without authorizing any charge.
- Twilio sign-in succeeded. The account home and free-units tracker showed an active trial with 100/100 SMS units and 75/75 voice minutes remaining. The number inventory showed no owned number; obtaining one was gated behind Upgrade. An upgrade details screen was viewed, but no details, payment or upgrade were submitted. Browser control was stopped with Escape and later resumed after the owner explicitly reactivated the goal. The resumed inspection showed the Numbers & Senders page; no upgrade was performed.
- Current Twilio trials use shared numbers rather than dedicated account numbers. Preset outbound SMS and restricted inbound webhook support cannot satisfy the required dedicated, conversational SMS acceptance path. Do not register a shared trial number as an owned Vance number or count a template exchange as completion. [Trial rules](https://www.twilio.com/docs/usage/trials), [SMS trial API limits](https://www.twilio.com/docs/usage/trials/try-out-sms)
- Free voice trials support restricted custom TwiML, including Gather/Say, with a five-second fetch timeout and ten action/redirect hops. This is a possible component test, not verified compatibility with Vance's signed routes, polling, account mapping or SMS approvals. No call has occurred. [Voice trial reference](https://www.twilio.com/docs/usage/trials/try-out-voice)
- Free Google console setup is complete in the separate **Vance Pilot** project (`vance-pilot`). Gmail API was enabled earlier; Calendar now explicitly shows **Enabled**. The OAuth app remains External/Testing with exactly one owner test user. The console confirmed **Data access changes saved** for the six identity/Gmail/Calendar scopes. The **Vance Pilot Local** Desktop client, marked for an AI-powered agent, was downloaded from its existing details page, validated for the expected project/client/endpoints and moved to the private LocalApplicationData/Vance/secrets directory outside Git. The ignored configuration references that file. Billing was reverified: **This project has no billing account**. The existing Apex project was not changed. Standard API use is documented as free within quotas; no paid quota increases are authorized. See [Google setup and limits](docs/google-provider.md).
- The repeated browser URL/input failures were recovered using the supported fresh session and a coordinate click to close a stale Find overlay. Fresh screenshots then supported the download and approved submissions. No duplicate OAuth client was created. The previous missing-download/manual-download request is superseded. The remaining Google prerequisite is actual owner account consent, followed by provider workflow verification.
- `ops/vance-local.ps1` protects the Google token key with Windows CurrentUser DPAPI outside the checkout/state and supplies it only to a child CLI. Both key and Desktop client are configured privately. The owner completed a fresh consent session at 2026-11-16 17:03:36 UTC; a fresh process at 17:04:43 UTC independently verified the saved connection, expected owner identity and all six granted scopes. This supersedes the earlier failed/user-stopped attempt. No placeholder phone account was created; the pilot account/task/schedule tables remain empty pending a genuine dedicated number.
- Live Calendar connector verification succeeded: primary-calendar availability, a one-minute past test event with no attendees, exact create/update readback, event listing, then deletion and provider confirmation that the event was cancelled/absent. The private acceptance script initially supplied a UTC offset with America/Chicago; validation rejected that input before any write, and using the matching local offset fixed the harness.
- Gmail's observed RFC Message-ID rewrite is repaired without weakening operation identity: the connector persists the accepted API ID before verification and requires a unique account/operation header plus existing content/recipient/MIME/thread checks. At 17:21:05–17:21:07 UTC, a distinct corrected owner-only send/read/reply/replay passed against real Gmail, and independent search confirmed exactly two messages for its unique subject. The earlier diagnostic self-send was not resent and remains an explicitly uncertain legacy journal entry. All 38 Google tests pass, including eight added identity/recovery regressions. See [sanitized live Google evidence](docs/google-live-evidence.md); these are connector-level live checks, not live SMS-triggered execution.
- No SMS, call, purchase, public tunnel or external deployment has occurred. SMS/call allowances remain zero and billing is unlinked. Google tokens, provider IDs, the owner email/phone and detailed test receipts stay in ignored private storage. Three failed-test temporary folders remain because automatic approval review rejected their cleanup; successful tests cleaned their own resources.

### Model-batch handoff

The agreed Astra Max batch is complete: Windows supervision, owner Google grant,
real Gmail/Calendar workflow evidence, regression repairs and reproducible
operation are verified and saved. Pause at this checkpoint as requested. The
whole SMS-first pilot is still incomplete; this is not a completed-goal claim.

Recommended next model: **GPT-6.1 Sol High**, for a bounded local-runtime batch:
integrate the already-verified local model into background startup, make status
distinguish model/provider readiness, and verify whole-stack startup/recovery
with existing local resources. Finish with tests, a commit/push and continuity
update. Do not repeat completed OAuth setup or live emails. Keep dedicated SMS,
public ingress and any actual spending as separate unresolved prerequisites.
Use more reasoning if a material ambiguity emerges; model switching must serve
the build rather than interrupt small tasks or weaken verification.

### Alternative free SMS resource check

Official documentation was checked on November 16 while browser control remained stopped. These findings do not establish an alternative working provider or justify creating an account, changing the transport, or making a purchase:

| Provider | Evidence | Consequence for this pilot |
| --- | --- | --- |
| Vonage | Trial credit cannot buy a virtual phone number. [Trial limitations](https://api.support.vonage.com/hc/en-us/articles/212554438-What-are-the-limitations-of-a-trial-account) | The documented trial does not establish the required dedicated number. |
| Telnyx | Its no-card pretrial includes a number for AI products but excludes Messaging; access to other products requires an account upgrade. [Pretrial capabilities](https://support.telnyx.com/en/articles/14327893-telnyx-pretrial-accounts) | This pretrial does not provide the SMS route; no paid upgrade is approved. |
| Plivo | The quickstart describes trial credits, work-email/phone verification and number rental for US messaging. It does not establish that this owner's complete number and messaging setup is available without payment or an upgrade. [Python SMS quickstart](https://docs.plivo.com/docs/messaging/quickstart/python-quickstart) | Eligibility and full free coverage remain unverified; no signup, rental or adapter change performed. |

This was a bounded check of alternatives, not proof that every possible free resource is unavailable. The completed free Google setup and pending account consent are recorded above; no repeated console-setup approval or credential download is needed.

## Initial checkpoint — 2026-11-15

- Cloned existing private team repository into `C:/Users/Aarav/V.A.N.C.E/imperium`; initial clean head `a660393f3e1d1709ef9c8f1405efae73975eff96` (newer than handoff).
- Aarav explicitly confirmed existing `main`. Fetch/push target is `Saket0626/imperium`; upstream `origin/main`. Terminal clone/fetch authentication works. Git author recovered from the connected authenticated GitHub profile, Aarav Potdar.
- Read current repository guides, checklist and required implementation files; read Vance/shared/NASA vault context and lunar handoff. No prior project-state file or repository AGENTS existed.
- Existing local model transport: 6 focused tests pass on Python 3.11.9. Broader voice/lead/model baseline: 61 tests, 9 pass, 52 errors (missing tzdata and Unix-only filesystem APIs). SMS/Gmail/Calendar collection requires unavailable `fcntl`. macOS UI/build checks are not runnable here. These are baseline failures, not new-pilot results.
- Reuse existing `TwilioTextAdapter` for exact signed route and delivery checks. Desktop runtime, approval UI and local Mac asset launcher are not suitable always-on Windows service dependencies. Add a small Python/SQLite pilot package alongside them.
- At initial inspection, no provider credentials, model assets or hosted endpoint were found. Aarav does not know which provider resources already exist. Provider credentials/host remain absent. The pinned historical model and a Windows llama.cpp runtime have since been downloaded/hash-verified under ignored `.vance/assets`; actual local reasoning probes passed as described below. No live sends, purchases, public tunnels, or deployment have occurred.
- Live SMS, Gmail, Calendar, calling and deployed restart acceptance remain **blocked/unverified**, not complete.

## Shared voice and lead checkpoint

Implementation committed and pushed to confirmed `origin/main`: `f40b067c12b851d0d3475ad1d61c10b65f5764b7`. `git ls-remote origin refs/heads/main` matched the local commit after push. This documentation checkpoint records that verified implementation; the preceding SMS/model milestone is `07fae07768c398403611707bbd2344eef41ed26f`.

- **152 portable tests pass**. This includes 36 voice adapter/service tests, 20 configurable lead tests and 6 management/executor integration tests, alongside the SMS, Google, policy and reasoning suites. All provider transports in this suite are synthetic.
- Voice now shares account identity, conversation/memory, model allowance and action queue. Optional signed WSGI routes require the fixed owner and a one-use PIN. Tool proposals require an unexpired exact SMS approval even if standing permission exists. Revocation, interruption and memory deletion fence stale speech/proposals. Separate read-only audit permission retrieves a recorded call's provider duration/price after the session ends; repeated audits do not count a second charge.
- Configurable lead intake/discovery, qualification, exact follow-up and fresh-availability meeting proposals persist source evidence and configuration revisions. Recipient/calendar allowlists and scoped grants are rechecked at dispatch; source content cannot change permissions. Queued/replayed work cannot refresh an expired approval or reuse changed configuration. Stages advance only from matching provider evidence; estimates are never revenue.
- Local CLI commands configure these paths, while public HTTP remains limited to signed callbacks and health. Status exposes structured action/activity evidence and bounded cost/latency observations. Read-only Google reconciliation records verified activity and rejects revocation that arrives with a response.
- Ruff, formatting, compilation and dependency checks pass. A fresh loopback HTTP probe verified worker startup, health, mounted voice routing and absent public management routes; its process was stopped. The normal isolated wheel build succeeds. An attempted `--no-build-isolation` wheel build failed because the base venv lacked `bdist_wheel`; the supported isolated build installed declared build dependencies. Mypy remains blocked by host Application Control; no bypass attempted.
- The first combined management test run exposed mixed real/test clocks in its new harness; sharing the injected Store clock fixed those two scheduling failures. The final full suite passed. Independent review also fixed stale qualification after refreshed source coverage and configuration changes during provider reads/proposals.
- See `docs/voice-service.md` and `docs/lead-workflows.md` for configuration and verification boundaries. Actual calling, expressive streaming, live contacts, provider authentication and hosted deployment remain open.

## Integrated service and local-model checkpoint

Committed and pushed to confirmed `origin/main`: `07fae07768c398403611707bbd2344eef41ed26f`; remote head matched immediately after push. No credentials, private phone configuration, model assets or vault files were staged.

- Portable suite: **111 tests passed** across service, adversarial recovery/authorization, Google, policy, voice boundary and reasoning. Ruff, format, compilation and dependency checks pass; Mypy remains blocked by host Application Control.
- Actual pinned local Qwen inference works on the Windows CPU runtime. The first unconstrained output run failed; strict JSON Schema and action semantics fixed the observed omissions/false work promise. Five real-model probes passed. A signed synthetic-transport + real-model service probe passed 13 assertions, including context after Store/Pilot restart and exact SMS approval before one synthetic connector execution. Final observed model-call latencies: 32.234 s, 5.141 s, 19.906 s. See `docs/local-model-evidence.md` for hashes, failed baseline, scope and reproduction.
- Actual owner/test phone has been explicitly supplied and saved only in ignored `pilot.local.json`; no phone number is in shared documentation. America/Chicago is recorded from available context and was stated to the owner, not separately confirmed. No dedicated Vance number has been provisioned or mapped yet.
- Opened the existing Chrome profile to Twilio. It showed the sign-in screen; the owner has been asked to complete authentication. No password/token requested in chat; no purchase or external message. Browser connector unavailable; native browser inspection worked.
- No model probe process/listener remains running. The permanent configured reasoning endpoint is loopback-only; a foreground reproduction command and future service templates are documented, not installed/deployed.

## Next executable action

When the owner is ready to resume browser sign-in, start a fresh local authorization flow and complete Google account consent. The previous attempt is terminal, so its URL is expired. Verify the expected identity and granted scopes, then run owner-only Gmail read/reply and Calendar availability/create-or-update acceptance with private provider evidence. The local key/client and console prerequisites are ready; do not repeat those setup steps. A consent listener times out after 180 seconds: check its actual process/result before starting another session. The generic connector can be tested independently of phone provisioning; the full service still requires a genuine dedicated-number account mapping. Billing must remain unlinked. No public HTTPS ingress is selected or configured. The current Twilio trial cannot meet the dedicated conversational SMS criterion within the approved $0 budget, and no alternative qualifying free resource has been established. The full pilot remains incomplete.

## Portable adapters checkpoint

Committed and pushed to confirmed `origin/main`: `9fb225a9ef17954d3e0501f58fe39c0dbf58ece3`; `git ls-remote origin refs/heads/main` matched. Setup checkpoint remains `72ecc6e703fa0d9e89331b5cd6f6d59a12ab39e5`.

- Google provider workflows, scoped encrypted tokens, exact sent-message/event verification, read-only uncertain-operation reconciliation, revocation and idempotency are implemented and independently reviewed. 30 automated Google tests pass.
- Contact policy and briefing helpers: 15 automated tests pass. Voice provider boundary: 21 automated tests pass. Both are synthetic-provider verification, not live SMS/calls.
- The integrated account/conversation/task/outbox/scheduler service is implemented locally. Reviewed fixes cover exact proposal transactions, future-message isolation, immediate cancellation/contact restrictions, dispatch-time policy, revocation fences and memory deletion. Actual loopback webhook HTTP startup and worker pass succeeded; wheel build succeeded.
- Mypy execution is blocked by Windows Application Control. Lint, formatting, compile checks and relevant automated tests run without bypassing that policy. Existing Mac-only checks remain unverified.
- Personal vault overview and implementation notes were written and read back successfully. No vault content is part of this repository.
