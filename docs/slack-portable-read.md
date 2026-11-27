# Slack exact public-channel read adapter

Status: fixture-verified independent read provider registered in the shared
owner pilot, exact SMS/Studio review, saved activity and connection directory.
No Slack account, app, token, workspace, channel, consent, provider access or
live traffic was used. See the separate [host OAuth contract](slack-owner-setup.md)
for the remaining trusted HTTPS setup-host dependency.

## Official current contract

The [Slack token guide](https://docs.slack.dev/authentication/tokens/)
describes workspace-installed bot tokens and their granular permissions.
The [OAuth guide](https://docs.slack.dev/authentication/installing-with-oauth/)
documents the X-OAuth-Scopes header returning the calling token's
authorized scopes on Web API responses. Slack permission grants can be
additive; an existing token cannot be assumed narrowed just because an
installation requested fewer scopes.

The adapter accepts only a host-admitted Slack bot token (ordinary or
rotating bot access token), an exact finite local expiry and these
provider scopes:

- [channels:read](https://docs.slack.dev/reference/scopes/channels.read/)
  for one public channel's metadata, required for every grant.
- [channels:history](https://docs.slack.dev/reference/scopes/channels.history/)
  optional, additionally required to read one recent page in an admitted
  member channel.

Other provider scopes, user/app/refresh tokens and unverified scope
headers are not accepted. The [rotation guide](https://docs.slack.dev/authentication/using-token-rotation/)
describes the shorter-lived rotating access token; its actual expiry
must bound the local admission. No token refresh or acquisition is
implemented.

[auth.test](https://docs.slack.dev/reference/methods/auth.test/)
is an identity-only POST, not a message or workspace mutation. It
supplies team, user and bot IDs. [conversations.info](https://docs.slack.dev/reference/methods/conversations.info/)
and [conversations.history](https://docs.slack.dev/reference/methods/conversations.history/)
are fixed GET endpoints. The [conversation object](https://docs.slack.dev/reference/objects/conversation-object/)
describes channel type, workspace, membership and sharing flags; a
C-prefixed ID alone cannot prove public visibility.

The [history method's pagination contract](https://docs.slack.dev/reference/methods/conversations.history/#pagination)
and [general pagination guide](https://docs.slack.dev/apis/web-api/pagination/)
do not justify inferring full coverage from a short result set. The
adapter never follows a cursor, reads another time page, or fetches
thread replies.

[Slack's provider rate-limit announcement](https://docs.slack.dev/changelog/2025/05/29/rate-limit-changes-for-non-marketplace-apps/)
and [subsequent clarification](https://docs.slack.dev/changelog/2025/06/03/rate-limits-clarity/)
distinguish internal customer-built apps from commercially distributed
non-Marketplace apps: the latter's affected installs have one history
request per minute, with a 15-object cap. Internal and Marketplace tiers
differ. The VANCE adapter conservatively caps a single explicit
history request at 15 events; no cursor traversal or automatic retry.
HTTP 429 or Slack's ratelimited error fails with no receipt/replay. The
runtime records observed Retry-After in a bounded process-local cooldown
keyed by workspace/bot/method; an explicit retry before that deadline
is blocked without another provider request. Missing or malformed
headers use a conservative 60-second fallback. Other methods remain
available unless separately limited. The cooldown is shared across
connector instances in the current process, but is **not durable**:
process restart or a separate worker loses it. It is not a proactive
commercial quota scheduler or a guarantee about overlapping requests
already in flight. Restart is not a permitted way to avoid a provider
limit; durable multi-worker pacing and applicable rate/terms review
remain production prerequisites. Commercial distribution
requires provider Marketplace/terms review, actual entitlement and
appropriate data handling; do not route commercial customers through
templated custom apps to sidestep these requirements.

## Independent grant

Namespace slack-read. Host-only protected CAS grant accepts closed
credentials for a selected workspace and explicitly approved bot
membership/channel allowlist:

- subject: stable Slack bot workspace user ID (U/W).
- team_id: exact workspace ID (T).
- bot_id: exact bot identity (B).
- scopes: exactly channels:read or channels:read plus channels:history.
- channel_ids: one to 20 exact uppercase C-prefixed IDs.
- access_token: protected bot access bearer (never displayed).
- expires_at: finite future local admission expiry, bounded by any
  provider-issued expiration.

The token must originate from legitimate owner-approved host setup.
This adapter does not discover/guess channels or obtain/rotate/revoke
tokens. Team or Enterprise-wide identity substitution is not allowed.
An Enterprise installation, private/group/DM/MPIM, externally shared,
org-shared, pending-shared, frozen or non-member channel is refused.
The adapter validates the documented public/member/same-workspace flags
on every metadata response. Missing required flags, scope headers or
IDs fail closed; real provider response compatibility remains a live
acceptance gate.

Operations:

- slack.channel.get: one exact channel_id, metadata only.
- slack.messages.recent: one exact channel_id, max_results 1–15
  (default 10), one recent provider page only. Archived channels are
  rejected for the message operation.

Example authenticated owner literal: Read last 5 Slack messages in
channel ID C123ABC456. No channel name guessing, URLs, all-history
requests, explicit older/date-range retrieval or arbitrary paths.

Every request rechecks the saved grant snapshot and action authority,
has bounded fixed-origin TLS transport, and refuses redirects, ambient
credentials/proxies, malformed or oversized responses. The metadata
operation brackets the exact channel with identity proofs. The recent
read brackets one history call with exact channel metadata and identity
proofs, including membership/type/sharing checks before and after.
A changed channel or grant, stale identity or malformed later response
discards the entire result.

No provider work writes, joins, member listing, search, files,
attachments, link activation, thread reads or history traversal.
Supported plain top-level user/bot text is limited to 2,000 characters
per projected message. Other events and thread children are explicitly
omitted; attachments, reactions and rich metadata are not projected.
Message timestamps are validated and unique, and projected messages
are sorted newest first within the returned page. Explicit cross-channel
or cross-team metadata is rejected. Cursor value is never persisted or
used; only a boolean that the provider provided one is retained.
Coverage reports returned events, projected/skipped events, shortened
text, has_more/cursor presence and provider retention limit. The receipt
always identifies one bounded page, never a complete history or atomic
snapshot. A statement of no more visible messages is not proof of all
historical messages, deleted messages or provider retention.

Evidence stores exact grant/account/team/bot/channel IDs, revision and
admission epoch, selected metadata, coverage, bounded text and response
hash/timing/correlation when available. Content is untrusted, inert
structured Activity only; routine replies are deterministic counts and
coverage, never names, sender IDs or raw text. No use in model
instructions, long-term memory or automatic training. Local disconnect
must purge the provider's working copies through the shared admission
lifecycle; remote Slack consent remains separate.

## Current source evidence

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_slack_provider test_pilot_slack_connection -v

16 isolated read/connection/plan tests passed: disposable HTTP exact
path/method/argument validation, 3-call
metadata and 5-call recent page, exact team/bot/channel identity, provider
scope header equality, private/shared/nonmember/enterprise denial,
bounded inert message projection, partial/retention coverage, malformed
and duplicate records, scope/revocation races, 429/Retry-After no retry
and observed cooldown across new connector instances, encrypted grant, pending recovery/peer isolation and exact owner literal
selection (including explicit spoken integer counts). Together with
10 isolated [OAuth/setup tests](slack-owner-setup.md), **26 tests passed**.
No live Slack calls, actual tokens or spend.

## Shared owner read workflow evidence

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_slack_workflow test_pilot_connection_directory test_vance_owner_studio_provider_keys -v
    .\.venv\Scripts\python.exe ops/test_voice_studio_slack.py --output <new-private-evidence-directory>

Seven signed/local owner workflow tests passed, along with four directory
projection and five Windows protected-key launcher tests (16). Together
with the 26 isolated adapter/setup tests above, these are distinct layers;
all use synthetic credentials and disposable state. Signed tests verify no
provider request before explicit review, metadata-only 2 auth POST plus 1
GET, recent 2 auth POST plus 3 GET (exactly one history page), no model or
provider for unadmitted/ambiguous targets, duplicate approval no effect,
late revoke discard, independent peers, offline exclusion, protected key
separation, and actionless source claim withholding.

Actual Chromium fixture `studio-slack-fixture-20261127-114120` (private
local evidence) verified six independent saved read grants, exact review
of channel ID and five requested recent messages, one bounded page and
partial coverage, inert source text in Activity and no model history,
credential-free offline isolation, cancel/confirm local grant removal,
peer grants unchanged and fresh reviewed Canvas read after Slack removal.
The exact captured five calls were POST identity, GET channel, GET history
with limit=5, GET channel, POST identity. This is a simulated provider
transport, not live Slack, actual user delivery or a production load test.

Directory card is an implemented exact read surface; a configured-but-
missing authorization is not a live-connected result. No login button or
setup shell command is offered until the trusted HTTPS setup host exists.
The normal Windows launcher forwards only the separately selected Slack
grant encryption key; offline forwards none. Remote consent, actual
real-provider fields/header compatibility, data handling and rate limits
must be verified before live acceptance. $0.
