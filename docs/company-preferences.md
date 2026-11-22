# Optional check-ins and recall

Implementation checkpoint `f3f7759fe54e85ec5687b087ef987c04053f87ce` was
committed/pushed to `main` and matched against its remote ref.

This increment adds owner-controlled check-ins and recall to the current shared
SMS/phone/browser company path. All Batches A–C remain open. No real owner
check-ins were enabled, no provider request was sent, and no spending occurred.
The owner worker remains disabled and its SMS allowance stays0.

## Deliver check-ins on the thread that enabled them

A schedule saved from authenticated RCS or iMessage retains the exact native
binding and grant in its schedule task. Each occurrence uses that route and must
still pass current contact policy, Company context and grant checks. A schedule
saved from SMS or local account controls uses the configured SMS pair. A recall
change leaves the original route in place. Revoking a native grant stops sends
through that schedule until the owner opts in again on an authorized route.

On reopen, the worker can recover an older route from the saved authenticated
conversation task that enabled the exact schedule. If that source is missing or
was replaced by a later preference change, the schedule shows that fresh opt-in
is needed. Previously queued items with the wrong route stop before dispatch.
Already issued items keep their original delivery records. Recovery creates no
replacement for an old slot.

The previous build at `547ac92` attempted SMS for a check-in enabled on signed
RCS. The updated fixtures deliver the due check-in once over RCS or iMessage,
preserve an older provable SMS schedule, and stop a revoked grant. An opt-out
after outbox reservation prevented submission through both the SMS guard and the
configured RCS request guard. Older ambiguous schedules stayed paused, and the
legacy wrong-route queue produced no provider attempt.

Source and the exact wheel each passed 296 tests. Eight focused cases passed
four additional wheel runs. All 155 runtime paths matched source. Lint,
formatting, targeted typing, compilation and dependency checks passed.

```powershell
$suite = 'test_pilot_company_controls test_pilot_context_handoff test_pilot_messages test_pilot_rbm test_pilot_rbm_runtime test_pilot_policy test_pilot_privacy test_pilot_service test_pilot_bandwidth_integration test_pilot_revisions test_pilot_voice_service test_pilot_voice_intake_time' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/checkin-route-final
$wheel = Get-Item .vance/wheels/checkin-route-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.company_controls as controls; assert '.whl' in controls.__file__; unittest.main(module=None)" -q @suite
```

The tests used fixture transports. Live native delivery still needs the approved
provider and authorized device for its selected route. No owner check-ins were
enabled and spending was $0. [Native messaging gates](messaging-channels.md).

## Keep delayed opt-ins from overriding a newer choice

The prior build at `2f2cf85` reopened check-ins when an older signed RCS
schedule arrived after `Company check-ins off` over SMS. The account now
stores the time of its latest check-in edit. A timed opt-in must be newer
than that edit, including one made through local account controls. Matching
timestamps keep the existing choice. Opt-outs accepted by the channel take
effect at intake. Transports without trusted send times use their
existing authenticated intake order.

The ordering record stores one timestamp per account and contains no
schedule text or context label. For older databases, the first timed opt-in
also checks the saved settings and recorded Company stop turns. This covers
an older opt-out entered before any schedule existed. Recall changes use
their existing settings and do not advance the new check-in clock.

Signed SMS and RCS fixtures checked an older opt-in, a timestamp tie, an
older attempt to change both time and route, and a newer explicit opt-in.
Reopening kept the same native schedule, with one anchor and three skipped
intake commands. Separate cases covered an older journal and a local opt-out
followed by newer signed consent.

Source and the exact wheel each passed 299 tests. Four signed cases passed
four additional wheel runs. All 155 runtime paths matched source. Lint,
formatting, targeted typing, compilation and dependency checks passed.

