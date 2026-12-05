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

## Exact product archive and incremental transport successor

Exact product commit `5fad0a200d70529f03aab8e245b0a44d0784ac26`:
316/316 selected packaged tests across 16 modules in 109.786s, no failures,
errors or skips. 570 runtime byte matches, exact wheel import verified;
offline wheel hash `3d358c14c9ac3c90ec235c1e1f289079b6e8a29d0a4104b3e08ef9e17c887011`.
Report `.vance/first-inbox-phone-stream-archive-20261204/report.json`, SHA-256
`42b45d4783a1cdd5692c29a8d12295a3cf7d9b206dc3cbddfff7f9b3e082a8af`.

Follow-on candidate `PhoneOutputQueue`: one bounded native producer, two
40ms queued blocks, nonblocking serial consumer and one caller-held pacing
packet. Every packet carries generation and exact absolute output sample;
short final tail held until orderly source completion. No late packets after
retirement or known renderer failure, no successful-drain claim for empty,
malformed, incomplete or failed stream. Retirement is bounded and explicitly
reports if the source worker failed to exit so replacement must not start.
This is a renderer-drain contract, not playback or authority. The serial
socket owner must recheck both live authorization and generation/failure
before each dispatch and separately verify actual playback. Existing full
phone conversation host is unchanged.

Actual disposable authenticated local WebSocket, exact production
`BandwidthMediaOffer` one-use authentication and `BandwidthMediaStream`
media serialization/pacing/clear, real pinned local Pocket voice. One full
turn and one explicit fixture cancellation followed by a replacement:
- Full: first received media packet 254.681ms, 43,840 exact samples received
  matching the one native render byte-for-byte; no clear. A bounded paced
  consumer intentionally backpressures the renderer (source completion
  5537.511ms in this case); not equivalent to unpaced synthesis timing.
- Cancellation: first packet 279.511ms, exactly 320 old samples received,
  one actual clear at 5.180ms after the fixture cancellation signal; prior
  generation rejected, source reaped; replacement first submission 177.900ms,
  10,560 exact replacement samples received, no old tail. No second use of
  authenticated offer, actual isolated renderer/socket shutdown verified.
- This is **not** a production phone-host conversation, ASR-detected
  interruption, physical handset, end-to-end speech latency or human hearing.
  No provider, real audio or spending. Final report
  `.vance/phone-incremental-transport-final-20261204/report.json`, SHA-256
  `3bdfbe16e9f12eb831b8ba7886cc9eba2781d5a6e10aa72c8b29e1f1fe5b8eec`.
  Retain earlier successful transport run separately, SHA-256
  `8fdb8c61e2e5f2d4d5cdddfbbca893152c441df85cceec09fd75a8f166f92d48`.

Next: controlled production-host integration only for eligible ordinary
reply lane, preserving echo reference, interruption/cadence and freshness
at every send, and keeping work receipts/readback on existing proven complete
render path until separately accepted. Continue independent model and workflow
improvement; cannot infer live carrier or Hume access.

Exact successor archive `24b0ce95e65790bcf69066a874037687e3b7909c`:
**375/375** tests in 570.796s (seven modules, including the full 196-case
Bandwidth voice module), no errors/failures/skips. 571 runtime paths match
wheel bytes and exact wheel import verified. Offline wheel SHA-256
`98616651d8eb494de02e91127a054ce13b1ce0d322b204520a158799e555bc22`;
report `.vance/phone-incremental-transport-archive-20261204/report.json`, SHA-256 `360f8fd3e263d552b8e103bf583b92c0752ca5b9c2847b137915439a9414e52a`.
The 316 and 375 scoped runs overlap and are not a full-suite acceptance.
Owner Scheduled Task remains Disabled; no external provider request or spend.
