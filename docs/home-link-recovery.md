# Messages home across link loss

## Recheck an uncertain home send from private voice

After confirming the simulated link, an authenticated browser voice session
can check the original send with “Check Gmail again” immediately after VANCE
reads its unconfirmed status. The browser must acknowledge complete playback
in that same private session. Explicit `HOME RECHECK <draft ID>` also works
when the authenticated voice transcript includes the exact ID. The bundled
`vance-crew-guide-v3` explains both ways to check.

The worker reads the original Gmail operation and its matching Sent item.
The browser can continue talking while that worker runs. The result stays
bound to the original draft and the current private context. Priority mute,
leaving the context or loss of the link can retire the check or its playback.
A verified Sent item confirms Gmail's record. Recipient delivery can still be
unconfirmed.

In an authenticated loopback WebSocket rehearsal, the browser acknowledged
the home status. VANCE queued the exact recheck and answered a short game
request while the first Gmail read was held. The result stayed tied to the
earlier action with a second draft present. A playback request for the previous turn
generation could not release the result. A separate case refused partial
playback and a transcript captured before full playback. The priority-mute
case ended at the first GET and left the original send uncertain.

The previous package told the caller to text the command in the signed
Bandwidth Gather fixture. The updated package verified the exact recipient,
subject and body through two GETs after the original send timed out. The
duplicate poll returned the same response. The browser success and signed
call fixtures each recorded one original fixture send and zero replays.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/private-home-voice-recheck
$wheel = (Get-Item .vance/wheels/private-home-voice-recheck/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k private_home_voice_recheck test_pilot_bandwidth_integration.BandwidthIntegrationTests test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -m unittest -q test_pilot_presence test_pilot_company_controls test_pilot_privacy test_pilot_context_handoff test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_contention
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_google_review
& $python -m unittest -q test_pilot_google test_pilot_reply_evidence test_pilot_status_benchmark test_pilot_revisions test_pilot_voice_service
& $python -m unittest -q -k company -k home -k recheck -k handoff test_pilot_bandwidth_voice.BandwidthVoiceTests
```

All 765 targeted packaged tests passed, including 56 signed phone cases.
The four focused tests passed three repeated runs. Ruff, formatting,
targeted typing, compilation and dependencies passed. All 160 packaged
runtime files matched source. The owner task stayed disabled and spending
was $0. The protected configuration and owner journal hashes matched.

Evidence comes from an authenticated local browser socket with simulated
playback acknowledgments and signed local carrier callbacks. After a real
link interruption, a staffed rehearsal still needs someone to confirm the
link, hear the status and request the follow-up. Live reception on the owner
handset remains gated on [provider access](bandwidth-provider.md).

## Check an uncertain home send after reconnect

After confirming the simulated link, text `HOME RECHECK <draft ID>` from
the active private Company context. The command uses the exact saved
Gmail operation and its original payload. Intake requires an authenticated
message timestamp after link confirmation and pins the operation before
the worker runs. The worker rechecks the context, link, route, draft and
Google connection before using the existing read-only reconciliation.
The command creates no new review or send. Voice can read the resulting
receipt in the same private context with `HOME STATUS <draft ID>`.

In the authenticated Bandwidth rehearsal Gmail retained one exact fixture
message before the send response timed out. After a simulated three-day
outage and journal restart, a loopback HTTP fixture received two GETs for
the original message. The saved receipt confirmed the Sent-folder item,
and the outbound result kept recipient delivery unconfirmed. The earlier
wheel left the outcome uncertain after the same text. Both mailboxes
retained one original message. A repeated check used the saved result.
Offline, delayed and wrong-context texts made no Google request.
Changing Company context during the first GET blocked the second read and
retired the reply. In the signed RCS test, a check timestamped at link
confirmation and a later check with a revoked tester grant both made
zero Google requests. A fresh authenticated RCS request then verified
the original send.

The loopback fixture uses a separate HTTP listener for the read. The
initial probe used the wrong shutdown method for that listener. The
corrected replay closed it in both arms. The bundled crew guide is now
`vance-crew-guide-v2` and includes the new recovery command.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/private-home-recheck
$prior = (Get-Item .vance/wheels/phone-endpoint-fresh-catchup/*.whl).FullName
$wheel = (Get-Item .vance/wheels/private-home-recheck/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$focus = '-k','private_home_recheck','test_pilot_bandwidth_integration.BandwidthIntegrationTests','test_pilot_rbm.RbmTests'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q @focus
& $python -u .vance/probe-private-home-recheck.py prior .vance/NEW-home-recheck-http-prior.json
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q @focus
& $python -u .vance/probe-private-home-recheck.py current .vance/NEW-home-recheck-http-current.json
& $python -m unittest -q test_pilot_presence test_pilot_company_controls test_pilot_privacy test_pilot_context_handoff test_pilot_revisions test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_google_review test_pilot_draft_review test_pilot_sms_parts
& $python -m unittest -q test_pilot_google test_pilot_reply_evidence test_pilot_status_benchmark test_pilot_service test_pilot_adversarial
& $python -m unittest -q -k company -k home -k recheck -k handoff test_pilot_bandwidth_voice.BandwidthVoiceTests
```

All 820 targeted packaged tests passed. Five focused checks passed three
repeat runs. Ruff, formatting, compilation and dependency checks passed.
Four runtime files passed targeted typing. The engine retained the same
typing diagnostic at line 85 as the prior wheel. All 160 packaged runtime
paths matched source. Owner runtime disabled, $0.

Evidence uses temporary journals and provider fixtures. After a real outage,
the staffed rehearsal still needs to confirm the link, submit the fresh
check and compare the handset reply with the saved receipt.

## Keep home review approval in its private session

A home review must still belong to the active Company session when the
owner approves it. The approval transaction checks the saved review and
the authenticated approval turn against the same context and generation.
An old review ID cannot authorize a send from ordinary chat, a different
crew context or a reopened session. Work that already has approval uses
the existing link, permission and dispatch checks.

After returning to the original context, `HOME STATUS` tells the owner
when an earlier proposal needs a fresh review. `HOME REVIEW` retires the
unapproved proposal and reuses the exact saved draft in a new review.
The old ID and any old delivery receipt cannot approve the replacement.
Restart and link confirmation leave the draft local until review and
approval are requested again.

On `665360f`, a signed approval in Dry Crew sent a private Habitat draft
to the fixture mailbox. A separate case could not open a fresh review
after returning to Habitat until the stale proposal expired. The updated
signed Bandwidth scenario refused the wrong-context approval and sent
nothing after simulated restart and reconnect. After a new review was
delivered, a fresh signed approval produced one Gmail fixture message
with the exact recipient, subject and body. Duplicated authenticated
callbacks did not replay the send.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-review-context
$wheel = (Get-Item .vance/wheels/home-review-context/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k home_review_requires_fresh_delivery_after_leaving -k home_review_can_be_reissued -k exact_payload_fresh_approval -k link_loss_after_company_off test_pilot_presence test_pilot_bandwidth_integration
& $python -m unittest -q test_pilot_presence test_pilot_company_controls test_pilot_privacy test_pilot_context_handoff test_pilot_revisions
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm test_pilot_messages test_pilot_google_review test_pilot_draft_review
& $python -m unittest -q -k company -k home test_pilot_bandwidth_voice test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_service
& $python -m unittest -q test_pilot_reply_evidence test_pilot_status_benchmark test_pilot_google test_pilot_service
```

All 620 distinct packaged tests passed. The five focused tests passed
three repeat runs. Ruff, formatting, targeted mypy, compilation and
dependency checks passed. All 160 packaged runtime files matched source.
The protected owner database and configuration hashes matched.

These tests use isolated journals and provider fixtures. The owner
runtime stayed disabled and spending was $0. During the staffed
rehearsal, switch between Habitat and Dry Crew after sending a review,
then return and verify that a fresh review is required. Physical outage
recovery and the independent human channel still need participant evidence.

## Save an authenticated home draft before acknowledging intake

A valid `HOME QUEUE` in an authenticated text turn inside an active
Company context now saves the literal draft in the same SQLite transaction
as the inbound receipt. The conversation task can still acknowledge it.
Its expiry or a later link change leaves the already saved draft intact.
The draft keeps its original account, private context, epoch and stable
ID. A repeated provider event reuses its receipt and draft. Reconnect
still requires a fresh, delivered exact review and explicit approval for
any send. Browser draft edits and the prior worker path for older queued
text remain available.

The previous wheel acknowledged the callback even when a fixture trigger
would have rejected the draft write. In the updated signed Bandwidth
rehearsal, the trigger caused HTTP 503 and rolled back the receipt. Retrying
the same event after removing the trigger saved one exact multiline draft.
An unsigned callback, duplicate JSON fields and a stale input from another
Company context created no drafts. The reply expired during a simulated
72-hour link loss. Restart and link confirmation kept the draft local and
made zero Gmail requests. After a fresh review delivered, two copies of
the same signed approval produced one verified Gmail fixture message with
the reviewed recipient, subject and body.

Two runs per wheel used an abrupt process exit immediately after intake
and a separate detached SQLite WAL truncated across its final commit.
The detached image recovered neither the inbound receipt nor the draft;
its retransmission committed once. After 72 hours and a worker restart,
each updated scenario preserved its draft. The previous wheel's
acknowledgment tasks expired without a saved draft in both scenarios.
A separate erasure regression cleared the new draft before its reply ran
and refused to restore it on duplicate intake.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-draft-intake
$prior = (Get-Item .vance/wheels/phone-silence-tail/*.whl).FullName
$wheel = (Get-Item .vance/wheels/home-draft-intake/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$run = 0
foreach ($build in @('previous','updated','updated','previous')) {
    $source = if ($build -eq 'previous') { $prior } else { $wheel }
    $env:PYTHONPATH = "$source;prototype/tests;ops"
    $run += 1
    & $python -u .vance/probe-home-draft-intake.py $build ".vance/NEW-home-draft-intake-$run.json"
}
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k home_draft_intake_survives -k legacy_draft_intake -k crash_before_erasure_worker test_pilot_bandwidth_integration test_pilot_presence test_pilot_privacy
& $python -m unittest -q test_pilot_presence test_pilot_privacy test_pilot_company_controls test_pilot_context_handoff test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_google_review test_pilot_revisions
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_google test_pilot_service test_pilot_adversarial
& $python -m unittest -q -k company -k home -k google_disconnect test_pilot_bandwidth_voice
```

The final wheel passed 601 tests. Three focused checks passed four
additional packaged runs. Ruff, targeted typing, compilation and dependency
checks passed, and all 160 runtime files matched source. The evidence index
is `.vance/home-draft-intake-evidence.json`. These are simulated link and
journal faults. Physical outage and participant rehearsal remain open.
Owner runtime disabled, $0.

## Recover a committed rejection after a torn task update

The Google journal records an HTTP 429 from a mutation separately from
generic retry eligibility. A later attempt reserves the same operation
before transport and clears the earlier attempt's rejection. When the
worker restarts, it retires the old home-send authority and uses a
matching rejection from the local connector journal to settle the
interrupted task. This lookup uses the saved account and operation ID.
The worker holds unresolved attempts for verification. If the journal
becomes readable on a later boot, the worker checks the open task again.

The fault fixture used the real Google connector with a fixture mailbox.
The mailbox returned one 429, and the connector committed it. The test
truncated the final task-journal WAL frame, which restored the old running
lease in the detached image. The previous package reported uncertainty
and left the review blocked. In the updated run, the first boot with the
connector journal unavailable kept the outcome uncertain. A second boot
read the saved rejection and reported it in Home status. Both boots made
zero provider requests.

After a three-day simulated gap, confirming the link made no send or
proposal. A new review kept the exact recipient, subject and body. It
used a different operation ID, and explicitly approving it produced one
verified message in the fixture sent mailbox. The torn-receipt control
preserved an earlier accepted operation for reconciliation. A separate
connector regression checks that another account sees none of the
rejection evidence and that a later reservation removes the old rejection
before a new request reaches transport.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$previous = (Get-Item .vance/wheels/dialogue-recall-boundary/*.whl).FullName
$env:PYTHONPATH = "$previous;$parser;prototype/tests;ops"
& $python -m unittest -v -k restart_recovers_committed_rate_limit test_pilot_presence

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-rate-limit-restart
$current = (Get-Item .vance/wheels/home-rate-limit-restart/*.whl).FullName
$env:PYTHONPATH = "$current;$parser;prototype/tests;ops"
& $python -m unittest -v -k restart_recovers_committed_rate_limit -k explicit_rate_limit -k torn_receipt test_pilot_presence test_pilot_google
& $python -m unittest -q test_pilot_presence test_pilot_company_controls test_pilot_privacy test_pilot_context_handoff test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_supervision
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_reply_evidence test_pilot_draft_review test_pilot_revisions test_pilot_service test_pilot_bandwidth_integration
```

The package passed 543 tests. The three focused cases passed four
additional runs, and all 160 packaged runtime paths matched source.
Ruff, targeted typing, compilation and dependency checks passed.
The evidence index is `.vance/home-rate-limit-restart-evidence.json`.

This fixture corrupts a detached copy of a real SQLite WAL. Physical
power loss and the staffed dry-crew rehearsal remain open. The owner
service stayed disabled and spending was $0.

## Hold a reentered draft while the earlier send is unresolved

The review checks the exact recipient, subject and body against other
drafts in the same account and private Company context. An active review
or unresolved send holds an identical draft even if the owner typed it
again in the browser or by text. The check and the new proposal share
the same journal transaction. A changed payload and a different private
context keep their own review paths.

At `fbf0cdf` the fixture opened a second review for a reentered copy
while the first review was active, and again after an ambiguous Gmail
send. In the updated reconnect fixture Gmail writes one message, then
the response times out. The journal reopens under a new connection
epoch. The owner reenters the draft offline and reconnects. The
review command makes no Google request and leaves the second draft
unreviewed. A read-only reconciliation verifies the original message.
A new explicit review then proposes the exact payload with fresh
approval still pending. The fixture mailbox retains one message.

The final wheel passed 623 targeted tests. Five draft and recovery cases
passed three additional packaged runs. Ruff, targeted typing, compilation
and dependency checks passed. All 160 packaged runtime files matched source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-reentered-draft
$wheel = (Get-Item .vance/wheels/home-reentered-draft/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_presence test_pilot_privacy test_pilot_company_controls test_pilot_context_handoff test_pilot_revisions test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_receipts test_pilot_service test_pilot_adversarial
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_sms_parts
```

The fixture evidence is indexed in `.vance/home-reentered-draft-evidence.json`.
The owner runtime stayed disabled. Spending was $0.

## Honor link loss after leaving Company

`Company off` exits the private companion context. An already approved
home send can still be pending. A later explicit `Company offline` now
closes the home link even in that state. A reordered authenticated
offline report within the accepted time window can apply across a
context change. Duplicate, unauthenticated and expired inputs still go
through the existing transport checks. Normal conversation keeps its
current context when Company is off.

An unissued approval is retired at intake. An issuing attempt keeps its
original operation ID and stays available for verification. An earlier
online confirmation cannot undo the loss. A newer confirmation restores
the simulated link while leaving Company off, and queues zero reviews or
sends. The next home review still needs its own exact approval.

In the paired rehearsal, the process handling the offline report exited
before the reply worker ran. The previous package left the
link online and wrote one message to the fixture mailbox using the old
lease. The updated package saved the offline state and made zero writes
on that lease. After a 72-hour simulated delay and reconnect, the exact
same draft produced one verified fixture message under fresh approval.
The Bandwidth callback fixture checks the reordered report and preserved
review receipts. The local voice fixture keeps an already accepted send
uncertain after reopening. No replacement sends for that issued attempt.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/status-lineage/*.whl).FullName
$focus = '-k','link_loss_after_company_off','test_pilot_presence','test_pilot_bandwidth_integration'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/disabled-company-link
$wheel = (Get-Item .vance/wheels/disabled-company-link/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_presence test_pilot_company_controls test_pilot_privacy test_pilot_context_handoff
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_rbm_runtime test_pilot_messages
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service test_pilot_voice_worker_storage
& $python -m unittest -q -k private -k company -k handoff test_pilot_bandwidth_voice
& $python .vance/probe-disabled-company-link-crash.py
```

All 457 targeted packaged tests passed, including 22 streaming phone
fixtures. Both focused cases failed on the previous package and passed
four runs on the update. All 159 packaged runtime files matched source.
Lint, targeted typing, compilation and dependency checks passed.

These are fixture transports and a simulated analog link. The physical
handset and staffed dry-crew rehearsals remain open. Owner runtime
disabled, saved outbound Bandwidth 403 unchanged, $0.

## Hold matching copies after an unresolved send failure

An exact linked copy now checks for failed attempts that reached the
issuing stage as well as active reviews and uncertain sends. The check
covers the original, copies and descendants in the same account and
Company context. The earlier wheel opened a second review for both
failed issuing fixtures before the original outcome was established.

In the first fixture the mailbox accepted the original message and the
transport returned a deliberately conflicting error. Both a copy and
its descendant stayed on hold after reconnection. The existing owner
`reconcile` command read the original mailbox result and verified the
one exact message. Verification used only GETs. An explicit request then
opened one fresh proposal with its own approval still required.

The second fixture ended before transport and recorded `not-submitted`.
A new Google subject could neither reconcile the old operation nor use
its proof to review the copy. With the matching Google subject, the
same exact receipt retired the old operation across the permission
epoch change. The fresh review made no provider request and carried
no old approval. A materially changed draft still has its own review
path.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/home-review-expiry-final/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v -k copy_waits_for_failed_issued -k copy_retires_failed_reservation -k copy_waits_for_unconfirmed_send -k matching_draft_review test_pilot_privacy test_pilot_presence

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-copy-failed-issued
$wheel = (Get-Item .vance/wheels/home-copy-failed-issued/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k copy_waits_for_failed_issued -k copy_retires_failed_reservation -k copy_waits_for_unconfirmed_send -k matching_draft_review -k provably_unsent_google -k home_review_replaces_unissued_expiry test_pilot_privacy test_pilot_presence
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_calendar_plan test_pilot_receipts
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q -k status -k exact_review -k google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification test_pilot_readiness
```

All 822 tests passed against the packaged runtime. That includes 208 SMS
and profile tests, 122 native messaging tests, 187 privacy and recovery
tests, 88 local voice tests, 13 filtered phone tests, 163 Google tests and
41 authorization and readiness tests. The six focused cases also passed
four repeat runs. Ruff checks, package integrity and dependency checks
passed. Mypy reproduced five CLI diagnostics already present in the
previous commit and found none in the changed presence module.

The Gmail scenarios ran against a synthetic mailbox. The owner runtime
stayed disabled and spending was $0. The physical handset path still
needs Bandwidth outbound access on the existing trial after the saved
HTTP 403.

## Request a fresh home review after an unissued send expires

An explicit `HOME REVIEW` can replace an expired send while the analog
link stays online. The transaction matches the exact saved draft to the
old Gmail operation and checks the current account epoch. An expired
action still in the ready stage can be retired before issuing. The old
deadline and failure remain available, the lease and approval are
cleared, and unsent prompts for that approval are retired. The new
proposal keeps the exact recipient, subject and body and requires a
fresh approval. Repeat review returns the existing proposal.

The previous wheel refused both online recovery fixtures. The first
now recovers after Gmail preparation expires and both journals reopen.
An altered saved recipient cannot use the expiry proof. A separate
explicit approval leads to one exact verified fixture message. The
second fixture requests review after the task deadline while OAuth
still holds a live lease. The old lease can no longer mark issuing. It
makes no business request and the replacement remains proposed.

Once an action has marked issuing, recovery still requires exact
connector proof that the transport never started. The timeout control
keeps the original operation available for verification. Deferred
drafts never start a review or send on reconnect alone.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/google-dispatch-expiry/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v -k home_review_replaces_unissued_expiry -k home_review_retires_an_expired_ready -k provably_unsent_google -k original_after_transport_timeout test_pilot_privacy

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-review-expiry-final
$wheel = (Get-Item .vance/wheels/home-review-expiry-final/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k home_review_replaces_unissued_expiry -k home_review_retires_an_expired_ready -k provably_unsent_google -k original_after_transport_timeout -k legacy_offline_review_stays_blocked -k offline_during_issuing test_pilot_privacy test_pilot_presence
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_calendar_plan test_pilot_receipts
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q -k status -k exact_review -k google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification test_pilot_readiness
```

All 820 distinct packaged tests passed, including 13 filtered phone
cases. The six focused cases passed four additional packaged runs. All
158 runtime paths matched source. Formatting, lint, targeted typing,
compilation and dependency checks passed. Evidence is indexed in
`.vance/home-review-expiry-evidence-index.json`.

These checks used the actual runtime and a synthetic Gmail mailbox. The
owner runtime remained disabled and spending was $0. The physical SMS
round trip still needs Bandwidth to confirm outbound access on the
existing trial using the saved HTTP 403 correlation.

## Enforce the saved task deadline before Google writes

The worker checks the action deadline when it starts and again inside
the transaction that marks the action issuing. A managed Google write
checks the saved deadline once more after reservation and before calling
the transport. These checks use the current task and lease. An approval
and lease that are still live cannot extend the task deadline.

Gmail OAuth and Calendar preflight each crossed the deadline with no
business write and no issuance marker. When Gmail crossed the deadline
after reservation, the connector saved its exact `not-submitted` proof.
Both journals were reopened. The original operation refused execution
and reconciliation without a provider call, and status reported that
the request expired before dispatch.

In a control, the clock crossed the deadline after Gmail transport had
already admitted the write. The worker verified the exact recipient,
subject and body in the fixture mailbox. A later saved-result read
returned the receipt without issuing another write. The new deadline
check sits before the mutation. The existing checks still govern
receipt verification. The previous package made a business write in
all three pre-dispatch cases and passed the admitted-write control.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/deadline-review-send/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -v -k google_deadline test_pilot_privacy

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-dispatch-expiry
$wheel = (Get-Item .vance/wheels/google-dispatch-expiry/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k google_deadline -k provably_unsent -k transport_timeout test_pilot_privacy
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_calendar_plan test_pilot_receipts
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage
& $python -m unittest -q -k status -k exact_review -k google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification test_pilot_readiness
```

All 818 distinct packaged tests passed, including 13 filtered phone
cases. The six focused cases passed four additional packaged runs. All
158 runtime paths matched source. Formatting, lint, compilation and
dependency checks passed. The four-module mypy comparison retained the
one existing engine diagnostic. Evidence is indexed in
`.vance/google-dispatch-expiry-evidence-index.json`.

These are fixture HTTP requests and actual local journal transactions.
The owner runtime stayed disabled and spending was $0. A handset
round trip still needs Bandwidth to confirm outbound access on the
existing free trial after the saved HTTP 403.

## Simulate a torn database write during a crew restart

The storage fault fixture uses the private crew browser protocol and
the real SQLite write-ahead log. It saves a multiline draft edit with
`synchronous=FULL`, then holds the writer lock while the separate
operator control publishes priority mute. The browser sees the stop
signal and is killed before it can save the mute in SQLite.

Two disposable images share the same database and pending mute file.
One has the complete write-ahead log. The other ends halfway through
the final commit frame of the edit and models a storage interruption
before that transaction reached durable media. The test applies the
fault to the copy after obtaining the original bytes through the real
editor. The connected owner database is outside the experiment.

Both copies open with link status `unknown` and the same pending mute.
An early Resume is discarded while the mute settles. A fresh Resume
then opens the exact draft. The complete image keeps the edited body
and revision. The torn image keeps the previous body and revision.
Retrying the same edit after Resume converges to the same new revision
in both images. After explicitly restoring the link, each database
passes `integrity_check`, has one draft and has no task to dispatch.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "prototype;$parser;prototype/tests;ops"
& $python -m unittest -v -k torn_wal test_pilot_local_voice

$wheel = (Get-Item .vance/wheels/crew-link-restart/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..8 | ForEach-Object {
    & $python -m unittest -q -k torn_wal test_pilot_local_voice
    if ($LASTEXITCODE -ne 0) { throw 'Crew storage fault test failed' }
}
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_contention test_pilot_voice_worker_storage
& $python -m unittest -q test_pilot_company_controls test_pilot_presence test_pilot_privacy test_pilot_context_handoff
```

The fixture exercises a process stop and the recovery of a partially
written final WAL frame. All eight packaged repetitions passed both
images. The 188 distinct packaged regression tests passed using the
unchanged runtime wheel from `0ff511a`. Lint and formatting passed.
Evidence is indexed in `.vance/crew-torn-wal-evidence-index.json`.
Hardware power loss, write-cache and rename durability, and access under
separate Windows sign-ins still need an approved device and crew
participants. This Windows host had one enabled local account. Owner
runtime disabled, $0, no live provider requests.

## Revalidate a restarted private crew profile

An authenticated local browser session takes an exclusive lock in the
profile state directory before reading or changing the saved link. An
admitted session changes a saved `online` link to `unknown`. It keeps
draft contents, draft versions and priority mute. A competing process for
the occupied profile is refused, and a separate profile opens normally.
An old launch token cannot reopen the profile or change its link.

The restart fixture saved a multiline draft, asserted priority mute
through the trusted local control and killed the real lab process with
its loopback connection open. A fresh process recovered the same draft
and mute. After Resume, the test explicitly restored the link and opened
a local `HOME REVIEW`. The task journal remained empty. The contention
fixture opened two distinct private profiles concurrently, refused a
second session for the first profile and confirmed that the other profile
could not retrieve its draft even with the exact draft identifier.

Both cases failed on the prior wheel at `2df4e33`. It restored `online`
after process loss and admitted the competing session. Both passed on
source and in three additional runs of the new package. All 674 distinct
packaged regression tests passed. All 158 runtime files matched source.
Lint, formatting, targeted typing, compilation and dependency checks
passed. The checks used loopback WebSockets and temporary profile
directories. The owner runtime stayed disabled and spending was $0. The
local evidence index is `.vance/crew-link-restart-evidence-index.json`.
Next, repeat the reconnect and priority mute sequence with separate
operating-system sign-ins and an actual power-loss exercise on an
approved test device.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$prior = (Get-Item .vance/wheels/voice-analysis-recovery/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k private_crew_process -k competing_private_crew test_pilot_local_voice

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/crew-link-restart
$wheel = (Get-Item .vance/wheels/crew-link-restart/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k private_crew_process -k competing_private_crew test_pilot_local_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_voice_interruption test_pilot_voice_analysis test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_contention test_pilot_voice_intake_time
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_profiles test_pilot_reply_evidence test_pilot_service
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_management test_pilot_rbm_runtime test_pilot_messages
& $python -m unittest -q -k context -k mute -k private -k company test_pilot_bandwidth_voice
```

## Recover a reserved Google write that never reached transport

The Google connector records `not-submitted` when an action has a write
reservation and the final authority or connection check refuses it before
transport. That state is terminal for the original operation. A timeout
after entry into transport keeps the original uncertain and available
for reconciliation. A process exit before the connector records proof
still uses the conservative recovery path.

After reconnect, `HOME REVIEW` can use this local proof to retire the
old task and open a fresh proposal. The proof matches the owner account,
operation ID, exact payload and Google subject. The newly proposed task
still needs delivery and approval. The same proof lets a spoken Calendar
correction retire the old request and open its exact replacement review.
Automatic retry of the original operation remains fenced.

The Gmail fixture lost the link immediately after reservation and reopened
both journals. A changed Google subject or recipient could not use the
proof. The original ID refused execution and reconciliation before any
provider request. After a fresh review and approval, one exact fixture
message reached the verified Sent state. The transport-timeout control
retained its original review. The phone fixture interrupted Calendar
after reservation, made one preflight GET and zero original writes, then
verified one corrected event after fresh RCS review and approval.

The prior wheel reproduced both stuck reviews and passed the timeout
control. The final wheel passed 586 distinct tests, including 21 phone
cases. All three focused cases passed three additional packaged runs.
All 158 runtime files matched source. Lint, formatting, targeted typing,
compilation and dependency checks passed. Local evidence is indexed in
`.vance/google-unsent-proof-evidence-index.json`. The owner task stayed
disabled and spending was $0. Live handset acceptance remains open.

```powershell
$python = './.venv/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/google-final-write-boundary-fixed/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v -k provably_unsent -k original_after_transport_timeout -k uses_proof_after_google_reserves test_pilot_privacy test_pilot_bandwidth_voice
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-unsent-proof
$wheel = (Get-Item .vance/wheels/google-unsent-proof/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_management
& $python -m unittest -q test_pilot_calendar_plan test_pilot_receipts test_pilot_revisions test_pilot_service test_pilot_adversarial test_pilot_draft_review test_pilot_context_handoff
& $python -m unittest -q -k correction -k clock -k streamed_calendar -k pending_google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_rbm_runtime test_pilot_bandwidth_integration
```

## Keep Google request preparation cancellable

The Google action worker records `issuing` when the prepared Gmail or
Calendar write reaches the connector's final request boundary. Credential
refresh, request construction and read-only preflight run with the task
still eligible for cancellation. The marker rechecks the lease, and the
connector rechecks current authority before handing the request to the
transport. The existing conservative recovery applies once the marker
commits. A dispatched operation uses its original receipt or
reconciliation path.

The prior package recorded `failed` at the `issuing` stage when link loss
interrupted Gmail credential refresh, which kept the saved home draft tied
to an unusable review. In the updated fixture, the only request before
reconnect is the token refresh. The old approval is cancelled and its
ID stays retired after the journal reopens. Reconnect starts no work.
A fresh exact review and approval issue one Gmail fixture write with the
same recipient, subject and body. The fixture checks that `issuing` was
durable when the outgoing write reached its transport.

The Calendar fixture also cancels during the initial event GET. It makes
no event write and records the action as cancelled before issuing. The
phone correction fixtures then pause the worker just before and just
after the marker. Both permit the existing preflight GET and block the
original POST. In the second case, the connector's missing write
reservation lets reconciliation retire the old action and open a fresh
review. The test after provider acceptance instead reconciles the exact
accepted event before reviewing an update.

The final wheel passed 583 distinct tests, including 20 phone cases.
The two new regressions passed three additional packaged runs. All 158
runtime files matched source. Lint, format, Google connector typing,
compilation and dependency checks passed. The worker's existing
`isinstance` type diagnostic also appears on the baseline wheel.
The wheel and results are indexed in
`.vance/google-final-write-boundary-evidence-index.json`.

A packaged loopback with local Vosk and Windows synthesis completed the
spoken Calendar correction, tool wait, fresh approval and matching text.
The Calendar fixture verified one Friday event from 3 to 4 p.m. Central.
The client checked four reply openings and recorded two clear commands.

```powershell
$python = './.venv/Scripts/python.exe'
$baseline = (Get-Item .vance/wheels/retired-carrier-sessions/*.whl).FullName
$env:PYTHONPATH = "$baseline;prototype/tests;ops"
& $python -m unittest -v -k dispatch_boundary test_pilot_privacy
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-final-write-boundary-fixed
$wheel = (Get-Item .vance/wheels/google-final-write-boundary-fixed/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_management
& $python -m unittest -q test_pilot_calendar_plan test_pilot_receipts test_pilot_revisions test_pilot_service test_pilot_adversarial test_pilot_draft_review test_pilot_context_handoff
& $python -m unittest -q -k correction -k clock -k streamed_calendar -k pending_google_disconnect test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_rbm_runtime test_pilot_bandwidth_integration
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
```

These are local connector and journal fixtures. Live handset access
and participant acceptance remain open. Spending was $0.

The habitat and dry-crew analogs persist messages home locally until an exact
review and approval. A baseline replay of `3f8e66c` showed a gap after approval.
When the worker had claimed the action and authenticated intake set the analog
link offline, the stale worker still wrote one message to the fixture mailbox.
The replay used an isolated SQLite store and the existing connector fixture.

## Reject delayed link confirmations and review requests

A signed phone message can reach the journal after a newer voice command
or a worker restart. The analog now saves the time of link transitions
and the worker-start boundary. A timed `Company online` confirmation
must come after the latest boundary to restore the link. A timed
`HOME REVIEW` request must come after restoration to open a review.
Equal timestamps require a fresh command. The ordering uses the
authenticated timestamp already captured by Bandwidth, RCS or iMessage.
Local controls and routes without a signed timestamp use intake order.

The prior wheel restored the link when an older Bandwidth-timed fixture
arrived after voice set it offline. The corrected rehearsal approved
an exact draft, recorded loss and priority mute by local voice intake,
then advanced the clock three days and reopened the database through the
worker command. Mute persisted until explicit resume. Delayed and
same-timestamp confirmations left the link offline. After a new
restoration, delayed and same-timestamp requests created zero new
reviews. The old approval stayed cancelled and the same draft ID and
payload survived. Fresh review, simulated delivery and a new signed-time
approval produced exactly one verified fixture mailbox write. A separate
check reopened a journal without the new column and verified that only a
fresh timed confirmation could restore its saved offline state.

These were isolated journal and connector fixtures. They exercised
local voice intake with text, the Bandwidth timestamp admission path,
the delivery transition and the actual worker startup command. Physical
power loss, participants, device audio and live carrier delivery remain
open. The owner worker stayed disabled and the rehearsal cost $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -v test_pilot_presence.PresenceTests.test_delayed_phone_link_controls_cannot_reopen_a_review_after_voice_loss_and_restart test_pilot_presence.PresenceTests.test_legacy_offline_journal_requires_a_new_timed_link_confirmation
```

The exact wheel passed 365 tests and matched 158 source paths. Both
targeted cases passed four packaged repetitions each. The wheel hash,
commands and results are recorded in `.vance/home-link-timing-evidence-index.json`.

## Recover after a torn journal commit

Two Windows fixture tests exercise a damaged copy of the SQLite write-ahead
log. A reader pins a checkpoint, then production code writes the transition
to the original journal. The test copies the database and log into a new
directory and removes the last eight bytes of the last commit frame from
the copy. SQLite rebuilds its shared-memory index when the copied database
reopens. Earlier complete commits and the independent mailbox state remain
available. [SQLite write-ahead log format](https://sqlite.org/fileformat2.html#wal_file_format)

- **Link loss before dispatch.** The intact journal has the offline link
  and cancelled approval. The torn copy recovers the preceding online link
  and approved task. The actual worker startup path marks the link unknown
  and retires the old approval before claiming work. Reconnect after a
  simulated three-day delay sends nothing. A new exact review and approval
  produce one fixture message with the original recipient, subject and body.
- **Receipt after provider acceptance.** A loopback Gmail fixture accepts
  one message and the connector verifies it. The torn copy recovers the
  issuing marker with no local completed receipt. Worker startup records
  uncertainty. Reconnect and repeat review preserve the same action ID
  and make zero mailbox calls. Explicit reconciliation restores the
  original verified receipt from the separate connector journal with zero
  additional mailbox calls. The saved status still distinguishes the
  Sent-folder result from recipient delivery.

The existing socket-drop comparison still recovers an accepted message
using three GETs when the connector receipt itself is missing. The new
faults run on disposable fixture copies. They simulate an incomplete final
write and preserve the original operator database. Physical power cuts and
participant trials remain open.

The three focused source cases and 186 focused tests against the retained
wheel passed. Both torn cases also passed four packaged repetitions each.
All 155 packaged runtime files matched source. Owner disabled, no live
requests and $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_presence.PresenceTests.test_restart_retires_approval_after_a_torn_link_loss_commit test_pilot_presence.PresenceTests.test_home_send_recovers_over_loopback_after_a_torn_receipt_commit -v
$wheel = Get-Item .vance/wheels/phone-segment-confidence/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_presence test_pilot_google test_pilot_google_review test_pilot_privacy test_pilot_company_controls test_pilot_context_handoff test_pilot_revisions -q
```

## Corrections stay in their own context

The `5ef7d10` package let an ordinary conversation revise a private
home review after Company mode ended. Both an exact task ID and an
implicit subject correction sent the original payload to the normal
reasoner. Each created a replacement with a fresh approval but no home
draft binding. The worker sent each replacement to a fixture mailbox
after authenticated intake marked the analog link offline.

Normal corrections now exclude Company actions. An implicit correction
stops looking for older work when it reaches a Company action link.
It asks for clarification when it has no newer eligible link.
The original review stays attached to the home draft until the owner
requests fresh review in Company after reconnect.
Normal correction, approval and dispatch checks follow saved replacement
lineage, so an older replacement cannot acquire home review authority.
Known legacy correction replies stay out of ordinary recall and pending
text delivery. Their saved audit state is available for local inspection.

The regression runs both correction forms against the old wheel and
the updated source and wheel. It also reopens a journal containing a
legacy replacement and outbox notice, then checks normal recall,
explicit status, approval and the issuing boundary. The updated path
makes zero sends in the regression. The existing reconnect scenario
still verifies one exact fixture email after fresh home review and
approval. These use isolated state and a fixture mailbox. The owner
runtime stayed disabled and spending was $0. An intermediate package
also found a regression in ordinary action recovery across a mode
switch. The final package preserves the original read-only recovery.
The full pilot passed 974 tests with two scheduler skips. The final
wheel passed 107 tests and matched all 150 source paths.
Lint, formatting, typing for the four changed modules, compilation and
dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_presence test_pilot_revisions test_pilot_privacy test_pilot_context_handoff -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-correction
.\.venv\Scripts\python.exe .vance/check-home-correction-wheel.py
```

Next rehearse private voice and a deliberate link loss with a participant,
then reconcile the original operation before any new approved dispatch.
Actual owner texting still needs Bandwidth send authorization and evidence
from the handset. Physical power loss still needs separate verification.

## Selecting a saved draft by recipient or subject

The previous resolver could return the only saved home draft when
the owner asked about a different recipient. It could also report
ambiguity when the owner gave an exact address that matched one of
several drafts. The initial regression reproduced both behaviors.

Company now takes exact address and quoted-subject filters from the
authenticated owner's current turn. Address comparisons ignore ASCII
case. Subject comparisons use the exact saved text. An address or
long hexadecimal string inside the quoted subject stays part of
that subject. If the owner supplies more than one type of reference,
all of them must identify the same draft. Multiple candidates or a
recipient phrase without an address prompt a clarification. Candidate
lookup remains scoped to the current account, Company context and
permission epoch. The model still selects a read with empty arguments.

The socket-drop fixture used a recipient for the held SMS and a
quoted subject for the held browser reply. A new matching draft
arrived after both questions. After reconciliation, both replies
still reported the verified result for the original draft. A separate
question about a mismatched address disclosed no receipt, and the
independent fixture mailbox still counted one send.

The existing local Qwen passed eight synthetic text and browser voice
checks. It selected the read for literal address, quoted subject,
combined selectors and a plain request. A missing address match and
conflicting details stayed unavailable. Two named-recipient questions
prompted clarification. The matched synthetic warm-up took 41.91
seconds. After warm-up, the eight reply-text times had a 6.31-second
median and 14.05-second maximum. The isolated wrapper exited
successfully and closed its port. Spending and external provider
requests were zero.

The full pilot passed 948 tests with two scheduler skips in 214.92
seconds. The wheel passed 184 checks and matched all 150 package
paths. Lint, formatting, targeted typing, compilation and dependencies
passed. Live handset verification still depends on resolving
Bandwidth's outbound HTTP 403.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/run-company-selectors-model.py company
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/company-selectors
.\.venv\Scripts\python.exe .vance/check-company-selectors-wheel.py
```

## First Company question after startup

The pinned local Qwen ran four fresh model-only processes in sequence
with the other test suites stopped. All used the same synthetic draft,
first SMS question and subsequent browser voice turn. The native model
had one slot. The Company warm-up contained the public offline
knowledge note and a synthetic acknowledgment request. It carried
zero owner messages, personal facts or connected data.

| Warm-up before first SMS | Warm-up | First SMS | Subsequent browser voice text |
| --- | ---: | ---: | ---: |
| Transport ready only | 0 s | 60.08 s, deadline | 5.19 s |
| Existing assistant probe | 71.87 s | 41.28 s | 5.24 s |
| Company probe, first run | 83.57 s | 18.85 s | 4.93 s |
| Company probe, second run | 77.99 s | 17.99 s | 4.88 s |

The first SMS reused 1,676 of 2,724 prompt tokens after the assistant
probe and 2,336 after the first Company probe. The matched probe cuts
the wait after the question. The two warm-up-plus-reply totals were
102.42 and 95.98 seconds. Managed startup continues with its existing
single assistant probe.

A compact experimental prompt completed the first question in 46.71
seconds and passed 7 of 15 routing and saved-state checks. It gave saved
draft outcomes in prose when it should have used the tool. One fixture
had a verified Sent receipt while the model asserted that the draft
had never been sent. The host now withholds recognizable affirmative
and negative draft-state claims without a receipt. The fallback points
to the exact local `HOME STATUS` control.

A second experiment added synthetic examples of status, clarification
and a new send request. It passed 15 of 15 routing and saved-state
checks, including both held-out requests. Its first question took
48.59 seconds. A four-turn replay through the actual prompt selector
passed, with a 44.20-second first question. In the standalone
conversation case, the experimental model invented a childhood memory.
That behavior required a further change before adoption.

A third compact trial added instructions about personal memories and
passed 16 of 16 routing and saved-state checks. The first question took
47.60 seconds, with a 6.23-second median and 21.16-second maximum for
the remaining 15 turns. Its answer about childhood correctly declined
to claim one. Its ordinary rain conversation still claimed to remember
walking through a garden and offered unrelated drafting. The existing
guard returned a generic reply. The established Company prompt remains
active because that ordinary case missed the intended conversation.

With the compact candidate loaded after the regular assistant warm-up,
one first question took 45.11 seconds after 69.34 seconds of warm-up.
The candidate reused 148 of 1,620 prompt tokens. The current prompt's
corresponding run used 1,676 of 2,724 and took 41.28 seconds after its
71.87-second warm-up. These single-run comparisons do not demonstrate a
startup gain for that path.

The released reply guard withheld all seven archived draft-status
assertions from the first compact trial. Text and browser voice
fixtures exercised terminal Company model outages, discovered the
exact `HOME STATUS` command from the fallback, and read the saved
draft without inference or external work. Socket-drop recovery still
reported the verified Sent receipt. All isolated model processes
closed their ports with zero external provider requests and $0 spent.

The full pilot passed 947 tests with two scheduler skips in
217.32 seconds. The wheel passed 183 checks and matched all 150
package paths. Lint, formatting, targeted typing, compilation and
dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
foreach ($arm in @('cold','assistant','company','company-repeat')) {
    .\.venv\Scripts\python.exe .vance/run-company-prefill.py $arm
}
.\.venv\Scripts\python.exe .vance/run-company-compact-candidate.py
.\.venv\Scripts\python.exe .vance/run-company-compact-examples.py
.\.venv\Scripts\python.exe .vance/run-company-compact-production.py
.\.venv\Scripts\python.exe .vance/run-company-compact-verified.py
.\.venv\Scripts\python.exe .vance/run-company-prefill-compact.py assistant
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/company-startup
.\.venv\Scripts\python.exe .vance/check-company-startup-wheel.py
```

The private record identifies which experimental source each arm
loaded. Both selector-based compact replays use that experimental
source. The published branch retains the established selector.

## Natural questions about home drafts

A Company conversation can ask about a saved home draft in ordinary
language. The model selects `company.home_status` with empty arguments.
The host reads the authenticated turn and uses its exact draft ID or
the only draft in that account and Company context when the question
arrived. Several drafts prompt a clarification. The model receives no
candidate payloads and cannot designate a draft or dispatch work.

The reply uses the saved receipt. An open draft, uncertain provider
attempt and verified Sent result each have distinct wording. Exact
`HOME STATUS <draft-id>` remains available while the model is offline.
The outbox and supported voice playback refresh the selected draft
before release. In the socket-drop test, a new draft arrived after the
status question. Both queued replies still reported the original
verified Sent result. The independent mailbox counted one send.

Previously entered literal home-message payloads stay in the private
draft view and are represented by a short reference in model history.
The host also refuses a status selection for recognizable direct
requests to send, retry or change work. The normal action executor
rejects the read capability if it appears as a persisted action.

### Local Qwen results

The first isolated Qwen3-4B arm passed 9 of 10 routing and saved-state
checks. It misclassified a request to send as an outcome question.
The revised Company instructions and host guard passed 11 of 12 checks
with two held-out prompts. The first status query hit its 60-second
deadline. On the later held-out send request, the model again selected
the read. The host withheld the read and pointed to exact review.
Neither trial sent another message or produced an approval.

The first request took 49.95 seconds for v3 and 60.10 seconds for v4.
Subsequent v3 turns had a 10.10-second median and 25.61-second maximum
(9 turns). Subsequent v4 turns had a 13.14-second median and
44.00-second maximum (11 turns). Tests overlapped the native runs.
These are wall times for synthetic text and browser voice turns against
loopback model transport. The quote case selected no tool and
received a generic reply from the completion guard. Both isolated
model processes exited successfully and closed their ports. External
provider calls and spending were zero.

The concurrent full regression run hit Windows socket error 10053 while
testing the model gateway's content-type rejection. The three gateway
tests passed immediately on their own. The isolated full run passed
946 tests with two scheduler skips in 216.59 seconds. The wheel passed
244 tests and matched all 150 packaged paths. Lint, formatting,
compilation and dependency checks passed. The engine typing diagnostic
matched the baseline.

The follow-up cold and synthetic warm-up trials appear above.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/run-natural-home-model.py
.\.venv\Scripts\python.exe .vance/run-natural-home-model-v4.py
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/natural-home-v4
.\.venv\Scripts\python.exe .vance/check-natural-home-v4-wheel.py
```

## Live Gmail search and saved home status

On November 20 at 11:06 UTC, a read-only probe used the already
approved November 16 self-send. Metadata retrieved by its saved API ID
returned HTTP 200, the exact operation marker and a rewritten RFC
Message-ID. The original RFC lookup returned HTTP 200 with zero
results. The exact custom-header lookup returned HTTP 200 with one
result and no next page. The result matched the saved API ID. A bounded
recipient and time lookup returned two candidates, illustrating why the
operation identity matters.

The probe used one OAuth refresh against a disposable encrypted copy
and four Gmail GETs. It read metadata only from the known approved
message, fetched no bodies and sent nothing. The original token store
and approval manifest hashes remained identical. The live check proves
search discovery for this saved message. The socket-drop fixture below
exercises the complete recovery and payload verification.

Within the active Company context, `HOME STATUS <draft-id>` reads
saved status by draft ID. It opens no approval. A local draft remains
readable while offline. A recovered Gmail receipt gives the Sent result
and leaves recipient delivery unconfirmed. The activity view retains
structured evidence.

The socket-drop regression now asks for status before reconciliation
and holds that reply in the SMS outbox and browser playback queue.
The outbox replaces stale uncertainty and the browser prepares the
verified Sent result after recovery. Another account,
another Company context and the ordinary assistant cannot retrieve the
draft through this control. Status performs zero inference or provider
calls. The independent fixture mailbox still counts one send.
A signed phone callback fixture also reads an unreviewed draft through
the assistant journal and leaves it local.

The full run collected 944 tests with 942 passes and two scheduler
skips. A signed phone case added after that run began passed separately.
The wheel passed 191 tests including all three status scenarios, and
matched all 150 package paths. Lint, formatting, targeted production
typing, compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_service.VoiceServiceTests.test_signed_phone_reads_a_home_draft_from_the_current_company_context -v
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-status
.\.venv\Scripts\python.exe .vance/check-home-status-wheel.py
```

The read-only run preserved the original uncertain SMS journal.
Outbound owner SMS remains gated by Bandwidth HTTP 403. A participant
rehearsal and physical link-loss evidence still need completion.

## Connection drops before Gmail's response

A loopback mailbox accepted one approved home message, rewrote its
RFC Message-ID and closed the socket before returning the API ID.
The production connector recorded uncertainty. After a simulated
three-day offline period and store reopen, reconnect and repeat
review left that same operation attached to the draft.

Explicit reconciliation previously returned uncertainty because
the RFC lookup could no longer find the message. It now searches
for the reserved operation's custom header when the RFC search is
empty. The fixture recovered the original receipt with three GETs.
It compared the raw sender, recipient, subject and full body.
The task moved from uncertain to verified in the Sent mailbox.
The independent mailbox still contained one message and recipient
delivery stayed unknown.

The negative cases supplied duplicate results, a partial page,
the wrong marker, and a legacy message with no marker and a
rewritten RFC ID. All retained uncertainty. These checks used real
loopback HTTP with synthetic credentials and message data. The later
read-only live header check is recorded above.

The full pilot passed 941 tests with two scheduler skips. The wheel
passed 94 focused checks, and all 150 packaged paths matched source.
Lint, formatting, compilation and dependency checks passed. The
Gmail MIME typing diagnostics match the baseline. Spending was $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_google test_pilot_google_review test_pilot_presence test_pilot_privacy -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-link-socket-recovery
.\.venv\Scripts\python.exe .vance/check-home-link-socket-recovery-wheel.py
```

## Worker restart with a saved online link

The previous implementation could dispatch an approved home draft
after the worker stopped abruptly, even though no new process had
confirmed the saved online link. The reproduction acquired the worker
lock, approved the draft and exited with `os._exit(23)`. The replacement
entered the actual worker command with its fixture clock advanced by
30 seconds and sent once using the old approval.

The worker now checks the saved link before its first claim, under its
exclusive runtime lock. It marks the saved online link unknown and
retires unissued home approvals and their pending review notices in one
SQLite transaction. The exact local draft and its previous operation
remain inspectable. Already issuing home operations become uncertain
immediately. Their original ID and recovery arguments stay attached to
the draft for verification.

Restart also preserves an authenticated `HOME QUEUE` request waiting
to save its draft in the same private context. The worker saves that
literal payload locally. Other stale turns retain their prior generation.

In the updated fixture, the worker processed ordinary pending work
and made zero home sends after restart. After a simulated three-day
gap, reconnect produced neither a send nor a review. Fresh exact
review and approval produced one verified fixture send of the
original payload. A second fixture persisted acceptance before
exiting. The restarted worker retained the uncertain operation and
made zero additional attempts across reconnect and repeat review.

Run the continuous worker during a connected rehearsal. A fresh
`worker --once` invocation also applies the restart check before its
one claim. Then `Company online` confirms the analog link, and
`HOME REVIEW` and exact approval govern any later dispatch. The
rehearsal uses abrupt process exit and an on-disk fixture mailbox.
Physical outage and participant acceptance remain open.

The full suite passed 939 tests with two scheduler skips. The packaged
restart and related privacy/control checks passed 62 tests. All 150
wheel paths match source. Lint, formatting, targeted typing,
compilation and dependency checks passed. Spending was $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_presence test_pilot_company_controls test_pilot_voice_worker_storage -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/home-worker-restart-final
.\.venv\Scripts\python.exe .vance/check-home-worker-restart-final-wheel.py
```

## Recovery behavior

- The account's analog link change and its dispatch fence are committed in the
  same authenticated intake transaction. This works from owner SMS or a local
  voice session. The reply worker can stop or restart after the transaction.
- An approved or proposed home message that has yet to reach the issuing
  marker is retired. The original action ID and review history stay available
  for inspection. The exact draft remains local. Repeated `Company online`
  while already online preserves a valid current review.
- When the link returns online, the owner can request review of a retained draft.
  Reconnection queues no send or review. An explicit `HOME REVIEW` creates one
  fresh review for a retired draft. The new task has a new ID, retains the exact destination,
  subject and body, and needs fresh approval. A standing Gmail grant cannot
  approve it. The earlier ID remains retired and duplicate review requests
  resolve to the current task.
- Approval, worker selection and issuing check the current link for home
  reviews. Reconnection also fences legacy reviews that were left pending by
  the previous implementation. A review that expired before issuing can be
  reviewed again after reconnect with its original expiry still in activity.
- At the issuing boundary, link loss records a request to stop further writes.
  A provider may already have accepted the current attempt. The original
  operation stays attached to the draft for verification. Reconnect and review
  cannot replace it or replay the send. Work that times out at that boundary
  stays uncertain until there is receipt or reconciliation evidence.

The analog link scopes messages home. Human mission and dive communications
use their own equipment and authority. Priority mute and external task
controls continue to serve separate purposes.

## Demonstration

The regression uses the actual Store, approval and action paths with a fixture
mailbox. It claims an approved home action, commits `Company offline` in a
child process and exits the child with `os._exit(23)` before its reply worker
runs. The parent tries the stale lease and checks that nothing reaches the
mailbox. After a simulated three-day delay and a database reopen, reconnect
preserves the draft and creates no task. A fresh exact review and approval
then produce exactly one attempt and one message, with its recipient and
entire payload compared to the original draft.

A separate case records one fixture provider acceptance before the worker's
receipt exists, then commits offline from an authenticated local voice turn.
Lease expiry leaves the operation uncertain. Reconnect and repeat review
preserve the original operation ID and the one fixture send. A legacy-store
case verifies offline approval and claim are blocked and fresh review works
following expiry. These are process-loss and simulated-link observations.
Physical power loss, actual crew deployments, real carrier reconnection and
provider-side reconciliation remain separate acceptance gates.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -q test_pilot_presence
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.venv\Scripts\python.exe -m mypy prototype/imperium/pilot/presence.py prototype/imperium/pilot/store.py
```

The private evidence includes the failing pre-fix test, the baseline fixture
send and the post-fix test output. The full pilot suite ran 741 tests, with 739
passing and two existing opt-in scheduler skips. The three new scenarios also
passed against the packaged wheel. Both changed modules passed targeted mypy.
The owner service stays disabled. Real provider writes and spending were zero.
Next exercise the protected queue in a dry-crew session using noisy simulated
contact loss and priority mute, with
separate evidence for any production communications.
