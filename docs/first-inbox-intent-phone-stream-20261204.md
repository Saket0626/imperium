# Natural first useful inbox action and incremental phone audio — 2026-12-04

## First useful action without a separate setup command

An authenticated normal owner can now type an explicit standalone request such
as `Can you check my unread Gmail messages?` before Google is connected.
A genuinely absent saved grant or missing Gmail read scope leads to the existing
one-use, expiry/scope/generation-bound Google consent card. The user must click
Continue with Google and complete official consent. An unverifiable grant or
explicitly revoked grant does not trigger an inferred reconnect. No automatic
consent, account change, provider read or write. Once connected, ordinary
`Show me my unread mail` leads directly to the same exact bounded review of
five unread headers, with a selectable verified message for a separate read.
No model call. Mixed requests, filters, importance judgments and body-read
requests do not get silently converted into header-only checks. Canonical UI
commands remain valid; ordinary carrier conversation is unchanged. The intent
is a closed tool shortcut, not a scripted ordinary conversational reply.

Actual Chromium and authenticated local host, disposable synthetic OAuth and
GoogleHTTP: first natural request before connection, denied/cancelled consent,
retry, one verified grant saved, natural typed inbox request, exact header
review then selected body approval. Three fixture GETs and zero model calls,
actual provider requests or sends. Click/submit to review 215.9/208.8ms.
Independent same-identity reconnect and existing button flow passed with
207.6/206.9ms click to review. No real user data; reports:
- `.vance/google-intent-first-value-20261204/report.json`, SHA-256
  `ff3abb659fdcc42f030c2b92977cdf41df05f25cf83e5e8370100a85b13cb3a8`.
- `.vance/google-intent-reconnect-20261204/report.json`, SHA-256
  `c73e4103d044960d88f5732316bd33173072b78a131977a16297fc28bb3bc048`.

## Incremental native phone-format speech adapter (not promoted to carrier)

Prior actual signed local paired Pocket/Kokoro phone evidence was regraded
without rerendering. Two matched clock/correction/backchannel cases per arm:
Pocket median full synthesis 667ms vs Kokoro 1026ms; first complete word on
received packets 1923 vs 1985ms; correction-to-clear 813 vs 820ms. Both kept
clock/full backchannel replies and recognized both corrections. Pocket's
offline decoder missed the name Joe in one of two calendar clips; Kokoro
recovered it in both. No subjective or phone-quality promotion. Original
`.vance/pocket-phone-paired-1/calls.jsonl` SHA-256
`c9befcaa750f86442ba5d67ab6292d48f922de76ed4d47b9d1c71b99fe263dd5`.

The key removable delay is waiting for a full local render before adapting it
to phone media. Added a portable stateful 24kHz mono PCM16LE → 8kHz G.711
mu-law converter; exact current 3:1 reference decimation and quantization,
source offset/phase/gap/duplicate/20s/alignment bounds, no added padding or raw
audio storage. `PocketSpeech.phone_chunks` uses the existing protected local
stream, yields 320-sample (40ms) packets plus the exact final tail, and closes
on retirement without yielding queued late packets. No new provider, playback,
carrier route or execution authority. It is available as a local candidate;
production Bandwidth playback, status-freshness and clear fences are unchanged.
This is not an anti-alias or codec quality improvement. All 65,536 signed
sample encodings match the independently generated reference digest; varied
sample-aligned splits, gaps, caps, cancellation and short-tail fixtures pass.

Actual freshly started pinned Pocket native renderer, four fixed synthetic
phrases x three repeats, one synthesis per matched sample. Incremental bytes
match the existing buffered `audioop.ratecv`→`lin2ulaw` reference **12/12**.
Numbers below are packet availability, not carrier submission, first intelligible
word or physical playback:

| Local synthesis/codec metric | Median | p95 nearest rank (n=12) |
|---|---:|---:|
| First phone-format packet | 117.519ms | 138.927ms |
| First non-silent phone packet | 218.967ms | 304.268ms |
| Full source available | 1180.691ms | 1560.990ms |
| Full converted result | 1180.698ms | 1560.996ms |

Median paired non-silent-packet head start 948.535ms. Actual mid-render
retirement returned no next packet, client exit 14.941ms; replacement render
completed and matched reference. Owned native child reaped and isolated
loopback listener twice confirmed closed. No account, model, microphone,
real audio, provider or spend. Original report
`.vance/phone-stream-conversion-20261204/report.json`, SHA-256
`bfb6523a5cfaecdf919713fc04d49b668701aeba31deb377090a0d31b087bef9`.

Reproduce on existing pinned local assets (no download or new spend):

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -B -m unittest test_pilot_phone_output_stream test_pilot_studio_gmail_inbox
.\.vance\activity-env\Scripts\python.exe -B ops/probe_phone_stream_conversion.py --output .vance/phone-stream-conversion-new
```

Next voice acceptance: signed loopback incremental playout with generation,
backpressure, stale result, stop/clear and full-tail evidence before enabling
any carrier-facing option. Actual intelligibility, hearing and Hume remain
independent. Distinct user consent and carrier entitlement still required;
original uncertain SMS and later 403 unchanged. Product and full regression
acceptance remain open. $0.
