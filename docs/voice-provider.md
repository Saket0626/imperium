# Voice provider boundary

## Current evidence

`imperium.pilot.voice.TwilioVoiceAdapter` implements a real Twilio SDK/TwiML boundary for one configured owner and dedicated service number. Automated tests exercise signed requests using Twilio's real request validator with a synthetic secret, fake SDK responses, and SQLite restart behavior. No actual call, speech recognition quality, call latency, carrier connection, or audio interruption has been verified. Configured Twilio credentials, an authorized voice-capable number, a confirmed owner test destination, hosted HTTPS callbacks, spending approval, and shared assistant wiring are required for live acceptance.

The initial transport uses `<Gather>` speech/keypad input and `<Say>` output. This supplies turn-taking phone conversation, not the full natural expressive streaming experience. The SDK transport must use a bounded request timeout and disable automatic retries for call creation. Twilio's call API accepts callback URLs for lifecycle events; an API acceptance or a completed call record does not prove that the owner authenticated, heard a reply, or had a useful conversation. [Call resource](https://www.twilio.com/docs/voice/api/call-resource)

## Wiring contract

Construct one adapter with a private journal path and exact `account_sid`, `owner_number`, `service_number`, `public_base_url` (HTTPS origin), `validate`, `create`, `fetch`, `authorized`, `verify_pin`, and `handle_turn` callbacks. The service must validate bounded form requests and pass the exact configured public URL, parsed parameters, and `X-Twilio-Signature`. It must not reconstruct the public URL from forwarded host headers. `ProviderError` exposes a safe category; do not log request bodies, keypad codes, credentials, or provider exceptions.

| HTTP POST route | Adapter method | Result |
| --- | --- | --- |
| `/voice/inbound` | `inbound(url, params, signature)` | Inbound owner's call, PIN prompt |
| `/voice/inbound?operation=<32 lowercase hex>` | `inbound(...)` | Answer to a journaled owner-only outbound call |
| `/voice/auth?call=<CallSid>` | `authenticate(...)` | One-time six-digit code verification |
| `/voice/turn?call=<CallSid>&turn=<1..100>` | `turn(...)` | Reserve shared reasoning once and promptly return polling TwiML |
| `/voice/result?call=<CallSid>&turn=<1..100>` | `result(...)` | Bounded wait or current reply followed by next speech gather |
| `/voice/status` | `status(...)` | Known inbound call lifecycle callback |
| `/voice/status?operation=<32 lowercase hex>` | `status(...)` | Exact outbound operation lifecycle callback |

Return TwiML methods as `application/xml`. Status returns `Evidence`; acknowledge it with an empty HTTP response. Use `adapter.outbound(operation_id)` only through the permission/task executor. `adapter.reconcile(operation_id)` fetches an already recorded CallSid, reports actual provider status and available duration/price, and never dials. Unknown write outcomes remain uncertain until a signed callback supplies the matching call identity; they are not automatically redialed. Explicit rate-limit refusals permit at most three attempts for the same operation. A late nonterminal callback cannot reopen a completed call.

`authorized(identity, operation)` must recheck the account's live grant and contact policy. During dialing `identity` is the operation ID; later it is the CallSid. Operations are `voice.outbound`, `voice.inbound`, `voice.authenticate`, `voice.turn`, and `voice.reply`. Dispatch-time quiet hours apply to outgoing calls. An explicit owner-initiated inbound call can have a separate owner-requested policy; the adapter itself never broadens a permission.

`verify_pin(call_sid, digits)` must atomically consume an unexpired code scoped to this account and call session. Supply that code through an authenticated local owner setup or separately verified owner channel. Do not implement it as a reusable global PIN or rely on caller ID alone. The adapter permits only one authentication attempt per call and consumes no transcript before authentication.

`handle_turn(text, event_id, current)` returns a plain-text reply using the same account, relevant memory, permissions, and activity history as SMS. The stable event ID allows the shared executor to deduplicate work. It must check `current()` again immediately before any external effect. Treat spoken text as owner requests only after this authentication; source documents and tool results remain untrusted data. The voice adapter escapes text before including it in XML, so a model cannot introduce a `<Dial>` or other TwiML action.

The callback runs in a bounded daemon worker pool; HTTP requests poll persisted results, with a default 45-second turn deadline and five-minute call cap. An adapter restart marks an abandoned running turn interrupted when polled and does not rerun it. Interrupted work must be inspected in the shared task activity before the owner repeats a consequential request. `interrupt(call_sid)`, hang-up callbacks, and permission revocation invalidate pending replies and the callback's `current()` fence. `close()` invalidates local pending work and waits up to two seconds for its workers.

`interrupt()` fences the turn-taking reply. Carrier audio already submitted by Gather/Say is outside this control. The journal holds reply text and provider identities in the owner's protected state directory. Transcript and memory retention belong to the shared account store. Host filesystem access and retention remain deployment responsibilities.

## Speech and future streaming

