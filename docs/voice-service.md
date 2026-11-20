# Shared account voice pilot

The optional voice service uses the same account, SMS/voice conversation history,
saved memories, reasoner, capability schemas, model allowance, and durable action
queue as SMS. The service accepts signed Twilio calls and authenticated inbound
Bandwidth calls between the account's configured owner and service numbers.
A valid caller number is insufficient.
every call must consume a fresh owner-issued PIN before accessing conversation
context.

This is a turn-taking pilot using TwiML or Bandwidth BXML. The automated evidence uses synthetic carrier
and model responses; no real phone conversation, speech quality, billing amount,
or live delivery is verified by those tests.

See the [Bandwidth owner call path](bandwidth-provider.md#owner-call-bxml-path)
for its configuration, callback contract, and loopback evidence. The Twilio
examples below apply to the Twilio transport.

The authenticated “text me instead” control ends the phone's listening turn
when the text handoff can continue. See [phone transition](voice-text-handoff.md#phone-transition)
for replay handling and the signed voice-to-SMS fixture.

## Configuration and local controls

Keep the account numbers, credentials, state directory, and provider configuration
in the existing ignored local config. Voice adds an explicit account opt-in:

```json
{
  "voice": {
    "accounts": {
      "owner": {
        "enabled": true,
        "calls_per_24h": 0,
        "max_call_seconds": 300,
        "turn_timeout_seconds": 60
      }
    }
  }
}
```

The factory reuses `twilio.<account>` and the configured HTTPS origin. It checks
the Twilio account SID against the stored account and uses bounded SDK transports
with automatic retries disabled. Construction starts no calls. Outbound calling
defaults to zero and needs an explicitly approved positive call allowance before
use. This count is a conservative rolling 24-hour reservation limit, not a dollar
spending cap; provider charges must be reviewed separately. A failed/abandoned
reservation still counts toward the limit.

The account must already be enabled, linked, and provisioned. Voice permissions
are independent, expiring owner grants:

| Grant | Effect |
| --- | --- |
| `voice.inbound` | Accept the configured owner's incoming calls, still requiring a fresh PIN. |
| `voice.outbound` | Dial the configured owner after current contact-policy and call-limit checks, still requiring a fresh PIN. |
| `voice.audit` | Fetch status/billing for a recorded outgoing CallSid after the conversation ends. It cannot place a call or read conversation memory. |

Optional grant constraints are exact/allow-list `to` (the owner) and `from` (the
service number). The adapter has no alternate destination argument. Voice grants
are local management capabilities, not model tools.

The CLI exposes these owner-only operations:

```text
vance --config pilot.local.json grant owner voice.inbound --hours 24
vance --config pilot.local.json voice-pin owner --lifetime 300
vance --config pilot.local.json voice-pin owner --call-sid CA... --lifetime 300
vance --config pilot.local.json voice-dial owner --operation-id <32-lowercase-hex-digits>
vance --config pilot.local.json voice-reconcile owner --operation-id <same-operation-id>
```

`voice-dial` also needs `voice.outbound`, an approved positive limit, and allowed
contact hours. `voice-reconcile` needs `voice.audit`. The operation ID must be
retained and reused when checking an attempt; an uncertain call is never blindly
redialed. These examples do not authorize spending or invoke a provider call.

PIN issuance prints the new six-digit code once to the local owner. It is not
automatically texted or exposed through HTTP. Lifetime is 30–600 seconds. A PIN
can be issued for an existing call or left pending; the first valid fixed-owner
call atomically consumes and binds a pending PIN. Stored state contains a salted
PBKDF2 digest, epoch, expiry, and attempt count, not the plaintext code. Five
failed attempts across calls exhaust the challenge; the adapter permits only one
authentication attempt within a call. A new PIN replaces the previous challenge.
Account revocation invalidates old call sessions and PINs even if a grant is
later restored.

Forgetting saved memory also expires existing voice sessions and clears bridge
reply caches. A reply being generated or waiting to be spoken cannot continue
using the forgotten context. Private adapter journals and backups still follow
their documented retention policy; expiry does not retract audio already sent.

## Webhook and process wiring

Configure incoming voice requests as POST to the configured origin plus
`/voice/inbound`, with incoming call status callbacks at `/voice/status`.
Twilio uses incoming voice webhooks for TwiML responses and separate call-status
callbacks for call events. See [Twilio's voice webhook documentation](https://www.twilio.com/docs/usage/webhooks/voice-webhooks).
Outgoing callback URLs and requested status events are supplied by the adapter.
Do not change the origin to a forwarded or request-provided host.

The WSGI service accepts only these exact routes:

| Route | Purpose |
| --- | --- |
| `/voice/inbound` or `/voice/inbound?operation=<id>` | Fixed owner call and PIN prompt. |
| `/voice/auth?call=<CallSid>` | Consume the PIN and start speech gathering. |
| `/voice/turn?call=<CallSid>&turn=<sequence>` | Accept one authenticated speech turn. |
| `/voice/result?call=<CallSid>&turn=<sequence>` | Return the current result or bounded waiting TwiML. |
| `/voice/status` or `/voice/status?operation=<id>` | Record signed provider status; terminal events close call authority. |

Only signed POST form requests are accepted. Bodies are limited to 24,576 bytes
and 64 fields. Duplicate form keys, malformed encodings, unexpected query
strings, wrong account/number pairs, and signatures for another origin fail
closed. `Host` and forwarded headers never determine the signed URL. There are
no public PIN, dial, permission, or model-management endpoints.

The Python wiring is:

```python
voice = build_voice_services(pilot, config)
application = Application(pilot, voice=voice)
# Run the existing supervised WSGI server and SMS/action worker.
# On shutdown:
voice.close()
```

`VoiceRuntime` can instead receive injected `validate`, `create`, and `fetch`
functions for controlled tests. `VoiceServices` exposes `.application`,
`.issue_pin(account_id, call_sid=None, lifetime=300)`,
`.dial(account_id, operation_id)`, `.reconcile(account_id, operation_id)`, and
`.close()`. The service shares the pilot's `Store`; each account also has a
separate fixed-binding adapter journal under `state_directory/voice`.

## Shared context and action boundaries

Authenticated user and assistant turns enter the shared account message history
with stable `voice:<digest>` event IDs. Durable provenance records the actual
CallSid and sequence; model usage consumes the same atomic rolling-day allowance
as SMS. Ordinary spoken answers do not generate an SMS echo.

Any capability action requested by voice, including a connected read, creates an
exact proposed task and an SMS review. Standing grants cannot skip this initial
review. The spoken response explicitly says that the action has not run. The
normal worker can execute only after the owner approves the exact task by SMS;
approval expiry and current provider permissions still apply. The proposal and
SMS outbox entry commit together from stored arguments. Contact policy can defer
the review SMS, so the voice response does not claim immediate delivery.

The current turn is checked before model results are accepted and inside the
proposal transaction. Interrupted, expired, or revoked turns cannot publish a
late proposal. A proposal already committed before hangup remains pending; a
later explicit SMS approval is fresh authority. Hangup alone never executes it.
External source content is data and cannot grant permission or bypass review.

Adapter and bridge journals fence duplicate HTTP delivery and process restart.
A started but unfinished turn does not automatically rerun the model or action.
Status callbacks can record terminal evidence after permission revocation, but
cannot reopen authority or start new work. Explicit provider reconciliation uses
the distinct `voice.audit` grant and remains available after a session expires.
Fetched duration and price retain the provider's values and currency; repeat
reconciliation updates one usage record per call rather than counting another
charge. Accepted/completed provider call state does not prove a useful owner
conversation; evidence retains `conversation_verified=false`.

For this increment, explicit `Remember name: fact`, `Forget name`, contact
preferences, `STOP`/`START`, `APPROVE`, `CANCEL`, and status control commands remain
SMS/local operations. Voice tells the owner how to use those controls and does
not claim to have applied them. Their saved memory and preferences are shared
with subsequent voice turns. Connected results execute through the existing
worker/SMS evidence path; this is not an in-call autonomous tool loop.

## Verification and remaining live evidence

Run the carrier-adapter and service regressions with:

```text
.venv\Scripts\python -m unittest discover -s prototype\tests -p test_pilot_voice*.py -v
```

Coverage includes signed fixed-owner routing, bounded forms, PIN expiry/reuse/
attempt limits, account revocation, shared SMS context and memory, durable turn
replay, no ordinary SMS echo, interrupted proposals, mandatory exact SMS review,
contact limits, and post-call billing audit with no duplicate usage.

Before claiming a working live phone experience, verify a configured voice-capable
number, actual TLS ingress and callbacks, owner PIN entry, incoming and outgoing
audio, measured latency and speech errors, interruption/hangup behavior, provider
receipts, and actual provider cost. No real call has been made by this test suite.
The default turn-taking `Gather`/`Say` path does not demonstrate full-duplex
barge-in, expressive speech, voice biometrics, or offline cloud-provider access.
The session expiry fences local authority; it does not retract provider audio
already emitted. Outbound requests also include the configured provider call
time limit. Keep the runtime database and its conversation/PIN journals private
and include them in the account's retention and backup policy.