```powershell
$suite = 'test_pilot_company_controls test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_policy test_pilot_privacy test_pilot_revisions test_pilot_bandwidth_integration test_pilot_service test_pilot_voice_service test_pilot_voice_intake_time test_pilot_context_handoff' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/checkin-order
$wheel = Get-Item .vance/wheels/checkin-order/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.company_controls as controls; assert '.whl' in controls.__file__; unittest.main(module=None)" -q @suite
```

No live check-ins were enabled. The owner runtime stayed disabled at $0.
The next live gate requires provider and device access for the chosen
thread. [Native messaging gates](messaging-channels.md).

## Keep check-in consent in the chosen Company context

The previous build at `663d587` attached a delayed native opt-in to the
currently selected context, even when its send time was before the switch.
Company now records when the selection was made. A timed opt-in or `Company
on` request sent before that selection leaves the active context and its
check-in schedule in place. Both ignored requests stay out of automatic
Company recall. A fresh request can enable check-ins in the selected context.

The control uses verified provider send time when available, bounded by
intake time. That lets a request sent after a switch use the new context when
both messages arrive in one batch. An admitted `Company off` and local
clear/erasure use their intake or execution time when closing the context.
Untimed transports keep their existing intake order. Older databases recover
the cutoff from the last journaled selection when that evidence is available.

Signed fixtures switched from habitat to dry crew over SMS. They rejected an
older RCS opt-in and an older RCS context selection, kept both out of recall,
and saved one newer opt-in on its RCS route. A delayed selection after SMS
`Company off` left Company disabled. The same sequence passed after reopening
the older schema and adding the selection column.

Source and the exact wheel each passed 325 tests. Three signed cases passed
four additional wheel runs. All 155 runtime paths matched source. Lint,
formatting, targeted typing, compilation and dependency checks passed.

```powershell
$suite = 'test_pilot_company_controls test_pilot_presence test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_policy test_pilot_privacy test_pilot_revisions test_pilot_bandwidth_integration test_pilot_context_handoff test_pilot_voice_service test_pilot_voice_intake_time' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/checkin-context-final
$wheel = Get-Item .vance/wheels/checkin-context-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.company_controls as controls; assert '.whl' in controls.__file__; unittest.main(module=None)" -q @suite
```

The owner runtime stayed disabled and spending was $0. The live gate requires
provider and device access for the chosen thread. [Native messaging gates](messaging-channels.md).

## Honor exact opt-outs when messages arrive out of order

The earlier build at `e4c44de` ignored a fresh `Company check-ins off` or
`Company off` when the same provider delivered a newer message first. The
two exact commands now reach the normal Company controls once the sender,
route and timestamp have been verified. `Company check-ins off` stops the
account's check-ins. `Company off` closes the active Company context and
stops its check-ins. Both leave the ordinary assistant account available.

The order exception is restricted to those two commands. A combined
request, an expired or invalid timestamp, and a bad signature still fail
the existing gates. The signed receipt keeps its timestamp and the intake
order audit records the stop. The stop takes effect in the intake
transaction, so a retransmission leaves the schedule revision unchanged.
An older opt-in from the other channel still cannot restart it.

The RCS and Bandwidth fixtures each delivered ordinary text ahead of the
opt-out. A separate configured RCS fixture delivered the reordered stop
after a due check-in had reserved its dispatch. The final request guard
refused the provider POST. All effects were confined to test accounts.

Source and the exact wheel each passed 316 tests. The three focused cases
passed four additional wheel runs. All 155 runtime paths matched source.
Lint, formatting, targeted typing, compilation and dependency checks passed.

```powershell
$suite = 'test_pilot_company_controls test_pilot_presence test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_policy test_pilot_privacy test_pilot_service test_pilot_revisions test_pilot_context_handoff' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/company-stop
$wheel = Get-Item .vance/wheels/company-stop/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.store as store; assert '.whl' in store.__file__; unittest.main(module=None)" -q @suite
```

The owner runtime stayed disabled at $0. The saved Bandwidth outbound
HTTP 403 and native handset access remain the live-path gates.
[Pilot acceptance](PILOT_ACCEPTANCE.md).

