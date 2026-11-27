# Local browser voice lab — partial Batch B evidence

## Owner offline launch, local reminders, independent Workspace and better transcript review

### Launch the same assistant without requiring a carrier or provider login

The explicit existing-owner mode can now open its verified local account and
exact local reminder lane even without any external provider credential.
`-Offline` strips all provider config/keys from the voice child as well as model
and renderer; the owner context remains local and the ordinary carrier/outbox
worker is not started. Browser readiness distinguishes local review/reminders
from external execution. The actual owner offline Vulkan startup took 81.594 s
in one run; authenticated metadata showed enabled/provisioned owner, local
review/reminders true, external execution false, with no user message, provider
request or action. All owned ports/children closed and session URL was removed.

From the repository, with the existing private account config and local assets:

```powershell
# Offline owner: no provider key/consent needed, same local context.
& pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account YOUR_ACCOUNT_ID -Device vulkan -Offline -OpenBrowser
# Existing saved authorized providers; review is still explicit.
& pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account YOUR_ACCOUNT_ID -Device vulkan -OpenBrowser
# Opt into a second local final transcript suggestion (no auto replacement).
& pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account YOUR_ACCOUNT_ID -Device vulkan -RecognitionReview -OpenBrowser
# Existing Google refresh required fresh consent: renew SAME identity, then open.
& pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account YOUR_ACCOUNT_ID -Device vulkan -ReconnectGoogle -OpenBrowser
```

CPU remains the generic default; Vulkan is a measured option on the installed
Intel GPU. For convenience, `ops/install-vance-studio-shortcuts.ps1 -Account
YOUR_ACCOUNT_ID -Device vulkan` creates per-user Start Menu shortcuts with the
original VANCE icon, not a network service or always-on deployment. The owner
chooses the reauthentication shortcut explicitly. The existing PKCE flow
checks the same encrypted prior subject/email, exact account/revision and
current enabled owner before publication; different identity, disabled
owner and revoke during consent cannot replace the saved credential. Regular
launch and offline mode do not start OAuth. Fixture tests passed; live owner
consent and a subsequent actual resource read are still needed. A saved grant
does not establish current reachability.

The four per-user Start Menu shortcuts were actually created and verified on
this Windows owner machine (normal, offline, enhanced recognition, reconnect
Google). They point to the same checked-out launcher and use the measured
Vulkan option. Installation did not start Studio or consent. The native
V-mark ICO loaded at 128px and contains 16/32/48/64/128/256px resources.

### Local visual reminders

An exact reviewed `reminder.create` in Studio commits the independent durable
local-only reminder journal atomically with its verified task, never the
ordinary carrier schedules/outbox. The host binds the real owner intake time,
explicit date/duration, AM/PM or offset, and saved timezone; it rejects
ambiguous, past, conflicting or daylight-saving gap/fold times rather than
trust a model-guessed timestamp. The exact reminder text and canonical due
time remain in the review. In the actual browser, a deliberately wrong 2099
model proposal was corrected to the explicit owner ISO time before review.

The bounded authenticated Studio polls due reminders independently of chat,
honors quiet hours and temporary policy, suppresses private/Company/mute,
persists one due notification, and offers explicit Manage/read/ack/cancel.
No audible alert, call, SMS, provider request or generic schedule is generated.
Speech stop does not cancel the reminder. If the session closes, the durable
schedule survives; on authenticated normal rejoin within its 24-hour missed
window the local instance can present the same due notice, not duplicate it.
After the window it expires honestly. Global owner epoch retirement fences
old local reminders (a conservative limitation until identity/provider epochs
are separated). This is bounded local-session scheduling, not 24/7 delivery
while the computer or Studio is stopped.

Real Chrome passed creation/review, all-day quiet holds, due after preference
release without fresh chat, private context clears, normal/fresh-session
rejoin, one durable acknowledgment and explicit second reminder cancellation.
The tests also exercised wrong scope/digest, stale context and owner epoch,
atomic rollback, default unconfigured profile and no carrier tasks. See
`.vance/studio-reminders-final-replay` screenshots.
Natural requests such as "Which reminders are due?" now read the same scoped
journal through the actual LocalVoiceSession with zero model/provider calls
or implicit acknowledgment. Status includes a bounded, timezone-aware
view, distinguishes due time from a saved notice and quiet hold, and routes
cancellation/read-state changes to the exact Manage control. The reply is
journal-derived, not durable unverified model context.

### Speech recognition quality and content-grounding

