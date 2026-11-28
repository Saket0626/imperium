# Discord owner-local read admission (host component; live relay missing)

## What is implemented, and what is still missing

The protected Discord read adapter has an explicit owner-local setup component.
It cannot start a provider login, install a bot, register commands, start a
Gateway or public receiver, accept a pasted user token, or accept a copied
publisher receipt as authorization. No runnable live setup CLI is provided
because the trusted signed interaction transport is not configured or approved.
No app, real installation, credential, owner identity, channel, message,
entitlement, public ingress or paid service was used to build/test this slice.
This is fixture evidence of a safe local publication contract, not live setup.

A future approved Discord publisher/receiver must deliver the original raw
interaction bytes and the original signature timestamp/signature, through an
authenticated local handoff for the exact outstanding challenge. Discord
documents HTTP interactions for a registered public HTTPS endpoint, or
Gateway delivery. The latter does not automatically provide the same HTTP
signature proof; a separately evaluated trusted binding would be needed.
Do not paste or reconstruct JSON, accept a boolean "verified" receipt,
start an unauthorized tunnel, accept a local assertion of guild authority,
or substitute the historic user-install receipt for the raw proof.
The bounded setup component does not expose any ingress endpoint.

Official references checked 2026-11-28:

- [Interaction object and authorizing integration owners](https://docs.discord.com/developers/interactions/receiving-and-responding#interaction-object):
  the guild owner key is "0" and identifies the exact server in guild context;
  the user owner key "1" identifies the authorizing user. Both keys can
  appear if the app and command support both installations in that context.
  Invoking member includes permissions.
- [Application installation contexts](https://docs.discord.com/developers/resources/application#installation-context):
  guild installations must be authorized by a member with MANAGE_GUILD;
  user installation does not grant guild access.
- [Guild member permissions exact route](https://docs.discord.com/developers/resources/guild.md#get-guild-member-permissions)
  and [Application identity](https://docs.discord.com/developers/resources/application#get-current-application):
  exact current member permission GET and app public verification key.
- [Developer Policy](https://support-dev.discord.com/hc/en-us/articles/8563934450327-Discord-Developer-Policy)
  and [Developer Terms](https://support-dev.discord.com/hc/en-us/articles/8562894815383-Discord-Developer-Terms-of-Service):
  actual app-approved purpose, policy/data retention/deletion and member
  expectations must be separately reviewed; no collection/training, user
  credential harvesting, profiling or arbitrary channel disclosure.

## Required independent configuration and secrets

Use a dedicated server-installed bot application, explicitly authorized by
a guild administrator, with narrowly configured read permissions and an
independent user-installable setup command. A user-installed command alone
is insufficient. The same application must support guild and user installs
and the chosen setup command must support both contexts in the exact
selected guild text channel. The guild administrator who is also this
local owner runs the fresh challenge themselves. The setup does not
perform either installation, command registration or permission changes.

The existing private owner configuration profile would contain **public
identifiers and protected references only**:

- discord.enabled=true; operations exactly discord.channel.get and/or
  discord.messages.list
- application_id, bot_user_id, guild_id, owner_user_id, command_id,
  setup_channel_id: exact Discord snowflake IDs
- public_key: exact 64 lowercase hexadecimal Ed25519 verification key
  for the dedicated app (also compared against fresh provider app metadata)
- bot_token_env: e.g. VANCE_DISCORD_BOT_TOKEN
- encryption_key_env: e.g. VANCE_DISCORD_ENCRYPTION_KEY

The two protected values are distinct from each other and other provider
references. The bot token is an actual **server bot credential**, never a
Discord human/user token, password or self-bot. Do not provide it in CLI
arguments, config, chat, logs, output or Git. Use existing
ops/vance-provider-secrets.ps1 private CurrentUser DPAPI mechanism for the
two separate secret references outside checkout/state. The new isolated
ops/vance-discord-read-setup-secrets.ps1 defines
Set-VanceDiscordReadSetupEnvironment on an **unstarted** ProcessStartInfo:
it uses the existing DPAPI reader to load these two exact protected
references, clears inherited provider secrets and forwards only ordinary
OS variables plus the two exact protected values in the future private
setup child's environment. It does not itself launch anything, create a
key, acquire a token, set up a relay or change the actual owner config.
Fixture tests copy the helper and use real synthetic CurrentUser DPAPI
blobs in a disposable directory, not the actual user's provider store.
The caller must dispose of the child and clear its environment references
at exit. No peer provider secret is loaded.

The actual local owner must be enabled/provisioned, authenticated by the
approved owner host, not a local crew route. open_owner_discord_admission
claims the existing owner worker exclusion lock, confirms the existing
route, reads the independently protected encryption key and uses the
separate Discord grant manager. The setup attempt reads the injected
bot-token reference only after the fresh signed challenge is accepted.
The token itself remains in process RAM and is only saved in the encrypted
grant upon final verified CAS. Local grant expiry (default one day, explicit
five minutes to seven days) is not a provider token expiry claim. Local
revocation clears the encrypted active grant and working copies; it is not
a remote bot revoke or automatic deletion of the separate DPAPI seed.
Any reuse requires a fresh signed owner review. No refresh or automatic
sign-in.

## Exact one-use proof and review

1. Private host chooses 1..3 exact channel IDs (no discovery or alias)
   including the exact setup-channel ID. Metadata-only is default. For
   message access, explicitly request it and supply a separate independent
   content-policy verifier for the exact immutable account, app, bot,
   guild, human, selected channel IDs, requested capability labels and
   finite local expiry. This dependency must verify actual approved
   provider purpose/intent, data handling and third-party member consent
   context; no default implementation or live bypass exists. Absence or
   withdrawal refuses the content mode. Test callback is synthetic only.
2. begin() issues one fresh random in-memory setup code for five minutes,
   exact expected app/command/guild/channel/owner. The owner invokes the
   corresponding slash command from the selected guild channel. There is
   no arbitrary URL, credential transfer or user-selected command lookup.
3. accept_signed_interaction receives only exact raw bytes plus timestamp
   and Ed25519 signature. Reuse historical
   prototype/imperium/discord_install.py verified_user_installation with real
   cryptographic Ed25519 verification against pinned app public key; enforce
   fresh signature and challenge window, exact user-install owner/actor,
   application, command and code. Require exact guild context, guild and
   setup channel IDs, the exact authorizing owner map {"0":guild,"1":owner},
   slash-command type, current signed member MANAGE_GUILD or ADMINISTRATOR,
   non-bot/non-pending actor. User-install signature alone is explicitly
   refused. Code is consumed once (at most eight invalid attempts); no
   receipt can be replayed. Raw interaction bodies/continuation tokens
   never enter persistent state or the model; retain only temporary proof
   digest for review.
4. prepare() performs eight bounded fixed GETs per exact selected channel.
   Reuse the read connector's current bot, app, human member, guild and
   channel permission and metadata checks. The setup-only extra operation
   is GET /guilds/{guild}/permissions/member/{owner_user_id}; require
   current guild admin permission, independently of the signed payload.
   The exact app's returned verify_key must match the pinned signing key,
   otherwise even a valid signature under a substituted key cannot admit
   the credential. Message mode must also show actual app content flag and
   exact public-to-members history permission; no message request at all.
   The ordinary runtime connector's execute path cannot invoke this extra
   setup-only operation. No bot or admin role is modified.
5. Display in a private owner terminal the exact app, guild, bot, human,
   channel IDs/names/topics/parent/type and fresh observed permissions, scope,
   local expiry, replacement revision and digest. Treat labels/topics as
   escaped literal untrusted data; no rendering or instruction execution.
   Final exact digest confirmation is a separate local review. No grant
   publication on signature, metadata response, model suggestion or
   unconfirmed review alone.
6. confirm() consumes review before further reads, repeats the same exact
   metadata/current admin and policy/credential checks; material channel,
   overwrite or permission change, revoked owner/grant revision, token
   rotation, missing policy, expired deadline, wrong digest or network error
   fail closed. Protected CAS uses the current independent provider admission
   epoch and revision. Verify resulting protected grant and shared journal
   mirror against exact principal/channel/scope/expiry. Existing current
   grant replacement requires explicit opt-in and same app/guild/bot/human
   identity. Other peer grants are preserved. No automatic retry.

The final success receipt is sanitized: connected, revision,
admitted_channels, content_admitted, provider_message_read_verified=false.
It means a verified local grant, not actual body access, physical delivery,
complete mailbox/history or provider entitlement beyond current observations.
The signed evidence demonstrates current owner/admin authorization and app
guild-install context, not which person historically installed the bot.

## Reproduction and evidence

11 setup fixture methods use actual Ed25519 signatures over exact raw bytes
and actual disposable loopback HTTP for fixed bot metadata. Cover wrong
signature/actor/app/guild/channel/context/code/installation/admin, expiry,
replay, app public-key substitution, metadata and admin changes, content
policy absence/withdrawal/flag checks, local credential rotation, revoked
grant, exact digest/cancel/replacement and existing owner lock. Disposable
real Store/SQLite mirror and protected manager CAS; when the shared registry
is not yet integrated, fixture-local namespace spec binds these tests with
no production registration. Peer To Do grant survives. No setup message
request in any passing or refused fixture. Two copied Windows DPAPI
helper tests verify actual selected-only protected injection to stub child,
missing/unsafe/colliding/invalid protection refuses before launch. Existing
Discord provider regression also verifies ordinary runtime cannot call the
setup owner-admin route and serialized/host-added task_epoch receipts remain
strict. See [Discord read contract](discord-portable-read.md).

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_discord_setup test_pilot_discord_provider test_pilot_discord_connection test_vance_discord_setup_secrets -q

Final combined run: 29/29 passed in 16.872 seconds (11 setup, 13 provider/plan,
3 protected grant and 2 copied Windows DPAPI tests). Focused Ruff and four-module
mypy passed. No owned fixture processes remain.