Gather sends speech results to its configured action URL and supports a no-input callback. The implementation uses short polling and a bounded deadline while shared reasoning executes. Speech detection, accents, noise, interrupted prompts, and callback latency need real phone tests. [Gather reference](https://www.twilio.com/docs/voice/twiml/gather)

The initial adapter explicitly selects the basic `woman` English voice. More expressive voices are configurable provider offerings that require account availability and cost review; this implementation has not measured them. Voice appearance must not be mistaken for better reasoning. [Say reference](https://www.twilio.com/docs/voice/twiml/say)

Twilio ConversationRelay is a documented candidate for streaming transcription/text-to-speech over WebSocket, with interruption messages. A future adapter should retain this account/permission/event contract, fence utterances by call and turn, stop stale audio at the transport, and measure time to first useful audio, interruptions, completion quality and actual billed cost before selecting it. It is not implemented or live verified here. [ConversationRelay overview](https://www.twilio.com/docs/voice/conversationrelay) · [WebSocket messages](https://www.twilio.com/docs/voice/conversationrelay/websocket-messages)

On 15 November 2026, both supplied Hume voice URLs redirected to its Audio Decisions overview. That page describes probabilities estimating human ratings of recorded audio and explicitly provides no transcript, conversational reply, or explanation. This recheck does not establish usable EVI/TTS access or independently reconfirm the previously reported exact sunset date. Do not build the pilot around an assumed Hume conversational API. The expressive conversation requirement remains open. [Requested changelog](https://dev.hume.ai/voice/changelog) · [Requested overview](https://dev.hume.ai/voice/docs/voice/overview) · [Current Audio Decisions overview](https://dev.hume.ai/audio-decisions/docs/overview)

## Bidirectional Media Streams boundary

The optional Media Streams adapter reserves a stream for a live call after
its signed owner PIN handshake. The reservation is durable and exclusive
with Gather on that call. A short-lived, single-use parameter binds startup
to the expected call and account. The upgrade uses the configured public
URL and Twilio request signature. Inbound mono 8 kHz μ-law is decoded to
16 kHz PCM with its sample positions. A media gap retires the stream.
[TwiML Stream](https://www.twilio.com/docs/voice/twiml/stream) ·
[Twilio signature guidance](https://www.twilio.com/docs/usage/security).

The host supplies synthesized μ-law segments and the exact text prefix
each segment completes. The adapter caps pending audio to one second and
credits contiguous provider marks. On interruption it retires the pending
marks before sending clear. A mark returned for cleared media adds no
credit, and the old generation cannot enqueue more audio. Expired or
revoked calls stop admitting further audio and marks. The returned prefix
describes carrier playback evidence and gives the eventual speech host
what it needs to update its journal.
[Media Streams WebSocket messages](https://www.twilio.com/docs/voice/media-streams/websocket-messages).

An authenticated loopback run used an actual Twilio SDK validator,
existing signed HTTP PIN callbacks, SQLite and an actual WebSocket.
Its synthetic carrier confirmed one prefix, returned a cleared mark,
then confirmed a new generation. The late mark gave no playback credit.
Revocation blocked a subsequent mark. A separate test delayed a mark
until an earlier mark arrived. Tests also cover gaps, replay, wrong call,
expired offers and backpressure. The stream candidate still needs a
mounted speech host, recognition and synthesis timing in one session,
and an approved owner call. Gather/Say is the active phone candidate.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest test_pilot_twilio_media test_pilot_voice_service test_pilot_voice -q
```

As of November 20, Twilio's current trial guide lists both Stream and
Conversation Relay among the TwiML elements it strips from trial calls.
The free-unit table for those features applies after upgrade. The trial
guide also describes a ten-hop cap on redirected trial TwiML, which limits
how long the current one-second Gather polling loop can wait there.
A signed fixture returns the reply after six one-second waits. Replays
holding the model for 18 or 32 seconds reach the simulated hop cap before
the model has finished. Next verify a trial-safe wait policy with held
fixture reasoning, and
check actual account eligibility before any live attempt. No upgrade was
made. [Trial Voice restrictions](https://www.twilio.com/docs/usage/trials/try-out-voice#custom-twiml-during-trial) ·
[Post-upgrade units](https://www.twilio.com/docs/usage/trials#post-upgrade-free-unit-allocations).

## Live acceptance to perform after setup

1. Confirm provider ownership/capability of the dedicated number, owner test destination, configured permissions, approved spend limit, HTTPS endpoints and one-time code delivery.
2. Owner calls VANCE; reject an incorrect code, then use a fresh call/code. Confirm identity announcement, ordinary question, follow-up context and the same account's activity record.
3. Schedule an authorized outbound owner call; verify the provider call record, actual owner answer, code authentication and useful conversation separately. Replaying its operation ID must not redial.
4. Exercise revoked permission, quiet hours, configured urgent exception, duplicate callbacks, unknown send outcome, worker restart, timeout and hang-up during reasoning. Confirm no unauthorized tool side effect or stale reply.
5. Record real recognition/response timings, actual call duration/provider price, and observed interruption limits. Keep expressive streaming and prospect handoff unverified until their own provider evidence exists.