The matched synthetic 1,056-recognition benchmark and regrade selected
Whisper Tiny as an opt-in final-only **suggestion**, not a replacement for
Vosk live/interrupt authority. Correct critical fields increased 172/264
→208/264, noisy-phone subset 26/66→44/66, while WER was slightly worse and
all engines still struggled with names. Prior false France transcript is
preserved. A real isolated Studio/Vulkan synthetic microphone run produced
Vosk `what did the capital of friends` at 172 ms after Finish and a local
Whisper suggestion `What is the capital of France?` at 1,234 ms. The original
composer and empty thread were untouched. Use copied only; explicit Send
made the corrected actual model turn (Paris), with streamed Pocket output.
Only the corrected user text persisted; 0 tasks/non-model usage. No user
audio, external analysis, raw audio retention or physical listening claim.
See [matched recognition evidence](streaming-recognizer-comparison.md#november-25-matched-final-recognition-replay).

The separate 12-trial sealed synthesis-prefetch experiment did not improve
end-to-end latency; the validated reply/SSE/PCM pipeline remains. Neither
speculative audio nor work claims were promoted. Source-claim filtering now
also withholds recognizable unverified Canvas/Drive/Docs model prose.

### Workspace read workflow

Drive file search/metadata and Google Docs exact read use an independent
protected grant, scoped tool contract, exact approval, verified local
activity and read-only detail. Actual Chrome approved a Docs ID and showed
its verified receipt plus inert literal document body in structured detail;
3 disposable GETs, pre/post identity checks, no Gmail/Calendar request or
SMS, revoke erased old result and detail. See [integrated evidence](google-workspace-portable-read.md#integrated-shared-workflow--november-25).
Live setup/identity consent and simultaneous Canvas+Workspace admission
migration remain open. Existing Google scope set was not expanded.

All third-batch work remains $0. Live Google consent, original Bandwidth
403 and handset/native rich messaging, Hume actual access and human
listening, always-on deployment and full A/B/C acceptance stay open.


## Incremental exact speech, local activity recovery and a second provider

Studio now streams the already-authorized, exact reply range into a
bounded browser AudioWorklet instead of waiting for a complete WAV.
The authenticated media grant authorizes only the current generation
and character range, never a model prompt, supplied text, approval or
tool. The server checks context and authorization throughout streaming
and after terminal media while the browser drains the range. PCM is
24 kHz signed mono, bounded and sequenced. The audio worklet starts with
120 ms of prebuffer, and a stop disconnects the renderer and retires
the media socket before the ordinary generation fence. Incomplete or
stale ranges do not acknowledge history. Only fully drained ranges may
be recorded; this is transport/render evidence, not word or hearing
alignment. Non-default speed retains the existing buffered behavior; specific
accents and unsupported languages retain installed-voice playback. Literal
pronunciation guides use [the same exact-range expressive transport](studio-expressive-pronunciation.md).
Fallback is permitted
only before receiving PCM and only for a current unavailable renderer.

The pinned Pocket service was verified to use HTTP/1.1 chunked transfer,
with placeholder RIFF/data lengths. Transport must terminate correctly;
an unframed placeholder WAV, truncated length/chunked response, stale
scope and partial stream all fail closed without a completion ack.
Bounded queue and a single reader slot prevent accumulated stalled
renderer workers; a stopped media session does not claim acoustic silence
or external-action cancellation.

### Measurements (November 25, local synthetic speech / muted Chromium)

| Matched fixture | Buffered signal median / p95 | PCM signal median / p95 |
| --- | ---: | ---: |
| Short clock reply | 918.5 / 1008.6 ms | 388.4 / 553.8 ms |
| Calendar reply | 1478.5 / 1818.8 ms | 517.3 / 540.0 ms |

Five repetitions per mode/fixture plus five interruption trials per mode
(30 trials and one recovery). Zero post-onset underruns in completed trials;
streaming stop-to-worklet-silence acknowledgement median/p95 4.8/9.6 ms,
including deliberately late PCM rejected on all five; no post-stop
nonzero samples. Muted browser signals, not a listener or intelligible words.
Production Studio replay with actual pinned Pocket completed all 90
characters, then interrupted a second turn after exactly 21 completed
characters; four media sockets closed, no buffered or installed fallback,
no late completion. Final framed replay text-submit-to-render signal
742.7/507.1 ms with fixture reasoner. Preserve the distinction between
synthetic PCM and actual model latency.

The existing pin-verified Intel Vulkan option now works in this same local
launcher. CPU remains the default. In a matched real Qwen run (four
model-required turns per device, five total scenarios), median response
9.008 s CPU vs 5.602 s Vulkan, 37.8% faster; sample p95 11.687 vs 6.688 s.
With actual Chrome/Vosk/Pocket/Vulkan, the synthetic mic recognized
"eight plus three" exactly. A generalized exact-word arithmetic route
answered 8 + 3 = 11 without calling Qwen (106 ms from reviewed submit,
609.6 ms to worklet signal); reviewed capture itself took 4.844 s including
fixture/padding/manual review. The actual model returned Paris then Rome
after a correction; text-to-reply 10.497/6.961 s, first render 11.078/7.415 s,
stop during the third stream disconnected in 0.9 ms at the browser boundary.
All 3 media sockets closed, 2 completed; no WAV/installed fallback. Startup
47.485 s, listeners/children closed. Physical/acoustic latency target remains
open; simple deterministic routing is not evidence of faster model inference.

### Durable activity across local session loss

Read-only detail views show the exact stored action arguments and verified
receipt (including retrieval time in structured data) after rejoining the
current authentic account/context. Old details do not restore approval
buttons, action authority or provider access. On owner-local startup and an
explicit activity query, bounded journal-only recovery retires expired or
abandoned ready work, leaves live leases untouched, preserves uncertainty
after possibly dispatched work, and restores only an exact previously
verified encrypted Google receipt for the current identity, original digest,
past approval and current scope. No send, provider read or retry occurs.
An actual disposable child process exited at the saved Gmail submission-ID
boundary after one exact fixture MIME send. Rejoin marked it uncertain, with
no new provider requests. A separate torn final-task-commit fixture restored
the saved verified receipt with its original observation time. Revoked access,
context transition and old approval were blocked. Real Chrome rejoined,
viewed the read-only receipt, switched context and cleared the old detail.

Canvas course and assignment reads now use the same exact Studio review and
activity mechanism behind an independent, explicitly configured protected
grant. Actual Chromium plus disposable Canvas HTTP executed only the two
approved GETs for the confirmed course and assignments, rendered the verified
assignment/due-date receipt, and removed old details on revoke. No real school
account, scope expansion or SMS. See [Canvas evidence](canvas-portable-read.md).

Reproduction using existing local assets / disposable fixtures:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe ops/probe_pocket_browser_streaming.py --out .vance/pocket-browser-streaming-replay --repeats 5
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_local_speech_stream test_pilot_studio_activity test_pilot_canvas_studio
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_workflow.py --out .vance/studio-workflow-rejoin-proof
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_canvas.py --out .vance/studio-canvas-workflow-proof
& .vance/activity-env/Scripts/python.exe -u ops/run_shared_voice_studio.py --device vulkan --context-size 4096 --minutes 30
```

Private evidence: `.vance/pocket-browser-streaming-ab/analysis.json`,
`.vance/shared-speech-stream-framing-proof/result.json`,
`.vance/studio-device-comparison-1/comparison.json`,
`.vance/studio-vulkan-browser-1/report.json`; review/rejoin/Canvas screenshots
are in the two workflow proof directories. $0. The earlier saved Google grant
startup was metadata-only; a subsequent isolated support-thread refresh
reported `google-reconnect-required`, so fresh live owner consent is needed.
Carrier HTTP 403, native iPhone messaging, live Hume, acoustic listening and
always-available deployment remain unaccepted.

Final staged-source wheel had 178 matching packaged runtime paths and
824 passing regression tests (235.008 s), including the real protocol and
the separate disposable provider boundaries. Three JavaScript browser
contracts and real Chromium setup, Gmail correction/rejoin and Canvas
workflows passed. Ruff/format, targeted 19-module mypy, compilation,
PowerShell parsing, dependency and staged-diff checks passed.

## Shared VANCE Studio and exact local owner work

The approved three-image onboarding now opens the same authenticated
BrowserVoiceLab that runs the shared assistant, rather than a separate
voice demonstrator. Setup can be skipped or revisited. The mic/speaker
checks, turn timing, existing listening/interruption controls, wording
profile (independent of voice), context, saved connection state and
recent work all share this session. The package contains the optimized
artwork and licensed typeface. Connection metadata never implies a
new provider reachability check; the account's carrier binding and
transport availability are separate. General activity metadata is
bounded and scoped to the authenticated account, epoch and context.

### Start the actual local Studio

From the repository with the existing pinned local assets and activity
environment, run one of these in PowerShell 7.2+:

```powershell
# Independent persistent local profile, no provider access.
& .vance/activity-env/Scripts/python.exe -u ops/run_shared_voice_studio.py --context-size 4096 --minutes 30

# Explicitly select the existing enabled, provisioned owner account.
# Uses only the existing protected Google encryption key; no carrier worker.
& pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account YOUR_ACCOUNT_ID -Minutes 30
```

Open the private loopback URL printed by the launcher; do not share it.
The link admits one authenticated connection. Session lifetime is
bounded, the stop-file path is printed, and the launcher reaps the
owned model, renderer and voice server. The local profile is isolated
from the owner's existing state. Owner mode refuses a missing or
unprovisioned account, an active ordinary dispatch worker, a mismatched
state directory or a missing/locked Google grant; it never activates
the carrier, changes the owner route, or loads unrelated credentials
into the model/speech processes. No new credential is created.

With the explicit owner mode, a typed or reviewed voice request can
produce an actual Google action proposal. The review displays exact
arguments, action ID, immutable digest and expiry. Only the separate
explicit button approves it; a transcript or model output cannot.
The local worker claims only that approved action; it cannot run the
general queue or SMS outbox. Dispatch rechecks the exact approval,
context, contact/connection and expiration. A complete literal mail
correction cancels the predecessor and forms a fresh independently
approved proposal; ambiguous corrections ask for details. Cancellation
and stopping speech remain distinct. A verified result gets a natural
receipt plus a separately inspectable structured result. The existing
foreground work playback handshake offers short receipt-based results
without another model/provider call and rechecks the current offer
before speaking with the installed browser voice. Longer results stay
in the activity panel. Uncertain effects are not resent.

### Evidence, November 25, 2026

- Real Chromium desktop completed the three-step onboarding and the
  390px narrow layout had no horizontal overflow. The actual local
  Qwen model answered arithmetic and a geography question in 15.109 s
  and 7.875 s from text submission to reply respectively (model time
  14.875 s and 7.750 s). Pocket WAV playback began at 16.036 s and
  8.492 s from those submissions; renderer-start delays from synthesis
  request were 1.028 s and 0.620 s. The first reply completed; the
  second was paused and detached in 1.7 ms at the browser command
  boundary, with no additional completed audio. Physical hearing and
  first intelligible audio are not established. The synthetic mic/Vosk
  incorrectly transcribed France as friends; explicit transcript
  review corrected the utterance and the shared model answered Paris.
  Preserve this recognition failure, not just the corrected answer.
- The real browser-to-WebSocket-to-disposable-Google workflow reviewed
  a quoted Gmail draft, cancelled it on a complete correction, displayed
  the replacement recipient, subject and literal body, and rejected
  the detached stale approve control. One deliberate click generated
  exactly one fixture MIME submission followed by Sent-folder readback.
  The receipt stated recipient delivery was unconfirmed. Check status
  and activity refresh made no additional requests. Ambiguous repair,
  fresh request, cancel and private session exit were also exercised;
  no carrier tasks. Screenshots showed the corrected exact payload and
  natural verified receipt. These are disposable fixture effects, not
  real owner mail.
- The loopback protocol additionally exercised Calendar freeBusy with
  the exact selected-calendar window, authentication/one-use token,
  missing/wrong digest, stale session, duplicate approval, context
  changes, revoked access and accepted-but-response-lost uncertainty.
  Natural verified and uncertain foreground speech offers were matched
  at the same-generation preparation boundary, not heard by a person.
- The actual existing owner account and DPAPI-protected saved Google
  grant passed startup and an authenticated Studio metadata handshake.
  The 74.0 s startup used the actual local model and renderer; no real
  owner messages, Google requests, approvals or effects were issued.
  All owned listeners/children closed, URL removed and the ordinary
  scheduled worker remained disabled. Owner enabled/provisioned,
  pending work/SMS 0, configured SMS allowance 0, no public origin.

Reproduction (disposable local profile and fixtures only):

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_local_review test_pilot_studio_owner test_pilot_studio_state test_pilot_studio_workflow test_run_shared_voice_studio
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_ui.py --out .vance/studio-ui-rechecked
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_workflow.py --out .vance/studio-workflow-proof
```

Real local runtime evidence: `.vance/studio-browser-qa-local-3/report.json`,
`.vance/studio-qa-local-3.json`; prior ASR failure retained in
`.vance/studio-browser-qa-local-2/report.json`. Owner startup evidence:
`.vance/studio-owner-check-20261125.json` and
`.vance/studio-owner-check-20261125-auth.json` (redacted). These private
reports and screenshots are not committed. Spend $0. Owner usability is
now ready for a bounded live local session, but live action approval,
acoustic quality, carrier/RCS/iMessage, Hume, always-available runtime,
recovery across process loss, and full Batches A–C remain open.

Final packaging and regression: the wheel included 172 byte-identical
runtime paths. 699 packaged review/Studio/voice/Calendar/Google/privacy/
Bandwidth/RBM/receipt/quick-reply/launcher tests passed in 221.945 s.
Eight launcher tests passed again after a type-only cleanup; both Node
browser contracts, Ruff, six-module targeted mypy, compileall, PowerShell
parse/fail-closed startup, `pip check`, and diff checks passed.

## Expressive exact-reply narration

The shared browser assistant now has an opt-in **Expressive local voice**
using a configured, already-running Pocket TTS sidecar on loopback. It
is separate from the isolated LFM3 audio-native conversation demo.
The existing reasoner, persistent account/session, action proposal,
approval transport, executor and receipt formatter remain authoritative.
The speech renderer does not decide what to say and has no tools.

Launch the existing private local-voice CLI with
`--local-speech-port PORT` in addition to the usual arguments. Use the
pinned offline Pocket model, config and voice from the
[voice comparison](hume-integration.md#reproduce-the-evi-experience).
The sidecar binds 127.0.0.1 only and uses the existing local files.
The browser uses the configured expressive voice for English narration;
explicit accent or unsupported language overrides retain the installed renderer.
Saved literal pronunciation guides are bound to the exact response's
[original ranges](studio-expressive-pronunciation.md).
The user can toggle the expressive voice off. Opt-in bounded foreground
work announcements now use the same compatible expressive voice through a
[separate exact work-media grant](studio-expressive-work-speech.md).

The authenticated WebSocket issues a separate ephemeral render grant.
The browser requests only a generation and character range (no text in
the URL); the host renders a bounded slice of the current trusted reply.
It rejects stale, cross-context, expired and unauthorized requests.
The host does not record generated audio as heard. The browser commits
only fully completed audio chunks, never estimated word positions.
Stop aborts the pending fetch and pauses local playback before sending
the existing interrupt command. A stale/unauthorized response must
not fall back to speaking the retired reply. A current unavailable
renderer can fall back before speech starts. The new voice path is
buffered per short chunk; it is not streaming first-PCM playback.

Evidence on November 24, 2026:

- Two focused Python tests checked exact renderer POST text, valid
  24 kHz WAV, grant/range validation, no heard history on render, and
  a blocked render that was interrupted before returning. The stale
  render was rejected. The browser contract additionally checks that
  HTTP 409 cannot fall back, while a current HTTP 503 may.
- Existing signed disposable Calendar rehearsal used the production
  connector against its fixture: the exact review was delivered and
  approved, one selected-calendar read occurred, duplicate approval
  made no extra read, and the persisted verified receipt was selected
  from the shared browser session. The actual offline Pocket sidecar
  rendered the exact receipt in 3745 ms across two bounded requests.
  Audio length 12.64 s. Vosk recovered Thursday November 19 2026
  8 a.m. to noon Central Standard Time, busy 9 to 10 a.m., and
  selected-calendar coverage. It was a synthetic calendar, not a
  live owner/provider operation.
- Real muted Chrome played two Pocket-rendered chunks for a fixture
  conversation, recorded all 58 characters in the shared session,
  then started and interrupted the next turn. No further chunk ended,
  the installed synthesizer was not used, and zero characters of
  the interrupted chunk were recorded. Physical hearing not verified.

The final wheel's 162 runtime paths matched the checkout byte-for-byte.
112 packaged local-speech, local-voice, capture and interruption tests
passed. Both JavaScript browser contract suites, Ruff and compilation
passed.

Private fixture evidence: `.vance/shared-neural-calendar-render.json`,
`.vance/shared-neural-calendar-fixture.wav`,
`.vance/shared-neural-browser.json`. Reproduction uses
`.vance/run-shared-expressive-calendar.py` and
`.vance/run-shared-neural-browser.py` with the pinned local assets and
the previous browser fixture harness. The isolated owner service
remains disabled; no real SMS, writes, Hume requests or charges.

## Keep listening until the user asks for a reply

In the browser and the Bandwidth streaming voice path, say **Just listen**
to stay quiet for the current voice session and conversation context. Say
**You can answer now** to resume. Both commands have a short acknowledgment
in the selected wording profile. Priority mute, a context change, **Let's
drop it** and **Text me instead** keep their existing control paths.
The mode ends when the session closes. Gather/Say uses its existing
single-turn pause.

Between the controls, local recognition still listens for a resume or
priority command. Other utterances create no conversation row, model call,
draft, or saved voice turn. Transcript preview in the local browser may
appear briefly and is cleared when the turn is discarded. Expression
analysis is skipped for captures opened while listening. The mode change
leaves the approval and execution state of earlier work in place.

A signed loopback test verified one approved Calendar action while the
call remained quiet. After an explicit resume, the caller requested the
saved result and the fixture text matched it. Two separate runs passed
synthetic 8 kHz phone audio through real Vosk and Windows synthesis on
the built wheel. Four utterances were recognized, three were recorded and
replied to, and every byte of the three replies matched at the receiving
WebSocket. The discarded utterance produced no speech or saved transcript.
Actual carrier playback and independent listener feedback remain open.

All 416 distinct packaged tests passed. Both browser contracts passed in
Node, and all 159 runtime files in the wheel matched source. The prior
wheel failed the sustained-listening tests. Local evidence is indexed in
`.vance/voice-listen-only-evidence-index.json`.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
& $python -m unittest -v -k listening_only -k listen_request -k company_wait test_pilot_local_voice test_pilot_bandwidth_voice test_pilot_presence
& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-listen-only
$wheel = (Get-Item .vance/wheels/voice-listen-only/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_local_voice test_pilot_readiness test_pilot_voice_capture test_pilot_voice_interruption test_pilot_voice_analysis test_pilot_voice_worker_storage test_pilot_context_handoff test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_profiles test_pilot_profile_threads test_pilot_privacy
& $python -m unittest -q -k listen -k handoff -k priority -k analysis test_pilot_bandwidth_voice
node ops/test_voice_lab.mjs
node ops/test_voice_capture.mjs
```

## Stop speaking a saved status that has changed

The loopback host monitors a selected status reply after handing it to
the browser. While it is queued or playing, the host checks the saved
task and receipt about every 100 ms. A new observation timestamp alone
has no effect. If the selected result changes, the host retires the old
generation and the browser cancels local synthesis and replaces that
reply's text. Only the acknowledged prefix stays in history. An older
withdrawal cannot stop a later reply, and withdrawing a reply leaves
the newer request and the underlying action intact. The monitoring ends
when speech completes, the browser presents the reply as text, or the
turn ends.

The earlier wheel kept speaking and displaying a withdrawn Calendar
fixture 650 ms after the database update in all three muted Chrome
trials. In the updated wheel, all three trials stopped local synthesis
and cleared the stale text. The time from SQLite commit to the browser's
cancel call had a median of 105 ms and a maximum of 115 ms across the
three trials. These are browser events from an installed local voice and
real loopback WebSockets. They do not measure audible stop time or
carrier playback. The separate loopback check verified a fresh status
request after withdrawal, kept the exact acknowledged prefix, and
rejected a late completion acknowledgment for the withdrawn reply.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/bandwidth-http-access/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v -k loopback_status_waits test_pilot_local_voice

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/browser-status-withdrawal
$wheel = (Get-Item .vance/wheels/browser-status-withdrawal/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k loopback_status_waits -k revoke_expiry test_pilot_local_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_contention test_pilot_voice_capture test_pilot_voice_analysis
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_calendar_plan test_pilot_receipts
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification test_pilot_readiness

# Run the browser contract against source in Node. For the package,
# run the same script in a mirror with voice_lab extracted from the wheel.
node ops/test_voice_lab.mjs
foreach ($mode in 'prior','current') {
    $env:PYTHONPATH = if ($mode -eq 'prior') { $prior } else { $wheel }
    & $python .vance/probe-browser-status-withdrawal.py $mode ".vance/NEW-browser-withdrawal-$mode.json"
}
```

All 1,086 distinct packaged tests passed, including 175 tests of the
Bandwidth phone path. The two focused tests passed four packaged runs.
The packaged browser assets passed 26 contract checks, and all 158
packaged runtime files matched source byte for byte. The owner task
stayed disabled, no provider was called and spending was $0. The saved
Bandwidth 403 still gates the physical handset round trip.

## End a private session during a reply

The lab checks the browser's WebSocket state before admitting commands
and inside the existing turn and action fences. A socket that closes
while the worker is sending ends publication and runs the ordinary
session cleanup. The receive loop can still save a playback report that
was already read or queued before close. It checks the account, context
and reply generation as usual, and saves only the acknowledged words.
[WebSocket threading server reference](https://websockets.readthedocs.io/en/15.0.1/reference/sync/server.html)

The prior wheel attempted to send an error on the same socket after a
failed reply send. A separate fixture paused a Habitat offline command
after the socket read and resumed it after disconnect. That command took
Habitat offline on the prior wheel. The current wheel leaves it online
and creates no voice turn. Normal close and abrupt TCP loss fixtures
retired the worker, cleared the unplayed reply and preserved both an
earlier acknowledged prefix and a separately approved Calendar fixture.
The independent worker later verified one Calendar fixture create with
the exact approved summary and time window. The receipt queued locally
and the Calendar operation could not be claimed again.
Closing immediately after a playback or interrupt report saved its exact
prefix. The first implementation lost that acknowledgment in a broader
fixture, so the final receive path handles it explicitly.

Two paired native Chrome runs clicked **End private session** while the
reply was held at the WebSocket send. The harness withheld the browser's
two stop messages to exercise disconnect cleanup by itself. The earlier
wheel raised a worker exception after each attempted error send. The
current wheel exited cleanly in both trials. The page cleared, the
single-use link was rejected, and no unplayed reply entered history.
This exercises Chrome and local journal behavior. Physical playback and
carrier disconnect evidence remain open.

The focused source run passed 13 checks. The exact wheel passed 463
checks with two skips across the browser, phone and shared assistant
suites. All eight browser contract suites passed. All 158 packaged
runtime files matched source. Commands, native replays and hashes are
indexed in `.vance/private-voice-close-evidence-index.json`.

```powershell
$wheel = Get-Item .vance/wheels/private-voice-close-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_voice_contention
./.venv/Scripts/python.exe .vance/probe-private-voice-close-chrome.py after .vance/NEW-private-close.jsonl
./.venv/Scripts/python.exe .vance/probe-voice-close-independent-work.py
```

The [recognition readiness record](recognition-readiness.md) prepares the local
decoder in the background while text and Stop remain available. The microphone
button enables after preparation and still requires an explicit user click.

The [speech stage accounting record](speech-pipeline-timing.md) separates decoder,
transport, reasoning and synthesis events. Engine callbacks and generated WAVs
remain distinct from sound heard.

The [whole-turn timing record](voice-turn-timing.md) adds bounded ASR end checks,
quiet-speech handling and truthful local-reply progress. Automatic modes remain
experimental/off; manual Finish/Stop and existing action permissions still apply.

Optional [local speech timing](local-speech-activity.md) runs beside recognition
with `--activity-model`; it is off by default and has no playback/tool authority.

The [recognition-confirmed interruption comparison](recognition-interruption.md)
continues this harness. Automatic interruption/end-of-turn remain experimental,
off by default and unaccepted; detection lag and shared-speaker/echo gaps persist.

This is an implemented, reproducible local transcription → shared reasoning →
chunked local synthesis path. It is a lab, with experimental end-of-turn and
interruption detection. Batch B remains incomplete. No live owner microphone,
phone conversation, Hume benefit or production-scale claim is made here.
The [sequenced capture/phone fault record](voice-capture-faults.md) documents the
current `vance-capture-v2` protocol, tail/microphone lifecycle fixes and actual
μ-law/Vosk replay. Old raw lab clients must update. Measured RMS interruption
failures remain unaccepted; experimental automatic controls stay off by default.
Use the separate [offline listening comparison](voice-listening-evaluation.md)
for matched synthetic clips and human rating collection; it cannot establish
actual microphone, carrier, live-Hume or subjective comfort acceptance by itself.
The optional [expression integration](voice-analysis-lab.md) now runs beside the
actual capture path with synthetic local cues, bounded worker pacing and explicit
speed/patience precedence. Hume network media stays disabled. ASR segment boundaries
are joined until browser patience or explicit Finish completes the turn.

## Run with the existing environment

The existing local Qwen configuration/assets are reused. No API subscription,
public ingress or provider credential is needed. Install the optional dependency
extra into the existing environment, then prepare the official free ASR model:

```powershell
.\.venv\Scripts\python -m pip install -e ".[voice-lab]"
.\.venv\Scripts\python ops/prepare_voice_lab.py
./ops/vance-voice-lab.ps1 -FixtureAccount -Minutes 15
```

Open the private `session.url` file reported by the launcher in Chrome. It contains
an ephemeral loopback authorization token; do not share or commit it. The page
removes the token from its address/history entry. The lab binds only 127.0.0.1,
checks Host/Origin, and accepts the launch link once within 30 minutes. A refresh
or disconnect ends that browser session. Launch a fresh lab and use its new
private link to reconnect. There is no external asset, font, recognition API,
analytics or Hume call.
The launcher uses the pinned existing local model supervisor with a separate empty
account database. It does not launch a worker against the owner's database.
`-FixtureAccount` explicitly creates a synthetic account, not a real route proof.

If the model is missing or unavailable, the local fallback opens without
starting the model supervisor. It supports text, installed local browser
speech, and capture when the existing local recognizer assets are present.

```powershell
./ops/vance-voice-lab.ps1 -FixtureAccount -NoModel -Minutes 15
```

This fixture can start without a model configuration. Use `Company on habitat`
and `Company status` to see the remaining controls. [Offline fallback evidence](company-offline-analogs.md#local-fallback-during-model-loss).

For a persistent offline crew profile, sign in to Windows as the crew
member and run:

```powershell
./ops/vance-voice-lab.ps1 -CrewProfile habitat -CrewTimezone America/Chicago -NoModel -Minutes 15
```

The first launch creates a local identity without a phone or provider
account. Future launches with the same profile name in that Windows
sign-in reopen its local database. Use a fresh private link each time.
Home drafts stay local. [Crew profile storage and verification](company-offline-analogs.md#private-windows-crew-profiles).

For the already phone-verified owner, omit `-FixtureAccount`. The lab then shares
the owner's actual Store, memory, preferences and proposal journal. This owner
mode has **not** been live tested. Keep the regular owner background runtime
stopped while using this lab; its existing outbound allowance remains zero.

Start with typed `hello`, `preview style butler`, `style robotic`, `talk slower`.
Only voices the browser reports as `localService` are selectable. If none are
available, use text; there is no automatic remote voice fallback. Local voice
selection, language, speed and saved pronunciation persist independently of
wording. Accent and expressiveness are stored settings awaiting a renderer.
The installed voice provides the local synthesis baseline.

The microphone is off initially. The owner can explicitly start it in the browser.
Default manual mode streams partial transcripts locally, joins pauses and presents
the final transcript for correction before Send. Automatic mode is opt-in.
Patience (500–2500 ms silence) and sustained speech (150–600 ms) are lab controls.
Keeping the mic open allows experimental sustained-speech interruption; echo
cancellation is requested from the browser. These controls are not calibrated
against real noise, backchannels, accents, overlapping or second-speaker audio.

End private session stops capture/playback, clears the visible conversation and
invalidates that session. The assistant's shared, acknowledged context remains
until deleted through the existing memory controls. After the session closes and
its workers finish, the lab stops and removes the private URL file. To stop an
unused or open lab, create `stop.request` in the reported run directory. The
launcher shuts down its isolated model supervisor when the lab exits. It does
not enable the regular Scheduled Task or change Google/Bandwidth settings.
[Private session and crew switch evidence](drycrew-contact-loss.md#single-use-private-launch-links).

## Saved pronunciations in local playback

Type these controls in the lab or send them through an authenticated owner text
channel. Each command takes effect for the current account.

- `voice pronunciation set Zoë as zoh ee` saves a spoken guide.
- `voice pronunciation preview Zoë` plays the saved guide in the lab. On text it
  displays the guide. The baseline phone voice directs the owner to the lab.
- `voice pronunciation reset Zoë` removes that entry and restores normal local
  synthesis of the spelling.

Names and guides accept letters, spaces, apostrophes and hyphens. Local speech
matches whole names case-insensitively and tries the longest match first.
Pronunciation applies to explicit previews and eligible conversational replies.
The browser displays the original wording. Reviews, work status and correction
replies use their exact wording for speech too. Each match is a single unit for
playback history. Stopping inside a guide saves only an acknowledged original
prefix before that name (or the last complete expressive range). A completed
turn saves the original spelling. The selected compatible expressive voice now
reads the same literal guide without changing the written reply; see
[expressive pronunciation](studio-expressive-pronunciation.md).

Three isolated Chrome trials from source and three from the built wheel each
saved a name through the text worker, previewed it through actual local
synthesis, and interrupted a fixture reply midway through another guide. Each
saved the original preview and kept only `Hello ` from the interrupted reply.
Process-scoped Windows digital render reported 179 active packets per preview
and 60–61 packets on interrupted turns. The packaged replay also logged one
loopback connection closing before the HTTP request line. All authenticated
trials completed. The probe retained numerical signal levels and timestamps.
Human ratings of pronunciation and spoken-input spelling remain open.

Reproduce the source and package checks from the checkout. The local evidence
scripts and their sanitized reports are in the private `.vance` directory.

```powershell
.\.venv\Scripts\python.exe .vance/probe-pronunciation-native.py --output .vance/pronunciation-replay
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/pronunciation-verified
.\.venv\Scripts\python.exe .vance/probe-pronunciation-wheel.py
```

The browser contracts in `ops/test_voice_lab.mjs` also exercise partial playback,
overlapping names near a chunk boundary and exact work-status speech.

## Shared identity and action boundaries

For a saved work-status question, the browser requests a fresh read just before
display or speech. The server keeps this read bound to the selected task and
the active playback generation. See [status playback evidence](current-work-status.md#refresh-before-local-playback).

`voice_conversation.py` is shared with the existing authenticated Twilio voice
runtime. It uses the current instruction version, account timezone, relevant
Store memory/history, wording profile, capability schemas and usage limits.
Exact arithmetic, clock queries and presentation controls have deterministic fast
paths. Ordinary greetings and conversation use the configured Qwen. The SSE transport is
loopback-only, bounded, cancellable by shutting down its owned socket, and still
validates the **complete** structured plan before any reply enters synthesis.
Unvalidated tokens are never spoken as action results.

All actions use `Store.propose_from_channel`, with exact payload and required SMS
review. The lab constructs no connector, loads no provider secrets and calls no
dispatch worker. A proposal is explicitly reported as not run. The existing
executor remains responsible for argument, epoch and permission checks at actual
dispatch. No voice setting, model output, transcript or vocal observation can
approve work. SMS review/delivery is still blocked by the recorded provider403.

Stop speaking cancels generation, clears synthesis and fences late results/events.
It does **not** cancel an already persisted proposal or external operation. A
single correction received during model generation replaces the pending turn,
with one bounded replacement slot. Tests prove no Thursday proposal can escape a
cancelled in-flight generation before a Friday correction is proposed. Repairs
after a proposal has persisted or dispatch begun now have a shared
[state-aware correction contract](action-corrections.md), with local Google
connector/HTTP-fixture evidence. Real owner/handset correction acceptance remains open.

Only browser-acknowledged played prefixes enter spoken assistant history. Word-boundary
indices are converted from UTF-16 to Unicode code points; without boundary events,
only completed chunks are retained. Full unplayed replies stay in RAM and are
cleared on completion, interruption or close; an abrupt process loss cannot write
their tail into shared history. The journal retains state/counts/action references.
Disconnection/revocation/expiry fence responses. Forget clears shared history,
pending reply copies and expires local sessions. Browser reports are playback
evidence, not proof that a particular human heard the sound. In text-only mode,
a separate exact display acknowledgment can admit an action-free reply to the
conversation history without changing its heard count or completing playback.
See [text-only conversation continuity](studio-text-display.md).

## Observed local evidence

Actual native Chrome UI, Windows installed Microsoft David voice, synthetic account:

| Evidence | n | Median | p95 (nearest rank) |
| --- | ---: | ---: | ---: |
| Typed deterministic turns → synthesis `start` event | 3 | 510.7 ms | 1185.4 ms |
| Same turns → browser receives reply | 3 | 63.6 ms | 71.3 ms |
| Real local Qwen arithmetic → synthesis `start` event | 1 | 19,549.9 ms | 19,549.9 ms |
| Qwen server reasoning/proposal aggregate for that turn | 1 | 19,018.6 ms | 19,018.6 ms |
| Final-source typed greeting protocol roundtrip, loopback WS | 5 | 29.9 ms | 39.3 ms |
| Offline ASR decoding of 100 ms synthetic PCM frames | 46 | 2.7 ms | 251.1 ms |

The first speech start missed the one-second target; the two subsequent
deterministic starts were about 0.51 s. These are synthesis-event proxies, not
measured first intelligible acoustic audio or proven warm/cold OS conditions.
Actual microphone, phone-quality and tool-assisted timing cohorts each have n=0.
There was no tool dispatch. No human listening/comfort comparison was conducted.

The spoken Butler fixture was interrupted before its last word. The persisted
assistant prefix was exactly 75 Unicode characters, ending `offer Joe `; the
unplayed `both?` tail was absent from history and the generated journal copy was
cleared. A separate real Qwen request was stopped during generation with no
assistant history/proposal. Button-to-`cancel()` return was 0.1 ms in the preview
case. That is **not** evidence of the 300 ms acoustic playback-stop target; actual
stop sound and false-cutoff/missed-interruption rates remain unmeasured.

A locally generated Windows SAPI WAV (mono s16le16k) was decoded directly and
streamed through the actual authenticated loopback WebSocket: 46 frames, 41
transcript events, exact recognized words `hello vance tell me a short story about
the moon`. It is synthetic clip evidence, not an owner microphone test. Raw human
audio was not recorded/transmitted. The fixture WAV/reports are ignored private
lab artifacts. Hume was off throughout.

Recovered failures: initial voice enumeration disabled playback even after voices
loaded; fixed and exercised in Chrome and JS tests. A Windows test cleanup race
was fixed with an explicit handler-idle signal. Optional `waiting` can precede a
new turn while the previous worker exits; tests account for that documented status
without allowing duplicate turns. Build without isolation failed because the
existing environment lacks `bdist_wheel`; the normal isolated wheel build passed.

## Verification and remaining gate

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python -m mypy prototype/imperium/pilot/local_voice.py prototype/imperium/pilot/voice_conversation.py prototype/imperium/pilot/reasoning.py
.\.venv\Scripts\python -m ruff check prototype/imperium/pilot prototype/tests/test_pilot_*.py ops/prepare_voice_lab.py ops/probe_voice_lab.py
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m pip wheel --no-deps --wheel-dir .vance/dist .
```

Full portable regression: **286 collected; 284 passed, two opt-in scheduler skips**.
The 12 new Python tests cover actual WebSocket auth/origin/host, late capture,
prefix acknowledgments, Unicode, stale/duplicate playback, cancellation,
correction, exact proposals, revoked/expired access and deletion. The original
Twilio voice and reasoning tests also pass after extraction. New/changed reasoning
and voice modules pass targeted mypy. Whole-package mypy still has 57 existing
errors across the same six files; it is not green.

`ops/test_voice_lab.mjs` passes nine JS contract groups using the provided Node
runtime (also runnable with a local `node ops/test_voice_lab.mjs`). They cover local
voice loading/selection, immediate cancel before network, old-event fences,
Unicode/played chunks and 44.1/48 kHz stateful capture alignment. These are VM
contract tests, separate from the actual Chrome observations. The built wheel's
modules and all three static assets were compared to the source bytes.

`ops/probe_voice_lab.py --url-file <private-session.url> --synthetic-audio <fixture.wav>
--output <new-report.json>` reproduces the local clip/protocol probe. It waits
for offline recognition to be ready, measures Finish to the final reviewable
transcript, and times the exact Friend style preview. It works with
`./ops/vance-voice-lab.ps1 -FixtureAccount -NoModel` and takes the lab's one-use
link. Use a synthetic clip. The probe records no live microphone audio.

Next: actual owner mic/listening scenarios and acoustic timing, live acceptance of
the correction contracts, useful work/tool waits while talking, richer local voice
delivery and Hume fixture attachment/evaluator-blinded comparison. A full owner
call and matching follow-up text remain gated on verified transport and current
approvals. The original uncertain SMS and outbound403 are unchanged. No batch is
accepted complete. Commit/remote checkpoint is recorded in `../PROJECT_STATE.md`.

## Official references and asset pins

- [Vosk installation](https://alphacephei.com/vosk/install),
  [official model list](https://alphacephei.com/vosk/models): small US English0.15,
  Apache2.0, official archive 41,205,931 bytes;
  SHA256 `30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498`.
- [Vosk PyPI release](https://pypi.org/project/vosk/0.3.45/): Windows x64 wheel
  SHA256 `6994ddc68556c7e5730c3b6f6bad13320e3519b13ce3ed2aa25a86724e7c10ac`.
- [Web Speech API](https://webaudio.github.io/web-speech-api/): localService,
  cancel, synthesis events and character indices. Browser support/voice behavior
  remains an observed property of this host, not a cross-platform guarantee.
