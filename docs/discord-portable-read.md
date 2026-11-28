# Discord server-bot exact read adapter (integrated fixture evidence)

## Scope and source verification

This is a narrow independently admitted bot capability, not Discord user chat,
a self-bot, messaging channel, member search, general server access or bot
management. The intended feature is an owner-requested lookup of one exact
already-admitted course/club announcement-style text channel and, only when
the app and owner are entitled to it, a small recent text page. Not globally
public: "public-to-members" means the ordinary guild role can view it and
our conservative overwrite test finds no member or role visibility denial.
No DMs, private channels, NSFW, threads, announcement-channel type, voice,
forums, or other channel types. No gateway, background collection, scraping,
search, pagination, full history, author directory, identity inference,
model-context use, training, attachment downloads, link traversal, posts,
reactions, joins, moderation or administration.

Current official docs checked 2026-11-28:

- [Discord channel resource](https://docs.discord.com/developers/resources/channel)
  and [official source with exact route paths](https://github.com/discord/discord-api-docs/blob/main/developers/resources/channel.mdx):
  channel metadata plus provider-computed member and role permission endpoints,
  the latter requiring VIEW_CHANNEL. The @everyone role ID equals guild ID.
- [Discord guild resource](https://docs.discord.com/developers/resources/guild.md#get-guild-member):
  exact single-member read (not member enumeration, which requires privileged
  GUILD_MEMBERS intent) and guild computed member permissions.
- [Application resource](https://docs.discord.com/developers/resources/application)
  and [official route source](https://github.com/discord/discord-api-docs/blob/main/developers/resources/application.mdx):
  GET /applications/@me is tied to the requesting bot, with public application
  intent flags. Flags GATEWAY_MESSAGE_CONTENT (1<<18) and
  GATEWAY_MESSAGE_CONTENT_LIMITED (1<<19) represent approval/configuration;
  [June 2026 policy notice](https://support-dev.discord.com/hc/en-us/articles/40281523410967-Changes-to-Privileged-Intent-Access-for-Discord-Apps)
  describes updated review threshold and annual renewal. Do not infer actual
  entitlement from guild count, assumed small-app status or an empty page.
- [Message resource](https://docs.discord.com/developers/resources/message#get-channel-messages):
  one most-recent page is newest-first, VIEW_CHANNEL and READ_MESSAGE_HISTORY
  required; absent history permission can yield empty results. Discord can
  suppress content-bearing fields without MESSAGE_CONTENT entitlement.
  We require the flag and explicit local content admission before the GET,
  bracket with the same fresh proof after; empty returned text remains
  "empty or unavailable", never proof of complete text. No claim that an
  app flag is a permanent entitlement or evidence of live access.
- [Permissions](https://docs.discord.com/developers/topics/permissions),
  [rate limiting](https://docs.discord.com/developers/topics/rate-limits),
  [Developer Policy](https://support-dev.discord.com/hc/en-us/articles/8563934450327-Discord-Developer-Policy)
  and [Developer Terms](https://support-dev.discord.com/hc/en-us/articles/8562894815383-Discord-Developer-Terms-of-Service):
  obey provider limits, don't mine/scrape, train on content, profile members or
  obtain user credentials. Actual app use must have the stated approved
  functionality, a current privacy policy, appropriate user/server
  expectations and applicable deletion/retention controls. Do not enable live
  retrieval for channels containing underage or otherwise restricted/sensitive
  data without proper applicable platform authority. A local owner grant is
  not a substitute for permission to receive other members' data off-platform.

## Closed operation contract

- Provider = discord, namespace = discord-read, app ID = discord, config
  intended independently protected discord profile (not the desktop
  user-install command integration).
- Operation discord.channel.get, arguments {channel_id: exact literal
  snowflake}; operation discord.messages.list, arguments {channel_id,
  max_results: integer 1..10, default 5}. Only one exact owner-reviewed
  literal; no alias, URL, ID inferred by model or combined request.
- Grant holds one exact guild ID, one bot user ID (subject), exact app ID,
  separately reviewed human Discord owner_user_id, at most 20 exact
  admitted channel IDs and finite local admission expiry. Scopes are explicit
  local capability labels, **not** Discord OAuth scopes:
  VIEW_CHANNEL alone for metadata; VIEW_CHANNEL, READ_MESSAGE_HISTORY,
  MESSAGE_CONTENT together for bounded text. Token is opaque dedicated
  server-bot credential only. The connector sends Bot authorization and
  validates that /users/@me is the exact bot, not a human. No token or
  secret supplied through chat, runtime model, user token, bearer OAuth
  identity scope or cookie. Finite grant expiry is local policy, not a claim
  the underlying Discord bot token expires automatically or is remotely revoked.

Both operations bracket their outcome with the following exact fixed GETs
against https://discord.com/api/v10 using the owner-approved grant:

1. /users/@me, exact bot ID and bot=true.
2. /applications/@me, exact app ID, optional returned bot identity matches,
   and actual bounded integer flags. For message read one content flag
   must be present at both observations.
3. /guilds/{guild}/members/{owner_user_id}, exact human member, non-pending,
   no member-store import. Only this one identity (not list/search).
4. /guilds/{guild}/permissions/member/{bot}, refuse all unknown/elevated
   flags, including admin, moderation, management and high-level insights.
   Ordinary inherited guild member capabilities may exist; the app never
   sends/joins/writes and the selected channel must be exact read-only.
5. /channels/{channel}/permissions/role/{guild}?implicit=false, @everyone
   VIEW_CHANNEL (and READ_MESSAGE_HISTORY for text).
6. /channels/{channel}/permissions/member/{bot}?implicit=false, bot
   must have VIEW_CHANNEL and, where requested, READ_MESSAGE_HISTORY;
   no channel permission bit except these two. This deliberately rejects
   ordinary inherited send/voice/etc permissions even if other provider
   masking might prevent their use. Set up an explicitly read-only bot in
   the admitted channel; never broaden privileges to make this pass.
7. /channels/{channel}, exact ID, guild, type=0, NSFW false, normal parent,
   permission overwrites present and bounded with no view deny (or history
   deny for text read). No private recipient/thread fields. Project only
   exact channel label/topic/parent/type/visibility.

The metadata operation uses fourteen GETs (two exact observations). Text
adds one GET /channels/{channel}/messages?limit={reviewed count} between
them (15 total), never before permissions/content flags and never page
again. The second authorization/permission/metadata/overwrite observation
must exactly match the first. Local grant, epoch, revision, expiry and
permission are checked before and after each HTTP call and on return;
late revoke discards the entire result. This is two observations, not a
claim of atomic provider snapshot or hidden visibility between reads.

Each GET has fixed scheme/origin/path, 60s overall deadline, 512KiB response
cap, strict duplicate-free JSON, no redirects, compression, proxy, cookie,
writes or retries. Observed Retry-After/reset-after sets a shared per-bot
process-local cooldown (decimal supported); unknown cooldown refuses further
requests in that process, never guesses a safe retry. A process restart does
not retain cooldown; durable quota scheduling is a separate live-use gate.

## Inert local result and setup gates

Evidence contains exact current owner/account, bot, app, guild, channel,
admission and revision, strict permission observations, per-call source
SHA-256 and retrieval time. Metadata contains name/topic as literal text.
Page verifies each returned exact channel/guild when present, unique strictly
descending message IDs and nonincreasing exact timestamp order, response row
count within reviewed limit. Only ordinary human messages/replies are
projected; system/bot/webhook/forwarded events omitted. No author identity
or contact data survives. Return bounded text (first 1000 of at most 4000 raw
characters), exact message ID/channel/time, character count, truncation and
empty-or-unavailable label. Attachment, embed, author, mention, reference
and other nested fields can occur in Discord JSON; not persisted, interpreted,
downloaded or linked. No full-history/content-completeness claim even for
short or empty pages. Coverage states exact returned/projected/skipped,
empty and truncated counts. Routine deterministic replies only report counts,
limitations and Activity; no raw channel labels/topics/body/IDs, no inferred
recipient identity or permission.

**Live setup remains gated.** The isolated [owner-local read admission component](discord-owner-read-setup.md) implements the historical signed user-install proof plus exact guild-context/admin challenge, app signing-key and current metadata rechecks, protected CAS and independent content-policy gate. It verifies actual fixture signatures and loopback metadata without reading messages. A real trusted HTTPS signed relay, dedicated app/bot installation and actual platform/privacy approval are not configured or authorized; no live CLI or copied receipt bypass. Historical user installation alone remains insufficient for guild authority. No live credentials, consent, provider request, spend or ingress was used.

Integration hooks: DiscordReadConnector(account_id, subject, guild_id,
application_id, owner_user_id, revision, account_epoch, load_grant, *,
session=None, clock, monotonic, rate_gate), DiscordConnectionStore,
DiscordGrant.channel_ids and scope labels, CAPABILITIES, canonical_arguments,
discord_plan.exact_arguments/mask_literals/matches_admitted/receipt_matches,
details_reply/CLARIFY/NOT_ADMITTED, render_discord_receipt. Store privacy and
Activity integration must verify labels/body remain inert local authenticated
display only with bounded retention/deletion, never model context or training.
The shared registry/engine/UI are not changed by this slice; no claim that
the capability is already callable from Studio.

## Evidence

16 focused passing methods (13 provider/plan, 3 protected grant). Actual
disposable HTTP fixtures routed only to loopback exercise exact fixed requests;
metadata without content entitlement, one bounded actual message page, no
raw author/embeds/attachment/mentions leak, empty text and truncation honesty,
wrong app/bot/human/guild, missing permission/privileged flag, private/DM/
NSFW/thread refusal, before/after revoke/race, invalid rows/order/limit,
exact literal plan, forged receipt, rate limit and blocked retry, encryption,
expiry and namespace-isolated peer grant. No actual Discord requests, owner
credentials or external effect. Focused Ruff and mypy pass.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_discord_provider test_pilot_discord_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/discord_provider.py prototype/imperium/pilot/discord_connection.py prototype/imperium/pilot/discord_plan.py prototype/tests/test_pilot_discord_provider.py prototype/tests/test_pilot_discord_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/discord_provider.py prototype/imperium/pilot/discord_connection.py prototype/imperium/pilot/discord_plan.py

## Actual integrated Studio browser evidence (2026-11-28)

The shared runtime, independent protected grant, exact review and Activity
renderer now passed one actual authenticated local Chromium fixture. Its
setup dependency guide has no fake command or live receiver; the exact
masked saved channel chooser prepared editable text only. The owner edited
limit 5 to 3 and explicitly sent, reviewed and approved. No provider calls
before approval; then exactly 15 fixed shape-checked disposable GETs for
the entitlement/bracketed page. Counts-only routine receipt, bounded literal
channel/topic/message preview, no nested author/mention/attachment data or
raw model text. Company/offline isolation, exact local revoke and fresh
Outlook peer preservation passed. Five screenshots and
`.vance/studio-discord-browser-20261128/report.json`; strict owned Chrome
closure 20 descendants→0 active, graceful acknowledgment/root exit0.
`ops/test_voice_studio_discord.py` reproduces with the current local fixture
environment. No actual Discord traffic, server, consent, ingress or spend.
The signed host setup component is fixture-tested; the approved live raw
interaction relay, dedicated admin-installed bot and applicable data policy
remain actual activation gates. See [owner admission](discord-owner-read-setup.md).