# Hume integration record

Reviewed November 16, 2026 (America/Chicago). Preliminary Batch B research;
not evidence of account access, a working adapter or a listening evaluation.
No Hume request, audio upload, signup, key creation or paid setup was performed.

An opt-in protocol/sidecar and phone-audio boundary are now implemented with
synthetic and real loopback WebSocket tests. See [adapter evidence](expression-adapter.md).
The [local voice harness](voice-analysis-lab.md) now feeds that parser from actual
capture frames using non-network synthetic fixtures; live access stays disabled.
This does not close account-access, real-audio or listening-evaluation gates.
The [phone-audio comparison](voice-analysis-lab.md#bandwidth-phone-audio-comparison)
uses the same parser beside Vosk and Windows synthesis. A fresh
opted-in fixture changed speed. Delayed, interrupted or unreliable
analysis retained ordinary delivery.

## Product and access boundaries

| Product | Intended VANCE use | Current local evidence |
| --- | --- | --- |
| EVI | Historical conversational experience reference | Old voice changelog URL now redirects to Audio Decisions. No usable EVI access verified; do not build a new dependency on it. |
| Expression Measurement | Optional side-channel vocal cues | No Hume configuration, credential environment name or protected credential file found in this project. Account/organization entitlement remains unknown. |
| Audio Decisions | Optional structured evaluation of recorded synthetic/consented clips | Credentials, entitlement, trial balance and payment eligibility independently unknown. |

Current APIs use `api.cloud.hume.ai` and keys issued in `cloud.hume.ai`.
Expression Measurement explicitly rejects legacy `app.hume.ai` keys; successful
authentication does not establish endpoint entitlement. Keep provider keys server
side and track the two products separately. [Expression authentication](https://dev.hume.ai/expression-measurement/docs/authentication),
[Audio Decisions authentication](https://dev.hume.ai/audio-decisions/docs/authentication).

The owner's EVI sunset reference remains a research direction. Its original
dated notice was not independently recovered in this review; the redirected old
URL does not prove the exact retirement/deletion dates. Do not treat historical
EVI retention settings as current Expression Measurement settings.

## Published transport, billing and limits

Expression audio realtime uses `wss://api.cloud.hume.ai/v1/expression/audio/realtime`.
Input is headerless mono signed little-endian 16-bit PCM at 16 kHz, typically
about 100 ms per frame. The adapter must decode phone μ-law and resample from
8 kHz while preserving the sample/time mapping. Configure before the first frame;
updates replace settings. Reconnect creates a new session with restarted IDs and
times. [Protocol and calling rules](https://dev.hume.ai/expression-measurement/docs/for-coding-agents).

The default measurement interval is 3 seconds, configurable to 3–10 seconds;
windows cover up to 10 seconds. Media may flow no faster than realtime, frames
are at most 320 KB, idle sessions close after 30 seconds, and the organization
limit is 600 requests/minute. These delays make cues unsuitable for blocking turn
completion or detecting an immediate interruption. That is a VANCE design
inference from the published limits. [Expression limits](https://dev.hume.ai/expression-measurement/docs/limits).

Expression usage bills submitted media duration, including silence, with a
10-second minimum for a billed run. Its reviewed billing page does not state a
dollar rate: account-specific price/free allowance remains unresolved.
[Expression billing](https://dev.hume.ai/expression-measurement/docs/billing).

A November 19 documentation recheck confirmed the 10-second measurement-window
limit and the distinction between expression and recording-quality attributes.
VANCE uses high overlap, crowd, noise or unintelligibility scores only to keep
delivery at the user's normal settings. The local cutoff of 0.85 is a lab
heuristic. The published scores describe estimated attribute intensity.
[Audio measurements](https://dev.hume.ai/expression-measurement/docs/audio/measurements),
[measurement scores](https://dev.hume.ai/expression-measurement/docs/scores).

Audio Decisions returns structured probability/score/span answers, not a transcript
or conversational reply. Its current limits allow one MP3/WAV, 1 second–5 minutes,
25 MB, up to 20 ordinary questions plus five span questions, and 600 requests/minute.
[Overview](https://dev.hume.ai/audio-decisions/docs/overview),
[limits](https://dev.hume.ai/audio-decisions/docs/limits).
The published price is $0.47/million input tokens; access grants a one-time
million-token trial credit. The same billing page says requests without a payment
method receive 402. A trial-credit announcement therefore does not prove this
owner has a usable $0 path. Do not add a payment method or activate billing.
[Audio Decisions billing](https://dev.hume.ai/audio-decisions/docs/billing).

## Data handling gate and implementation direction

The 2023 API policy says submitted customer data is not used for training, but
does not establish current product-specific retention/deletion for this account.
Current run documentation describes stored metadata/request records and media
recording fields. Neither proves a tested deletion procedure or retention period.
Resolve those points before transmitting real audio; do not rely on old EVI
privacy controls or consumer Playground terms. [API policy](https://www.hume.ai/api-data-usage-policy),
[Expression runs](https://dev.hume.ai/expression-measurement/docs/runs),
[Audio Decisions runs](https://dev.hume.ai/audio-decisions/docs/runs).

Start with synthetic fixture transport behind opt-in settings. Bound queues; bind
results to provider session, speaker, turn, generation and audio window. Discard
expired/interrupted/reconnected results without delaying speech. Keep raw audio
and scores out of routine logs and durable memory. Only reversible cadence or
neutral check-in adjustments are permitted; explicit owner instructions win.
Cues never grant action authority or establish feelings, identity, consent,
urgency or a clinical condition. Preserve fully usable operation without Hume.

Live gate: verified product entitlement and credential, verified $0 eligibility,
approved audio/consent, and documented account retention/deletion. Until then,
finish adapter, resampling/alignment, failure fixtures and blinded evaluation
materials locally. Account inspection remains outstanding, not a completed gate.
