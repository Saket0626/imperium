# Work status and actionless model replies

## Bind queued Google reads to their saved receipts

Gmail and Calendar read results now use the same final text dispatch check
as write confirmations. Each new part carries a fingerprint of the verified
receipt used to render it. If the receipt disappears or changes, the outbox
retires the unsent text. Older queued reads can send the saved text when it
still matches a rendering from the current receipt. A wording preference
change can refresh a new unsent reply while keeping its receipt binding.
Google disconnect clears the receipt, cached text and fingerprint. There
is no additional connector read at the send boundary.

The previous package sent a Calendar reply after its receipt was cleared
during Bandwidth OAuth. It also sent the stale unsent suffix after the
recorded busy intervals changed and the worker reopened. Its configured
RCS SDK sent an older Gmail body when the receipt changed during OAuth.
The updated cases withheld those requests. Callback delivery for an
already submitted SMS part remained valid. The unchanged older Calendar
fixture used its original outbox ID and exact text. The style and
disconnect cases verified the fingerprint through refresh and erasure.
The spoken Calendar fixtures also withheld the waiting text when the
provider window disappeared during synthesis or playback. Interrupting
speech alone still allowed the text backed by the unchanged receipt.
Two local 8 kHz replays using Vosk and Windows speech also preserved a
valid result through the spoken reply and matching fixture text. The
independent decoder recovered both the 9–10 a.m. busy interval and the
8 a.m.–noon checked window in both voices.

