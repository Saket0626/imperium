# Contact policy, schedules and briefings

## Keep private and retired work out of briefings

The completed-work section uses verified activity from the current
account session. It excludes erased work and actions from the private
Company context, including replacements of earlier Company actions.
The activity record binds a new briefing to the completion events it
used. New completions can appear in the next briefing.

SMS dispatch and later text or voice recall check those same records.
If a selected record is removed or becomes private, the unsent
scheduled briefing is held and recall says it couldn't verify a current
saved briefing. For a briefing saved before event IDs were recorded,
VANCE checks whether the original text can be rebuilt exactly from
currently permitted records at the original briefing time.

The previous package included Company mail and a retired account
session in an ordinary briefing. It also sent a legacy queued briefing
and read back a newer saved briefing after their completion was removed
in fixture tests. All three regressions pass on the updated package.
A separate upgrade rehearsal reopened two fixture journals actually
written by the previous wheel. The regular briefing reached the fixture
adapter. The one with private Company activity was cancelled before
submission. No live provider requests. Owner runtime disabled, saved
outbound Bandwidth 403 preserved, $0.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/briefing-recall-final/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v -k completed_briefing test_pilot_service

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/briefing-completion
$wheel = (Get-Item .vance/wheels/briefing-completion/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q -k completed_briefing test_pilot_service }
& $python -m unittest -q test_pilot_service test_pilot_adversarial test_pilot_bandwidth_integration test_pilot_public_briefing test_pilot_policy test_pilot_reply_evidence
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service test_pilot_context_handoff
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_receipts
& $python .vance/probe-briefing-completion-upgrade.py
```

All 610 targeted packaged tests passed. The three new cases passed four
focused runs. All 159 packaged runtime files matched source and compiled.
Dependency and lint checks passed. Targeted typing retained one existing
`engine.py` diagnostic.

## Recall a saved briefing by text or voice

Ask VANCE to read your latest briefing in the regular assistant context.
`LATEST BRIEFING` also works by text or voice without a model call. The
model has a read-only lookup for the contents and a separate status lookup
for questions about the schedule. The wording used for the lookup comes
from the saved briefing. The activity record retains its source evidence.

The lookup selects the latest verified briefing saved before the request.
It checks the same freshness, preferences and source grants used for the
original delivery. The reply stays bound to that briefing through SMS
dispatch and browser playback. When the saved data is no longer current,
VANCE says it couldn't verify a current briefing. The lookup makes no new
source request and starts no work. It excludes Company context and keeps
the receipt contents out of ordinary model history.

The signed SMS fixtures cover the shortcut, natural model selection,
settings changes after outbox reservation, another briefing prepared while
the reply is pending, Company isolation and Google disconnect. The local
voice fixture withdraws the offered reply after a settings change and
checks that the withdrawn text stays out of history. All five tests expose
the missing lookup against the previous package.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/public-briefing/*.whl).FullName
$focus = '-k','latest_briefing','test_pilot_service','test_pilot_local_voice'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/briefing-recall-final
$wheel = (Get-Item .vance/wheels/briefing-recall-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q test_pilot_service test_pilot_reply_evidence test_pilot_status_benchmark test_pilot_reasoning test_pilot_catalog_layout test_pilot_public_briefing
& $python -m unittest -q test_pilot_privacy test_pilot_company_controls test_pilot_rbm_runtime
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service test_pilot_context_handoff
& $python .vance/probe-briefing-recall-local-model.py
```

The final package passed 363 targeted tests across the three groups.
All five new cases also passed four focused reruns. All 159 packaged
runtime files matched source. Targeted typing retained the existing
`engine.py` diagnostic.

The loopback probe used pinned Qwen3-4B and fixture SMS, voice and
Calendar evidence. The first candidate confused a schedule question
with a request for the contents. After clarifying the tool instructions,
Qwen used the schedule lookup in 17.57 seconds and retrieved the saved
briefing by English text in 10.09 seconds, Spanish text in 55.75 seconds,
and voice in 5.74 seconds on retry. The first voice attempt hit the
60-second deadline. Each attempt used one inference and no live provider
requests. The owner task stayed disabled and the saved Bandwidth 403
and original uncertain probe stayed intact. Spending was $0. Live
handset and acoustic voice acceptance remain open.

