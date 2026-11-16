# SMS resources and phone acceptance

Reviewed November 16, 2026. Budget: **$0**. This is provider documentation and
local code evidence, not a provisioned or live-tested SMS connection.

## Current decision

Proceed to a **Bandwidth Build implementation batch**. The owner completed signup
and authenticated dashboard inspection on November 16 confirmed 3,000 credits,
the included number and the verified owner phone. My Numbers lists that number
as in service. The dashboard's SMS card shows the same number, and an existing
Messaging Application exposes a custom callback URL plus username/password
callback authentication. Billing shows no payment method and auto-recharge
disabled. The credential inventory is empty. No SMS/call was sent, callback
changed, API key created, purchase made or public tunnel started.

These are actual account UI observations. Provider API ownership/application
verification, credential setup and delivery remain pending. Detailed identifiers
are in ignored `.vance/bandwidth-resource-evidence.json`. The billing page shows
the credits expiring November 16, 2027; that is not evidence that the documented
30-day SMS trial lasts a year.

Sources: [messaging release](https://www.bandwidth.com/release-notes/messaging-is-live-on-bandwidth-build/),
[signup offering](https://www.bandwidth.com/build-sign-up/).

The documented SMS trial lasts 30 days, targets only the verified owner, adds a
trial prefix, and limits each send to 129 ASCII characters of application text.
Limits are six messages/minute and 200/day; exhausted credits return HTTP 402.
JSON-array callbacks report receipt/delivery/failure; acceptance alone is not
delivery. Vance's current Twilio adapter is **not compatible**. Confirm actual
account access, number ownership and authenticated callbacks before implementing
or enabling a replacement. Do not shorten an approval by dropping action details.

Source: [Build messaging contract](https://dev.bandwidth.com/docs/messaging/build-free-trial/).

The general Messaging Application supports separate inbound/outbound Basic
callback credentials. This Build account's actual application shows the
username/password callback control. Configure it before publishing intake; reject unauthenticated or
wrong-route/account/application/phone callbacks. Generic message retrieval exists,
but Build access is also unverified. Preserve accepted IDs and callback tags;
absence of a retrieval endpoint must never trigger a blind resend.

Sources: [application fields](https://dev.bandwidth.com/docs/account/applications/),
[message retrieval](https://dev.bandwidth.com/docs/messaging/getMessage/).

Implementation must add an explicit provider discriminator, native account/message
IDs and provider-specific usage/audit evidence. Every outgoing path, including
welcome and approval prompts, needs durable provider-sized parts. Give each part
its own task/tag, pacing and dispatch checks. Preserve exact action details with
reversible ASCII escaping; never submit several provider messages inside one
untracked send loop. These requirements now have an implemented transport and
durable queue path with synthetic-provider tests; live activation remains open.
See [Bandwidth implementation](bandwidth-provider.md).

## Other options checked

| Option | Current official evidence | Decision |
| --- | --- | --- |
| Twilio current trial | Shared trial routing and template-only API sends; custom conversational output is unavailable. [SMS trial](https://www.twilio.com/docs/usage/trials/try-out-sms) | Existing adapter remains useful for a future eligible account; this trial cannot pass acceptance. |
| Plivo | Current US plan table excludes SMS from Professional and places it in Enterprise. Generic free-credit quickstarts do not establish free messaging eligibility. [Plans](https://www.plivo.com/docs/faq/account/plans) | Do not sign up based on the older quickstart alone. |
| Telnyx | Pretrial excludes Messaging, but identity verification may promote it to a standard trial with $5 credit. Standard trials describe owner-only messaging and one number order. [Pretrial](https://support.telnyx.com/en/articles/14327893-telnyx-pretrial-accounts), [trial workflow](https://developers.telnyx.com/docs/account-setup/using-trial-account) | Possible fallback, eligibility and number/compliance access unverified. Earlier notes about pretrial did not establish that every Telnyx path requires payment. |
| Vonage | Trial credits cannot buy a virtual number. [Trial limits](https://api.support.vonage.com/hc/en-us/articles/212554438-What-are-the-limitations-of-a-trial-account) | No established free dedicated route. |
| Textbelt | Free key cannot receive replies. [API](https://docs.textbelt.com/) | Does not meet the two-way criterion. |

Do not equate generic marketing, old trial rules, a shared sender or a synthetic
phone number with this owner's provisioned resource. No provider signup or
upgrade is evidence of delivery.

## HTTPS ingress candidate

Cloudflare Quick Tunnels provide a free temporary HTTPS address without a domain
or account. This is suitable for bounded webhook acceptance, not a stable
always-available deployment. The public address stops with the tunnel process;
anyone can reach it, so provider authentication must be enforced by Vance.
Email-PIN protection is unsuitable for automatic provider callbacks.

Sources: [free quick-start](https://developers.cloudflare.com/workers/wrangler/commands/tunnel/),
[access and lifetime](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).

No tunnel has been launched. Before exposure, prepare an allowlisted webhook-only
ingress, keep management/model ports private, verify rejection of unauthenticated
requests, and obtain the explicitly required public-exposure authorization. Do
not tunnel the historical desktop server. A temporary hostname change requires
updating both callback configuration and the expected public origin.

## Account and runtime findings

The existing Google connection belongs to local account ID `aarav`. Register the
genuine SMS route under that same ID to reuse it; `account-add` does not overwrite
Google tokens. Do not repeat consent or the earlier uncertain Gmail send.

Management commands previously constructed the model client and therefore failed
without the supervisor's private per-run key. They now explicitly omit reasoning
and have zero model allowance. Runtime construction still requires the configured
key. Three regressions cover persisted constrained grants, Google-key enforcement
and unchanged runtime authentication. The affected management/voice suites and
model-supervision coordination checks pass (47 tests in total).

Stop the background runtime before code/configuration changes. Restart after
registering a route because the web application snapshots routes at startup.
Provider secrets will need protected child-environment injection: the current
launcher supplies the Google DPAPI key only, and the scheduled task does not
inherit an editor shell's transient environment. Do not store a provider secret
in JSON, Git, process arguments or documentation.

## Concrete acceptance sequence once resources exist

1. Retain the observed free balance, included number, owner-only destination and
   callback authentication controls. Create narrowly scoped provider credentials
   when required, then verify number/application binding and trial API access.
   Keep billing and automatic recharge off. Record identifiers privately.
2. Implement the eligible provider boundary, preserving the existing queue,
   account identity, replay protection, uncertain-write handling and permissions.
   Add provider-specific payload/authentication and failure tests. For Bandwidth,
   account IDs, message IDs, callbacks and output limits require explicit support.
3. Configure protected credentials and bounded usage. Register `aarav` with the
   confirmed owner and real service number; verify ownership through the provider.
   For an eligible Twilio account the existing command is `verify-number aarav`.
4. Configure the approved HTTPS callbacks and restart model/web/worker. Check local
   readiness and unauthenticated rejection separately from provider health.
5. Run `link aarav`; the owner texts the challenge from the real handset within
   ten minutes. Verify welcome delivery, a normal question, and a contextual
   follow-up. Record actual handset observation and provider delivery separately.
6. Use narrow read grants and SMS-triggered Gmail/Calendar reads. Propose a distinct
   owner-only email reply and a no-attendee test event; require exact SMS approval
   and verify each provider result. Prior connector evidence remains valid, but
   cannot stand in for this SMS-triggered path.
7. Verify a scheduled notification without fresh chat, quiet/urgent/temporary
   contact behavior, and controlled duplicate/restart recovery. Never intentionally
   repeat a provider write after an uncertain result.
8. Preserve private evidence and sanitized results, stop temporary ingress after
   the run, and distinguish trial acceptance from permanent availability. Retain
   zero voice allowance until a separate calling test is authorized and configured.