## Keep delayed messages out of a different Company context

The prior build at `3859553` could admit timed RCS text in a different context
when the owner switched over SMS before that text arrived. A private drafting
request could enter ordinary work after `Company off`. An earlier ordinary
request could also enter Company after activation.

The intake guard compares the verified send time with the latest saved
Company selection. A text dated before that selection is dropped from the
conversation path. The journal retains the authenticated receipt digest and a
reason for the disposition. The message body and a conversation task are never
written for that intake. A repeated callback is deduplicated by that receipt.
Exact stop commands, protective contact pauses and already fenced Company
selections and opt-ins still use their corresponding controls.

Signed fixtures crossed the boundary in both directions, repeated the delayed
callback and reopened the store. The delayed request was absent from messages,
tasks and reasoning history. New text entered the correct context in each
case. A delayed account-wide contact pause still took effect before the next
ordinary message. Transports without verified send times still use arrival
order. Journals written before this guard may contain previously admitted text.

Source and the exact wheel each passed 318 tests. The four focused cases
passed four additional wheel runs. All 155 runtime paths matched source.
Lint, formatting, targeted typing, compilation and dependency checks passed.

```powershell
$suite = 'test_pilot_company_controls test_pilot_presence test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_policy test_pilot_privacy test_pilot_service test_pilot_revisions test_pilot_context_handoff' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/company-scope
$wheel = Get-Item .vance/wheels/company-scope/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.store as store; assert '.whl' in store.__file__; unittest.main(module=None)" -q @suite
```

The owner runtime stayed disabled at $0. [Pilot acceptance](PILOT_ACCEPTANCE.md).

## Retire older queued text proved to have crossed contexts

The prior build at `1ed2560` could reopen a journal with delayed text that
the earlier intake had already assigned to the wrong context. Store startup
now checks pending timed conversation tasks against the last applied Company
selection before each message was stored. The same intake rules identify
protective controls. A proven mismatch cancels the queued conversation,
revokes its lease and excludes the source and task alias from automatic
recall. The original local transcript and receipt stay available for audit.

The restoration uses the order of saved user messages, so an older correctly
filed request can keep its original history even if Company changed later.
Repair covers waiting and running conversation tasks before dispatch with
enough saved timestamp and selection evidence. Completed and issued work
retain their existing records and reconciliation paths.

The fixture recreated two misfiled messages using authenticated SMS/RCS
intake, including a running task with a lease. Two reopens recorded exactly
two cancellations. The original bodies remained in the audit and were
absent from the next model history. The next ordinary message could be
claimed, and the misfiled requests were absent from the claim sequence.

Source and the exact wheel each passed 319 tests. Five focused cases passed
four additional wheel runs. All 155 runtime paths matched source. Lint,
formatting, targeted typing, compilation and dependency checks passed.

```powershell
$suite = 'test_pilot_company_controls test_pilot_presence test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_policy test_pilot_privacy test_pilot_service test_pilot_revisions test_pilot_context_handoff' -split ' '
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q @suite
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/company-legacy
$wheel = Get-Item .vance/wheels/company-legacy/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.store as store; assert '.whl' in store.__file__; unittest.main(module=None)" -q @suite
```

The owner runtime stayed disabled at $0. [Pilot acceptance](PILOT_ACCEPTANCE.md).

## Choose what VANCE can recall

First select `Company on personal` (or another context), then use:

| Command | Context available to company reasoning |
| --- | --- |
| `Company recall on` | This context's bounded thread and explicitly saved facts. This preserves the previous default. |
| `Company recall facts` | Explicit saved facts and the current message. Earlier conversation messages are excluded. |
| `Company recall off` | The current message. Earlier messages and saved facts are excluded. New Remember requests are refused until recall is re-enabled. |

