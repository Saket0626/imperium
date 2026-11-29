# Live Federal Reserve briefing source — scheduled worker

One distinct, credential-free, $0 public source check through the actual
briefing scheduler and worker, without owner data or real carrier activity.
The Federal Reserve Board's [official RSS directory](https://www.federalreserve.gov/feeds/feeds.htm)
publishes its all-press-releases feed for readers. The existing fixed URL,
bounded HTTPS request, XML validation, freshness checks and briefing renderer
were used unchanged.

An authenticated **synthetic** owner requested and separately approved a daily
briefing through the signed SMS service fixture. The verified schedule contained
a real durable next occurrence. Before due time, no HTTP request was made.
Advancing the disposable clock by 88.17 seconds relative to wall time reached
the scheduled occurrence; the production scheduler was ticked twice, the
worker drained, then ticked/drained again. Exactly one briefing occurrence
was created, and exactly one message submitted to the captured synthetic SMS
adapter. No new chat or model call was needed to run the briefing. No Google,
carrier, payment, credential, private account or other HTTP call occurred.

| Evidence | Result |
| --- | --- |
| Actual HTTPS GET | HTTP 200, text/xml, Date header present, 1,218 ms |
| Actual wall-clock request start | 2026-11-29 18:35:32.857859 UTC |
| Scheduled fixture retrieval timestamp | 2026-11-29 18:37:01 UTC (clock advanced only in disposable fixture) |
| Source scope | Federal Reserve Board press releases within the last 48 hours |
| Freshness threshold | 14,400 seconds |
| Matching valid recent records | 0; reply explicitly reported no matching usable records in the source's scope |
| Markets category | Explicitly unavailable, no selected markets source or request |
| Deduplication, work and cost | 1 occurrence, 1 synthetic message submission, 0 model calls during worker, 0 connected-provider or real carrier calls, $0 |

This verifies the public retrieval and truthful empty/gap rendering in a
scheduled execution. It is not evidence of a populated recent-news result on
that date, verified market data, real handset delivery, an owner schedule or
a continuous live service. The result remains historical; normal refresh
requires the existing active source opt-in and schedule authority.

Reproduction is an explicit **live** probe (one request, no automatic retry),
not part of the offline regression suite:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_public_briefing_live.py --output .vance/public-briefing-fed-live-NEW
```

Original sanitized report: `.vance/public-briefing-fed-live-20261130/report.json`.
No raw feed, headline text, fixture phone number or message body was saved to
the report; four relevant runtime source hashes were unchanged.

Related offline regression: `test_pilot_public_briefing` and
`test_pilot_briefing_schedule_status`: 18 tests passed in 34.267 seconds.
Ruff check and format passed for the opt-in probe.

## Distinct live FRED Treasury-yield source

The existing separately selected public series source was then exercised
through a new disposable signed/approved schedule. One fixed public CSV GET
for [DGS2](https://fred.stlouisfed.org/series/DGS2) and
[DGS10](https://fred.stlouisfed.org/series/DGS10) returned HTTP 200,
`application/csv`, Date header present, in 750 ms. Actual wall request start
2026-11-29 18:38:39.974961 UTC; the scheduled fixture's clock advanced 81.06
seconds to 18:40:01 UTC. Both valid latest series observations were dated
2026-11-25 (rather than treating retrieval as the observation day). Exact
provider value, series label and observation date were matched in the actual
rendered captured reply; no raw CSV or value is retained in the report.
Coverage: Federal Reserve H.15 daily yields via FRED; 43,200-second freshness
threshold. News was explicitly unavailable because it was not selected.

Exactly one occurrence and one synthetic SMS submission, with no new chat,
no model calls during the worker, no connected-provider or real-carrier calls,
no other HTTP and $0. This tests the second source independently, not a live
combined or owner-delivered briefing and not investment guidance. Original
report `.vance/public-briefing-fred-live-20261130/report.json`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_public_briefing_live.py --source treasury_yields --output .vance/public-briefing-fred-live-NEW
```
