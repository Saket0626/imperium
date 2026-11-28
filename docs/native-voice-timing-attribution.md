# Native voice: first-word availability versus planned playback

The [actual hesitation/correction study](native-voice-conversation-study.md)
showed a substantial gap between the first returned PCM and aligned speech.
The subsequent [leading-silence screen](native-leading-silence-study.md)
found no exact-zero prefix to remove safely. The older browser timing record
did not retain each packet's sample count or cumulative source range, so it
could not attribute the opening word to its exact arrival or scheduled
position. The new diagnostic answers that narrower question without
changing the native model, voice, endpointing, buffering or trusted shared
Studio work path.

## Bounded local diagnostic contract

The isolated lab's `timing.js` retains the latest eight response turns in RAM,
with at most 512 exact half-open cumulative PCM sample ranges per turn.
Each entry records only the sample count/range and relative monotonic
timing: arrival, scheduling call, estimated planned output start/end, and
natural drain or explicit retirement. A deliberately discarded late frame
has a range but no planned playback. Response creation/done, interruption
and cancellation-send clocks are separate. The pending request binds a
pre-response cancellation to the correct new turn, not the previous one.
Stale callback or retired range cannot become naturally drained. Truncation
is explicit, never a falsely complete timeline. End, device loss or session
release erases the metadata. It stores no PCM, transcript, speaker/device
identity, provider token, account information or absolute clock origin;
there is no routine upload, persistent log or UI export. Existing speech
behavior is unchanged.

`native_timing_attribution.py` accepts only complete, untruncated,
contiguous naturally drained ranges. It maps a known source sample to
that packet's arrival and planned position. For an offset inside a packet,
the complete packet is available at arrival; the within-packet playback
offset and packet queue wait are reported separately. The planned
performance-clock position maps the Web Audio scheduling time to the
local monotonic clock. A source-ended callback proves a browser natural
drain event, **not physical hearing/acoustic output**.

## Controlled real browser gate

In one disposable muted Chromium on the production isolated page and
authenticated local relay, a scripted realtime peer delivered the same
23,520 synthetic samples with known signal onset at source sample 14,400
(600 ms). Variable packet sizes placed that exact sample inside range
`[12960, 14880)`, 60 ms into the packet. One arm delivered packets ahead
of time (10 ms spacing); the other introduced a 700 ms delay immediately
before the onset packet. The peer and input are fixtures, not LFM3 or a
physical microphone. This isolates the mechanism before measuring a real
model.

| Controlled arm | Ahead | Delayed producer |
|---|---:|---:|
| First packet available after finish | 2.4 ms | 1.4 ms |
| Onset packet available | 66.8 ms | 768.1 ms |
| Onset availability after first packet | 64.4 ms | 766.7 ms |
| Packet schedule wait after availability | 535.767 ms | 65.100 ms |
| Offset within packet | 60.0 ms | 60.0 ms |
| Planned onset after finish | 662.567 ms | 893.200 ms |
| Planned onset after packet availability | 595.767 ms | 125.100 ms |
| Last natural source drain callback | 1,043.5 ms | 1,271.0 ms |

Both exact frame sequences and natural drain validated. The two planned
onsets demonstrate different causes: available audio already queued for
playback versus onset samples that simply have not arrived. A third turn
then verified actual interruption, retired scheduled ranges, an explicitly
discarded late PCM packet with no schedule, cancellation acknowledgement,
and metadata erasure on End. No raw fixture PCM was persisted in this
controlled run. Strict owned Chromium: Browser.close acknowledged,
22 total processes to zero active, root wait/exit zero, no forced
termination. Loopback peer/relay closed. Run completed in 5.094 s.
Private report: `.vance/native-timing-controlled-20261128/report.json`.

## One actual matched native simple-question pair

To obtain information missing from the older native packet logs, one
small additional actual LFM3 run used the same pinned signed executable,
weights and projector as the earlier study. One pinned process, two fresh
Patient-mode sessions, identical previously generated synthetic Paris
question (`.vance/native-voice-inputs/plain.wav`, SHA-256
`eb7a0603023db745ac566ef1bc0fedd0e7b6e2852a975bbd90f8475452f1ec0a`),
actual muted Chromium capture/worklet and production local relay. Native
health was observed at 1.718 s in this run with existing host assets/cache;
not a cold-start guarantee. The actual model produced the same raw text
both times:

> The capital of France is Paris.

The fixture recorded synthetic output WAVs explicitly for offline Vosk
alignment after the native/browser processes closed. This is separate from
routine diagnostic RAM metadata. Actual PCM packet counts and every exact
range matched the synthetic WAV sample counts; all ranges naturally drained.
The opening three words aligned in both clips, but the **second complete
audio had two word errors out of six**, compared with zero in the first.
The raw text alone cannot establish spoken correctness. This independent
recognizer is not a human listener.

| Actual native measurement | Arm 1 | Arm 2 |
|---|---:|---:|
| Total PCM samples / packet ranges | 49,920 / 27 | 61,440 / 33 |
| First packet available after finish | 495.1 ms | 607.6 ms |
| First aligned word, source PCM offset | 300 ms | 870 ms |
| Aligned onset sample / containing range | 7,200 / [7200,9120) | 20,880 / [20640,22560) |
| Onset packet available after finish | **752.9 ms** | **1,341.8 ms** |
| Onset availability after first packet | 257.8 ms | 734.2 ms |
| Packet schedule wait | 106.533 ms | 186.533 ms |
| Within-packet offset | 0 ms | 10 ms |
| Planned first-word onset after finish | **859.433 ms** | **1,538.333 ms** |
| Planned onset after availability | 106.533 ms | 196.533 ms |
| Natural last-source drain callback | 2,639.8 ms | 3,229.7 ms |
| Vosk whole-sentence word errors | 0/6 | 2/6 |

The planned first-word onset varied by ~679 ms. Most of that difference
(~589 ms, 87%) was already present at the point the opening-word packet
became available to the browser; the remaining ~90 ms was scheduling and
within-packet timing. The later waveform itself also contained 570 ms more
leading material before the aligned first word. This pair attributes the
dominant variation to the **producer/relay sample-availability boundary**,
not merely playback buffering. It does not separate native decoder/codec
CPU time from relay transport, establish why the waveform differed, or
give a causal population estimate. In particular, cutting quiet nonzero
PCM cannot make absent future speech samples appear, and the previous
strict trim gate was rejected. The first planned onset was below one
second from the browser finish request and the second was above it;
neither is an actual audible/human first-word timing claim. Endpoint delay
is not included in these request-relative values.

Keep the default model and playback timing unchanged. Directing subsequent
work at the native production/codec and word-delivery quality boundary is
more justified than more buffer tuning or amplitude deletion. The second
arm's spoken-word divergence is a held-out quality gap for an independent
listener and further native diagnosis. Two repeated synthetic runs are
not a reason to switch the verified shared assistant's model or claim
humanlike comfort.

Exactly one native child was reaped, model and relay ports each verified
absent on two consecutive checks. Actual strict owned Chromium closure:
44 total processes to zero active, root wait/exit zero, acknowledged
Browser.close, no forced termination. No actual microphone, human
listener, user account, provider, download or spending. Private evidence:
`.vance/lfm3-timing-matched-20261128/report.json`, two exact synthetic output
WAVs, per-arm records and ownership marker. Both actual browser reports pin
the tested source hashes.

## Source regression and reproducibility

Six deterministic V8 groups passed (relative exact range clocks,
interruption/late discard, pre-response cancellation, fresh scope/End,
hard bounds and invalid/status filtering). Four pure Python attribution
tests passed including half-open range boundaries and failed-partial
refusal. Two exact asset and 11 existing native lab recovery groups also
passed. Node was unavailable on this shell PATH; the exact reusable source
test function ran in the available V8 engine. Ruff, compile and format
checks pass.

```powershell
node ops/test_native_voice_timing.mjs
.\.venv\Scripts\python.exe ops/test_native_timing_attribution.py
.\.venv\Scripts\python.exe ops/test_native_voice_timing_browser.py --out .vance/NEW-native-timing-control
# Only with the existing verified local model and explicit experimental slot:
.\.venv\Scripts\python.exe ops/probe_native_timing_matched.py --out .vance/NEW-native-timing-matched
```