The policy is per account/context and shared across text and voice. It never
changes wording, voice selection, connector permissions or an action's payload.
Changing it at authenticated intake invalidates already-running old-context
responses and playback acknowledgments. It does not cancel external work.
Facts retain their existing source/update metadata and remain inspectable locally.

Recall off stops retrieval. Turns entered under facts-only/off stay excluded from
automatic thread recall after re-enabling it; explicit saved facts and earlier
recall-on history remain available. Task/audit copies can still be retained, so
this is not a recording-free/private session. Use `Forget name`, `Company clear` or the
stronger [Company erase](privacy-lifecycle.md) according to the desired deletion
scope. These are distinct controls; no automatic long-term fact extraction is added.

The local browser's Company preferences panel shows server-provided context,
recall and check-in settings. Apply recall, preview and pause buttons send the
same host-handled conversation controls. Controls disable when unavailable; a
cross-channel context change refreshes the panel and stops old playback/mic.

## Choose whether and when VANCE reaches out

Check-ins are **off by default**. Ordinary conversation, company opt-in, previews,
model output, imported messages, time spent and vocal expression cannot enable
them. Authenticated owner text or explicit local management can save a schedule:

```text
Company check-ins daily at 18:00 America/Chicago
Company check-ins weekly on Tuesday at 18:00 America/Chicago
Company check-ins preview
Company check-ins off
```

Use a 24-hour clock. Weekly schedules require the weekday. An omitted timezone
uses the authenticated account's configured IANA zone; the resolved zone is saved
and shown in confirmation. A changed account timezone does not silently move an
existing fixed-zone schedule. Missing/invalid times, weekdays and zones produce
focused instructions without enabling contact. The existing local-clock helper
uses the first fold on a repeated-clock day and the first valid minute after a
spring gap. Check-in times are scheduling intentions, not delivery guarantees.

Enabling/changing recurring contact by voice requires authenticated text/local
controls, following the existing review boundary. Voice may pause future
check-ins. The browser exposes preview and pause; it does not silently subscribe
the owner. Preview alone creates no check-in or SMS task.

Local owner commands, using the existing private config/OS-user trust boundary:

```powershell
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.local.json company-settings aarav personal
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.local.json company-settings aarav personal --command "Company recall facts"
.\.venv\Scripts\python -m imperium.pilot.cli --config pilot.local.json company-settings aarav personal --command "Company check-ins daily at 18:00 America/Chicago"
```

These are instructions for the product; development did not execute them against
the owner's account. Saving a local setting does not start a worker, enable a
provider, change budgets or open public ingress. A selected context must be
active before its check-ins can dispatch.

## Delivery and interruption contract

- The existing scheduler tick evaluates the saved settings transactionally. At
  most one task is created for a slot. Duplicate ticks/intake do not add copies.
- A slot more than five minutes late is skipped. Missed days do not accumulate
  messages. Quiet hours, channel exclusions, pauses, inactive/different contexts,
  priority mute and the offline analog setting skip the current slot.
- Pending check-ins expire five minutes after their slot. Dispatch atomically
  rechecks current settings revision, account permission epoch, active context,
  mute/link state and ordinary contact preferences. Changed rules drop the slot;
  it is not delayed into a later conversation.
