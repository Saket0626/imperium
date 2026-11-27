# Slack bot installation and exact local admission

**Status:** host-only OAuth code exchange and admission contract implemented
and fixture-tested. No Slack app, account, token, browser sign-in, consent,
channel access, HTTPS callback listener, public ingress or spending occurred.

## Precise live dependency

The [current Slack OAuth installation guide](https://docs.slack.dev/authentication/installing-with-oauth/)
requires a registered HTTPS redirect for standard installation. The
[2026 PKCE guide](https://docs.slack.dev/authentication/using-pkce/) explicitly
does not permit bot scopes on desktop redirects; custom URI callbacks or
localhost callbacks with PKCE enabled are therefore unsuitable for this
adapter's workspace bot/member-only contract. The implementation does not
substitute a user token, request broad user scopes, register custom URI
handlers, weaken TLS, open a tunnel, or accept pasted callback codes.

A trusted owner-controlled HTTPS callback host, exact registered URL and
appropriately authorized workspace-scoped Slack app are prerequisites.
The host must already authenticate its exact local owner/session, maintain
the private in-memory consent transaction, receive the exact TLS request
without trusting arbitrary forwarded headers, and return a static,
no-store browser completion page without query/code/state or provider
response logging. It must never accept code/state from assistant input
or a pasted arbitrary URL. No listener or callback routing is started
by this slice. If an existing trusted HTTPS loopback registration is
actually accepted by Slack and has a valid local TLS deployment, that
requires separate host engineering/verification; it is not assumed here.

The official [provider rate-limit/Marketplace announcement](https://docs.slack.dev/changelog/2025/05/29/rate-limit-changes-for-non-marketplace-apps/)
requires distinct handling of internal development versus commercial
distribution. Review applicable provider terms, app entitlement and data
handling before any distribution; there is no claim that a commercial
provider app or third-party account currently is approved.

## Host-only OAuth contract

The dedicated Slack app must use the standard confidential-client bot
installation flow (not desktop PKCE), be limited to the intended workspace,
and request only channels:read plus channels:history if recent text reads
are approved. An owner/admin must explicitly install/authorize the app
and arrange bot membership in the exact public same-workspace channels
selected by the owner. This setup does **not** join conversations or
discover channel IDs.

Client ID, app ID, expected workspace ID, exact registered HTTPS redirect
(/vance/slack/oauth/callback) and confidential client secret are supplied
by the trusted local host. The confidential secret is protected outside
Git and is not a browser/assistant argument. Token acquisition happens
only via provider consent and code exchange; returned access/refresh
credentials are never rendered. The host uses the existing worker
exclusion/owner fence and a separate protected Slack grant key.

The host invokes setup_slack_grant in imperium.pilot.slack_setup with
these private, trusted callbacks:

- current_owner: exact authenticated eligible owner/context epoch still
  current; the host holds the normal owner worker exclusion lock.
- current_epoch: current independent Slack admission epoch, not a
  mutable global conversation context.
- confirm_initial: explicit review of exact app, team, channel IDs,
  scopes, registered redirect, local expiry duration and any intended
  replacement. Only explicit approval proceeds.
- receive_callback: private SlackConsentSession from which the host
  obtains the fixed provider authorization URL and then accepts the
  actual trusted HTTPS callback. No browser is opened before the
  initial review. No live receiver is supplied by this module.
- confirm_admission: explicit review of the verified bot user/bot/team
  UUID-like Slack IDs, exact member public-channel IDs, provider scopes,
  finite expiry and replacement.
- verify_mirror: verify the shared durable admission revision/epoch,
  including current owner route.

The consent session uses random state, 180-second expiry, exact registered
scheme/authority/path/method and duplicate-parameter rejection, and
thread-safe one-time consumption. It permits a provider denial outcome
but never persists error details or callback codes. The fixed
[oauth.v2.access endpoint](https://docs.slack.dev/reference/methods/oauth.v2.access/)
uses Basic authentication and form-encoded authorization code plus exact
redirect. No redirects or automatic exchange retries. Invalid scope,
user-token issuance, mismatched app/team, org installation, malformed
or expired rotating token fails before publication. The refresh token
is discarded: there is no automatic refresh.

After exchange, auth.test verifies the exact workspace/bot principal and
wire X-OAuth-Scopes. The adapter GETs only the explicitly selected
conversations.info IDs, verifying all public/member/same-workspace
sharing flags. It rechecks identity and scopes after the probes.
Final explicit admission expires after 180 seconds; identity and exact
metadata are verified again before the protected CAS publish. No
message text, history, thread or attachment is fetched during setup.
No local grant is published on cancellation, owner/revision/epoch change,
wrong membership, shared/private/enterprise transition, unknown response
or failed scope/identity verification. If consent already happened,
local cancellation does not itself revoke a remote app installation.

An admitted rotating token's expiration caps the finite local grant.
A saved setup result means verified identity, scope and public membership
metadata only, never a verified history read or live carrier delivery.
The ordinary assistant's exact review path is registered and is required
for every requested Slack read. See [Slack read adapter](slack-portable-read.md).

## Local runtime configuration after reviewed setup

The read-only service has its own registry, state directory `slack`, and
admission namespace `slack-read`. A legitimate setup host must publish to
the same protected manager with the independent admission and current
owner mirror. Illustrative local config section, **not** authorization:

```json
{
  "slack": {
    "enabled": true,
    "operations": ["slack.channel.get", "slack.messages.recent"],
    "encryption_key_env": "VANCE_SLACK_ENCRYPTION_KEY"
  }
}
```

The optional recent operation is usable only if the exact grant includes
channels:history. The normal owner Studio wrapper resolves only the
selected existing key through the protected DPAPI/environment reader;
its generic supervisor forwards only that key to the voice child. It
never forwards client credentials or access tokens, initializes a new
key, or opens the grant in offline mode. A missing, invalid or shared key
fails closed. Live consent still requires the trusted setup host above;
manual credential pasting and an ordinary untrusted callback URL are not
substitutes. Removing a grant in Studio removes local authorization and
working copies after exact review; it does not remotely uninstall the app.

## Isolated fixture verification

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_slack_setup -v

Ten tests run the private callback state machine, real disposable HTTP
mapping of the official Basic/form POST and exact bot auth/info probes,
concurrent duplicate callback acceptance, expiry, bad redirect, denial,
scope/app/team/user token mismatch, rotating expiry, rate-limit/redirect/
invalid body failure, two reviews, old owner and late identity/membership
changes, encrypted local publication and explicit replacement. No real
HTTPS host, provider sign-in or traffic is implied by these fixtures.


Combined isolated Slack read/connection/plan and setup suite: 26 tests.
Observed runtime Retry-After cooldown is process-local (see the read
adapter record), not a durable multi-worker throttle or a claim of
commercial deployment readiness. The isolated setup exchange itself
never automatically retries.
