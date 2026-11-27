# Private Telegram fallback — owner launcher

**Status:** local launch and protected-secret boundary is implemented and fixture-verified. No real Telegram bot, token, pairing, conversation, carrier message, public ingress or money was used. This is a private Telegram-app fallback, **not** the dedicated carrier number, iMessage, RCS, or SMS. A bot's private chat is provider-routed; this path does not establish end-to-end-encrypted secret-chat support. A real conversation heard/read on the owner's device remains a separate acceptance gate.

## Owner-controlled prerequisites (not executed)

1. An already enabled/provisioned real VANCE owner account, existing owner config and database, and no active managed dispatch/Studio worker. The local worker lock enforces exclusion. Existing reviewed provider profiles must remain configured and independently protected; the launcher does not silently bypass disconnected/missing managers or grant authority from conversation. A matching warm Qwen host is needed only for `run`, never for `pair` or `revoke`.
2. The owner must separately create or dedicate a free Telegram bot via the official [BotFather](https://core.telegram.org/bots/tutorial). This implementation does not create a bot, remove a webhook, enable paid broadcasts, purchase Stars or load an unrelated existing bot. It refuses a bot whose existing webhook is nonempty. The Bot API documents an optional fee-bearing broadcast flag; the runtime explicitly uses `allow_paid_broadcast: false`. See [Bot API](https://core.telegram.org/bots/api) and [free and paid broadcast limits](https://core.telegram.org/bots/faq). Confirm the account's no-cost usage before a real provider trial. No positive spending is authorized.
3. The local Windows owner controls the dedicated BotFather token and independently protected Telegram encryption key. The matching names are exactly `VANCE_TELEGRAM_BOT_TOKEN` and `VANCE_TELEGRAM_ENCRYPTION_KEY`. They may already be present in the controlled process environment or in the existing DPAPI directory `Vance/secrets` under CurrentUser LocalApplicationData with lower-case reference filenames. They are never passed as command arguments, printed, or stored in the runtime configuration. The bot's public numeric ID is distinct from the token and is verified against the provider and token prefix; do not paste a token into chat.

## Explicit pairing

After obtaining the correct dedicated bot and approving the free, private pairing, run in a private interactive PowerShell terminal (substitute local placeholders):

```powershell
& .\ops\vance-telegram.ps1 -Command pair -Config <existing-owner-config> -Account <existing-owner-id> -BotId <public-numeric-bot-id> -Days 7
```

For a genuinely new protected Telegram installation, the optional `-InitializeEncryptionKey -SaveBotToken` activates the existing CurrentUser DPAPI save helper locally. Initialization checks eligible owner, existing worker exclusion and absence of any previous Telegram grant row before generating a new independent key; it refuses an existing key or grant, and never rotates. `-SaveBotToken` uses a local secure prompt, verifies the entered token's exact bot ID and refuses an existing token (a separate intentional provider credential rotation would be needed). A configured existing protected key/token is reused by default. No real secret was saved or initialized while verifying this launcher.

Pairing only verifies the bot, presents a short-lived private one-time link and checks the exact challenge from the chosen private Telegram account/chat. Open that link on the intended owner device, tap Start and review the local exact identity and `LINK` proof. VANCE sends no text during the pairing operation. The saved grant admission is finite (1–30 days, default 7); explicit `-Replace` is required by the pairing boundary for a prior revision. This proves a paired private chat, not a handset phone number, not a live conversation, and not permission to execute an arbitrary external action. Pairing never opens the Qwen host or loads other provider/OAuth/carrier keys.

## Run a bounded session using the existing warm model

Start the exact existing warm model host explicitly in its own terminal, or reuse the already-running matching warm model and its existing owner-approved recipe. Example for the established CPU default:

```powershell
& .vance/activity-env/Scripts/python.exe ops/run_studio_warm_model.py --minutes 120 --device cpu --threads 6 --context-size 4096
```

Wait for its existing ready proof; no provider credentials belong in that process. In a separate private terminal, launch only the Telegram fallback:

```powershell
& .\ops\vance-telegram.ps1 -Command run -Config <existing-owner-config> -Account <existing-owner-id> -Minutes 15 -Device cpu -Threads 6 -ContextSize 4096
```

The wrapper selects exactly the existing configured reviewed provider encryption references, using unchanged legacy Google DPAPI key format (or explicit process key), existing Canvas/Workspace/GitHub process-only keys, and the shared provider-secret reader for Notion and Microsoft To Do. No OAuth client secret, raw provider token, carrier credentials, proxy environment or inherited arbitrary model key is forwarded. If an expected peer key/config is absent, the runtime refuses; no silent chat-only bypass of existing imported-source mirrors. An alternate existing protected root outside checkout/state can be selected explicitly with `-SecretDirectory` when it matches the saved setup root. The warm runner does not accept a remote endpoint, arbitrary model recipe or a second native Qwen process. It projects the exact pinned local model recipe and preserved owner state path into a temporary private config containing only existing reviewed provider references, then uses the already-running host's authenticated lease key and exact loopback port. The lease health and idle slot are checked before the child starts, with no provider credential in the model-only probe environment. The child invokes `imperium.pilot.telegram_setup run` and owns the account worker lock; the lease supervisor cannot bypass that lock. The config excludes carrier/RBM/public listener/controller configuration and any previous remote reasoning endpoint. The app can still execute narrowly authorized connected work through the same assistant executor subject to active approval policy and receipt verification.

Sessions are bounded to 1–30 minutes; the existing warm lease limit is also 30 minutes. The launcher requests one minute of join/cleanup grace within that ceiling, so a 30-minute request can stop early if the lease or host expires. No automatic retry or persistent worker. Ctrl+C stops the owned foreground runtime; an interrupted external action is not proved cancelled, and a provider timeout must use normal receipt/reconciliation policy. The supervisor monitors fresh lease proof, reaps its owned worker before releasing the lease, and demands confirmed reset after normal completion. If cleanup or reset cannot be verified, the runtime does not claim healthy completion; the independent warm host's expiry/erase fence remains authoritative. It never kills or starts the model host itself.

To stop the independent warm host when it is no longer needed, use its separate existing stop command:

```powershell
& .vance/activity-env/Scripts/python.exe ops/run_studio_warm_model.py --stop
```

## Explicit local removal

After stopping the Telegram run, revoke the local route in a private terminal:

```powershell
& .\ops\vance-telegram.ps1 -Command revoke -Config <existing-owner-config> -Account <existing-owner-id>
```

The owner confirms the exact local removal phrase. The wrapper loads only the independent Telegram encryption key: not the bot token, model or other provider keys. It does not revoke Telegram-side bot credentials, delete prior messages or reverse existing effects. It neither starts nor stops the warm model host. Telegram-side consent/token management remains separate with BotFather.

## Acceptance evidence

### Shared assistant and transport contract

Telegram is a secondary **app-to-app** fallback while the dedicated number is
blocked. It is not iMessage, business RCS, SMS, a voice call or a phone-number
allocation. A dedicated Telegram bot and owner-initiated private pairing are
required; existing VANCE phone/account provisioning is not changed. Official
[Bot API](https://core.telegram.org/bots/api), [Bots FAQ](https://core.telegram.org/bots/faq)
and [private deep-link features](https://core.telegram.org/bots/features#deep-linking)
document the long-poll/owner-initiation/free-limit basis. Paid broadcast is
explicitly disabled. No bot setup or account access was attempted here.

- One five-minute private `/start` challenge; verify bot identity, no
  existing webhook, exact private human sender/chat, unique candidate and
  exact final review before encrypted CAS publication. No offset is sent
  during pairing, no unrelated text persisted, no `sendMessage` or automatic
  activation. Old token, epoch, revision, expired or conflicting route
  cannot pair or send. Private terminal only for pair/revoke.
- The bounded foreground fallback polls exact `getUpdates` from the provider
  over the fixed TLS API, no public callback. A durable per-bot lease and
  exact owner route filter, source timestamp, message-scoped receipt and
  persisted offsets prevent replay after interruption. Old high offsets
  retire without acknowledging new random IDs after prolonged inactivity;
  existing receipts deduplicate any re-read. Only fresh literal private
  messages from the bound human are admitted. Forwarded, group, bot, paid,
  stale, unrelated and setup challenge data is not handed to the model.
- The same VANCE conversation, current permissions, exact review and Google
  executor are reused. The dedicated worker claims only tasks with the
  current Telegram binding; it does not run unrelated carrier work, old
  approved tasks or global schedules. No carrier fallback is configured.
  Telegram sends have a journaled issuing marker and exact accepted native
  message ID/body digest. Acceptance is **not** delivered/read/handset
  evidence. Definite rejection differs from an uncertain lost response; no
  ambiguous `sendMessage` is automatically repeated. Crash after persisted
  API acceptance restores only that exact submitted receipt, not another
  POST. Single-chat pacing defers unused attempts before provider dispatch.
- The Bot API has no general handset delivery receipt for this use. Replying
  to the exact bot review with the shown `APPROVE <id>` establishes a
  provider-observed **owner-referenced** review. It binds the accepted native
  message ID, exact body digest, timestamp/ordering, route and same owner
  input. This causal evidence is distinct from physical carrier delivery;
  it never backdates when VANCE actually observed it. Plain approval or an
  altered/wrong reply-to fails closed. No model or imported text grants
  authority. An approval acknowledgment may be superseded by the actual
  verified result under chat pacing rather than send stale work status.
- Local grant revoke or unrelated external disconnection never replays
  work. Existing external effects and user-owned conversation retention are
  distinct; the transport journal retains only minimal routing/receipt and
  body-digest evidence, not raw messages copied from Telegram. The existing
  Company/forget/control policies still govern conversational copies.

Actual disposable Telegram-shaped HTTP used real shared `Pilot` and Store:
context-dependent two-turn dialogue, exact API accepted/replied evidence,
cursor save loss and dedup recovery, bot/lease exclusivity, no carrier claim,
wrong review digest and plain approval denied, then exact replied approval
performs one verified Gmail **fixture** send (recipient, subject and body
checked independently in fixture Sent), duplicate approval does not repeat.
The bounded foreground runner fixture sends one exact ordinary model reply;
old unbound carrier task remains waiting. A paced second send defers before
the POST/refunds attempt, then a synthetic HTTP 500 stays uncertain with no
retry. A persisted acceptance survives issuing-lease loss without a resend.
The general worker cannot claim the private route's conversation, exact
review/action, or reply; the shared journal can recover its already-persisted
API acceptance without repeating the POST. Frozen wheel: 210 byte-identical
runtime files, 224 targeted tests passed (397.243s), with both focused
source route isolation and acceptance recovery rechecked after the freeze.
No owner data, real message/Google action, live token, actual provider call
or spending. The free app fallback still requires real owner pairing and
observed device conversation to become live verified.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_telegram_setup test_pilot_telegram_channel test_pilot_telegram_transport
```

### Protected warm launcher

```powershell
& .vance/activity-env/Scripts/python.exe ops/test_run_telegram_owner.py -q
& .vance/activity-env/Scripts/python.exe -m unittest -q ops.test_vance_telegram_launcher
```

8 warm runner tests passed (1.885s) with real disposable authenticated model HTTP `/health`, `/v1/models`, `/slots` and fixture worker/lease handles; no native model load. They verify exact pinned recipe, owner state path, no carrier/public/remote config, exact isolated child environment, no provider credential in configuration/command line, child-owned worker lock, rechecked projection, no spawn on invalid health or busy slot, missing protected values/host refusal, stale-lease interruption, worker creation failure, child reap before lease release, reset truthfulness, transient config cleanup, and read-only first-key preflight refusing active worker or existing grant.

Four actual copied Windows launcher tests passed (10.703s) against synthetic DPAPI protected files and stub Python children. Pair inherited only the exact bot credential and independent Telegram key; revoke did not read or inherit the bot token even when ambient; run forwarded only the exact existing reviewed provider key references and Telegram key/token and selected warm recipe. Incorrect token/ID, missing key, wrong command-mode parameters, attempts to initialize in a nondefault root, wrong peer key and state-path violations prevented launch. No plaintext fixture secret in copied child output or protected file. Ruff and PowerShell parser clean. Native warm-host slot erase itself is an existing separately verified contract; these are launcher fixtures, not fresh Qwen execution, actual provider traffic, handset evidence or an SMS/RCS substitute. Spend $0.
