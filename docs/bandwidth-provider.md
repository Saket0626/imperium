# Bandwidth Build pilot

## Keep literal punctuation in verified receipts

Verified Google replies and journal-backed work status can use printable
trial-compatible ASCII directly. The sender still counts GSM-7 units,
reserves the trial prefix and saves each numbered part before dispatch.
Quotes around a Calendar title or Gmail subject now appear as ordinary
quotes in the outbound `text` field. Non-ASCII text, controls and the
backtick still use reversible escapes. Native text keeps its original
channel formatting. Exact reviews keep their existing reversible encoding
and delivery requirements. Previously queued parts use their saved bodies.

The signed phone fixture reproduced the defect on the previous package.
The JSON-decoded provider request still contained literal backslashes
around the title. The fixture now records each outgoing message and builds
the Calendar outcome from parts linked to the Calendar action. The
approval acknowledgment was already a separate text. Signed mail tests
compare the exact quoted subject on the wire and confirm the fixture Sent
record and original approval payload.

The native Windows speech replay waited for a fresh Friday approval,
verified one fixture Calendar write and emitted the separate approval
acknowledgment and both numbered result parts. The result kept the exact
title and 3–4 p.m. Central window. It verified four local response openings
after the interrupted initial review. The proof is the signed local
carrier fixture. The real Build send still needs authorization for the
saved HTTP 403 before an owner handset replay. Owner runtime disabled, $0.

The final package passed 548 messaging, Google and policy tests plus three
signed phone correction cases. All 160 packaged runtime files matched the
checkout. Lint, formatting, targeted typing, compilation and dependency
checks passed. The replay's private evidence file is
`.vance/literal-google-calendar-final.json`.

