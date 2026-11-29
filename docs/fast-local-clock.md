# Fast sourced local date and time

Use ordinary direct questions such as “Could you tell me what time it is?”, “What day is it?”, “What time is it in Chicago right now?” (when Chicago is the actual saved timezone), or “What date is it in UTC?”. The model can still interpret other requests; this small deterministic lane computes the exact requested clock fact rather than guessing or using ordinary scripted chat. Whole requests only: mixed work, quoted text, unsupported free-text places or material corrections retain normal reasoning/review. No external provider, authority or model call. The host uses its current clock and saved IANA zone, or explicitly requested UTC; the city alias is derived only from the exact saved zone, never invented. The source carries the actual UTC capture time and offset-bearing local timestamp, including DST. If clock or time zone cannot be verified, the assistant reports uncertainty. Wording profile remains independent. This clock route is versioned vance-host-clock-v3; existing arithmetic and offline reference route remain vance-quick-replies-v2.

## Evidence

33 local quick-replies/offline reference/science fixture tests passed (51.519s), including real shared SMS conversation tasks, normal and offline session, zero model allowance, local-vs-UTC different dates, DST two repeated hours, blocked malformed clock and unrelated mixed/quoted requests. No provider writes or model usage.

Native run: .vance/studio-clock-native-20261130-2/report.json. Real pinned local Pocket George and Chromium streamed PCM worklet, six exact synthetic typed queries, fixed disposable clock crossing local/UTC midnight, one native streamed chunk completed per turn. Every full answer was acknowledged and saved; no microphone or physical listening / intelligibility claim. Owned Pocket and relay ports and browser job 13→0 closed, exact source hashes unchanged. First run preserved as startup-fixture failure without any measured turn (el was not yet loaded); repaired only the fixture and reran.

| Measure | n | Median | Nearest-rank p95 |
| --- | ---: | ---: | ---: |
| Typed submission → exact reply received | 6 | 352.65 ms | 823.50 ms |
| Typed submission → first rendered native PCM signal | 6 | 1,945.90 ms | 2,712.10 ms |
| Reply received → first rendered native PCM signal | 6 | 1,581.80 ms | 2,043.00 ms |
| Typed submission → completed playback signal | 6 | 7,022.90 ms | 12,352.90 ms |

No inference/usage, actual provider requests or spending. The subsecond simple warm first-audio lab target is not met; text reply timing demonstrates the fast fact lane and native synthesis/transport/playback accounts for most remaining delay. These measurements do not establish end-of-speech or intelligible first audio.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_quick_replies test_pilot_offline_reference_projection test_pilot_offline_science_reference
.\.venv\Scripts\python.exe ops/test_voice_studio_clock_native.py --output .vance/<new-disposable-output>
```

Exact committed archive d84374ea1d5a44b9b8d850b26642ec818931d873: 347 runtime file matches,41 fixture tests36.517s, report .vance/archive-local-clock-20261130/report.json.