- The Bandwidth and configured RCS submission guards also recheck the
  queued message's context generation after reservation. Reconnecting
  in time for the same slot does not make an old check-in eligible again.
  [Reconnect fixture evidence](company-offline-analogs.md#recheck-company-context-before-submitting-a-reserved-text).
- `Company check-ins off` stops all the owner's contexts at intake, before a
  worker wait. `Company off` stops the selected context's check-ins. STOP pauses
  account contact and disables them. Fresh opt-in is required to restart.
- A permission/contact epoch change suspends old schedule authorization; settings
  and browser metadata report that fresh opt-in is needed. Recall changes cannot
  renew contact permission. The existing provider/budget guards still apply.
- A provider-accepted/submitted message is not called delivered. A crashed or
  uncertain issuing SMS cannot replay. An already-issued message may still
  arrive after opt-out; no stop acknowledgment claims otherwise.

Messages use the current wording preset when queued, contain no private facts or
context label and require no inference. They fit the current single-part ASCII
trial boundary. The three previews are:

| Profile | Check-in |
| --- | --- |
| Butler | If you'd care for a conversation, I'm available. No reply is needed. |
| Robotic | Vance check-in. Conversation is available; replying is optional. |
| Friend | I'm here if you'd like a chat. No need to reply. |

There is no escalating follow-up to silence or inferred distress. Routine usage
records remain operational counts, not wellbeing or engagement scores.

## Retention and verification

The scoped privacy graph includes check-in anchors/outbox descendants. Erasure
stops settings at intake and removes the selected controls row during cleanup.
Other accounts/contexts remain independent. Re-enabling a fully erased context
creates a fresh anchor; old tombstones cannot be reused. The ordinary briefing
query now excludes erased action payloads, preserving proactive briefings without
crashing or recalling erased material.

Public verification:

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_company_controls.py' -q
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\ruff check prototype/imperium/pilot prototype/tests/test_pilot_company_controls.py
.\.venv\Scripts\ruff format --check prototype/imperium/pilot prototype/tests/test_pilot_company_controls.py
.\.venv\Scripts\mypy prototype/imperium/pilot/company_controls.py prototype/imperium/pilot/presence.py prototype/imperium/pilot/local_voice.py prototype/imperium/pilot/privacy.py prototype/imperium/pilot/voice_conversation.py
.\.venv\Scripts\python -m compileall -q prototype/imperium/pilot
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m pip wheel --no-deps --wheel-dir .vance/company-controls-wheel .
```

Twenty-three new tests grade real Store/scheduler state and dispatch, exact owner
routing, quiet hours and rule changes before dispatch, expiry, outage/backlog,
provider uncertainty, restart, DST gaps/folds, cross-account/context isolation,
recall filtering, late voice/model results, erasure, real CLI parsing, and the
actual adapter's zero-allowance boundary with provider create never invoked.
Twelve JS VM groups include authoritative settings display and command mapping.

Native Chrome also rendered a separate fixture account's Saved facts only / Check-ins
off panel, and Preview check-in produced the exact Friend text with local installed
speech. The private fixture recorded one played62-character prefix, zero SMS tasks
and zero model usage. The mic/ASR, reasoning model, providers and account worker
were absent. The bounded fixture server exited0 and removed its private URL.
These are local UI/transport observations, not owner listening, acoustic timing,
comfort, wellbeing or actual handset acceptance. Prior model probes remain their
own versioned evidence; this increment adds no inference benchmark.

Frozen verification: **385 collected,383 passed,two existing opt-in scheduler
skips**,275.416 s. All23 new controls scenarios pass;12 JS VM groups pass. Lint/
format, five-module mypy, compile, dependency and isolated-wheel checks pass.
Whole-package mypy retains the same normalized57 pre-existing diagnostics in six
files. All30 packaged Python/HTML/JS files are compared against source. Wheel
SHA256: `e76364c2d5cfb6e564275f091c9621c5e7fabbb4a6f8ba663ec383c326e329e0`.
Test-suite wall time is not a voice/model latency measurement. Private ignored
records: `.vance/company-controls-final-verified.txt`, `company-controls-mypy-verified.txt`,
`company-controls-wheel-verified.txt`, `company-controls-ui-evidence.json` and the
controls evidence index. Prior intermediate results remain separate. The original
uncertain SMS file still matches its earlier evidence-index hash.

Remaining gates: real handset/callback/action/receipt after the recorded provider403
is resolved, actual owner mic and phone listening, human comfort/agency ratings,
private crew authentication, native iPhone transport and independent Hume access/
retention/consent/budget verification. The full goal and its acceptance scope remain
unchanged. Companion/clinical and flight/diving operational limits still apply.