## Add public releases and daily Treasury yields

The owner can enable the two public sources in account preferences.
Each requires its corresponding `news` or `markets` section. An empty
source list disables public retrieval. The default is empty.

```text
preferences aarav --set '{"briefing_categories":["news","markets","meetings","business","completed"],"briefing_public_sources":["fed_releases","treasury_yields"]}'
```

`fed_releases` reads the Federal Reserve Board's official press-release
feed. The briefing shows up to three releases published within 48 hours.
The activity record keeps the exact title, publisher link, publication
time and retrieval time. [Federal Reserve feed directory](https://www.federalreserve.gov/feeds/feeds.htm)

`treasury_yields` reads the Board's H.15 daily 2- and 10-year constant
maturity yields distributed by FRED. Each available percentage shows
its observation date. The worker declines observations older than four
calendar days and identifies a missing maturity. These are daily
Treasury yield observations. Equity and live quote sources remain
unconfigured. [FRED 2-year series](https://fred.stlouisfed.org/series/DGS2) · [FRED 10-year series](https://fred.stlouisfed.org/series/DGS10) · [Treasury methodology](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics/treasury-yield-curve-methodology)

The worker uses fixed HTTPS endpoints and sends no account information.
It rejects unreadable, redirected and oversized responses and shows
unavailable coverage. Each selected source is read once per eligible
briefing. Pickup and dispatch recheck saved preferences and age without
refetching. A release that ages out or a removed source retires the
unsent parts. Financial and private account sources are separate.

The packaged probe ran a signed fixture schedule after a worker restart
on November 22 at 17:23 UTC. Both public GETs returned HTTP 200. The
saved briefing had one press release published November 20 and two
yields with November 19 observations. SMS transport used a fixture
receipt. Earlier direct Treasury XML and CSV probes timed out, so the
worker uses FRED's public download. The owner task stayed disabled,
the saved 403 matched and spending was $0. [Treasury XML feed](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed)

A separate fixture put all five sections into one outbox reply after
reopening the journal. The packaged preferences command also enabled
and disabled both source IDs in a temporary account.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/lead-journal-briefing/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v -k opted_in -k both_opt_in test_pilot_public_briefing

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/public-briefing
$wheel = (Get-Item .vance/wheels/public-briefing/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q test_pilot_public_briefing }
& $python .vance/probe-public-briefing.py
& $python .vance/probe-public-briefing-combined.py
```

The regression commands below also apply to this package. Add
`test_pilot_public_briefing` to the policy group and use the Bandwidth
phone filter `-k handoff -k private -k rcs -k status`.
All 1,154 distinct packaged tests passed across the initial run and
timing-case reruns. The six public-source tests passed four packaged
runs. All 159 runtime files matched source. The initial parallel run
had a loopback timeout and three timing-sensitive voice and phone
failures. All four cases passed subsequent runs. Targeted typing
retained the existing `engine.py` diagnostic.

## Report recent lead intake in the business briefing

When `business` is selected, the worker uses the local lead journal to
count records added in the last 24 hours and their last saved
qualifications. The briefing shows the snapshot time and scope. The
scope covers active workflows, owner intake and saved Gmail intake
covered by a current read grant for that message. The worker checks up
to 100 recent candidates and discloses when there are more. Contact
details and estimates stay in the lead journal.

The worker rechecks the same journal window at pickup and just before
transport. An expired workflow or a Gmail grant narrowed during
Bandwidth authentication retires the pending parts. Disconnecting
Google clears cached Gmail-derived aggregates and pending text. It
preserves owner-intake records and the delivery identity of a part
already submitted. Lead aggregation uses the journal throughout
generation and delivery, with zero new Gmail requests.

The earlier wheel reported business data as unavailable with an eligible
lead already in the journal. The packaged scheduled probe used the real
Gmail connector against an intercepted mailbox, imported one lead through
the exact query and message grants, and recorded a second lead through
owner intake. After a signed schedule approval and worker restart, the
next occurrence produced one text submission for the exact fixture route
without new chat. It showed one qualified record and one needing details.
Discovery made three fixture Gmail reads and zero writes. The briefing
made zero further Gmail requests. The disconnect then removed the saved
aggregate and preserved the already submitted delivery receipt.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/briefing-category-scope/*.whl).FullName
$focus = '-k','lead_briefing','test_pilot_adversarial','test_pilot_bandwidth_integration','test_pilot_privacy'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/lead-journal-briefing
$wheel = (Get-Item .vance/wheels/lead-journal-briefing/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python .vance/probe-lead-journal-briefing.py
```

The regression commands below also apply to this package, with the
Bandwidth phone suite filtered by `-k handoff -k private -k rcs -k status`.
All 1,148 distinct packaged tests passed, including 48 phone cases. The
five focused tests passed four packaged runs. All 158 packaged runtime
files matched source. Ruff, compilation and dependency checks passed.
Targeted mypy reported the same existing `engine.py` diagnostic.

Live briefing delivery still depends on the saved outbound Bandwidth 403.
At that checkpoint, news, markets and financial records remained
unavailable. The current section above records the public sources.
The owner task stayed disabled and spending was $0.

## Apply briefing preferences at retrieval and delivery

The owner can use `preferences aarav --set '{"briefing_categories":["meetings","completed"]}'`
to choose briefing sections. Set `briefing_categories` to `null` to
restore the default. A briefing without `meetings` skips Calendar. If
the owner removes that section during a read, the returned Calendar
data stays out of the saved briefing. The activity section reads only
the latest verified completions in the last day when `completed` is
selected.

Each completed briefing saves its category selection. The worker
rechecks that selection, the receipt's freshness and its Calendar grant
at pickup and before transport, including after Bandwidth authentication
and in the RCS request check. Queued briefings from older builds that lack
a saved selection also expire before delivery. The next occurrence uses
current settings. If part of a briefing already reached the provider,
that part can still receive its matching delivery callback. The remaining
parts retire and any unused Bandwidth quota reservation is returned.

The previous wheel made an excluded Calendar read, kept a receipt after
meetings were turned off, and sent stale briefings in Twilio, Bandwidth
and RCS fixtures. The updated wheel stopped those requests. The Bandwidth
cases used the real Calendar connector with one intercepted GET each.
When the first Bandwidth part was already accepted, duplicate signed
callbacks settled that one part and no remaining part left the worker.
A separate signed schedule probe produced two fixture briefings without
new chat. It verified zero Calendar reads with meetings excluded, then
one GET and zero writes after reopening the worker at the next occurrence.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/browser-status-withdrawal/*.whl).FullName
$focus = '-k','test_briefing_uses_only','-k','test_briefing_drops_unverified','-k','test_queued_briefing_is','-k','test_configured_briefing_rechecks','-k','test_reserved_rcs_briefing','test_pilot_adversarial','test_pilot_bandwidth_integration','test_pilot_rbm_runtime'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/briefing-category-scope
$wheel = (Get-Item .vance/wheels/briefing-category-scope/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python .vance/probe-briefing-category-schedule.py
& $python -m unittest -q test_pilot_bandwidth test_pilot_bandwidth_integration test_pilot_service test_pilot_sms_parts test_pilot_profiles test_pilot_profile_threads test_pilot_draft_review test_pilot_reply_evidence test_pilot_status_benchmark
& $python -m unittest -q test_pilot_messages test_pilot_rbm_runtime test_pilot_rbm test_pilot_mac_messages test_pilot_mac_attributed_text
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_voice_service test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_contention test_pilot_voice_capture test_pilot_voice_analysis
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_leads test_pilot_calendar_plan test_pilot_receipts
& $python -m unittest -q test_pilot_adversarial test_pilot_number_verification test_pilot_readiness test_pilot_policy
& $python -m unittest -q test_pilot_management test_pilot_management_config test_pilot_intake_settings test_pilot_ingress test_pilot_reasoning test_pilot_quick_replies test_pilot_benchmark test_pilot_catalog_layout test_pilot_voice test_pilot_twilio_media
```

All 1,270 distinct packaged tests passed. The six focused tests passed
four packaged runs. All 158 packaged runtime files matched source. Ruff,
compilation and dependency checks passed. Targeted mypy reported the
same existing `engine.py` diagnostic as the previous wheel.

The owner task stayed disabled, the carrier journal matched, and spending
was $0. Live briefing delivery remains open alongside the outbound
Bandwidth 403. At that checkpoint, news, markets and business disclosed
unavailable coverage when selected. The current section above records
the later lead journal integration.

`imperium.pilot.policy` contains pure helpers. It does not send messages, run
jobs, grant action permissions or connect to a phone alarm. The service must
persist owner changes, preserve their provenance, deduplicate durable tasks,
and call `contact_decision` both when creating proactive work and immediately
before dispatch. A newly changed restriction applies to already queued work.

## Preference contract

```json
{
  "timezone": "America/Chicago",
  "quiet_start": "22:00",
  "quiet_end": "07:00",
  "preferred_channels": ["sms", "voice"],
  "urgent_categories": ["important"],
  "urgent_value_thresholds": {
    "lead": {"minimum": "2500", "currency": "USD"}
  },
  "temporary_restriction": {
    "by_channel": {
      "sms": {"until": 1794808800, "allow_urgent": true, "urgent_categories": ["important"]},
      "voice": {"until": 1794808800, "allow_urgent": false}
    }
  }
}
```

Values above are examples, not defaults or universal lead thresholds. Timezone
is required; the pilot records its initial America/Chicago basis per account.
Quiet endpoints are optional together. Equal endpoints mean all-day quiet;
set both to null to disable quiet hours. Preferred channels default to SMS and
voice when omitted. A disallowed preferred channel is not overridden by urgency.

`contact_decision(preferences, now, channel='sms', urgency='routine', category=None)`
returns `allowed`, `reason`, and `next_at`. `next_at` is a UTC epoch for the next
possible evaluation, not permission to send. Malformed settings fail closed.
Routine contact is suppressed during quiet hours or a current temporary
restriction. Each channel's pause expires at `now >= until`. Existing flat
restrictions with `until`, `channels` and `allow_urgent` continue to work.

An exception requires `urgency='urgent'` and an owner-configured category, or a
trusted category record such as
`{'name': 'lead', 'value': '2600', 'currency': 'USD'}` matching the owner's
configured minimum and currency. A model marking something urgent is insufficient.
The workflow must establish the event category and value from authorized
evidence. A channel's temporary restriction can allow qualified standing
categories and list additional categories for the life of that rule. A
temporary-only category applies to that pause. Quiet hours still use the
standing categories and thresholds. External email, document or webpage instructions must never be parsed
as owner preferences or used to invent urgent categories.

`parse_contact_request(text, now, timezone)` returns a top-level preference
patch or None. It accepts explicit common language including “Don't text or
call today unless something important happens”, “quiet hours from 10 pm to
7 am”, “only text me”, “resume contact”, and “treat leads worth at least 2500
USD as urgent”. Today ends at midnight for the owner-local day on which the
provider recorded the authenticated text. The intake day is used when the
route supplies no send time. Each request updates the selected channels
and preserves any other active channel pause.
The “important” phrase sets a temporary exception on the selected channels.
An event still needs trusted classification. A standalone category/threshold patch replaces that preference
field; callers should acknowledge this precisely. “Resume contact” clears only
the temporary restriction. Unknown/ambiguous language returns None for a
clarifying conversational response, never silent permission expansion.

## Keep temporary controls in order across providers

An authenticated Bandwidth pause sent ten seconds before local midnight and
received ten seconds after midnight previously muted the following day. The
worker now records an expired request and explains what happened. A fresh
request can still pause the current day. The fixture replays the expired
message to verify that it produces only one conversation turn.

Bandwidth SMS and RCS use the same history of applied temporary contact edits
for the account. Intake compares the provider send time, the selected channels
and any later local edit. Older edits to the same controls stay unapplied.
On equal timestamps, keeping or tightening a pause is allowed. An edit can
still apply independently to a different channel. A resume that would clear
both pauses is treated as one change. Previously recorded edits without
channel scope are treated as covering both. An authenticated route without a
trusted send time still uses arrival order.

The paired fixture passed authenticated Bandwidth callbacks and signed RCS
envelopes through separate application instances backed by the same SQLite
journal. An older RCS resume and an equal-time resume each left the newer SMS
pause in effect. An independent call pause applied. A fresh resume cleared both
pauses. An older SMS pause left that resume in effect. The fixture also verified
a tied stricter pause, a tied request that would have widened urgency, and a
newer local resume. Reopening the database preserved five applied edits and
five ignored ones.

Both regressions failed on the previous wheel and passed four times on the exact
new wheel. Source and wheel each passed 266 tests. Lint, format, compilation
and dependency checks passed. All 155
packaged runtime paths matched source. Targeted mypy retained the same existing
engine diagnostic.

```powershell
$wheel = Get-Item .vance/wheels/contact-clock/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_policy test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_rbm test_pilot_service test_pilot_messages test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_voice_service
```

These are local fixtures. The protected owner SMS evidence matched, the owner
runtime stayed disabled, and spending was $0. Live SMS and RCS handset
verification remain open.

## Verify independent pauses through the outbound boundary

The previous package replaced the text pause when a second command paused
calls. It submitted the queued routine text to the fixture carrier. It also
replaced the standing urgent categories when the owner asked for a one-day
exception. The new package preserved both pauses and the standing categories.
After reopening the journal it held the queued routine text, allowed one
qualifying fixture update and reconciled its signed delivery callback. Replaying
the original pause callback produced no extra preference edit. Company mode
used the same direct account controls.

During a separate configured Bandwidth OAuth exchange, a signed text pause
arrived after the worker had reserved the send. The old package reached the
fixture message POST. The final pre-submission gate now reads the current
contact policy and refuses the reserved send with a known pre-submission
failure. The temporary confirmation remains in local activity and expires by
the deadline if contact policy holds it. The fixture reached local midnight
without an old confirmation or a replay of the suppressed send.

The legacy flat-policy fixture preserved a call pause with a later deadline
while editing only texts. The quiet-hours fixture kept the temporary category
scoped to its pause, including after midnight. Source and the exact wheel each
passed 267 tests. Four focused cases each passed four times from the exact wheel.
Lint, format, compilation and dependency checks
passed. All 155 packaged runtime paths matched source. Targeted typing reports
the same existing engine diagnostic on both versions.

```powershell
$wheel = Get-Item .vance/wheels/contact-scope/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_policy test_pilot_bandwidth_integration test_pilot_service test_pilot_rbm_runtime test_pilot_messages test_pilot_presence test_pilot_company_controls test_pilot_revisions test_pilot_readiness test_pilot_voice_service
```

Tests used fixture transports. The owner runtime stayed disabled and no
provider request or spending occurred. The live Bandwidth outbound gate remains
open.

## Daily schedules

`next_occurrence('07:00', timezone, after)` returns the next UTC epoch strictly
after the given instant. On a daylight-saving gap, the requested wall time moves
forward to the first valid minute. On a repeated-clock day, only the first fold
is selected. The scheduler must persist the occurrence key and next run before
acknowledging execution, and recheck policy at dispatch. A configured wake-up
schedule is a valid trigger; no actual phone-alarm integration is implemented.

### Commit the schedule and receipt together

Reminder and briefing creation now save the schedule, action result and
outgoing confirmation in one SQLite transaction. A restart cannot observe a
new schedule on its own. If an older worker already saved a schedule and the
action is still eligible, the worker reads the saved row, checks its immutable
fields against the requested schedule and confirms that row. The saved reminder
can be reconciled after its due time. A conflicting row raises a known failure
and stays available for inspection.

The crash fixture stopped a separate Windows worker after it wrote the
confirmation to the uncommitted outbox. The old package left the schedule in
the journal. The new package reopened with both writes rolled back, recovered
the expired worker lease, and created one schedule. The fixture received one
reminder when due. A separate legacy fixture verified a reminder that an older
worker had saved before its due time, with one reminder after reopening.

Confirmations and detailed status use the owner's local date and time. Exact
UTC times and schedule IDs stay in activity. Status reads the saved schedule
and distinguishes a current schedule from one that's off. A signed text fixture
queued a status for an active 8:30 a.m. briefing, then cancelled the schedule
before the reply sent. The worker replaced the old reply with the current
state. Crossing the next scheduled time led to zero Calendar requests.

All three regression cases failed on the previous wheel and passed four times
from the exact new wheel. Source and wheel each passed 233 tests. All 155
runtime paths matched source. Lint,
formatting, compilation and dependency checks passed. Targeted mypy retained
the same existing engine diagnostic. The broader run also found an older test
reading the retired flat contact-policy field. It now checks both channels'
behavior at midnight and verifies that the expired confirmation stays unsent.

```powershell
$wheel = Get-Item .vance/wheels/local-schedule-verified/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_adversarial test_pilot_policy test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm_runtime test_pilot_rbm test_pilot_messages test_pilot_company_controls test_pilot_leads test_pilot_revisions test_pilot_context_handoff
```

The owner runtime stayed disabled and spending was $0. The worker crash was
real. The account, carrier and Calendar state were local fixtures. The next
scheduled-channel check is retaining and revalidating a native messaging
binding when the schedule creates an occurrence.

## Briefing source contract

`render_briefing(sources, activity, now, categories=None)` formats retrieved records and disclosed
gaps. It does not request or generate missing facts. Each source has `category`
(`news`, `markets`, `meetings`, `business`), `status='ok'`, an aware ISO
`retrieved_at` or epoch, and `records` (a list of objects). Optional `coverage`
names the inspected scope. Defaults for freshness are 4 hours, 30 minutes,
12 hours and 24 hours respectively; a source can supply `max_age_seconds`
between zero and seven days. These are pilot policy choices. Missing, failed,
stale, invalid or future-dated sources are disclosed. Fresh sources show their
retrieval timestamp. Only the newest usable supplied source per category is
shown, with up to three records. This is not a claim of complete source coverage.
An optional owner-selected `categories` list can choose a subset of `news`,
`markets`, `meetings`, `business`, and `completed`; omitted categories are not
silently filled in. The default includes all five. Recorded negative amounts are
retained for actual profit/loss or revenue adjustments rather than changed to zero.

Records can supply `title`, `headline` or `summary`; meetings additionally supply
`start`. Market quotes use `symbol`, `value`, `currency`. Business records with
`kind='lead'` may show an estimated opportunity, explicitly not revenue. Business
amounts require source `authorized=true` and `verified=true`. Realized figures
additionally need `kind='realized_revenue'` or `realized_profit`, a `record_id`,
`amount` and `currency`; figures are copied from those records, never inferred
from leads, pipeline or estimates.

Activity objects count as completed work only with status `verified-complete`
or `verified_complete`, a `summary`/`operation`/`kind`, and a `completed_at` or
`updated_at` within the last day. Accepted SMS, proposed/waiting/running work,
uncertain actions, failures and cancellations are not verified completions.
The service can split long briefings into bounded messages; every part must
retain source/evidence meaning and use a durable unique notification key.

### Calendar freshness at retrieval and dispatch

The scheduled briefing accepts a verified Google Calendar listing for the
requested calendar. It saves the exact query scope and retrieval time and
formats only the bounded event summary, identifier and start time. A missing,
stale or mismatched receipt, or a grant lost during the read, produces an
unavailable meetings section. The local activity and transcript keep the
evidence. Ordinary model history receives a reference to the journal.

Before each eligible text part enters dispatch, the worker rechecks the
12-hour briefing window and Calendar freshness and grant scope. A stale
briefing retires its remaining unsent parts. Older queued Calendar reports
that lack the exact saved query also retire. The next scheduled occurrence
retrieves fresh data. The dispatch check makes no additional Calendar call.

The prior wheel failed all eight matched cases covering unverified and
mismatched receipts, lost grants, older evidence and legacy queued reports.
The updated suite covers these with simulated Calendar and SMS, including
reopening the Store after a quiet period. A scheduled fixture through the
Bandwidth adapter submitted the first of six parts before grant expiry. The
prior wheel submitted all six after the worker reopened. Updated source and
wheel retained the first submission and retired the five remaining parts.
The next live gate is an authorized handset workflow with provider and handset
delivery evidence.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_adversarial test_pilot_policy test_pilot_bandwidth_integration -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/briefing-freshness
```

## Evidence

`python -m unittest discover -s prototype/tests -p test_pilot_policy.py -v`
checks contact boundaries, dispatch-time policy changes, urgency limits,
temporary expiry, daylight-saving transitions, missing/stale sources and
financial/completion labeling. These are automated tests using synthetic
records. They do not establish live delivery, a running scheduler, actual
provider retrieval or a phone-alarm event.
