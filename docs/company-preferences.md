# Optional check-ins and recall

Implementation checkpoint `f3f7759fe54e85ec5687b087ef987c04053f87ce` was
committed/pushed to `main` and matched against its remote ref.

This increment adds owner-controlled check-ins and recall to the current shared
SMS/phone/browser company path. All Batches A–C remain open. No real owner
check-ins were enabled, no provider request was sent, and no spending occurred.
The owner worker remains disabled and its SMS allowance stays0.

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