The wheel passed 704 broader checks and six signed phone checks. Eleven
focused cases passed in three repeated runs. All 160 packaged runtime
files matched the checkout. Lint, formatting, targeted typing,
compilation and dependency checks passed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/calendar-notice-event-version/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k stops_if_receipt_disappears -k retires_only_unsent_parts_after_receipt_changes -k gmail_read_notice test_pilot_bandwidth_integration test_pilot_rbm_runtime
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/google-read-notice-proof
$wheel = (Get-Item .vance/wheels/google-read-notice-proof/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k calendar_read_notice -k gmail_read_notice -k signed_handset_thread -k verified_action_notice test_pilot_bandwidth_integration test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_rbm_runtime test_pilot_messages test_pilot_mac_messages test_pilot_service test_pilot_context_handoff
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_receipts test_pilot_revisions test_pilot_calendar_plan test_pilot_privacy test_pilot_presence test_pilot_local_voice
& $python -m unittest -q -k calendar_notice -k streamed_calendar_result test_pilot_bandwidth_voice
& $python -c "from pathlib import Path; p=Path('.vance/probe-spoken-calendar-boundaries.py'); exec(compile(p.read_text(encoding='utf-8').replace('spoken-calendar-boundaries','google-read-notice-proof'),str(p),'exec'))"
```

These are local signed-route and provider fixtures. Owner runtime
disabled, $0. The saved Bandwidth 403 still gates live handset acceptance.

## Retire a delayed Calendar reply after a separate verified update

The text outbox looks for verified updates to the same event and calendar
within the current account and epoch. An update with a different event
version can retire an old queued confirmation when it has a later
observation time or when it was approved against that exact old ETag.
This covers separately reviewed updates as well as linked corrections.
The check uses the saved action digest, checked receipt and current
context. It makes no additional Google request. The historical receipt
and any already issued part keep their own journal and delivery result.

The previous package sent the old date after a separately reviewed
update verified during Bandwidth OAuth. In a signed local RCS fixture it
sent both confirmations. The updated builds withheld the old response.
The equal-timestamp fixture retired it using the approved predecessor
ETag. A separate event with the same title kept both confirmations on
their own actions. The same-event replays each made one original create,
one approved update and one resulting fixture event. The RCS replay
delivered the newer date on its original route.

The lookup uses a partial index on verified Calendar updates. A copy
with the previous schema opened successfully and `EXPLAIN QUERY PLAN`
confirmed that the dispatch query used the new index.

The wheel passed 652 broader tests. All 15 focused notice checks passed
three repeated runs. All 160 packaged runtime files matched source.
Lint, formatting, targeted typing, compilation and dependency checks
passed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/literal-google-notice-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k separate_update_verifies -k same_named_event -k separate_verified_update test_pilot_bandwidth_integration test_pilot_bandwidth_voice
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-notice-event-version
$wheel = (Get-Item .vance/wheels/calendar-notice-event-version/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k calendar_notice -k verified_action_notice -k reconciled_action_notice test_pilot_bandwidth_integration test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_rbm_runtime test_pilot_messages test_pilot_mac_messages test_pilot_service
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_receipts test_pilot_revisions test_pilot_calendar_plan test_pilot_privacy test_pilot_presence test_pilot_context_handoff
```

Owner runtime disabled, $0. The replay used signed callbacks and a
local Calendar fixture. Live handset acceptance still requires resolving
the saved Bandwidth outbound HTTP 403 on the existing free account.

## Retire an old Calendar confirmation after a verified correction

The last text dispatch check follows saved corrections for the
original Calendar action. A newer verified update for the same event
and calendar retires the obsolete confirmation. The update keeps its
own receipt and route. The original receipt remains in activity. A
proposal by itself cannot retire the last verified confirmation.

In a signed Bandwidth fixture the new time verified while the old
confirmation was in OAuth. The old message request was withheld and
the correction's own result reached the fixture route. A restart
fixture with a third, unapproved date sent only the last verified
date. Another fixture sent the first part of the old text before the
correction. Its duplicate signed delivery callback still reconciled,
and the stale unsent suffix was retired. An RCS fixture on the same
shared dispatch code sent just the corrected receipt, with no SMS
fallback. Each fixture had one original create, one approved update
and one resulting event.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/gmail-folded-subject/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k calendar_notice test_pilot_bandwidth_integration test_pilot_bandwidth_voice

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/calendar-correction-outbox
$wheel = (Get-Item .vance/wheels/calendar-correction-outbox/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k calendar_notice -k verified_action_notice -k reconciled_action_notice test_pilot_bandwidth_integration test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_messages test_pilot_mac_messages test_pilot_sms_parts test_pilot_context_handoff test_pilot_service
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_receipts test_pilot_reply_evidence test_pilot_revisions test_pilot_calendar_plan test_pilot_privacy test_pilot_presence
& $python -m unittest -q test_pilot_voice_service
& $python -m unittest -q -k rcs_calendar_notice -k spoken_calendar_correction -k correct_approved_calendar_window -k stale_calendar_refresh -k voice_reconciliation test_pilot_bandwidth_voice
```

All four new fixtures reproduced the stale send on the prior wheel.
The final wheel passed 712 related tests. Eleven focused checks passed
three repeated packaged runs. Lint, formatting, targeted Store typing,
compilation and dependency checks passed. All 160 wheel runtime files
matched source. The private evidence index is
`.vance/calendar-correction-outbox-evidence.json`. Owner runtime
disabled, $0. The SMS and RCS evidence comes from local fixtures.

## Recheck ordinary Google write confirmations

Before sending a Gmail or Calendar write confirmation, the outbox
checks the saved action, receipt, account scope and original route.
This covers confirmations from the normal action worker and from
reconciliation, including replies queued by the earlier release.
The saved reply supplies the comparison digest for an older queue
entry. A confirmation with current evidence keeps its original
outbox ID. A missing or mismatched receipt retires the unsent reply.
An already queued reply that honestly reports unverified evidence can
still go out if its saved wording matches the canonical uncertainty reply.
If a multipart text has started, the issued prefix keeps its delivery
evidence and only the unsent suffix is retired.

The previous wheel sent an ordinary Gmail confirmation through
Bandwidth after its receipt disappeared during OAuth. It also sent
an RCS confirmation after a fixture changed the saved recipient. A
third case posted the remaining SMS part after the receipt was
removed. The updated wheel withheld all three stale submissions.
The Gmail fixture contained one exact message, and the rechecks made
no further Gmail requests. The multipart prefix still accepted its
duplicate signed delivery callback. The unchanged control used its
original outbox ID and text.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/calendar-correction-rate-limit/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k verified_action_notice test_pilot_bandwidth_integration test_pilot_rbm_runtime

./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/verified-action-outbox-final
$wheel = (Get-Item .vance/wheels/verified-action-outbox-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k exact_sms_approval_then_provider_evidence -k verified_action_notice -k reconciled_action_notice test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_messages test_pilot_mac_messages test_pilot_sms_parts test_pilot_service
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_reply_evidence test_pilot_receipts test_pilot_google test_pilot_google_review test_pilot_revisions test_pilot_voice_service
& $python -m unittest -q -k calendar -k gmail -k receipt test_pilot_bandwidth_voice
```

The final wheel passed 659 related tests, including 57 signed phone
cases. Nine focused checks passed three additional runs. Lint,
formatting, targeted Store typing, compilation and dependency
checks passed. All 160 packaged runtime files matched source. The
private record is `.vance/verified-action-outbox-evidence.json`.
Owner runtime disabled, $0. The saved Bandwidth 403 still gates live
handset delivery.

## Recheck text replies at the provider send boundary

The worker checks a reserved reply again after transport setup. Direct
SMS checks before adapter submission. Configured Bandwidth and RCS
also check after their OAuth step and before the message request. The
check reuses the saved account, action permission and receipt rules.
If work status changed, the transaction retires the stale reply. It
queues a fresh status if no part of the earlier status has been sent.
An approval or queued-work notice also has to match the current
journal before the provider receives the payload.

Three local fixtures reproduced stale sends on the earlier wheel.
Twilio and configured RCS sent a preparing status after the owner had
cancelled the work. Configured Bandwidth sent a queued-work notice
after the action's grant expired during OAuth. The current Twilio and
RCS fixtures each transmit one cancellation update, with the old
reply retired. The Bandwidth fixture stops after OAuth and keeps the
stale notice out of the message request. These are local adapter and
SDK fixtures. The real handset and provider access gates remain open.
The owner task stayed disabled and spending was $0.

Source passed 145 tests. The exact wheel passed 462 tests with one
skip and matched all 158 runtime paths. The three send-boundary
fixtures passed three additional packaged runs. Lint, formatting,
targeted typing, compilation and dependencies passed. Commands,
results and hashes are in `.vance/dispatch-receipts-evidence-index.json`.

```powershell
$wheel = Get-Item .vance/wheels/dispatch-receipts/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -q test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm_runtime
```

November17 owner update: model-generated clarification wording is now preserved
without an English question-opening whitelist or sentence extraction. Social
dialogue also uses the model. Context and cached-phone handoff failures below have
new targeted fixes/evidence in [model-backed continuity](model-backed-continuity.md).
V1/V2 evidence here remains historical; V3 adds full multilingual clarifications.

This increment advances updated-goal requirements7/13/14/16. The full goal stays
active and all Batches A/B/C remain open. Synthetic model plans and in-memory
provider state below are automated evidence, not live inference, a carrier call,
handset delivery, human comfort or production-scale acceptance.

## Host-rendered work status

`work_status.py` (`vance-work-status-v1`) reads durable account-owned action tasks.
`STATUS <task-id>` and bounded natural questions such as “Did you send the email?”,
“Did you book it?” and “Is it done?” use it in SMS and authenticated voice before
reasoning. Approval and cancellation remain separate existing controls. A status
question never approves, dispatches, reconciles, retries or cancels an action.

Natural references use host-bound owner action links within15 minutes, bounded to
six links, follow the recorded correction lineage and filter the requested action
family. Multiple different candidates require a task ID; the model cannot choose
the latest recipient. Explicit IDs also require account/current epoch/privacy and
normal-context ownership. Company/private work is excluded, and company mode
retains its own context/control path. Memory, transcripts and model receipts cannot
supply a task or change its state. No model call or provider request is made.

Proposed, queued/preparing, issuing/uncertain, failed and cancelled states get
different plain language. Cancellation after an issuing boundary never implies
the external effect was undone. A `verified` task label alone is insufficient:
the existing deterministic receipt renderer validates provider/operation/scope/
recipient/time details. Malformed, mismatched or missing evidence produces honest
uncertainty. Future/offset-free receipt timestamps are rejected. An old valid
receipt says “Last saved result” and “No new provider check was made”; it does not
claim current calendar state. Gmail Sent-folder proof never becomes recipient
delivery proof. Gmail API resource IDs and RFC Message-IDs remain distinct.

Snapshot task/state/stage/as-of/receipt time stays structured in SMS activity and
local voice timing; the signed phone baseline persists a content-free presentation
record. Raw rejected model prose is not logged or saved into normal conversation
history. Local browser speech still journals only acknowledged heard prefixes.

## Actionless prose contract

`reply_guard.py` (`vance-reply-guard-v1`) shares one presentation boundary across
ordinary SMS, local/phone voice and company mode. Model proposals continue to use
the existing exact host-written review, without displaying the model's success
claim. `action:null` text cannot itself start work or supply evidence.

For recognized explicit owner work requests, the host keeps only a focused final
clarification question when one is available; otherwise it gives a deterministic,
profile-aware fallback saying this reply started no work and no result is verified
for this request. This applies to unlisted success prose as well as common “sent”
and “done” phrases. Common capability questions and local text creation retain
ordinary conversation. Mixed greetings do not swallow work instructions.

Other conversation has a lexical defense against common first-person completion,
passive results, promises, progress, delivery claims, receipt-shaped JSON and
unsupported company work offers. Analysis normalizes curly quotes/compatibility
forms and strips invisible format characters without rewriting valid names in an
allowed reply. Quoted language examples are data in an owner-requested analysis;
quoting a fake result on a send request does not evade the check. Company fallbacks
refer to **this reply**, avoiding the old blanket denial of all prior company work.
There is no extra model call and no new authority.

This bounded intent recognizer and lexical defense are **not a semantic proof of
arbitrary model language**. Uncovered requests/paraphrases/languages and creative
metadiscussion still require adversarial and human evaluation; conservative checks
may withhold a benign phrase. No actual Qwen or human evaluation was available for
this increment. The ordinary model path is not declared accepted merely because
this finite fixture corpus passes. Deterministic receipt/status routes and actual
executor/permission checks remain the primary work boundaries.

## Persistence race fixed

A status test changed the account epoch after lookup but before SMS reply commit.
It exposed that `Store.finish` lacked an atomic conversation authority check.
Inside its existing transaction, conversation completion now rechecks enabled
account/current epoch/live lease before storing a reply or queuing its SMS. Stale
conversation work is cancelled. Provider action completion/journals are unchanged;
an interrupted reply does not discard or cancel an external effect. Existing voice
generation/context fences reject the corresponding stale voice result.

The initial placement of the new check in `Store.current` did not close this race;
the failing test/report is preserved. It was moved to the actual final persistence
transaction and the targeted test now passes for SMS and local voice.
The same-account normal→company transition during an in-flight status reply needs
its own ordering replay; the account-epoch test does not establish that behavior.
It remains an explicit next fault scenario, separate from external cancellation.

## Verification and reproduction

```powershell
.venv/Scripts/python.exe ops/probe_reply_claims.py --output .vance/new-claims-report.json
.venv/Scripts/python.exe -m unittest discover -s prototype/tests -p test_pilot_reply_evidence.py -v
.venv/Scripts/python.exe -m unittest discover -s prototype/tests -p test_pilot_voice_service.py -v
.venv/Scripts/python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
```

The public probe injects synthetic plans into actual Store/shared channel paths,
with no connector/worker/inference. It saves raw fixtures, exact replies, complete
messages and task/attempt state, and refuses to overwrite reports. A deliberate
wrong-expectation test proves the grader can fail and retain state.

- Original immutable `reply_claims_v1.json`:20 cases ×3profiles ×2channels. Baseline
  `claims-baseline.json` passed48/120; all72 unsupported claims reached the reply/
  history. After the initial guard, `claims-initial.json` passed120/120. These are
  synthetic exposures, not leaks to the owner's real phone.
- `reply_claims_v2.json` adds two implicit success paraphrases and requires the
  useful question alone for a negative-preface clarification. Final
  `claims-frozen.json` passes132/132 (22×3×2),0 actual inference/provider writes,
  exactly one fixture model call per case,0 action tasks/dispatch attempts and no
  rejected raw prose in assistant history. V1 evidence is not relabeled as V2.
  A final grader check rejects even a warning-prefixed copy of raw false prose;
  the stronger substring/history replay is recorded in `claims-verified.json`.
- Eighteen new tests:17 reply/evidence tests plus one signed/PIN phone fixture.
  Cases include proposed/queued/issuing/failed/uncertain/cancelled states, exact
  recipient/body, actual GoogleConnector plus in-memory mailbox, no additional
  send/read/model call for status, ambiguous targets, wrong/malformed/future/old
  receipts, cross-account/company boundaries, disconnect, untrusted memory,
  correction lineage, JSON/Unicode/quoted claims and the epoch race.
- The real connector fixture requires exact approval, dispatches once and grades
  the independently stored mailbox's To/Subject/body. Saved Gmail proof still says
  recipient delivery is unconfirmed. This is not a live Google write.
- Targeted17 reply/evidence tests pass. Initial530 regression passed528/two existing
  skips in129.955s. After strengthening the work contract, the531 regression caught
  one obsolete test expecting arbitrary mixed-work model prose; that test now
  verifies reasoning was called, the no-proposal fallback and no action. Final
  regression passed529/two existing skips (531 collected) in131.362s, preserved in
  `claims-regression-verified.txt` and the newest `PROJECT_STATE.md`.
- Six changed modules pass targeted mypy; full mypy retains57 normalized existing
  diagnostics in six files,36 modules. Lint/format/compile/dependency/build pass.
  All41 packaged Python/HTML/JS files match source; actual isolated wheel ZIP
  imports guard/status/voice code and assets. Wheel SHA256:
  `9119943eebabe66d853b644a8b2b70e5df68fd3713e431f43d08f71384272102`.

Private evidence includes `claims-{baseline,initial,frozen}.json`,
`claims-targeted-{initial,verified,final,v2,frozen}.txt`,
`claims-regression-{initial,frozen,verified}.txt`, `claims-mypy-frozen.txt`,
`claims-wheel-frozen`, `claims-package-frozen.json` and the source/artifact evidence
index. No JavaScript changed and earlier ASR/acoustic/human results are not reused
as evidence for this feature.

Owner task Disabled, SMS allowance0/public origin empty, original uncertain SMS
journal/recorded outbound403 preserved. The current Windows signing-policy failure
still blocks actual local-model startup; no retry, bypass, replacement or model
switch was attempted. No owner deletion/write, real mic/Hume/phone/provider action,
public ingress or spending occurred. Live handset/native messaging/call/Hume and
human/scale gates remain open. Next: expand measured semantic/intent coverage and
task-state fault tests while the trusted local-runtime dependency is unresolved;
rerun the same actual-model suites only when that dependency clears.