[Bandwidth Build message limits](https://dev.bandwidth.com/docs/messaging/build-free-trial/#free-trial-message-rules).

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/literal-google-notice-final
$wheel = (Get-Item .vance/wheels/literal-google-notice-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_receipts test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_privacy test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_context_handoff
& $python -m unittest -q -k streamed_correction_clears_playback -k streamed_correction_and_calendar_receipt -k streamed_correction_after_backchannel test_pilot_bandwidth_voice
& $python -u ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
```

## Recover a recorded throttling refusal after worker loss

If a worker exits after recording exactly one HTTP 429 for its authorized
SMS attempt, VANCE can put the same task back in the outbox. Its next due
time respects both the saved provider deadline and the normal backoff.
The three-attempt cap, route, contact policy, review and expiry checks
still apply on dispatch. A cancelled review, expired task or owner STOP
prevents a retry. A callback that conflicts with the recorded refusal keeps the
operation uncertain. An older attempt without the recorded POST boundary
or with ambiguous response evidence stays uncertain. [Bandwidth Messaging errors](https://dev.bandwidth.com/docs/messaging/errors/#http-status-codes)

The configured fixture cut the first worker off after it saved the refusal
for the final part of a Gmail review. Before the deadline it made zero
retry requests. At the deadline the recovered worker submitted that exact
part once. It still needed a matching authenticated delivery callback
and fresh owner approval. The fixture mailbox received the exact reviewed
recipient, subject and body once despite duplicate delivery and approval
events. The conflict cases retired the replay even when a terminal receipt
arrived after recovery, and the no-header case stopped at three attempts.

A separate Python child exited with code 7 immediately after its response
transaction committed. Both packages used the same disposable account and
fixture provider. The previous wheel left the task uncertain. The updated
wheel restored the queue, made zero pre-deadline requests and submitted one
retry at the deadline. Evidence is in the private
`.vance/bandwidth-throttled-process-{baseline,candidate}.json` reports.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$old = (Get-Item .vance/wheels/bandwidth-retry-after-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$old;$parser;prototype/tests;ops"
& $python -m unittest -v -k recover_bandwidth_rate_limit test_pilot_bandwidth_integration
& $python .vance/probe-429-worker-loss.py --baseline

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-throttled-recovery-final
$wheel = (Get-Item .vance/wheels/bandwidth-throttled-recovery-final/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_service test_pilot_draft_review test_pilot_reply_evidence test_pilot_number_verification test_pilot_readiness
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_privacy test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions test_pilot_google_review test_pilot_google
& $python -m unittest -q -k sms -k exact_review -k streamed_correction -k work_status test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -m unittest -q -k recover_bandwidth_rate_limit -k recorded_response_controls -k retry_after_date -k expiry_after_rate_limit -k bandwidth_first_attempt_worker_loss test_pilot_bandwidth_integration
& $python .vance/probe-429-worker-loss.py --candidate
```

The related packaged suites passed 716 tests, including 14 signed phone
cases. The added expiry and signed STOP control brings the distinct total
to 717. All ten focused recovery checks passed three final repeat runs.
Ruff, formatting, targeted Mypy, compilation and dependency checks passed.
All 160 runtime files matched the wheel. The owner task stayed disabled,
the protected journal matched its hash, and spending was $0. Live handset
acceptance still needs Bandwidth outbound authorization for the saved 403.

## Respect the provider's retry time after throttling

If a Bandwidth SMS submission returns HTTP 429 with a valid `Retry-After`,
VANCE records the deadline and applies it to SMS using that provider account.
The header may be a delay in seconds or an HTTP date. The transport retains
the normalized deadline and the bounded request correlation in the local
journal. The original `Retry-After` text stays out of the journal. The account
deadline and response evidence commit together. The longest still-active deadline holds
across worker restart. [HTTP Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#name-retry-after)
· [Bandwidth rate limits](https://dev.bandwidth.com/docs/messaging/rateLimits/)

The worker checks the deadline during preparation and again before the
configured transport authorizes its POST. If the account is throttled
during OAuth, it returns the unused reservation and queues the task until
the deadline. A separate provider account can still prepare its own messages.
Existing expiry, approval, delivery and conflicting-callback rules still
apply. An absent, past or malformed deadline keeps the existing backoff.
An HTTP 429 is a rejected submission, and a wait never verifies delivery.
[Bandwidth Messaging errors](https://dev.bandwidth.com/docs/messaging/errors/#http-status-codes)

The previous package scheduled a retry two seconds after an HTTP 429 even
when the fixture asked for 45 seconds. It also issued a new POST in the test
that recorded throttling during another message's OAuth exchange. The updated
package sent neither queued task early. At 45 seconds both eligible messages
were submitted once to the fixture. Matching authenticated callbacks marked
them delivered, including on duplicate intake. The legacy HTTP-date fixture stopped
the worker after the response was recorded without a saved POST authorization.
On reopen the original operation stayed uncertain,
the waiting message expired before its send time and the independent account
was eligible to prepare. These checks use synthetic HTTP responses.
A disposable journal created by the previous wheel reopened with its original
fallback retry time and no new pacing deadline.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$old = (Get-Item .vance/wheels/confirmed-mail-address-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$old;$parser;prototype/tests;ops"
& $python -m unittest -v -k bandwidth_retry_after test_pilot_bandwidth_integration

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-retry-after-final
$wheel = (Get-Item .vance/wheels/bandwidth-retry-after-final/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k bandwidth_retry_after test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_service test_pilot_profiles test_pilot_draft_review test_pilot_reply_evidence test_pilot_number_verification test_pilot_readiness
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_privacy test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions test_pilot_google_review
& $python -m unittest -q -k sms -k exact_review -k streamed_correction -k work_status test_pilot_bandwidth_voice.BandwidthVoiceTests
```

All 660 related packaged tests passed, including 14 signed phone cases.
The four focused cases passed three final repeated runs. All 160 runtime
files matched the wheel. Ruff, formatting, compilation, dependency and
four-file Mypy checks passed. `engine.py` retained its existing `isinstance`
typing diagnostic in both the previous and updated source. The protected
owner files and journal matched their recorded hashes. Owner runtime disabled, $0.

The browser access host was unavailable during the read-only dashboard check.
The last signed-in observations remain the latest dashboard evidence, and the
saved outbound HTTP 403 still needs a Bandwidth determination for this free
route. No live SMS or provider change occurred. [Build trial prerequisites](https://dev.bandwidth.com/docs/messaging/build-free-trial/)

## Match an early callback to the accepted message

After the configured SMS request passes its final dispatch check, the
callback handler can hold terminal evidence for up to four distinct native
message IDs on that attempt while the response is pending. The worker
applies only the receipt for the ID in the validated HTTP 202 response.
Recovery after worker exit uses the same ID and attempt. If the response
is ambiguous and held IDs disagree, the exact review remains undelivered
for approval purposes. The read-only journal flags conflicting candidate
IDs without choosing a delivery status. A provider receipt and physical
handset observation remain separate evidence. [Bandwidth Build response
and callback contract](https://dev.bandwidth.com/docs/messaging/build-free-trial/).

The `6138e75` package discarded a matching receipt when another native
ID arrived first. Under a fixture HTTP 500 it applied the first of the
competing receipts. The updated WSGI and mounted worker fixtures checked
the matching receipt in both callback orders and after lease recovery.
A fresh SMS approval after the matched final review part produced one
verified Gmail fixture send with the reviewed recipient, subject and body.
The delivered fixture reply distinguished Gmail Sent confirmation from
recipient delivery.
The ambiguous response stayed uncertain across reopen and callback
redelivery, and no approval could queue the action. The fixture sent one
POST for the final review part in each case. Legacy single-receipt,
definite rejection, 429, duplicate and expiry behavior also passed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-receipt-selection-final
$wheel = (Get-Item .vance/wheels/bandwidth-receipt-selection-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k keeps_the_matching_early -k conflicting_early_ids -k validated_acceptance_recovers -k different_id_cannot_override -k concurrent_conflicting_callbacks test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_service test_pilot_profiles test_pilot_profile_threads test_pilot_reply_evidence test_pilot_number_verification test_pilot_readiness
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_privacy test_pilot_company_controls test_pilot_revisions test_pilot_google test_pilot_google_review test_pilot_context_handoff test_pilot_receipts
& $python -m unittest -q test_pilot_bandwidth_voice
```

The package passed 815 tests, including 210 in the Bandwidth voice suite.
All five focused tests passed in four packaged runs. Ruff, targeted typing,
compilation and dependency checks passed, and all 160 wheel paths matched
source. The local record is `.vance/bandwidth-receipt-selection-evidence.json`.
The packaged read-only trace confirmed the existing outbound HTTP 403 and
saved correlation, with no accepted native ID or callback. The earlier
uncertain probe and owner database were preserved. Bandwidth still needs to
confirm free-trial send authorization using the saved request ID, followed by
a distinct authorized handset test. Owner runtime disabled, $0.

## Require a recorded send before accepting review delivery

The configured Bandwidth worker records the attempt reservation in
the same transaction that moves the SMS into the issuing stage. The
final dispatch check records authorization after OAuth and before the
message POST. A terminal callback for an attempt with only a
reservation is refused. A handoff callback for that attempt contributes
no evidence. The existing handling for evidence that conflicts with a
prior HTTP 429 still retires that retry.

If the worker lease expires before the final check, recovery records
a failed request that never started, releases that attempt's unused
reservation and leaves the exact review unapproved. If the
request was authorized and its response is ambiguous, an authenticated,
matching delivery can still settle it. Records created before the
reservation marker keep their existing receipt rules.

The `e53aab5` baseline accepted a callback during OAuth and marked
the final part of a Gmail review delivered after an ambiguous HTTP 500.
It also accepted a late callback after a worker exited before the POST.
In the updated fixture, a text approval sent before valid delivery
stayed ineffective even when the worker processed it later. A fresh
approval after authenticated delivery sent one exact message to the
fixture mailbox. The interrupted-worker case made zero SMS POSTs and
kept the action proposed after reopening.

The final wheel passed 514 targeted tests. The two first-attempt cases
also passed three repeated packaged runs. Ruff, compilation, dependency
checks and targeted typing of the store and configuration passed.
Engine typing reported the same existing diagnostic in both builds.
All 160 packaged runtime files matched source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-first-request
$wheel = (Get-Item .vance/wheels/bandwidth-first-request/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_service test_pilot_profile_threads
& $python -m unittest -q test_pilot_privacy test_pilot_messages test_pilot_rbm_runtime test_pilot_revisions test_pilot_google_review test_pilot_google test_pilot_context_handoff test_pilot_reply_evidence
& $python -m unittest -q -k exact_review -k streamed_calendar_result -k handoff -k review_crossing -k delivery test_pilot_bandwidth_voice
```

The local evidence index is `.vance/bandwidth-first-request-evidence.json`.
The owner runtime stayed disabled. The previous outbound 403 and
uncertain setup message still need provider evidence. Spending was $0.

## Check account-level HTTP Messaging access without sending

The `bandwidth-sms-access-check` command now reports whether `HTTPV2`
appears in the account product catalog when `--read-products` is used.
The optional `--read-http-feature` flag separately reads the account's
HTTP Messaging settings. On success it reports whether Bandwidth provided
a default proxy ID and keeps the ID out of the result. A denial keeps its
HTTP status and bounded request correlation. Invalid settings remain
unavailable. These are provider diagnostics, never send authority or
handset delivery proof. [Bandwidth Numbers API reference](https://dev.bandwidth.com/apis/numbers-apis/numbers/)

At 16:33 UTC on November 22, the existing trial credential read the
Messaging application, number assignment and account product catalog
with HTTP 200. The catalog listed both SMS and HTTP V2. The new account
HTTP Messaging settings read returned 403, as did the account Messaging
settings and location SMS feature. The provider still needs to confirm
the existing Build number's SMS enablement and the minimum permission
for the saved outbound 403. The new request ID is in the private support
draft. [Build trial requirements](https://dev.bandwidth.com/docs/messaging/build-free-trial/)
· [Messaging HTTP errors](https://dev.bandwidth.com/docs/messaging/errors/#http-status-codes)

The live run used one OAuth exchange and eight GETs. It preserved the
owner journal and authenticated inbound evidence. No SMS was submitted,
and no settings, roles or billing changed. Owner runtime disabled, $0.

The November 22 recheck at 18:24 UTC reproduced the four HTTP 200 reads
and four HTTP 403 reads with one OAuth exchange. The product catalog
still lists SMS and HTTP V2. Access to the existing number's SMS settings
and account HTTP Messaging settings still needs provider confirmation.
The correlation IDs are in the private support draft. Owner runtime
disabled, $0.

At 02:32 UTC on November 23, the same read-only command on `0e33706`
confirmed the same four successful reads and four denials. The local
journal still held authenticated inbound proof. The provider's settings
are the unresolved point for the existing number and credential. The
private readout retains the new correlations. There was no submission,
route activation or spending.

All 865 distinct packaged tests passed. The seven focused tests passed
four packaged runs, including the denied and malformed response cases.
All 158 packaged runtime files matched source. Ruff, targeted typing,
compilation and dependency checks passed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/gmail-recovery-candidates/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v -k sms_access_uses_one -k sms_access_reads_account_http -k sms_access_check_reports_saved test_pilot_bandwidth test_pilot_bandwidth_integration

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-http-access
$wheel = (Get-Item .vance/wheels/bandwidth-http-access/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k sms_access test_pilot_bandwidth test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_calendar_plan test_pilot_receipts
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q -k status -k exact_review -k google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification test_pilot_readiness
$env:PYTHONPATH = $wheel
& ./ops/vance-local.ps1 -PilotArguments @('bandwidth-sms-access-check','aarav','--read-products','--read-http-feature')
```

## Preserve the documented submission rejection type

The outbound attempt journals the HTTP status and correlation before
reading its body. For the documented JSON error types paired with
400, 401, 403 and 415, the read-only trace can also show
`submission.provider_error_type`. The bounded parser drops mismatched
and invalid values, duplicate fields and oversized responses. The
journal omits descriptions and raw response data. An optional body or
diagnostic write failure leaves the saved HTTP rejection intact.
[Bandwidth Messaging HTTP errors](https://dev.bandwidth.com/docs/messaging/errors/#http-status-codes).

The trace binds the type to the same saved attempt, after its unique
HTTP response, with the exact status. An extra record from another
attempt or status is ignored. Conflicting records for the same response
leave the optional type unknown. The 403 review fixture retained
`forbidden` and its request correlation, made one outbound POST and
refused a later delivery callback. Google approval stayed proposed.
The local journal command made no provider call and left the database
unchanged. The prior wheel omitted the types. Older journal entries
continue to report their saved status and correlation.

The fresh owner preflight matched the Messaging application, account
location, assigned number and account products. Account Messaging
settings, general number details and location SMS feature reads still
returned 403. The existing Chrome window title showed Bandwidth sign-in. The
original uncertain SMS journal and later outbound 403 were unchanged.
The diagnostic performed one OAuth exchange and seven GETs. Owner
runtime disabled, no outbound submit or provider setting change, $0.
The next step is an account-specific Bandwidth answer on outbound SMS
enablement and minimum API access under the existing trial. The private
support draft has the saved denial and new read correlations.
[Bandwidth Build trial](https://dev.bandwidth.com/docs/messaging/build-free-trial/).

All 644 distinct packaged tests passed. The four focused checks passed
four additional runs. All 158 runtime paths matched source. Ruff,
formatting, compilation and dependency checks passed. The two-module
mypy comparison reproduced the same five existing CLI diagnostics.
Evidence is indexed in `.vance/bandwidth-rejection-type-evidence-index.json`.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/crew-link-restart/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v -k submission_error_type -k 403_during_an_exact_review test_pilot_bandwidth test_pilot_bandwidth_integration

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-rejection-type
$wheel = (Get-Item .vance/wheels/bandwidth-rejection-type/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k submission_error_type -k 403_during_an_exact_review -k keeps_local_403 test_pilot_bandwidth test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_number_verification test_pilot_service
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_revisions test_pilot_presence test_pilot_company_controls test_pilot_context_handoff
& $python -m unittest -q test_pilot_bandwidth_voice
& ./ops/vance-local.ps1 -PilotArguments @('bandwidth-sms-access-check','aarav','--read-products')
```

## Stop a retry on conflicting delivery evidence

Bandwidth reports delivery and failure through separate outbound
callbacks that carry the message ID and operation tag. The pilot now
uses either SMS callback to stop a retry when the latest recorded
submission returned HTTP 429 and the new claim has yet to pass the
final dispatch check. This also works when the handoff callback is
absent. [Bandwidth callback fields](https://dev.bandwidth.com/docs/messaging/webhooks/#callback-parameters)

The callback and retry retirement are recorded in one transaction.
The operation stays uncertain. The trace shows the HTTP 429,
correlation, source attempt when it differs from the latest worker
claim, and the callback with `stage: conflict`. An exact duplicate
is acknowledged without another state change. The callback supplies
no accepted provider ID or approval. The Gmail fixture's 9902 stayed
uncertain across restart and left the action proposed.

The previous wheel refused the callback while waiting and after
claim. It made a second SMS POST in the OAuth fixture. Each updated
fixture made one total SMS POST and none after reopening. A control
where the second request had already been authorized kept its own
acceptance and required the new provider ID for delivery. An
unauthenticated callback and a callback from the wrong channel
could not stop the retry.

The saved owner result was unchanged. It remains HTTP 403 with no
accepted native ID or handset proof. Bandwidth still needs to confirm
outbound SMS access and eligibility for the existing trial using
that correlation. Owner task disabled. No live requests or spend.

All 589 distinct packaged tests passed across the four groups below.
The 18 focused checks passed on four repeats. Ruff and mypy passed on
the changed runtime files. All 158 packaged runtime files matched
source. Compilation and dependency checks passed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-terminal-retry
$wheel = (Get-Item .vance/wheels/bandwidth-terminal-retry/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k bandwidth_handoff -k bandwidth_transport_handoff -k terminal -k local_sms_journal -k rate_limit test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_number_verification test_pilot_service
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_revisions test_pilot_presence test_pilot_company_controls test_pilot_context_handoff
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m imperium.pilot.cli --config pilot.local.json bandwidth-sms-check aarav --outbound-task $taskId --journal-only
```

Evidence is indexed in `.vance/bandwidth-terminal-retry-evidence-index.json`.

## Fence a retry after the worker claims it

After a Bandwidth SMS receives HTTP 429, a signed single-segment
handoff can stop the retry even after a worker claims it or starts
OAuth. The handoff transaction looks for the last journaled request
attempt and its exact 429. If the current lease has yet to pass the
final dispatch check, the transaction clears that lease, releases any
unused SMS quota reservation and leaves the operation uncertain. A
duplicate handoff or a terminal callback cannot turn this conflicting
evidence into an accepted message or unlock a reviewed action.

The final dispatch check records `request-authorized` in the same
transaction as the permission check, after OAuth and before the SMS
transport call. Once that transaction commits, the new request may
already have left. It keeps its own acceptance and receipt handling.
In the control fixture, the new request was delivered only after the
callback matched the new accepted ID.

The read-only trace keeps the worker claim in `attempt` and points
to the earlier HTTP 429 and its correlation with `submission_attempt`.
The two regression cases each made one SMS POST total and no further
POST after reopening. The prior wheel made a second POST in both.
The control made one POST for each authorized attempt.

The owner journal matched the saved 403 exactly. No live provider
requests were made. The owner task stayed disabled and the cost was
$0. Bandwidth still needs to confirm outbound access and SMS
eligibility for the existing trial number using the 403 correlation.

All 584 distinct packaged tests passed across the four groups below.
The six focused checks passed on four repeats. Ruff and mypy passed for
the changed runtime modules. All 158 packaged runtime files matched
source. Compilation and the dependency check passed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-retry-boundary
$wheel = (Get-Item .vance/wheels/bandwidth-retry-boundary/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k bandwidth_handoff -k bandwidth_transport_handoff -k configured_dispatch_rechecks -k local_sms_journal test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_number_verification test_pilot_service
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_revisions test_pilot_presence test_pilot_company_controls test_pilot_context_handoff
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m imperium.pilot.cli --config pilot.local.json bandwidth-sms-check aarav --outbound-task $taskId --journal-only
```

Evidence is indexed in `.vance/bandwidth-retry-boundary-evidence-index.json`.

## Distinguish downstream handoff from delivery

Bandwidth's `message-sent` reports that Bandwidth passed a message downstream.
The receipt has its own meaning before final delivery. The older
`message-sending` event has a separate contract and remains ignored in the
SMS trace. [Bandwidth callback announcement](https://www.bandwidth.com/support/en/articles/15606778-changes-to-message-delivery-callbacks-and-dlr-wait-time)

An authenticated, single-segment Bandwidth SMS handoff now records the
current operation, attempt and native message ID. The read-only trace
shows `transport_handoff` only once that ID matches the saved result.
It includes local receipt time and, when available, the provider event
time. Early observations are bounded and duplicate callbacks keep the
first recorded time. A matching handoff can arrive after final delivery.
It leaves the final delivery result and exact approval requirements in
place.

An early handoff conflicting with HTTP 429, or one arriving while
that attempt is waiting to retry, stops the automatic retry. The trace
shows `unconfirmed_transport_handoff` and the HTTP 429, with the task
uncertain. It supplies no accepted ID, delivery or approval. The two
rate-limit fixtures each made one provider POST and no repeat after
reopening the journal. A definite 403 remained failed despite an early
callback.

The early, late and duplicate callback fixtures verified exact binding
and unchanged approval eligibility until final delivery. The owner
journal returned the same saved HTTP 403 with its private correlation.
It had no accepted native ID, callback or handoff. The owner service
stayed disabled. There were no live provider requests and spending was
$0. The next live step is for Bandwidth to confirm outbound access and
SMS eligibility for the existing trial number using the saved 403
correlation. Use a distinct approved handset probe once the route can
be exercised within the $0 budget.

All 583 distinct packaged tests passed across four groups. The four
focused checks passed on four repeats. Ruff, formatting, compilation
and dependency checks passed. All 158 packaged runtime files matched
source. The broader mypy check reproduced the prior wheel's diagnostic
at `engine.py:79`. The other three changed runtime modules passed mypy.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-transport-handoff
$wheel = (Get-Item .vance/wheels/bandwidth-transport-handoff/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k bandwidth_transport_handoff -k early_bandwidth_handoff -k handoff_conflicting -k local_sms_journal test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_number_verification test_pilot_service
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_revisions test_pilot_presence test_pilot_company_controls test_pilot_context_handoff
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m imperium.pilot.cli --config pilot.local.json bandwidth-sms-check aarav --outbound-task $taskId --journal-only
```

Evidence is indexed in `.vance/bandwidth-transport-handoff-evidence-index.json`.

## Retain the carrier cause in the read-only callback trace

The SMS journal reports an optional `callback.provider_error_code`
when the exact current attempt has a held or applied callback with a
known native code. A code must fit the permitted numeric range and the
recorded outcome. The trace omits descriptions and message text. Older
applied rows can recover their cause from a matching current task result
when the saved native message ID and terminal state are present.

Bandwidth uses 9902 when the delivery receipt expires. The trace
shows that as an uncertain callback with its native cause. A later
matching delivery supplies the current callback outcome and leaves the
past expiry in the private task evidence. A definitive failure such as
the 4404 fixture reports undelivered with its code. The code provides
diagnostic evidence and grants no approval or retry authority.
[Bandwidth Messaging errors](https://dev.bandwidth.com/docs/messaging/errors/).

Bandwidth announced that final callbacks may arrive up to 73 hours
after submission. The operation can reconcile a matching late receipt
while the expired action review keeps its original deadline.
[Bandwidth delivery callback announcement](https://www.bandwidth.com/support/en/articles/15606778-changes-to-message-delivery-callbacks-and-dlr-wait-time).

The earlier wheel omitted the code for a held failure and an applied
expiry. The current package exercised both, recovery of a held expiry
after a worker exited, an older applied row and a matching late
delivery. The exact action review stayed blocked during uncertainty.
Every journal read left the fixture DB byte-for-byte intact.

The owner recheck still shows one attributable HTTP 403 with a request
correlation, with no message ID or callback. The Build credential
read the application, assigned location, scoped number and product
catalog. The account Messaging settings, general number details and
location SMS feature each returned 403. The existing browser window
showed Passport sign-in. The saved inbound route proof remains, the
public origin is unset and the SMS allowance is zero. The existing
private support draft contains the exact refusal and fresh correlations.
The next dependency is a Bandwidth determination of SMS enablement and
the minimum outbound access for the existing trial number.
[Bandwidth Build trial prerequisites](https://dev.bandwidth.com/docs/messaging/build-free-trial/) ·
[Bandwidth support intake](https://www.bandwidth.com/support/en/articles/12988357-bandwidth-s-new-support-experience-faq).

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-receipt-reason
$wheel = (Get-Item .vance/wheels/bandwidth-receipt-reason/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k expired_delivery_receipt_blocks -k definite_failure_retains -k local_sms_journal -k held_receipt_expiry -k validated_acceptance_recovers_after_exit test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_number_verification test_pilot_service
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_revisions test_pilot_presence test_pilot_company_controls test_pilot_context_handoff
& $python -m unittest -q test_pilot_bandwidth_voice
$freshReport = '.vance/NEW-bandwidth-access-check.json'
& pwsh -NoProfile -Command "& './ops/vance-local.ps1' -PilotArguments @('bandwidth-sms-access-check','aarav','--read-products')" > $freshReport
& $python -m imperium.pilot.cli --config pilot.local.json bandwidth-sms-check aarav --outbound-task $taskId --journal-only
```

The original uncertain probe and owner database were preserved.
The two read-only access checks each used one OAuth exchange and seven
GETs. The owner service stayed disabled and spending was $0.

All 580 distinct packaged tests passed. The five focused checks passed
four packaged runs. Lint, formatting, targeted typing, compilation and
dependency checks passed. All 158 runtime files matched the wheel.
Evidence is indexed in `.vance/bandwidth-receipt-reason-evidence-index.json`.

## Recheck the original probe without a message ID

`bandwidth-sms-check <account> --probe-journal <private-file>` uses the saved
timestamp from the legacy uncertain probe. It queries the configured owner
route for outbound SMS received from five seconds before through sixty seconds
after that timestamp. It reads the account journal in SQLite read-only mode and
reports sanitized metadata from one API page. No message body, phone number,
candidate ID or local operation ID appears in the report. The report exposes
the request correlation when Bandwidth supplies one. [Bandwidth message-log guide](https://dev.bandwidth.com/docs/messaging/getMessage/)

A lone matching record is a candidate. Multiple rows, missing pages, wrong
routes and records outside the window cannot identify the original probe.
Even if Bandwidth labels a candidate `DELIVERED`, the local probe remains
uncertain and approval and delivery records stay unchanged.

On November 22, 2026, the packaged command received HTTP 200 with zero rows
for `2026-11-16T18:46:14.799Z` through `2026-11-16T18:47:19.799Z`. The
response had no saved request correlation. The database, private probe and
local configuration matched their pre-read hashes. There was no handset
confirmation. The separate welcome send still has a saved HTTP 403 and a
private request correlation. Use that correlation to confirm the minimum
outbound access and SMS eligibility for the existing free trial number
before a distinct owner handset test. The owner runtime stayed disabled.
There were zero sends and $0 spent.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-probe-window
$wheel = (Get-Item .vance/wheels/bandwidth-probe-window/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k probe_window -k legacy_probe -k exact_message_log test_pilot_bandwidth test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_number_verification test_pilot_context_handoff test_pilot_service
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q -k handoff -k private -k rcs test_pilot_bandwidth_voice
& ./ops/vance-local.ps1 -PilotArguments @('bandwidth-sms-check', '<account>', '--probe-journal', '<private-file>')
```

The provider fixtures exercised empty, single, duplicate, incomplete,
paginated, mismatched and forbidden results. The integration fixture verifies
private-file and database preservation. A stale RCS regression assertion
reproduced on the prior wheel. It now checks that Google setup remains
cancellable and that revoking the grant still results in zero connector writes.
There were 473 distinct passing packaged tests, including 36 phone-group
cases. All four focused tests passed four runs. The wheel matched all 158
runtime files. Lint, formatting, adapter typing, compilation and dependency
checks passed. The CLI had the same five typing diagnostics as the prior wheel.
Local runs and hashes are indexed in `.vance/bandwidth-probe-window-evidence-index.json`.

## Preserve a definite rejection during worker recovery

Recovery reads the exact Bandwidth attempt from the journal. An
unambiguous final rejection restores the same failure that the
adapter would have reported. HTTP 402 keeps its credit-exhaustion
reason. A response arriving after erasure fenced a running lease
can still record the failure and let that erasure complete. A held
delivery event cannot override the rejection. Conflicting recorded
HTTP statuses leave the attempt uncertain and block callback
settlement. A nondefinitive response retains the existing receipt
reconciliation path.

The prior build left four definite rejection cases uncertain, and
a held callback incorrectly settled a fifth case with conflicting
403 and 500 records. The updated fixtures preserved the definite
failures, completed a local erasure after a late 403, and kept
conflicting evidence unresolved even after a later callback.
A separate HTTP 500 case still reconciled from an authenticated
delivery callback. Recovery made no additional sends.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-rejection-recovery
$wheel = (Get-Item .vance/wheels/bandwidth-rejection-recovery/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -v -k recorded_response_controls -k held_terminal_recovery -k definitive_bandwidth_response -k validated_acceptance -k configured_invalid_acceptance -k previous_rate_limit test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_bandwidth test_pilot_sms_parts test_pilot_number_verification test_pilot_context_handoff
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_service
& $python -m unittest -q -k handoff -k private -k rcs test_pilot_bandwidth_voice
```

The wheel passed 481 distinct tests, including 36 phone cases. All
eight focused tests passed four packaged runs. All 158 runtime files
matched source. Lint, formatting, targeted typing, compilation and
dependency checks passed.

The packaged journal-only command also read the owner's saved failure.
It found HTTP 403 and a recorded request correlation, with no accepted
message ID or handset-delivery proof. The database hash was unchanged.
The owner runtime stayed disabled and spending was $0. Live outbound
authorization on the existing trial remains the next carrier dependency.
Local evidence is indexed in
`.vance/bandwidth-rejection-recovery-evidence-index.json`.

## Recover a validated acceptance before task completion

The configured Bandwidth adapter records the accepted message ID for
the current attempt immediately after validating the exact HTTP 202
response. Validation checks the account route, application, recipient,
operation tag, text and segment count. On worker recovery, the journal
can restore that acceptance as submitted. A held callback settles
delivery only when it matches the recovered ID. An adapter response
that finishes after its lease expires uses the same recovery path.

The prior build lost the validated ID when the worker exited before
saving task completion. The updated fixtures recovered the accepted
ID after reopening, with no callback, a matching held callback, and
a held callback for another ID. A late response also resolved an
expired lease on the original attempt. A 202 containing different
text remained uncertain even with a signed callback for its candidate
ID. Each fixture made one POST. Recovery and duplicate callbacks
made no further sends.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-accepted-recovery
$wheel = (Get-Item .vance/wheels/bandwidth-accepted-recovery/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -v -k validated_acceptance -k configured_invalid_acceptance -k invalid_202_body -k held_terminal_recovery test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_bandwidth test_pilot_sms_parts test_pilot_number_verification test_pilot_context_handoff
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_service
& $python -m unittest -q -k handoff -k private -k rcs test_pilot_bandwidth_voice
```

The wheel passed 480 distinct tests, including 36 phone cases. All
six focused tests passed four packaged runs. All 158 runtime files
matched source. Lint, formatting, compilation and dependency checks
passed. Targeted typing passed for the adapter and store. The
configuration's method-assignment diagnostic also reproduced on the
prior package.

The HTTP responses and callbacks were fixtures. The owner runtime
stayed disabled, the original SMS journal was preserved and spending
was $0. The live test still needs Bandwidth outbound authorization
on the existing trial. Local evidence is indexed in
`.vance/bandwidth-accepted-recovery-evidence-index.json`.

## Inspect an unvalidated HTTP 202 candidate

`bandwidth-sms-check --outbound-task <id> --journal-only` can report an
`unvalidated_response_message_id` alongside the HTTP response. It
keeps `provider_message_id` reserved for a saved result. The candidate
needs one attributable 202 and a single-segment response object from
the same attempt. Conflicting callback IDs or duplicate response rows
leave it unresolved. Journal mode requires no provider credentials.

Omit `--journal-only` to check the saved ID or the eligible candidate
against the provider log. Candidate results require the route and SMS
metadata to match. The `receiveTime` must be within five minutes before
or 30 seconds after the local HTTP response timestamp.
A matching candidate is reported as `matched-candidate-log` with
`acceptance_verified` and `handset_verified` set to false. Bandwidth's
log omits the exact text. It cannot prove the copy reached the owner.
The command reads the journal without changing task, callback or
approval state. [Bandwidth message information](https://dev.bandwidth.com/docs/messaging/getMessage/).

The previous package stopped at `no-saved-message-id` for this case.
In the updated fixture, a provider row showed `DELIVERED` for the
candidate and VANCE kept the SMS uncertain. The Gmail action still
needed its delivered review. A missing or stale timestamp and a
mismatched recipient withheld provider status. Ambiguous local
candidates made no provider request.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-candidate-log
$wheel = (Get-Item .vance/wheels/bandwidth-candidate-log/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k invalid_202_body test_pilot_bandwidth_integration
& $python -m unittest -v -k ambiguous_or_conflicting_response test_pilot_bandwidth_integration
```

The source passed 97 tests and the exact wheel passed 286. Five focused
cases passed three additional runs. All 158 runtime files matched.
The read-only owner recheck found the original delivery still unknown
and the later HTTP 403 without a native ID, response candidate or
callback. The next provider step is to use the saved 403 correlation
to confirm SMS enablement and minimum outbound access on the existing
trial. The owner runtime stayed disabled, no live provider request was
made, and spending was $0. Local evidence is indexed in
`.vance/bandwidth-candidate-log-evidence-index.json`.

## Save validated acceptance before usage accounting

The adapter reads the HTTP 202 body before validating the application's
route, operation tag, exact text and segment count. That early journal
can hold a candidate ID. A 202 now needs a validated message ID saved on
the task before a terminal callback can settle delivery. An authenticated
early callback stays held until the adapter's result is available. An
unvalidated 202 stays uncertain, including after lease recovery. This
prevents an exact review from inheriting proof from a mismatched reply.

In the prior wheel, a matching signed callback marked an SMS delivered
even though the 202 response echoed different text. The fixed fixture
kept that SMS uncertain and the Gmail action proposed. Valid acceptance
now persists the ID and submission state before recording usage. A
child process that exited during usage accounting left one fixture POST
and a queryable 202, request correlation and native ID. Only the matching
callback settled it on reopen and its duplicate had no effect. A later
delivery after local receipt expiry can still settle an already validated
submission.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-validated-acceptance
$wheel = (Get-Item .vance/wheels/bandwidth-validated-acceptance/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k invalid_202_body test_pilot_bandwidth_integration
& $python -m unittest -v -k validated_acceptance test_pilot_bandwidth_integration
```

The source suite passed 96 cases and the exact wheel passed 285 distinct
cases. Three focused cases passed three repeats and all 158 runtime files
matched the wheel. The local evidence index is
`.vance/bandwidth-validated-acceptance-evidence-index.json`.

The read-only owner journal still shows one later attempt rejected with
HTTP 403, without a native ID or callback. The original probe remains
unknown. Carrier investigation must confirm that the trial number is
SMS-enabled and identify the minimum outbound access. The owner runtime
stayed disabled and spending was $0.
[Build trial requirements](https://dev.bandwidth.com/docs/messaging/build-free-trial/).

## November 22 read-only access checks

The configured Build credential still reads the SMS application,
dedicated number's location and account product catalog with HTTP 200.
The catalog lists Messaging and SMS. The general number read, account
messaging settings and matched location's SMS feature returned HTTP
403. The credential still shows an application role hint, and SMS
enablement for the number remains unverified. Bandwidth's public guide
describes a messaging 403 as denied API access. The provider needs to
identify the minimum grant and number eligibility for this account.
[Build SMS prerequisites](https://dev.bandwidth.com/docs/messaging/build-free-trial/)
· [Bandwidth messaging errors](https://dev.bandwidth.com/docs/messaging/errors/#http-status-codes)

The private support draft contains the fresh request IDs and the prior
send correlation. The owner route still has its saved authenticated
inbound challenge. The public origin is unset, the SMS allowance is zero,
and live outbound and handset acceptance remain open. This read changed
no provider configuration. The owner runtime stayed disabled and spending
was $0.

The 20:30 UTC recheck on November 22 reproduced four HTTP 200 and four
HTTP 403 results. The Messaging Application, its location link, the
number assignment at that location, and the account product catalog could
be read. The general number details, account Messaging settings, location
SMS settings, and account HTTP Messaging settings were denied. The
private support draft records the read-only correlations separately from
the original outbound rejection. There was no submission to retry.

At 20:58 UTC the same eight reads reproduced four HTTP 200 and four
HTTP 403 results. The verified inbound route remains in the owner
journal. The fresh read trace is attached to the private support draft.
No outbound SMS or provider settings change occurred.

## Read the local submission and callback trace

Use the exact outbound task ID to collect evidence from the local journal.
This works without a Bandwidth credential and opens the database read-only.
The output gives the current attempt, an attributable submission HTTP
status with allowed correlation fields, the saved native message ID when
present, and the callback stage and outcome. A callback can be held while
the POST is still in flight. An applied callback means its outcome made
it into the durable task state. Both use the local journal timestamp.
Set `$taskId` to the saved outbound task before running the command.

```powershell
./.venv/Scripts/python.exe -m imperium.pilot.cli --config pilot.local.json bandwidth-sms-check aarav --outbound-task $taskId --journal-only
```

Legacy one-attempt submissions can report an HTTP response without an
attempt field. A missing or ambiguous submission shows up as null.
Older terminal task states may lack a callback event. The trace omits
message content and phone numbers. Compare it with the provider log
when the task has a saved native ID. Record what appeared on the handset
separately. Bandwidth returns a message ID on acceptance and uses
callbacks for subsequent delivery status.
[Sending messages](https://dev.bandwidth.com/docs/messaging/createMessage/)
· [Message information](https://dev.bandwidth.com/docs/messaging/getMessage/).

The fixture saw a callback arrive before HTTP 202. The trace showed it
held with no saved native ID. It then showed an applied delivery for the
same attempt after acceptance. A callback duplicate left one applied
event. A retired attempt and an injected authorization field stayed out
of the trace. An older 403 journal showed its HTTP status and one
correlation, without a callback or native ID.
The source passed 165 tests, the exact wheel passed 225, and all 158
packaged runtime paths matched source. Commands, wheel hash and the
current read summary are recorded in
`.vance/bandwidth-sms-journal-evidence-index.json`.

The current owner recheck again found HTTP 200 for the application,
location association and account product catalog, and 403 for messaging
settings and the location SMS feature. The existing inbound challenge
is saved locally. The provider's inbound log read returned no rows.
The owner journal trace verified that the saved welcome's one attempt
recorded HTTP 403 and one correlation. The original uncertain probe
and owner configuration remained intact. The owner runtime stayed
disabled. There were no new sends, calls, account changes or spending.
The next live dependency is confirmation of SMS eligibility on the
number and the minimum grant for its existing free Build trial.
[Build trial requirements](https://dev.bandwidth.com/docs/messaging/build-free-trial/)
· [Messaging HTTP errors](https://dev.bandwidth.com/docs/messaging/errors/).

### Read one handset turn and its related SMS parts

Use the saved Bandwidth receipt ID for the original inbound request
or correction. The report includes its local processing state, any
action it created, and the local journal for each outbound part tied
to the turn or that action. A verified Google receipt is reported
separately with its retrieval time. A later approval can update the
action and its result parts in this same report. The option reads a
single local database snapshot without contacting a provider or
opening the writable store.

```powershell
$env:PYTHONPATH = 'prototype'
./.venv/Scripts/python.exe -m imperium.pilot.cli --config pilot.local.json bandwidth-sms-check aarav --inbound-event $receiptId
```

The report omits message and receipt content, phone numbers and
recipient addresses. It checks the current account epoch and withholds
the trace if a related record is marked for erasure. Record handset
observation separately from a signed delivery callback.

The signed handset fixture reported every part of the corrected Gmail
request, its authenticated delivery callback and the verified Google
receipt. A separate uncertain action showed no Google verification.
The check refused an unauthenticated event, an action marked for
erasure and a turn from a retired Google connection epoch. The fixture
verified no provider client or writable store was opened. All 189
packaged Bandwidth, number-verification and SMS-part checks passed.
Lint, targeted typing, dependency checks and all 160 runtime file
comparisons passed. Owner runtime disabled, $0.

## Compare the provider callbacks with the configured VANCE routes

`bandwidth-sms-access-check` compares the application's inbound and
outbound callback URLs with the same account route VANCE registers. It
reports the match for each direction when a local HTTPS origin is configured.
`bandwidth-voice-check` compares the number's attached application with the
configured Voice application and checks its Initiate and Disconnect paths
and POST methods. Both reports omit callback URLs, application IDs and
credentials. Missing provider URL evidence remains unknown. The comparisons
use the existing provider reads. Reachability and callback authentication
still require a bounded live test.
[Bandwidth application configuration](https://dev.bandwidth.com/docs/account/applications/).

Source checks passed 127 tests and the exact wheel passed 168. Synthetic
cases covered the matching paths, an unrelated HTTPS host, a wrong account
path or application, method mismatch, invalid ports, URL credentials and
unobserved callbacks. All 158 packaged runtime files matched source.

The owner recheck found both SMS callback URLs use HTTPS. The local SMS
origin is unset and the outbound allowance is zero. The application,
number association and product listing returned HTTP 200. Messaging
settings, general number details and the location SMS feature returned 403.
The credential reported an application-management hint. The provider's
inbound message-log lookup returned an empty result. The earlier locally
authenticated owner challenge remains in its original journal.

The Voice inventory confirmed the same number, its attached application,
active inbound and national outbound provisioning, and an HTTPS callback.
VANCE's local Bandwidth Voice route is unconfigured. RCS is also unconfigured.
The next carrier dependency is confirmation of the minimum grant for the
free Build SMS send. The private support draft contains the saved rejection
and the current read-only correlation IDs. The owner runtime stayed disabled,
with $0 spent and no new message or call submitted.
[Build trial requirements](https://dev.bandwidth.com/docs/messaging/build-free-trial/)
· [Bandwidth messaging errors](https://dev.bandwidth.com/docs/messaging/errors/).

```powershell
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-sms-access-check','aarav','--read-products')
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-sms-check','aarav','--verified-inbound')
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-voice-check','aarav')
.\ops\vance-local.ps1 -PilotArguments @('rcs-readiness','aarav','--check-provider')
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_number_verification test_pilot_sms_parts test_pilot_rbm_runtime
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/owner-callback-binding-final
$wheel = Get-Item .vance/wheels/owner-callback-binding-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_number_verification test_pilot_sms_parts test_pilot_rbm_runtime test_pilot_voice_service
```

## Read the Build account product catalog

On November 21 the signed-in Build dashboard showed 2,995 trial
credits and the owner SMS quick-start control. The account product
catalog independently returned HTTP 200 and listed both Messaging
and SMS. The application and dedicated number's location association
also returned HTTP 200. Account messaging settings and the location
SMS feature still returned HTTP 403. The saved welcome submission
remains HTTP 403 without a message ID. The earlier authenticated owner
text remains verified. Outbound API access and handset delivery
remain open. [Bandwidth Build SMS trial](https://dev.bandwidth.com/docs/messaging/build-free-trial/)
· [Account product reference](https://dev.bandwidth.com/apis/numbers-apis/numbers/).

The optional catalog check accepts both the documented array and the
nested product array returned by the pilot account. It reports the
two listing flags and a bounded request ID. The catalog entry,
messaging settings and successful sends are distinct evidence. The
initial parser's HTTP 200 with unavailable evidence is preserved
privately alongside the successful reread. The read-only commands
left the protected configuration and original SMS receipt intact.
The owner runtime stayed disabled and the dashboard was inspected
without initiating a test. Spending was $0.

The earlier dashboard inventory listed Voice as the number's only
visible capability. The next provider step is to reconcile that
number-level evidence with the account's SMS listing, trace the
saved send denial and confirm the minimum free Build API grant.
After the grant is confirmed, use one distinct approved owner
message and compare submission, authenticated callback and handset
evidence. The dashboard control is an independent trial check if a
separate owner test is approved. The RCS readiness check still
reports an unconfigured route and unverified handset delivery.

A later read-only recheck returned the same application, scoped
number and product catalog HTTP 200 responses. Messaging settings,
general number details and the location SMS feature still returned
403. The token reported an application role hint and no SMS role
hint. Bandwidth still needs to identify the exact grant for a free
trial send. The read-only check preserved the saved verified inbound
receipt.
The RCS route is still unconfigured. [Echo admission checkpoint](speech-pipeline-timing.md#grade-admission-after-an-echo-packet-shifts)

The final source and exact wheel each passed 88 focused tests. All
156 packaged runtime paths matched source. Formatting, lint,
targeted typing, compilation and dependency checks passed.

```powershell
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-sms-access-check','aarav','--read-products')
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-voice-check','aarav')
.\ops\vance-local.ps1 -PilotArguments @('rcs-readiness','aarav','--check-provider')
$suite = 'test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_number_verification test_pilot_sms_parts' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-account-products-final
$wheel = Get-Item .vance/wheels/bandwidth-account-products-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.bandwidth as bw; assert '.whl' in bw.__file__; unittest.main(module=None)" -q @suite
```

## Verify the dedicated number's application assignment

The November 21 read-only probe matched the dedicated number inside
the exact account location returned by the configured Messaging-V2
application. The application, associated-location list and scoped
number record returned HTTP 200. The broader number-details endpoint
and the account and matched-location messaging settings returned
HTTP 403. The scoped number record did not confirm its SMS-enabled
flag. The saved authenticated inbound challenge remains intact.
[Bandwidth number inventory](https://dev.bandwidth.com/apis/numbers-apis/my-numbers/)
· [Application locations](https://dev.bandwidth.com/docs/account/applications/)
· [Location SMS settings](https://dev.bandwidth.com/apis/numbers-apis/numbers/).

The check uses one OAuth exchange and up to six GETs. It compares
the provider's exact number, account and location data in memory.
When the general number read is denied and the application has one
location, it can check that exact number within that location. If it
cannot match the location, it leaves the association and its SMS
configuration unverified. The report includes HTTP status and bounded
request IDs. It omits phone numbers, account and location identifiers
and callback addresses. The scoped read confirms the association.
Bandwidth still has to confirm the free Build send entitlement and
minimum credential grant for the saved 403 before a distinct handset test.

Source and the exact wheel each passed 85 tests. The focused 16 passed
four additional packaged runs. All 155 runtime paths matched source.
Lint, formatting, targeted typing, compilation and dependencies passed.
The private support draft holds the saved rejection and the new read
correlations. The owner runtime remained disabled, protected file hashes
matched and spending was $0. No SMS or configuration writes occurred.

```powershell
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-sms-access-check','aarav')
$suite = 'test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_number_verification test_pilot_sms_parts' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-sms-route-final
$wheel = Get-Item .vance/wheels/bandwidth-sms-route-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.bandwidth as bw; assert '.whl' in bw.__file__; unittest.main(module=None)" -q @suite
```

## Inspect Build SMS access before the next handset trial

`bandwidth-sms-access-check` opens the saved account database read-only.
It uses the configured OAuth credential to read the exact Messaging-V2
application and the published account messaging settings. The report
separates these checks from the earlier authenticated inbound number
challenge. It keeps bounded HTTP status and correlation IDs and reports
callback schemes. Credential hints summarize selected claims received
from the first-party token endpoint. The provider controls send
authorization independently of the diagnostic.

The November 21 live check listed the configured Build account and an
application-management hint. The token did not advertise a role name
matching the SMS hint. The exact application GET returned HTTP 200 and
its two callback fields used HTTPS. The documented account messaging
settings GET returned HTTP 403. The prior authenticated inbound receipt
remains saved. Since the settings response was denied, the account's
actual product flag and precise grant are unresolved. The callback
scheme checks do not verify that the URLs currently point to VANCE.
[Messaging settings API](https://dev.bandwidth.com/apis/numbers-apis/numbers/)
· [Credential management](https://dev.bandwidth.com/docs/account/credentials/management/).

Bandwidth's current Build guide describes an owner-only SMS trial.
The published CLI source at `96bf54f` still exits locally for Build
messages and uses the full account messaging endpoint on the send
path. It provides no additional evidence about this account's Build
send entitlement. [Build SMS guide](https://dev.bandwidth.com/docs/messaging/build-free-trial/)
· [CLI send source](https://github.com/Bandwidth/cli/blob/96bf54f3cf680b8d6bfe8ee87bd8d314038d8e9c/cmd/message/send.go#L139).

```powershell
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-sms-access-check','aarav')
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_number_verification test_pilot_bandwidth_voice test_pilot_revisions -q
```

The fixture checks distinguish a denied settings read from valid enabled
and disabled settings. They also check an opaque token, a mismatched
application and the read-only database boundary. Source passed 143
checks and the wheel passed 226, with 155 matching paths. Lint, format,
targeted typing, compilation and dependency checks passed.

The original uncertain SMS and later rejected welcome remain in the
journal. The live command made one OAuth exchange and two GETs per
invocation. Hashes of the runtime configuration and journal matched
before and after the captured invocation. Both fresh request IDs are
in the existing private provider draft with the prior rejection.
The immediate dependency is confirmation of Build send eligibility for
this specific trial and the minimum grant for its existing credential.
After that clears, use the narrowly approved callback route for one
distinct authorized test. Keep the accepted message ID, signed delivery
and actual handset observation as separate results.

## Read a saved SMS in the provider log

The owner-local `bandwidth-sms-check` command uses a saved native message
ID from the authenticated number challenge or a scoped outbound task. It
compares the provider row's ID, account, direction, sender, recipient and
segment count. It reports only bounded status and request metadata. An
empty, ambiguous or unavailable log stays inconclusive. The HTTP read
does not serve as a delivery callback or unlock an exact review.
[Bandwidth message information](https://dev.bandwidth.com/docs/messaging/getMessage/).

On November 20 the real saved inbound number challenge gave a positive
control. The authenticated callback had been recorded locally. An exact
native-ID search through the existing approved credential returned
HTTP 200 with zero rows. This confirms that an empty log can occur for
known Build traffic in this account. A second exact read returned the
same empty response. The first outbound probe lacks a
native ID. Its earlier empty route/time search is still inconclusive,
so the original uncertain journal is preserved.

The local view of the later welcome reply reported a saved HTTP 403,
failed status and no native ID. The read works with older journals that
lack the optional privacy table and predate attempt numbering. For those
responses it reports a status only when the stored task had one attempt
and the scoped HTTP records agree. That view made zero provider requests.
Each live inbound check used one OAuth exchange and one GET. Spending was $0.

The synthetic CLI trial used authenticated intake, a durable exact
review and a read-only database opening. A matched provider log with
status `DELIVERED` left the SMS submitted and the action proposed.
The action became approvable after the authenticated delivery callbacks.
Other-account, route-mismatched, wrong-ID and paginated results were
reported as unmatched.

The final isolated pilot passed 979 tests with two scheduler skips.
The package passed 74 checks and matched all 150 source paths. An
earlier parallel run hit a Windows loopback connection abort in the
model gateway test. The gateway suite and full pilot passed in sequence.
Lint, formatting, targeted typing, compilation and dependency checks
passed.

```powershell
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-sms-check','aarav','--verified-inbound')
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-sms-check','aarav','--outbound-task','<task-id>')
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth test_pilot_bandwidth_integration -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
```

The remaining live dependency is authorization for the existing free
Build credential and number to send. Diagnose the saved request with
Bandwidth using its retained correlation ID. After access is confirmed,
the next distinct authorized trial needs the callback, the handset reply,
and a matching verified Google result. [Build SMS rules](https://dev.bandwidth.com/docs/messaging/build-free-trial/) ·
[HTTP errors](https://dev.bandwidth.com/docs/messaging/errors/#http-status-codes).

## Owner call BXML path

The opt-in Bandwidth Voice route reuses the pilot's owner account, six-digit PIN,
turn journal, model and exact SMS approval. The normal pilot web service mounts
it for an enabled Bandwidth account. The path handles inbound calls.

| POST endpoint | Bandwidth event | Response |
| --- | --- | --- |
| `/voice/bandwidth/initiate` | Initiate | BXML keypad Gather for the one-time code |
| `/voice/bandwidth/auth?call=<id>` | Gather | BXML speech Gather after the code is verified |
| `/voice/bandwidth/turn?call=<id>&turn=<n>` | Gather | BXML Pause and Redirect while shared reasoning runs |
| `/voice/bandwidth/result?call=<id>&turn=<n>` | Redirect | Another bounded wait, the current reply or Hangup |
| `/voice/bandwidth/disconnect` | Disconnect | HTTP 204 after closing the call and recording status |
| `/voice/bandwidth/media-status?call=<id>&offer=<id>` | Media Stream Started, Rejected or Stopped | HTTP 204 after saving stream evidence |

Initiate and Disconnect use the dedicated Voice application's Basic credential
over HTTPS. Gather and Redirect carry a derived credential scoped to the exact
call link. The application secret stays out of BXML and callback URLs. A
callback must match the account, Voice application, owner, destination, event
and expected call. The six-digit code also has to match on a retry. An
out-of-order Disconnect keeps the call closed across a restart. Duplicate
terminal callbacks retain the first receipt and any duration measured from its
provider timestamps. Billing and handset playback require separate evidence.

Speech uses Bandwidth Gather and Standard SpeakSentence. Authenticated replies
can use the saved speech settings described below. The shared model supplies
dialogue. The activity journal holds the exact payload and
verification. The assistant asks for the exact Calendar date when trusted
callback and receipt times put a relative date on different civil days. The
provider supplies final transcripts in Gather. Interactive streaming, measured
interruptions and history truncated to heard audio need separate work.
[Initiate](https://dev.bandwidth.com/docs/voice/programmable-voice/webhooks/initiate/) ·
[Gather](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/gather/) ·
[Gather callback](https://dev.bandwidth.com/docs/voice/programmable-voice/webhooks/gather/) ·
[Redirect](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/redirect/) ·
[Disconnect](https://dev.bandwidth.com/docs/voice/programmable-voice/webhooks/disconnect/).

Example private configuration for the registered Bandwidth account.

```json
{
  "voice": {
    "accounts": {
      "owner": {
        "enabled": false,
        "provider": "bandwidth",
        "application_id": "PROVIDER-VOICE-APPLICATION-UUID",
        "callback_username_env": "VANCE_BANDWIDTH_VOICE_CALLBACK_USERNAME",
        "callback_password_env": "VANCE_BANDWIDTH_VOICE_CALLBACK_PASSWORD",
        "max_call_seconds": 300,
        "turn_timeout_seconds": 60
      }
    }
  }
}
```

The HTTPS origin and enabled, provisioned account are required, along with an
unexpired local `voice.inbound` grant for the exact owner route. The application
credential is separate from the Bandwidth SMS credential. Keep both Voice
values in the existing protected environment mechanism. The local `voice-pin`
command issues the PIN. This provider has no dial or outbound allowance path.

The wait, correction and text follow-up ran through the production WSGI app
over loopback HTTP. The fixture carrier followed the BXML links, the first
spoken turn read prior SMS context, and fixture Calendar received one Friday
write after the corrected SMS review was delivered and explicitly approved.
The owner could ask about progress while verification was held. The BXML
response and delivered fixture text receipts both named Friday. Other fixtures
exercised wrong route, scope, PIN replay, duplicate and out-of-order Disconnect,
pending reply suppression, and a Calendar date crossing midnight. No live
call, external provider request or expense occurred in this increment.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice -q
```

The owner runtime remains disabled. Before a handset call, verify current
eligible Build credits and speech features, approve public ingress for the
dedicated listener below, and read back the exact Initiate and Disconnect
settings. The existing tunnel authorization covers SMS only. The independent
Bandwidth SMS outbound HTTP 403 still gates real exact SMS approval and the
matching handset text.
[Build trial description](https://www.bandwidth.com/build-sign-up/).

### Speech preferences on owner calls

After the owner PIN, VANCE reads current speech settings when it renders a
reply. A recognized `bandwidth:<voice>` ID selects a Standard speaker. Supported
locale values such as `en-GB` and `es-MX` map to Standard choices when a
provider-specific voice is absent. The language also controls the next Gather.
The default is US English. The transport uses only the Standard voice list,
which includes British English Emma. [SpeakSentence voice options](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/speakSentence/).

`Preview style Butler` speaks the exact reference in British English for that
reply. The saved speaker and wording profile remain as selected for later turns.
`Talk slower` applies the new speed to its own reply. Named pronunciation
preview and reset use the shared preferences. Saved pronunciation aliases are
used in ordinary eligible dialogue and explicit previews. Spoken preference
commands also accept trailing sentence punctuation. Exact action
proposals and receipt names retain their original words. The shared transcript
keeps the unaltered name. [SpeakSentence SSML options](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/speakSentence/#supported-ssml-tags).

The loopback fixture checked the British preview, reinstatement of the saved
Standard voice, a 90% rate, next-turn Spanish recognition, longest matching
name, and pronunciation reset. It also checked that a change in wording style
did not change the selected speaker. A separate fixture revoked access after
reading settings and received Hangup without the pending reply. The Calendar
fixture retained its exact event name with a pronunciation rule on that name.
The evidence covers BXML and task state. Carrier timing and listening quality
remain open.

The exact preview remains in the owner's transcript. Later model context
gets a short reference to the illustrative preview. Reopened SMS, phone
and interrupted browser fixtures confirm the history behavior.
[Style preview evidence](wording-evaluation.md#style-previews-in-model-context).

### Dedicated Voice callback listener

The managed web process can open a second loopback listener for the five BXML
POST routes above. Set `voice.bandwidth_ingress` to an object such as
`{"account":"owner","port":8792}` in private configuration. The selected account
must have Bandwidth Voice enabled. The port must differ from the private web
port. Leave the setting absent to run without the extra listener.

Set the Voice account's `public_base_url` to its approved HTTPS origin when
Voice and SMS use separate ingress. The root `public_base_url` remains the SMS
origin. The Voice listener binds only to `127.0.0.1` and shares the managed web
process's assistant, credentials and call journal. Its own bounded request
workers allow private health to remain responsive during callback work.
Provider authentication and call ownership checks still apply.

Target only this listener when establishing a scoped Voice tunnel. The listener
returns 404 for health, model, management, SMS, other voice routes, and invalid
callback URLs. The previously scoped SMS listener continues to handle SMS
separately. Binding a local port does not open a tunnel or change Bandwidth.

A temporary managed runtime served authenticated BXML on the dedicated port
and health on the private port. Following a web-process restart, the same
Disconnect receipt kept the call closed. The fixture supervisor closed both
ports on stop. Another test held two callback requests, checked private health,
and verified that shutdown returned both complete responses. An occupied
callback port failed startup and released the private listener. The five-turn
Calendar fixture through this listener still verified exactly one corrected
write and a matching text.

### Mount the streaming callback and media together

The managed `serve` path can opt in to a separate media port with
the following private configuration under `voice`. Use the path to
an existing local Vosk model. The Windows worker warms its installed
speech engine at startup.

```json
{
  "bandwidth_ingress": {
    "account": "owner",
    "port": 8792,
    "streaming": {
      "port": 8793,
      "vosk_model": "C:/path/to/local/vosk-model-small-en-us-0.15"
    }
  }
}
```

The private web, callback and media ports must be distinct. Both
dedicated listeners bind to `127.0.0.1`. When streaming is configured,
the main web listener declines Bandwidth callbacks for this account.
On the dedicated callback, a valid provider request and the exact
bound owner PIN select the stream and reserve its durable lane. An
exact PIN redelivery before connection receives the same offer.
After the upgrade it receives a wait for the existing stream. The
WebSocket listener permits one authenticated call. Unknown routes,
credentials from the callback, expired offers and reused media
credentials cannot open another stream. When a call is already
active, the other authenticated call receives a busy response and
closes. Without the streaming setting, the prior Gather behavior
remains available.
[Bandwidth stream verbs](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/startStream/)
· [Waiting for an existing stream](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/stopStream/).

The BXML URL uses the configured Voice HTTPS origin with the WSS
scheme. For an authorized carrier test, the Voice ingress must route
the named callback POSTs, including `media-status`, to the callback port, and exact
`/voice/bandwidth/media/<offer>` WebSocket upgrades to the media
port. The upgrade must preserve `Authorization`. Keep the private
web, model and SMS listeners outside this Voice route. The paired
local listener does not provision TLS, create a tunnel, change
carrier settings or make a paid request.

For the [optional streaming keypad stop](recognition-interruption.md#stop-a-streaming-reply-from-the-keypad),
set `keypad_stop` to `true` inside the `streaming` object. The Voice
ingress for that test also routes the offer-scoped
`/voice/bandwidth/keypad` POST to the callback port. VANCE registers
the callback via `StartGather` after PIN authentication. The owner can
press `*` during a reply and continue speaking after it clears.

The readiness fixture follows the signed HTTP response into a
separate WebSocket and verifies pending and claimed redelivery,
pairing credential separation, one active call, Disconnect and
managed stop while a socket is open. The source and wheel probes use
the same prerecorded synthetic question through real Vosk and
Windows synthesis. All four received 1,920 PCMU bytes. A separate
exact-wheel `runtime-run` used the actual `voice-pin` command,
submitted six audio chunks and stopped the open stream and all three
listeners in 626 ms. That is one local shutdown sample.
The microphone, handset playback, TLS routing and provider
entitlement remain live acceptance items.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice test_pilot_voice_service test_pilot_supervision
.\.venv\Scripts\python.exe .vance/probe-bandwidth-stream-mount.py --mode source --model .vance/assets/vosk-model-small-en-us-0.15 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-stream-mount
$env:PYTHONPATH = '.vance/wheels/bandwidth-stream-mount/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-bandwidth-stream-mount.py --mode wheel --model .vance/assets/vosk-model-small-en-us-0.15 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
.\.venv\Scripts\python.exe .vance/probe-managed-bandwidth-stream.py .vance/wheels/bandwidth-stream-mount/vance_pilot-0.1.0-py3-none-any.whl .vance/assets/vosk-model-small-en-us-0.15 .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
```

### Correlate carrier stream events with the local socket

The stream offer sets `streamEventUrl` on the authorized Voice origin.
The callback credential is scoped to this call and offer. The WebSocket
uses its separate existing credential. The callback checks the exact
account, application, endpoints, call, offer destination, track and
provider timestamp. Its activity receipt keeps the native stream ID,
call ID, timestamp, source and bounded reason category. Provider error
text, URLs, phone numbers, credentials and audio stay out of the receipt.
[Bandwidth StartStream](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/startStream/) ·
[Started](https://dev.bandwidth.com/docs/voice/programmable-voice/webhooks/mediaStreamStarted/) ·
[Rejected](https://dev.bandwidth.com/docs/voice/programmable-voice/webhooks/mediaStreamRejected/) ·
[Stopped](https://dev.bandwidth.com/docs/voice/programmable-voice/webhooks/mediaStreamStopped/).

The mounted local listener records a terminal socket result under the
same native stream ID when the start frame supplied one. It includes
bounded frame and turn counts without storing any speech. Started,
rejected, stopped and socket-ended receipts are independent observations.
A duplicate keeps the first receipt. A late or reordered event cannot
reopen a call, create work, or establish what a person heard. A rejection
received without a socket is useful evidence at the carrier boundary.

The signed fixture exercised HTTP callbacks and an actual separate
WebSocket. It verified out-of-order stop and start callbacks, one matching
local record, and a rejection received after disconnect and app reopen.
Unsigned, stale and mismatched callbacks were rejected. The fixture
created no actions, billing rows or outbound messages for the rejection.
Three focused source tests and all 188 packaged regressions passed.
All 156 runtime files matched source. The previous wheel lacked the
stream callback URL. Two packaged replays with Vosk and Windows speech
each delivered 1,920 PCMU bytes to the local client and matched the
carrier and socket receipts. Both inputs were synthetic.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_bandwidth_voice.BandwidthVoiceTests.test_media_rejection_is_bound_and_safe_to_retry_after_disconnect test_pilot_bandwidth_voice.BandwidthVoiceTests.test_mounted_pin_selects_one_stream_and_keeps_the_private_listener_separate test_pilot_bandwidth_voice.BandwidthVoiceTests.test_media_reservation_requires_pin_and_excludes_gather_after_reopen
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-media-evidence
$env:PYTHONPATH = '.vance/wheels/bandwidth-media-evidence/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_voice_interruption test_pilot_recognition_worker
.\.vance\activity-env\Scripts\python.exe .vance/probe-bandwidth-stream-mount.py --mode wheel --model .vance/vosk-acoustic-window/6 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
```

The next live step is to route these callbacks and the WebSocket through
authorized Voice ingress, confirm trial entitlement, and compare the saved
trace with what the test user hears. SMS send access remains a separate
Bandwidth account dependency. Owner disabled, $0.

### Bidirectional audio candidate

An explicit host can call `prepare_media(call_id)` after the existing
signed owner PIN and before the first Gather turn. It returns a
short-lived, single-use WebSocket offer. Its BXML starts an inbound
audio track in bidirectional mode and waits for the stream to close.
The journal reserves one media lane per call, including after a process
reopen. Once reserved, a Gather turn cannot start on that call.

The WebSocket upgrade checks the exact temporary path and separate
per-call Basic credentials. The start frame must match the expected
Bandwidth account, call, stream name and PCMU track. Inbound packet
sequences and sample positions stay continuous through the shared
8 kHz μ-law to 16 kHz PCM converter. An exact stop frame flushes its
tail. Closing or revoking the call stops further frames and sends.
[Bandwidth stream protocol](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/startStream/)
· [Stop Stream](https://dev.bandwidth.com/docs/voice/programmable-voice/bxml/stopStream/).

The host submits bounded PCMU audio chunks and advances a generation
on interruption. The adapter sends the carrier's clear event before
allowing new-generation audio. Its one-second pacing allowance measures
the local submission budget. Carrier playback remains unverified. The
published protocol describes stream lifecycle and buffer clearing, and
provides no audio-prefix receipt for the assistant journal.

The local fixtures use the signed PIN route and a real loopback
WebSocket. They check replay, call and account mismatch, sample
alignment, incomplete packet sequences, revoked access, speech
generation fences and permitted audio submission. An offline Vosk
replay uses the existing synthetic recording and grades the exact
transcript and decoded PCM across three packet layouts. All six source
and wheel trials decoded 27,920 identical PCM samples and recognized
“what time is it”. These fixture runs retained no assistant turn.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_twilio_media test_pilot_voice -q
.\.venv\Scripts\python.exe .vance/probe-bandwidth-stream-boundary.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-stream-boundary
```

The [loopback speech host](#loopback-streaming-conversation) now exercises
conversation over this adapter. The [paired local mount](#mount-the-streaming-callback-and-media-together)
exists. A carrier test still needs approved TLS ingress, confirmed Build
entitlement, and sufficient eligible trial credits.
Bandwidth advertises Build Voice trial credits and posts a per-minute
price for bidirectional streaming. The owner account's balance,
streaming entitlement and cost for the proposed test remain open.
[Build trial](https://dev.bandwidth.com/docs/voice/programmable-voice/build-free-trial/)
· [Bandwidth pricing](https://www.bandwidth.com/pricing/).

### Loopback streaming conversation

`BandwidthSpeechHost` accepts a single authorized call after the signed owner
PIN. It warms the local recognizer before it reserves the WebSocket offer
and binds only to an ephemeral loopback port. It runs speech recognition
and reply generation beside the serial socket loop. The exact call grant,
route and epoch fence capture, planning and playback. The host uses the
same local voice journal, preferences, context, and exact approval flow as
the browser. Recognition gates interruptions during a reply. Queued audio
is cleared and the generation is cancelled when the gate confirms an
interruption. A matching echo stays out of owner history.

The signed fixture completed a Thursday-to-Friday correction during
playback. It recorded two owner transcripts, zero heard assistant turns,
one clear, and zero Google writes before the new exact signed SMS approval.
After approval, the fixture contained exactly one Friday event with no
attendees. The verified follow-up SMS matched the event. Grant revocation
during held synthesis cancelled the generation and discarded the late
audio. Bandwidth has no playback acknowledgment for this path. The host
records local submission timing in its lab report and leaves heard
assistant history empty.

The Windows probe uses Vosk and SAPI with synthetic phone-quality audio and
an ordinary time question. It checks the recognized transcript, the exact
synthesized PCMU bytes received over the socket, and the absence of an
assistant playback journal or connector write. It replays regular packets,
variable packet sizes and jitter. The elapsed metric runs from the last
voiced sample estimate to the first successful WebSocket submission.
It includes endpointing, recognition, reply generation and synthesis.
Across the same three packet layouts in source and the built wheel (six
trials), median time to first submission was 1.53 s and the interpolated
p95 was 1.68 s. The initial one-second local target remains open.
These tests measure local submission.
Human hearing, stop-to-silence latency, overlapping speakers, production
synthesis preferences and time-to-first-audio on the carrier remain open.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_recognition_worker test_pilot_voice_endpoint -q
.\.venv\Scripts\python.exe ops/probe_bandwidth_speech.py --source source --model .vance/assets/vosk-model-small-en-us-0.15
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-speech-host
$env:PYTHONPATH = '.vance/wheels/bandwidth-speech-host/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_recognition_worker test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_twilio_media -v
.\.venv\Scripts\python.exe ops/probe_bandwidth_speech.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15
```

Pass `--input` with the existing synthetic 16 kHz mono “What time is it?”
sample to reuse the exact recorded stimulus. The synthetic speech probe
uses the bundled pilot's Python 3.11 environment and installed Windows
speech engine. No public endpoint, shared credentials, provider traffic,
live Hume audio or spending was required. The owner runtime remains
disabled. The callback uses Gather when the paired streaming setting
is absent.
Before a real call, confirm eligible Build streaming credits and approve
the dedicated Voice HTTPS and WebSocket ingress.

### Keep packet pacing through late socket polls

The Bandwidth speech loop schedules each packet on the previous audio
deadline. When a socket poll or receipt check is late, it can recover up
to 20 ms per packet. A long stall starts the schedule again near the
current time. The socket still submits one packet per poll, checks the
call, generation and saved receipt, and immediately clears cancelled
audio. The echo window uses the actual send time and the locally estimated
end of queued samples.

The controlled test introduces a late poll followed by a long stall.
It reproduces deadline drift on the previous wheel and checks recovery
and bounded submission on the current code. Native comparisons repeat
the signed Calendar workflow with the same synthetic inputs, worker hold,
voice, approval and resulting SMS. The client records the wire span and
compares the exact received bytes with the synthesized audio.

The previous wheel and the updated source and wheel each ran both cadence
conditions. All six calls verified one Friday event and the same follow-up
SMS. The revised proposal's full packet span fell from 13.14–13.25 s to
11.53–11.88 s. The short time reply fell from 4.17–4.22 s to 3.59–3.70 s.
The adjusted final status fell from 13.44 s to 12.16–12.33 s. Its neutral
match ranged from 11.92 to 12.53 s against a 12.11 s baseline. The captured
sample counts match in every completed reply at the same speed.

The initial fixed echo extension produced one additional clear in a source
regression run. Basing the echo window on the estimated queued audio
passed the final checks. Across eight stops in the four updated whole
calls, the median intervals were 800 ms from the first voiced frame to
the recognition source position, 14 ms from there to the decoder result,
and 16 ms from the result to clear submission.
Combined local onset-to-clear was 835 ms median and 844 ms p95.
These intervals are measured on the local wire timeline.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_recognition_worker test_pilot_voice_interruption test_pilot_local_voice test_pilot_voice_endpoint test_pilot_windows_phone_synth -q
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --source source --model .vance/assets/vosk-model-small-en-us-0.15 --listener-output .vance/phone-pacing-replay
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-pacing-final
$env:PYTHONPATH = '.vance/wheels/phone-pacing-final/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/assets/vosk-model-small-en-us-0.15 --waveforms .vance/interruption-baseline-waveforms.json --decode-ms 100
```

### Reuse Windows synthesis between replies

On Windows, a trusted local host can prepare a
`WindowsPhoneSynthesizer` before creating the call offer and pass it as the
`synthesize` callable. The worker uses installed Windows speech voices
and renders directly to 8 kHz mono μ-law. It keeps one request in flight
on private pipes. Cancellation discards the audio and can keep the
worker available when the host receives a matching cancellation
acknowledgment or a complete, validated response. If the exchange
does not settle within the cancellation deadline, the host retires the
worker. An expired, oversized or mismatched response ends the attempt
without replaying it. [Paired cancellation replay](speech-pipeline-timing.md#keep-windows-synthesis-ready-after-interrupting-an-unfinished-reply).

The renderer applies the saved speed, matches an available accent/language
or exact `sapi:<installed voice name>`, and applies the saved aliases for
pronunciation previews. A Butler preview prefers an installed British
English voice. The test machine exposed en-US installed voices, so an
actual British delivery still needs an appropriate voice and listening check.
The provider's existing Gather voice remains separate. Microsoft documents
the installed-voice and audio-stream interfaces.
[Windows SpeechSynthesizer](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer?view=netframework-4.8.1)
· [Audio stream output](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer.setoutputtoaudiostream?view=netframework-4.8.1).

The paired Vosk/WebSocket probe makes the same time question and reply with
both a new process per response and the prewarmed worker. It uses the same
input bytes, packet layouts, endpoint policy, reasoner and voice, and checks
that the complete rendered μ-law reply has the same hash in both arms.
It reports endpointing, final recognition, reasoning and tool work,
synthesis, and first WebSocket submission separately. The sample estimates
the end of speech from the local audio timeline. Carrier time to first
intelligible audio, interrupted playback and tool-assisted latency still
need independent measurements.

Source and wheel contributed six trials per arm each. All 24 rendered
the same μ-law bytes. Preparing the worker took 406 ms in source and
422 ms in the wheel. Here are the pooled medians and interpolated p95s
for the 12 trials in each arm.

| Measured stage | New process median / p95 | Prewarmed worker median / p95 |
| --- | ---: | ---: |
| Estimated end of speech to endpoint | 709 / 782 ms | 716 / 773 ms |
| Endpoint to final transcript | 31 / 47 ms | 31 / 47 ms |
| Reasoning and proposal | 39 / 62 ms | 34 / 48 ms |
| Local synthesis | 381 / 417 ms | 6.5 / 14.9 ms |
| First WebSocket submission work | 1.84 / 2.43 ms | 1.73 / 2.32 ms |
| Estimated end of speech to first submission | 1,224 / 1,305 ms | 839 / 901 ms |

Every warm reply was submitted within 907 ms. This was a simple local
question using the deterministic route. There were zero model calls or
tool writes. Source passed 99 tests. The wheel passed 149 and matched all
153 source entries. The first build without isolation found no
`bdist_wheel` command. The standard isolated build succeeded.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_windows_phone_synth test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_voice_endpoint test_pilot_recognition_worker
.\.venv\Scripts\python.exe ops/probe_bandwidth_speech.py --source source --synthesis paired --repeat 2 --model .vance/assets/vosk-model-small-en-us-0.15 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/warm-phone-speech
$env:PYTHONPATH = '.vance/wheels/warm-phone-speech/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_windows_phone_synth test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_voice_endpoint test_pilot_recognition_worker test_pilot_voice_analysis test_pilot_twilio_media
.\.venv\Scripts\python.exe ops/probe_bandwidth_speech.py --source wheel --synthesis paired --repeat 2 --model .vance/assets/vosk-model-small-en-us-0.15 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
```

This change uses local software only. The owner service is disabled and the
previous carrier, SMS and Hume acceptance gates still apply.

### Keep talking while a Calendar action verifies

The streaming host can give one brief progress update for the action
started by the current voice turn. It waits for an active worker lease
and for the foreground speech and capture to make room. The host reads
the same exact task and owner context used by the browser progress
check. It verifies the lease and wording before submitting each audio
chunk. A busy journal read gets a short retry window. If the task
finishes, loses its lease or changes context, the host discards the
unsubmitted update and clears remaining playback when appropriate.
Neither a spoken update nor an audio interruption changes the task's
approval or execution state.

The signed loopback fixture corrects a Thursday proposal to Friday,
delivers the exact review over a signed SMS fixture and approves the
replacement. It deliberately holds Calendar's verification request.
The caller interrupts the in-progress update and asks the time while
verification is held. After the worker returns, the caller asks for
status. The answer comes from the saved receipt. The SMS receipt,
provider fixture state and spoken status agree on one Friday event
with no attendees. The fixture also forces a busy read immediately
before progress playback.

The second scenario releases verification while the progress renderer
is held. No stale progress bytes reach the socket. The next status
request uses the verified Calendar receipt. The previous packaged
code times out waiting for the progress update even though its
Calendar action can still verify after release.

Each scenario ran twice in source and twice in the exact wheel. The
four interruption trials held Calendar verification for 3.31 s
median and 3.37 s interpolated p95. Progress began 2.06 s median
and 2.08 s p95 after the first observed active lease. The separate
time question took 776 ms median and 799 ms p95 from estimated
end of speech to first audio submission. The saved status answer
took 871 ms median and 907 ms p95 on those same four runs, including
a 1.9 ms median local status read. All four completion-during-synthesis
cases suppressed the stale update. Three packaged warm Vosk/Windows
synthesis replays of the simple time question submitted in 802–922 ms.
The earlier build could lose an update on a busy second read. The
current regression forces contention at submission and checks recovery
before any audio goes out.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_recognition_worker test_pilot_voice_endpoint
.\.venv\Scripts\python.exe .vance/probe-bandwidth-progress.py source 2
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-progress
$env:PYTHONPATH = '.vance/wheels/bandwidth-progress/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-bandwidth-progress.py wheel 2
.\.venv\Scripts\python.exe -m unittest test_pilot_windows_phone_synth test_pilot_bandwidth_voice test_pilot_voice_service test_pilot_local_voice test_pilot_recognition_worker test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_twilio_media
```

The work scenarios use an actual loopback WebSocket and synthetic
recognition, synthesis, SMS and Calendar responses. Their metrics
cover the local worker hold and socket submission. Human hearing,
live tool latency and carrier clear-to-silence still need a call.
No provider requests or spending. The owner runtime is disabled.

## Read-only Voice provisioning check

On November 20, the scoped OAuth credential confirmed inbound and national
outbound Voice activation for the exact registered number, an attached Voice-V2
application, and an HTTPS callback on that application. The exact-number Voice
read returned HTTP 404. The bounded account Voice inventory and exact attached
application reads each returned HTTP 200. The diagnostic reports sanitized status
and available correlation IDs. Private evidence retains those IDs.

```powershell
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-voice-check','aarav')
```

This command opens the existing account database read-only and makes provisioning
reads without starting the assistant. The Voice callback hostname stays private.
Current trial credits, a callback to VANCE, and a real owner call need separate
verification. The earlier browser safeguard stopped the balance check. No call or
configuration change occurred, and spending was $0. The separate SMS send HTTP 403
and original uncertain SMS remain open.

[Voice provisioning](https://dev.bandwidth.com/apis/universal-platform/voice-provisioning/) ·
[Voice configuration packages](https://dev.bandwidth.com/apis/universal-platform/voice-configuration-packages/) ·
[Application management](https://dev.bandwidth.com/docs/account/applications/)

## Live access checkpoint

On November 16 the owner approved a 30-day `Vance Pilot SMS` credential. It was
created with Basic access and HTTP application management only, expiring December
16, 2026 at 18:00 UTC, and protected with CurrentUser DPAPI. Local callback values
are separately random/protected. No billing/voice/credential-administration role
was retained. The private configuration references protected files; no secret is
in Git, command arguments or shared notes.

OAuth and the exact Messaging-V2 application read succeeded. Account voice-number
inventory confirmed the included number; this proves ownership of that voice
record, not SMS linkage. Generic number details returned 403. The non-mutating
activation checker reports messaging READY_TO_ACTIVATE. No service activation was
submitted. Build's actual Quick Start says the trial application is pre-attached
to its campaign and displays February 14, 2027 as trial expiry; generic docs say
30 days. Do not infer a paid activation or a longer guaranteed entitlement.

One owner-only setup SMS was attempted under a prewritten private issuing journal.
The result could not be verified, so it remains uncertain and must not be resent.
The harness saved only exception category and cannot now classify the original
provider response. A read-only source/destination/time search returned no records;
this does not establish rejection. Handset observation remains pending. No live
conversation, delivery callback or SMS-triggered Google action is claimed.

Cloudflare 2026.11.0 is downloaded/hash-verified but not run. Approval for temporary
SMS-only ingress and authenticated callback configuration is pending. The local
runtime is healthy, public origin absent and outbound allowance zero. The older
implementation-only paragraphs below retain their original scope; the previous
missing-credential blocker is superseded by this actual access evidence.

Vance now has a separate Build SMS transport. It uses the existing account,
conversation, action and delivery journal. Automated evidence uses synthetic
provider responses; real API credentials, callback configuration and handset
acceptance are still pending.

The trial is owner-only and time-limited. It provides one included US number and
credits; no payment method or auto-recharge was present during account inspection.
Never enable either under the current $0 authorization. HTTP 402 stops work;
there is no paid fallback. [Official trial contract](https://dev.bandwidth.com/docs/messaging/build-free-trial/).

## Configuration

Use ignored `pilot.local.json`. The following values are placeholders:

```json
{
  "bandwidth": {
    "aarav": {
      "account_id": "PROVIDER-NUMERIC-ID",
      "application_id": "PROVIDER-MESSAGING-APPLICATION-UUID",
      "client_id_env": "VANCE_BANDWIDTH_CLIENT_ID",
      "client_secret_env": "VANCE_BANDWIDTH_CLIENT_SECRET",
      "callback_username_env": "VANCE_BANDWIDTH_CALLBACK_USERNAME",
      "callback_password_env": "VANCE_BANDWIDTH_CALLBACK_PASSWORD"
    }
  },
  "secret_files": {
    "VANCE_BANDWIDTH_CLIENT_ID": "ABSOLUTE-LOCALAPPDATA/Vance/secrets/vance_bandwidth_client_id.dpapi",
    "VANCE_BANDWIDTH_CLIENT_SECRET": "ABSOLUTE-LOCALAPPDATA/Vance/secrets/vance_bandwidth_client_secret.dpapi",
    "VANCE_BANDWIDTH_CALLBACK_USERNAME": "ABSOLUTE-LOCALAPPDATA/Vance/secrets/vance_bandwidth_callback_username.dpapi",
    "VANCE_BANDWIDTH_CALLBACK_PASSWORD": "ABSOLUTE-LOCALAPPDATA/Vance/secrets/vance_bandwidth_callback_password.dpapi"
  }
}
```

The public HTTPS origin and SMS allowance must be explicitly configured. Allowance
defaults to zero. A request allowance is not a dollar guarantee; use only the
verified free trial while payment/recharge remain off.

`account-add` accepts `--sms-provider bandwidth` and the native numeric provider
account ID. Never fabricate a Twilio SID. Use `aarav` to retain the existing
Google token-store binding. `verify-number` now issues a single-use, 10-minute
owner SMS challenge for an inactive, unprovisioned Bandwidth account. Only an
authenticated callback with the exact challenge, application and phone route
enables it. Reissue invalidates the previous challenge; STOP/revocation invalidate
it. Registration alone never provisions or links the phone. This verifies the
route and owner phone possession, not legal number ownership or account inventory.

The callback path is `/sms/aarav/bandwidth`. Configure the Messaging Application
with the same dedicated callback username/password; passwords require 32–63
printable characters. The 63-character provider maximum was established by an
actual rejected configuration response (code 1011), then a successful corrected
configuration/readback. Use independent random values, not account login secrets.
Enable delivered/failed callbacks. The receiver authenticates before parsing,
validates the whole bounded JSON array and checks the application, direction and
both phone numbers. It acknowledges after durable processing; repeated callbacks
are safe. A rejected request cannot grant permissions.

## Credentials on Windows

Create only the needed provider credential roles, with an expiry. Persistent
credential creation requires the applicable computer-use action-time confirmation.
OAuth bearer tokens are requested from the fixed official token endpoint and
kept in process memory until shortly before expiry. Sends use the fixed Build
endpoint without automatic replay or redirects.
[OAuth reference](https://dev.bandwidth.com/docs/account/credentials/management/).

Save each value with `ops/vance-provider-secrets.ps1 -Name ENVNAME` at its secure
prompt. Do not pass plaintext in shell arguments. The script uses CurrentUser
DPAPI with distinct provider entropy, refuses replacement unless `-Rotate` is
explicit, and stores outside the checkout/state. The launcher validates paths,
rejects reparse paths and reserved Google/model names, and supplies decrypted
values only to its child environment. Keep the same Windows user/profile for
recovery; this is not a portable backup. Existing Google key protection remains
separate. No provider request is made by these scripts.

## Messages, review and recovery

Every Bandwidth SMS enqueue path uses durable parts of at most 129 GSM-7 units
after reserving the 31-unit trial prefix. Extended characters such as brackets
and backslashes use two units. Unicode, control characters, literal backslashes
and backticks use reversible JSON-string escapes. Numbered parts preserve the
full message. Each part has its own task/tag and checks current contact policy
at dispatch. A pending or uncertain predecessor blocks its suffix. Six attempts
per minute and 200 per rolling day are reserved durably across pilot accounts
sharing a Bandwidth account. The configured allowance may be lower.
[Trial message rules](https://dev.bandwidth.com/docs/messaging/build-free-trial/#free-trial-message-rules)
· [Bandwidth SMS encoding](https://support.bandwidth.com/hc/en-us/articles/29829023948183-What-is-SMS-messaging-encoding-and-why-is-it-important).

An exact action approval requires every part of its Bandwidth review to have a
verified delivery callback reporting exactly one segment. Missing or invalid
delivery evidence leaves the action proposed. Existing approval expiry,
revocation and execution-time constraints still apply.

The adapter verifies the accepted response against the exact payload, native ID,
trial prefix and single-segment result. Ambiguous writes become uncertain and are
never blindly repeated. An authenticated terminal callback can arrive before
the HTTP response. The worker holds it as evidence while the request is issuing
and checks the HTTP result and native ID before using it. `message-sent` is
nonterminal. Per-message billing retrieval is not
established for Build, so this transport reports billing unavailable rather than
inventing a charge or using Twilio's audit API.

Sanitized HTTP status and available request/correlation IDs are recorded to durable
`provider-boundary` activity before response parsing or strict acceptance checks.
A syntactically valid candidate native ID/segment count is recorded separately.
These observations never claim acceptance or delivery. Bodies, credentials and
message text are excluded. A journal failure after submission remains uncertain.

### Keep words whole across separate messages

New numbered Bandwidth messages prefer a word boundary within the existing
GSM-7 budget. A long unbroken value that exceeds a part can still span parts
between encoded characters. An exact word at the limit can use the full part
with its preceding space in the previous part. Rejoining the numbered parts
recovers the same message, including spaces, literal escapes and Unicode.
Persisted tasks keep their original text and order. The legacy review verifier
recognizes both exact layouts, and every required part still needs delivery
before approval.

Twelve paired Calendar fixtures exercised Butler, Robotic and Friend. The
`606c073` wheel split eight review words and ten result words across messages.
The final wheel split zero. Both used 36 review parts and 24 result parts.
All 24 matched review and result bodies were identical after reassembly.
Every part fit the existing trial budget. Each fresh approval verified one
exact Calendar read in the fixture. An approval sent before the last part
was delivered produced zero reads.

A separate restart fixture reopened a five-part review created by the previous
wheel after the first part was delivered. The new wheel used the original
IDs, text and order, accepted the repeated delivery callback idempotently,
rejected an altered draft, and queued the original reviewed payload after
the last receipt. The Calendar runs used signed callback fixtures and the
restart run used simulated journal receipts. Real handset rendering and the
outbound 403 remain open.

```powershell
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/sms-word-wrap-final
$python = '.\.vance\activity-env\Scripts\python.exe'
& $python .vance/probe-sms-word-wrap.py baseline
& $python .vance/probe-sms-word-wrap.py fixed
$replay = '.vance/sms-word-wrap-upgrade-' + [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
& $python .vance/probe-sms-wrap-upgrade.py prepare $replay
& $python .vance/probe-sms-wrap-upgrade.py resume $replay
```

The matched reports and wheel hashes are in
`.vance/sms-word-wrap-evidence-index.json`. The final wheel passed 465 related
tests. The owner runtime stayed disabled and spending was $0.

### Trial segment sizing and exact reviews

Five focused regressions failed on `e51dc16`. The old splitter could
exceed one segment while passing its ASCII length check. A legacy
queued part passed through to the provider fixture, and a two-segment
delivery callback was accepted as review evidence. The worker now
checks persisted parts before reserving quota or marking them issuing.
An incompatible old part fails with `bandwidth-invalid-submission`.
Its stored text and task ID remain available for inspection. A new
owner request can open a fresh review with valid parts.

Three matched loopback HTTP runs used the real SMS callback and
Bandwidth client against a strict fixture endpoint. Each Gmail review
took seven parts. The largest wire body used 160 units including the
prefix. Premature approval led to zero writes. Each two-segment
callback was rejected, and repeated one-segment callbacks reconciled
once per part. After reopening the database, a fresh authenticated
approval produced one verified write. The real Google connector's
fixture mailbox matched the frozen recipient, subject and body.
All loopback ports closed. [Bandwidth callback fields](https://dev.bandwidth.com/docs/messaging/webhooks/).

The focused suite passed 85 checks. The full pilot passed 828 with
two scheduler skips. The built wheel matched 143 packaged paths to
source and passed 187 checks, including additional segment-boundary
and receipt repetitions. Targeted typing, Ruff, formatting,
compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_rbm test_pilot_rbm_runtime test_pilot_revisions -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-bandwidth-gsm
```

Provider and mailbox responses in these runs were fixtures. The
original uncertain SMS, later outbound 403 and $0 budget are
preserved. The next live step is a provider diagnosis tied to the
retained 403 correlation ID under the existing free Build access.

### Conflicting terminal callbacks

The authenticated callback route now checks and saves the terminal receipt in
one SQLite write transaction. For an issuing operation, a duplicate with the
same status and native ID leaves the receipt unchanged. A conflicting status
or native ID is refused. Final failed and cancelled tasks are ineligible. An
already journaled nonretryable Bandwidth rejection also bars reconciliation
when a worker stops before it saves the task outcome. The rejection evidence
remains in activity. The newer recovery paths above also restore the task's
failed state when the current attempt has unambiguous rejection evidence.

Three regressions failed on `316f428` using the actual WSGI callback route and
temporary SQLite databases. A matching callback replaced an exact-review 403,
the same overwrite worked after an interrupted worker and a reopen, and two
concurrent callbacks with conflicting native IDs and statuses both returned 200.
With the fix, the rejected part and its correlation stay intact, the suffix
cannot dispatch, and the action remains proposed. For the concurrent case, one
callback wins and a later duplicate of the winner leaves the row unchanged.
The same worker-loss fixture with HTTP 500 still reconciles from authenticated
delivery. Early terminal callback and zero-allowance behavior remain covered.

The focused run passed 84 tests across Bandwidth, SMS parts, privacy and
revisions. The full pilot suite passed 744 tests with two existing opt-in
scheduler skips. All seven Bandwidth integration tests also passed with the
package imported directly from its built wheel. Reproduce from this checkout.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_integration test_pilot_bandwidth test_pilot_sms_parts test_pilot_privacy test_pilot_revisions -q
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/sms-terminal-reconciliation
```

These tests use synthetic HTTP responses, local callbacks and a simulated
worker exit. The provider authorization blocker remains. An earlier read-only
account metadata check using the protected credential was rejected before
execution by the automatic command policy. No fresh account-level evidence was
obtained. The next live step is a provider diagnosis of the retained request ID
for the existing free Build route, followed by a distinct authorized handset
test if outbound access is confirmed.

### Terminal callbacks before the HTTP response

Three synthetic provider cases reproduced a callback changing task state
before the worker saved its POST outcome. A callback had marked a rejected
message delivered, superseded a different ID from a valid 202, and turned a
conflicting 429 into delivery. These cases use the real adapter and authenticated
WSGI route, with a local provider fixture.

The journal now holds the first compatible terminal callback for the issuing
attempt. A duplicate leaves the held evidence unchanged. With a validated
202, only a callback with the accepted message ID can settle delivery.
A final rejection leaves the review blocked, and a 429 in conflict with
a held callback cannot retry the message. HTTP evidence is scoped to its
attempt so a prior 429 without a callback does not affect a later attempt.

The earlier recovery implementation treated a matching response-object
candidate as compatible HTTP 202 evidence. The current rule requires
the adapter's saved validated acceptance, as described above. Holding
a callback never unlocks an exact action approval. The review still
needs evidence for every message part and a fresh authenticated approval.

The source and wheel probes each ran three loopback cases. They held
each POST open while a separate callback listener processed delivery.
The HTTP 403 case recorded zero mailbox writes. With a mismatched
early ID, the review stayed submitted and
the first approval produced zero writes. The later matching ID and
fresh approval produced one. The matching early callback case also
produced one write after approval. In both successful fixture flows,
the real Google connector sent the exact approved recipient, subject
and body to the fixture mailbox. Each first review had one POST and
one recorded HTTP status and correlation. The callback and provider
ports closed.

The full suite passed 957 tests with two scheduler skips in 202.75
seconds. The focused suite passed 131 tests in source and from the
wheel. All 150 packaged paths matched source. Ruff, packaging, targeted
typing for Bandwidth and Store, compilation and dependency checks
passed. The engine retains one type diagnostic reproduced at the
previous commit. The tests did not contact Bandwidth or Gmail.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_bandwidth test_pilot_privacy test_pilot_revisions test_pilot_messages test_pilot_rbm_runtime -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe .vance/probe-bandwidth-early-terminal.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-early-terminal
.\.venv\Scripts\python.exe .vance/check-bandwidth-early-terminal-wheel.py
$vanceWheel = Get-ChildItem .vance/wheels/bandwidth-early-terminal/*.whl
$env:PYTHONPATH = $vanceWheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-bandwidth-early-terminal.py wheel
```

### Expired delivery receipts

Bandwidth uses `9902` when it times out waiting for a delivery
receipt. The code leaves handset delivery unknown. A separate
Bandwidth notice describes extending the general receipt window to
73 hours. The Build account's observed timing remains unverified.
VANCE uses the receipt evidence without assuming a fixed wait.
[Build callback example](https://dev.bandwidth.com/docs/messaging/build-free-trial/#message-failed) ·
[Error codes](https://dev.bandwidth.com/docs/messaging/errors/#carrier-errors-with-ambiguous-cause) ·
[Delivery timing notice](https://www.bandwidth.com/support/en/articles/15606778-changes-to-message-delivery-callbacks-and-dlr-wait-time).

The previous adapter treated all authenticated failure callbacks as
definitive. A `9902` now leaves the exact native message ID attached
to an uncertain send. The worker records valid numeric provider codes
without storing callback descriptions. A later matching delivery can
settle the message. A different ID cannot, and a repeated expiry
cannot reopen a settled receipt. A definitive failure keeps its
reported state and code.

The uncertain review part blocks approval and cannot retry. After a
matching callback, all review parts still need delivery and the
owner must send a fresh approval. If the review itself has expired,
the delivery evidence can update the SMS journal while the action
remains ineligible.

Three baseline cases reproduced the old state, discarded code and
rejected late matching receipt. The source and wheel loopback probes
each ran three cases through the real callback router, sending client
and Google connector. A matching receipt and fresh approval produced
one exact fixture Gmail write. The 73-hour expired review and the
definitive failure produced zero. The initial review part made one
POST in each case. There were no live carrier or Google requests.

The full pilot passed 961 tests with two scheduler skips in 223.22
seconds. The focused suite passed 135 checks in source and from the
wheel. All 150 packaged paths matched source. Ruff, targeted typing for
Bandwidth and Store, compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_bandwidth test_pilot_privacy test_pilot_revisions test_pilot_messages test_pilot_rbm_runtime -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe .vance/probe-bandwidth-receipt-expiry.py source
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/bandwidth-receipt-expiry
.\.venv\Scripts\python.exe .vance/check-bandwidth-receipt-expiry-wheel.py
$vanceWheel = Get-ChildItem .vance/wheels/bandwidth-receipt-expiry/*.whl
$env:PYTHONPATH = $vanceWheel.FullName + ';prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-bandwidth-receipt-expiry.py wheel
```

## November 16 owner handset checkpoint

An actual owner-sent nonce reached the authenticated callback, persisted a native
inbound receipt and enabled the existing account. The owner independently reported
sending it. The automatically queued welcome was submitted exactly once and
rejected with HTTP 403; its correlation ID is retained privately in activity.
There is no accepted outbound ID, delivery callback or verified handset reply.
The original earlier uncertain setup message remains unchanged; another read-only
route/time search returned 200 with zero matches, which does not prove rejection.

The limited credential still has only Basic access and HTTP application management.
Inspection of available roles found no send-specific choice; no role was changed.
A read-only GET of the Build message endpoint also returned 403 `forbidden`.
Provider authorization/entitlement for the existing free Build send path remains
unresolved. Do not upgrade, activate service, broaden roles speculatively or resend
the failed/uncertain operation to diagnose it. The exact next live dependency is
an explanation/fix for this credential/account's Build messaging 403, using the
retained request ID and confirmed inbound route.

The later documentation check confirmed that Build still documents outbound SMS
to the verified mobile on its free trial. Bandwidth describes HTTP 403 as denied
messaging API access. The public docs do not identify which account or credential
check rejected this request. A private support draft in
`.vance/bandwidth-build-support-draft.md` contains the UTC time and correlation ID
from the existing journal. No support request was sent.
[Build trial](https://dev.bandwidth.com/docs/messaging/build-free-trial/)
· [Messaging errors](https://dev.bandwidth.com/docs/messaging/errors/)

The concise private ticket at `.vance/bandwidth-build-support-ticket.md`
uses the original request ID and UTC timestamp. It asks Bandwidth to
trace the API authorization rejection, confirm outbound SMS eligibility
on the existing Build number and identify the minimum trial grant.
The full diagnostic history remains in the prior draft. This case is
an API refusal before carrier submission and has a request ID.
[Open a technical support ticket](https://www.bandwidth.com/support/en/articles/12822961-troubleshooting-technical-issues-and-service-impairments).

On November 23 the owner explicitly authorized submitting the ticket.
One support email was sent to the Bandwidth ticketing address published
in the Messaging API reference. Gmail returned HTTP 200 and a separate
read verified the exact message in Sent. Bandwidth's reply included a case
number and the status Submitted. The private submission and reply records
contain the case and Gmail identifiers. The original SMS journal,
protected owner files and provider configuration were unchanged. The
technical response on trial outbound access is pending. Spending was $0.
[Messaging API contact](https://bwdb-24875.staging.dev.bandwidth.com/apis/messaging-apis/messaging/)
· [Bandwidth support email and chat](https://www.bandwidth.com/support/en/articles/12988357-bandwidth-s-new-support-experience-faq).

November 25 read-only recheck of the **same** support thread used the
existing encrypted isolated-copy runner allowing only token refresh and
the exact thread GET. It returned `google-reconnect-required` before a
successful thread read; no conclusion about newer support replies can
be drawn. The prior acknowledgment is preserved as
`.vance/bandwidth-support-latest-before-20261125.json`; the redacted
current result is `.vance/bandwidth-support-latest.json`. Actual owner
token database, SMS journal and provider configuration were not
changed. No ticket was resent and no carrier submission/payment made.
Next dependency: owner Google consent/reconnection or access to the
existing Bandwidth case in the signed-in portal. The saved-key Studio
startup is not proof of live Google reachability.

### November 26 existing support-thread disposition

The Bandwidth dashboard still required sign-in, but the existing signed-in
Gmail web session opened the exact previously journaled thread by its saved
Gmail ID. Four messages were visible. The human support reply on November 23
said Build is self-service; human account support cannot change or directly
assist Build account configuration. It referred the owner to Synthi and
developer documentation, and mentioned upgrading; no upgrade is authorized.
The November 26 automated reply shows **Waiting on you**, asks whether the
case was resolved, and warns of automatic closure after the final check-in
if there is no reply. This is new actual read-only provider correspondence,
not an outbound carrier status or technical fix. It neither resolves the
403 nor confirms outbound SMS eligibility for this number.

Private redacted record `.vance/bandwidth-support-gmail-ui-20261127.json`;
the original acknowledgment and both SMS journal entries are preserved.
The previously unread email was opened (Gmail may mark it read); the
temporary browser tab was closed, other tabs left intact. No new reply,
ticket, SMS, configuration, credential change or spending. An unsent same-case
follow-up requesting exact self-service verification, not any upgrade, is
saved privately at `.vance/bandwidth-support-followup-draft-20261127.md`.
The owner was notified. The human support path on free Build is exhausted;
use authorized same-case Synthi guidance or an explicitly confirmed free
alternative transport if one exists, keeping original uncertainty intact.

### November 28 read-only recheck of the same case

Opened only the existing exact saved support thread in the owner's signed-in
Gmail browser. A newer automated final check-in dated November 27 at 16:37
local appeared as the fifth message. Status still said **Waiting on you**;
the message warns of automatic closure within 24 hours unless replied to,
and says a same-case reply can reopen it. No technical troubleshooting,
eligibility confirmation or resolution of the previous 403 was supplied.
The [official Build trial guide](https://dev.bandwidth.com/docs/messaging/build-free-trial/)
still limits trial SMS to the provisioned number and verified owner's mobile;
the documented Build endpoint and eligibility alone do not explain this
particular rejected request. Private redacted disposition saved in
`.vance/bandwidth-support-gmail-ui-20261128.json`; prior acknowledgment, saved
uncertain send, explicit 403, and previous unsent follow-up draft intact.
The new email was opened (marked read); closed only the temporary tab and
restored the previously selected tab. No reply/new ticket/SMS, provider or
billing change, consent, public ingress or money spent. New external
follow-up is not implicitly authorized by this read-only check.
Official [support access and ticket guidance](https://www.bandwidth.com/support/en/articles/12988357-bandwidth-s-new-support-experience-faq).

### November 29 exact existing support case recheck

The signed-in owner Chrome browser opened the exact saved Gmail thread.
The sixth message, dated November 28 16:37 local, was a verified-sender
automated completion notice. Its status now shows **Resolved**, but the
body only repeats the original 403 support request; no troubleshooting,
technical resolution, outbound entitlement or API remediation was supplied.
Do not interpret administrative ticket completion as working messaging.
The preceding notification warned of automatic closure. The existing
same-case follow-up remains unsent; a distinct owner-authorized same-case
response is the exact remaining support option, independently of the
original uncertain carrier probe and later explicit 403. Redacted evidence
.vance/bandwidth-support-gmail-ui-20261129.json. New message marked read
and only temporary browser tab closed, prior showcase restored. No new
SMS, ticket/reply, consent, provider configuration or money spent.

November 20 read-only recheck. The existing Chrome profile redirected
the account dashboard to Bandwidth Passport sign-in. The signed-in
Build controls and current eligibility could not be read. Bandwidth
documents a dashboard SMS test as a separate route from the API
credential. The registration reference also distinguishes optional
marketing or platform trial campaign consent from phone verification.
The current account consent and its relevance to the 403 are unverified.
No test SMS, provider permission change, support request or spend
occurred during this recheck.
[Dashboard test announcement](https://www.bandwidth.com/release-notes/messaging-is-live-on-bandwidth-build/) ·
[Registration reference](https://dev.bandwidth.com/tools/cli/reference/band_account_register/).

### November 21 signed-in account evidence

The owner signed in and the Build dashboard showed 2,995 trial credits,
automatic recharge disabled, and no payment method on file. Messaging
Quick Start showed February 14, 2027 as the SMS trial end. It listed the
expected Build number, verified handset and existing messaging application
on the Platform Free Trial campaign. Its send example used the same Build
endpoint as the saved rejection. The existing credential still shows
Basic access and HTTP application management, with expiration on December 16.

The assigned number is In service. My Numbers lists Voice as its only
capability and the number details expose Voice configuration. The provider
requires an SMS-enabled number for the trial API. The dashboard discrepancy
narrows the question to SMS enablement on this number and the credential's
messaging access. It does not determine which check rejected the request.
The support draft now includes these observations and the saved request ID.
No message was submitted, and no dashboard settings or billing changed.
[Build trial requirements](https://dev.bandwidth.com/docs/messaging/build-free-trial/) ·
[Messaging HTTP errors](https://dev.bandwidth.com/docs/messaging/errors/).

The public incident timing was checked against the saved 403. The reply
was rejected at 01:41 UTC on November 17. Bandwidth's ticketing incident
ended at 19:58 UTC the previous day and affected support and Help Center.
The reported SMS maintenance began at 05:00 UTC, after the rejection.
Neither report explains this account's API response.
[Ticketing incident](https://status.bandwidth.com/incidents/v5nsckpwxnsn)
· [SMS maintenance](https://status.bandwidth.com/incidents/rwjh8b79ldjg).

After the bounded run, the provider's original callback URLs and absent callback
credentials were restored by API and read back successfully. Ingress exited 0,
the tunnel child was stopped, the private public origin was cleared and outbound
allowance returned to zero. Saved phone-route proof remains valid; new temporary
ingress is required for further phone tests. No paid access or new Google write
was used. This is partial Batch A evidence, not a usable two-way pilot.

## Delayed text and approval timing

The Bandwidth adapter keeps the authenticated inbound message creation time
from `message.time`. The outer event time describes the callback event and
does not substitute for message creation. The store admits an ordinary
message only if it is at most five minutes old, at most 30 seconds ahead
of the local clock, and no older than the latest accepted Bandwidth input
for the account. This uses the same age and clock-skew limits as the RCS
tester route. Equal creation times retain receipt-ID deduplication.
[Bandwidth webhook timestamp fields](https://dev.bandwidth.com/docs/messaging/webhooks/#callback-parameters).

An admitted relative Calendar request uses these timestamps to catch a date
change between provider creation and local arrival. VANCE asks for the
exact date if the two interpretations differ in the window's timezone.
[Calendar date handling after midnight](calendar-intent-contract.md#messages-that-arrive-across-midnight).

An ignored message gets a deduplicated receipt and a reason in local
activity. Its text stays out of conversation history and cannot change
preferences, revise or cancel work, prove a phone link, or grant approval.
An authenticated STOP still disables the route even if its timestamp is
missing or old. Terminal delivery receipts continue to reconcile separately.

For a Bandwidth SMS approval, VANCE rechecks freshness when the worker
applies it. Both the provider's creation time and local callback arrival
must be later than the recorded delivery proof for every review part.
An approval sent before that proof needs a new message, even if the
handset saw the review before the callback arrived. A pending approval
from the older build also needs a new message because the old journal
did not record its provider creation time.

Matched loopback runs compared the prior wheel, updated source and
updated wheel. Each lane used actual HTTP callback and SMS submission
paths and the Google connector against a fixture Gmail mailbox.

| Scenario | Prior wheel, three runs | Updated source and wheel, three runs each |
| --- | --- | --- |
| Approval received early and processed after review delivery | One mailbox write per run before a fresh approval | No write before fresh approval |
| Early approval delivered late by the carrier | One mailbox write per run before a fresh approval | No write before fresh approval |
| Earlier cancellation delivered after a newer message | Review cancelled in every run | Review preserved |

In every updated run, a fresh approval then produced one verified
fixture write to the exact reviewed recipient with the same subject and
body. Duplicated callbacks and approvals left the write count at one.
The migration probe reopened a database from the prior wheel. It kept
the prior receipt and its deduplication, rejected the untimed pending
approval and accepted a new one without changing the reviewed payload.

```powershell
$env:PYTHONPATH = '.vance;.;prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-bandwidth-stale-loopback.py baseline
.\.venv\Scripts\python.exe .vance/probe-bandwidth-stale-loopback.py current
.\.venv\Scripts\python.exe .vance/probe-bandwidth-stale-loopback.py wheel
.\.venv\Scripts\python.exe .vance/probe-bandwidth-stale-migration.py
.\.venv\Scripts\python.exe .vance/probe-bandwidth-stale-wheel.py
```

The fixture uses synthetic phone messages, delivery reports and a
mailbox. No live API request tested the new timing policy. Bandwidth's
published 403 guidance identifies denied Messaging API access. The
remaining live dependency is account-specific diagnosis using the
saved request ID and the existing free Build access.
[Bandwidth Messaging errors](https://dev.bandwidth.com/docs/messaging/errors/#http-status-codes).

## Live activation gate

Before the phone run, establish provider API number/application binding, save
encrypted credentials, and configure authenticated callbacks. Prepare an
SMS-only loopback listener as the tunnel target; expose no management, model,
desktop or health path. Public ingress needs the explicit
authorization in `AGENTS.md`. Keep the local listener loopback-bound. A temporary
tunnel is acceptance infrastructure, not proof of permanent availability.

The dedicated acceptance listener is now implemented:

```powershell
.\ops\vance-local.ps1 -PilotArguments @('ingress', '--port', '8790')
```

It binds only `127.0.0.1`, has its own `ingress.lock`, and constructs no model
client. It snapshots only registered SMS callbacks. Exact POST routes without a
query or mounted prefix reach the provider authenticator; everything else returns
404, including `/health` and all voice routes. Configure resources before starting
it. This foreground acceptance process is not added to the normal background
supervisor; stop it cooperatively after the bounded run. If approved later, target
the temporary tunnel at port 8790, never the main runtime/model ports. Local HTTP
tests verify isolation and authentication dispatch; no internet exposure occurred.

Read-only review of the official CLI source found general application and number
lookup paths, but no verified Build-specific ownership/application response. The
general `number get` implementation returns voice configuration, which is
insufficient proof of SMS linkage. Credential access is still needed to establish
the actual provider response; do not invent a number-verification success from
that source review. [Official CLI source](https://github.com/Bandwidth/cli).

See [phone acceptance sequence](sms-resource-decision.md). Prior Google connector
evidence remains valid but does not establish SMS-triggered execution. No live
SMS, call or new Google write is claimed by this implementation.
