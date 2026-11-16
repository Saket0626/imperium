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

- Aarav explicitly prohibits account upgrades and all real-money spending. Use existing local resources and verified free allowances only; no payment methods, billing activation, auto-recharge, number purchases or paid hosting/model services. Earlier plans to seek spending approval are superseded.
- Twilio sign-in succeeded. The account home and free-units tracker showed an active trial with 100/100 SMS units and 75/75 voice minutes remaining. The number inventory showed no owned number; obtaining one was gated behind Upgrade. An upgrade details screen was viewed, but no details, payment or upgrade were submitted. Browser control was stopped with Escape and later resumed after the owner explicitly reactivated the goal. The resumed inspection showed the Numbers & Senders page; no upgrade was performed.
- Current Twilio trials use shared numbers rather than dedicated account numbers. Preset outbound SMS and restricted inbound webhook support cannot satisfy the required dedicated, conversational SMS acceptance path. Do not register a shared trial number as an owned Vance number or count a template exchange as completion. [Trial rules](https://www.twilio.com/docs/usage/trials), [SMS trial API limits](https://www.twilio.com/docs/usage/trials/try-out-sms)
- Free voice trials support restricted custom TwiML, including Gather/Say, with a five-second fetch timeout and ten action/redirect hops. This is a possible component test, not verified compatibility with Vance's signed routes, polling, account mapping or SMS approvals. No call has occurred. [Voice trial reference](https://www.twilio.com/docs/usage/trials/try-out-voice)
- The pinned local reasoning runtime is already available without a paid API. Free Google console setup has progressed in a separate **Vance Pilot** project (`vance-pilot`): project creation succeeded and Gmail API showed Enabled. A later browser inspection found the confirmation **OAuth configuration created**; its saved audience is External/Testing, with zero test users. Billing was rechecked and still explicitly reports no linked billing account. The existing Apex project was not changed. The **Vance Pilot Local** Desktop client (marked for an AI-powered agent), sole owner test-user entry, and exact six identity/Gmail/Calendar scope definitions are prepared but unsubmitted. Calendar API remains disabled pending its terms. No Desktop credential, OAuth token or service connection has been created. Standard API use is documented as free within quotas; no paid quota increases are authorized. See [Google setup and limits](docs/google-provider.md).
- Local Google token-key preparation is now complete: `ops/vance-local.ps1` protects a key with Windows CurrentUser DPAPI outside the checkout/state and supplies it only to a child CLI. The owner's private configuration references the key environment name; fresh-process diagnostics confirm the key is available and the OAuth client remains absent. Seven actual Windows launcher tests pass, including restart/reuse, corruption, missing-key recovery guards, unconfigured diagnostics and child argument/exit behavior. The earlier 152 portable tests and real local-model probes retain their original scope; unchanged application code was not retested for this launcher-only change. See [key setup and evidence](docs/google-provider.md#setup-api).
- No provider credentials were exported or configured, and no live messages, calls, purchases, public tunnel or deployment have occurred. The local encryption key grants no provider access. Outbound SMS/call allowances remain zero; no service is running from this setup step.

### Alternative free SMS resource check

Official documentation was checked on November 16 while browser control remained stopped. These findings do not establish an alternative working provider or justify creating an account, changing the transport, or making a purchase:

| Provider | Evidence | Consequence for this pilot |
| --- | --- | --- |
| Vonage | Trial credit cannot buy a virtual phone number. [Trial limitations](https://api.support.vonage.com/hc/en-us/articles/212554438-What-are-the-limitations-of-a-trial-account) | The documented trial does not establish the required dedicated number. |
| Telnyx | Its no-card pretrial includes a number for AI products but excludes Messaging; access to other products requires an account upgrade. [Pretrial capabilities](https://support.telnyx.com/en/articles/14327893-telnyx-pretrial-accounts) | This pretrial does not provide the SMS route; upgrading is prohibited. |
| Plivo | The quickstart describes trial credits, work-email/phone verification and number rental for US messaging. It does not establish that this owner's complete number and messaging setup is available without payment or an upgrade. [Python SMS quickstart](https://docs.plivo.com/docs/messaging/quickstart/python-quickstart) | Eligibility and full free coverage remain unverified; no signup, rental or adapter change performed. |

This was a bounded check of alternatives, not proof that every possible free resource is unavailable. No OAuth client appeared in the local filename checks. Following the owner's explicit goal resumption, Google console preparation advanced as recorded above; the pending decision now concerns the concrete Google terms, not browser resumption.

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

Reinspect the prepared browser forms on continuation; external state can advance without a chat reply, as observed for OAuth configuration. The current bundled confirmation covers the remaining Calendar terms/activation, creation and private download of the prepared Desktop client, adding only the signed-in owner as a tester, and saving the six declared scope definitions. The previous OAuth-branding acceptance request is superseded by the observed created configuration. Billing must remain unlinked. After these steps, the owner must complete actual Google account consent before authorized mailbox/calendar verification. The local encryption key is ready; use the Windows launcher to supply it. The generic Google connector can be tested independently of phone provisioning; the full service still requires a genuine dedicated-number account mapping. Public HTTPS exposure is separately unapproved. The current Twilio trial cannot meet the dedicated conversational SMS criterion under the no-upgrade restriction, and no alternative qualifying free resource has been established. The full pilot remains incomplete.

## Portable adapters checkpoint

Committed and pushed to confirmed `origin/main`: `9fb225a9ef17954d3e0501f58fe39c0dbf58ece3`; `git ls-remote origin refs/heads/main` matched. Setup checkpoint remains `72ecc6e703fa0d9e89331b5cd6f6d59a12ab39e5`.

- Google provider workflows, scoped encrypted tokens, exact sent-message/event verification, read-only uncertain-operation reconciliation, revocation and idempotency are implemented and independently reviewed. 30 automated Google tests pass.
- Contact policy and briefing helpers: 15 automated tests pass. Voice provider boundary: 21 automated tests pass. Both are synthetic-provider verification, not live SMS/calls.
- The integrated account/conversation/task/outbox/scheduler service is implemented locally. Reviewed fixes cover exact proposal transactions, future-message isolation, immediate cancellation/contact restrictions, dispatch-time policy, revocation fences and memory deletion. Actual loopback webhook HTTP startup and worker pass succeeded; wheel build succeeded.
- Mypy execution is blocked by Windows Application Control. Lint, formatting, compile checks and relevant automated tests run without bypassing that policy. Existing Mac-only checks remain unverified.
- Personal vault overview and implementation notes were written and read back successfully. No vault content is part of this repository.
