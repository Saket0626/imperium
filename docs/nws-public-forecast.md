# NWS public forecast (explicit Studio read, not a connected account)

## Actual live public read — verified Nov 29

One distinct live HTTPS read chain passed using the production adapter and an authenticated disposable owner Studio session. The location was the public example `39.7456,-97.0892` published in the official [NWS API documentation](https://www.weather.gov/documentation/services-web-api), **not the owner's location**. That official guide confirms no API usage fees, the application-identifying User-Agent requirement, and the point-to-grid forecast workflow. No account, key, OAuth, subscription or spend was needed.

The exact local preview and unchecked consent produced zero HTTP calls. Explicit confirmation of that public location and two 12-hour periods then produced exactly two fixed GETs:

| Actual request | HTTP | Elapsed to response headers |
|---|---:|---:|
| Exact documented `/points` example | 200 | 7,656 ms |
| Validated mapped-grid `/forecast` | 200 | 610 ms |

Both responses carried GeoJSON and Date, Cache-Control and Expires headers. The existing unchanged production checks verified two of two requested periods, out of 14 source periods (12 omitted). The source forecast update was `2026-11-29T17:26:35+00:00`, retrieved `2026-11-29T18:11:06.801991+00:00`, verified fresh until `2026-11-29T19:11:06.763885+00:00`, and display limited to 60 seconds. These are historical probe timestamps, not a current forecast. The disposable journal held just the generic verified audit and no raw coordinates/forecast or review nonces; conversation, task, saved-memory and schedule counts did not change. No model call, carrier, unrelated provider, credentials, proxy, redirect, retry, or paid action. Stop/End cleared the temporary UI; strict owned Chrome job 11→0, root wait 0, source hashes unchanged. Exit 0, complete and live-verified.

Evidence: `.vance/studio-nws-public-live-20261130/report.json`; harness `ops/test_voice_studio_nws_public_forecast_live.py`. One actual sample verifies this bounded public path at that time, not general provider availability, all locations, or an account connection. It does not establish observations, warning coverage, or navigation/operational suitability. The sanitized report retains status/coverage/freshness only, not raw forecast contents. No second live request was made. The earlier loopback and rejection tests below remain separate evidence.

## Actual integrated Studio path (Nov 28)

In normal authenticated owner Studio, **Connections → Public information →
Public weather forecast** offers an exact public-place coordinate review
and 1–4 twelve-hour periods. It is separate from the account catalog and
does not add a connection count. No GPS, geocoding, automatic location,
saved preference/memory or model authority. The exact preview is local;
only checking the public-place box and confirming the reviewed coordinates
and period count can start the two fixed requests. Do not enter a private
home or precise personal location.

The host creates a one-use, expiring, session/scope/generation-bound RAM
review. An independent bounded worker checks current normal idle owner
authorization at each request boundary, no automatic retry or refresh;
fixed `VANCE-Pilot/1.0` app identifier, credentialless public endpoint.
The browser displays only verified, fresh, bounded period facts for up to
60 seconds or until earlier retirement. Provider raw metadata and public
coordinates are not saved or sent to the model. The durable journal contains
only the closed generic verification audit; Stop, new turn, mute, hidden,
scope, end or disconnect clears the panel and prevents stale publication.
No work task, account connection, carrier alert, navigation, observation or
emergency/weather warning claim. Offline Studio has no public read control.

Actual adapter+host 16/16 tests0.884s, integrated89/89 tests31.674s, isolated
panel16 exact V8 cases and 12 related UI/wire groups passed. Ruff clean,
new host helper/adapters mypy clean; full legacy `local_voice.py` has the same
14 pre-existing type errors as the preceding archived revision (no new
diagnostics). Actual authenticated Chrome five stages3.007s, 0 initial and
preview HTTP, exactly two fixed loopback GETs after explicit confirmation,
one generic audit with no raw coordinates/forecast/nonces/messages/tasks,
duplicate/Stop/hidden/private, normal rejoin and offline exclusion.
Desktop exact review, desktop result and 390px mobile screenshot inspected;
strict Chrome job11→0. First failed fixture had reached verified result but
opened immediately after Stop before newer host generation acknowledgment;
corrected only fixture synchronization, original failure retained.
`.vance/studio-nws-public-forecast-browser-20261128-retry/report.json`.

At this earlier fixture checkpoint, no real weather request or live response
validation had been made. The Nov 29 bounded live probe above now supplies
one affirmative sample. Actual provider schema/headers can differ; the
reader still refuses invalid, stale or unavailable responses rather than
inventing a forecast. The owner must explicitly review each public-place
lookup in a normal connected-mode session. $0, no account required by the
documented current service. If the provider introduces a key or paid tier,
no automatic upgrade or alternate provider is permitted.

## Original isolated provider admission

2026-11-28, current official [NWS API guide](https://www.weather.gov/documentation/services-web-api) and [National Weather Service Change Notice](https://www.weather.gov/media/notification/pdf_2023_24/scn24-50_removal_of_digital_projects_from_forecast.pdf) confirm that `api.weather.gov` provides public forecasts without usage fees, with a required app-identifying User-Agent and an unpublished rate limit. The service describes cache expiry keyed to data lifecycle and a point-to-grid workflow: the first request maps geodetic coordinates to a forecast office/grid; the second retrieves forecast periods. The API may introduce API keys in the future. The [official OpenAPI endpoint](https://api.weather.gov/openapi.json) is linked by the guide; the research browser could not render its OpenAPI MIME type. No live forecast, owner location, account, key, OAuth, registration, paid service or spending was used. The forecast projection here is a strict synthetic contract, not proof of all current live response variations. NOAA documents 12-hour periods over the next seven days and warns that office/grid assignments can change; maps are therefore fetched anew for each explicit read. No marine, alert, observational, aviation, navigation, operational or weather safety claim is made.

## Exact public-only contract

- Isolated `nws_public_provider.py` and `nws_public_plan.py`; operation `nws.forecast.get`, provider `nws-public`, namespace `nws-public-forecast`, scopes empty (not an OAuth account or credential grant). Canonical string latitude/longitude, signed decimal only, up to four decimal places, valid ranges +/-90/180; 1-4 exact periods. No arbitrary URL, city geocoding, bookmark, current location inference or GPS. Four decimals do not prove a coordinate is public: the owner must explicitly confirm it is a public landmark/location before transmission. Never infer coordinates from prior memory, device, address, calendar or model.
- `admit(session_id, scope, generation, args, public_location_reviewed=True, now=monotonic())` is a **host-only** RAM admission with a unique review ID, exact local context, 120s monotonic expiry and one-use dispatch claim. A parsed ordinary literal is only a proposal. Every read must keep current authenticated scope, generation, expiry and explicit owner review through `authorized()`; cancellation, clock regression, changed review or expiry stops before publication. One admission cannot be reused by another connector instance.
- `NwsForecastConnector(admission, user_agent, shared_rate_gate)` sends only GET `/points/{latitude},{longitude}`, then fixed `/gridpoints/{office}/{x},{y}/forecast`. Accept GeoJSON, fixed clean nonpersonal app identifier, no proxy/environment credentials, authorization header, external redirects, or arbitrary requests; cookies cleared before the second GET. Point coordinates must match exactly apart from binary JSON representational drift (<= two ULPs, not rounded/nearby geocoding); require bounded grid IDs and exact canonical forecast link, reconstruct the second URL independently. No traversal of any other response link. It is a grid forecast mapped by NWS, not a precise sensor observation at those coordinates. Two bounded responses <= 256KiB each, 25s operation limit, no retry. Shared host rate gate admits at most one simultaneous operation or one start per five seconds; 429 extends local cooldown at least 60 seconds and honors valid bounded Retry-After (delta or HTTP date), without automatic retry or cache polling. Local gate is conservative and not proof of the provider's actual quota. No raw caches, automatic refresh or background location access.
- Require positive HTTP freshness, Date and validated Age when present, supported max-age and/or Expires; fail closed on stale, unknown or conflicting/invalid freshness. Require source generation and update timestamps in explicit offsets, update no older than 12h, no expired, misordered or overlapping periods, explicit source/requested/returned/omitted count. This 12h ceiling is a local conservative policy, not NOAA's freshness guarantee. Project only 1-4 current/future period literal names, starts/ends, day/night, bounded temperature with unit and short forecast. Unselected response fields (e.g. detailed text, icons, grid geometry and raw location fields) are discarded immediately, not claimed absent on wire. Forecast is predicted conditions and not observed weather or an alert. Fresh-until is the earliest source-update policy, point/forecast HTTP freshness and first period end; stale result is never displayed by `transient_display`.
- `receipt_matches(admission,args,evidence)` compares internal exact review ID and scope/generation, coordinates, and closed evidence schema. `transient_display(..., now=...)` validates freshness again and drops local review IDs; use only literal, owner-only current panel. It detaches the response projection, not raw source JSON. `durable_audit_receipt` is the closed generic verification timestamp/outcome only, no coordinates, provider forecast, counts, digest, review IDs or account identity. A generic textual receipt contains no derived facts. No model consumption, owner history or provider metadata persistence.

## Original host integration gate (historical design)

Do not add this to authenticated private-app ReadProvider registry or invent a protected grant, user identity or OAuth. A later explicit public-read Studio panel should collect exact public coordinates and period count in RAM, explain the specific outbound NWS request, and require authenticated owner review. Use a one-use current session/scope/generation slot and shared process rate gate. Only that exact reviewed slot may construct connector; recheck active normal owner/unmuted/idle state and slot on dispatch, each HTTP boundary, result presentation, and while visible. Reject any ordinary/model-implied location, automatic request, repeat, unsolicited weather alert or emergency/operational safety authority. Keep raw coordinates out of journal, model, local storage and ordinary receipts for the new panel. Clear response/coordinates on scope/mute/turn/end/hidden/expiry, without automatic refetch. Ordinary chat explicitly sent by the owner remains an ordinary separate conversation, not automatic weather permission. Generic outcome audit only. Actual current provider schema/header eligibility, user experience and safe host lifecycle remain independent tests; do not advertise this as an already connected or user-ready forecast. If NWS introduces a key or paid gate, stop rather than silently changing architecture.

## Verification

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_nws_public_provider -v
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/nws_public_provider.py prototype/imperium/pilot/nws_public_plan.py prototype/tests/test_pilot_nws_public_provider.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/nws_public_provider.py prototype/imperium/pilot/nws_public_plan.py

12/12 tests passed in 0.795s; Ruff/mypy passed. Disposable local HTTP actual fixture, strict 2 GETs and exact User-Agent, no credentials/cookies/link-follow, closed literal/explicit review, per-review replay prevention, independent exact review evidence, coordinate mismatch/ULP distinction, partial coverage and stale/unknown freshness, response bounds/malformed JSON/duplicate keys/status/redirect refusals, expiry/revocation before/between/during reads, throttle and local cooldown, forged receipt and inert isolated projection. No live resource, provider account, native inference, browser, or spend. No shared runtime or registry edits.
