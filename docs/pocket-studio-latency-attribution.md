# Actual Studio Pocket first-audio attribution

Evidence: `.vance/studio-clock-attribution-20261130-1/report.json`. Four matched exact typed clock/date turns from the earlier six-turn clock study, same fixed disposable UTC/Chicago clock, actual pinned local Pocket George and real Chromium streamed PCM worklet. Full replies acknowledged and saved. No model calls, provider calls, microphone, physical listener, intelligibility measurement or spending. No raw PCM retained. Owned Chrome job 14→0, Pocket port, relay port and relay worker all verified closed; recorded source hashes unchanged. This is a measurement-only harness, not a runtime tuning change.

All browser intervals use one `performance.now()` clock. Independent adapter elapsed durations use `time.perf_counter()`; there is no cross-clock subtraction. A significant PCM sample uses the actual worklet threshold `abs(int16) >= 300`, not an intelligibility or speech-activity classifier. Preroll readiness is 2,880 samples at 24 kHz (120 ms of PCM, not necessarily 120 ms of wall time). Playback and signal timings are main-thread receipt of worklet events, not physical audio output measurements.

| Interval | n | Median (ms) | Nearest-rank p95 (ms) |
| --- | ---: | ---: | ---: |
| Submit → verified local reply | 4 | 351.25 | 770.60 |
| Submit → first rendered threshold signal | 4 | 1,894.95 | 2,452.80 |
| Reply → media WS construction | 4 | 6.10 | 17.60 |
| Media WS construction → open | 4 | 26.05 | 58.70 |
| Media WS open → render request sent | 4 | 0.15 | 0.30 |
| Render send → server header received | 4 | 74.75 | 88.10 |
| Header → first PCM packet received | 4 | 877.30 | 927.00 |
| Reply → first PCM packet received | 4 | 1,002.90 | 1,048.00 |
| First PCM packet → first nonzero packet | 4 | 0.00 | 0.00 |
| First PCM packet → first significant packet | 4 | 481.65 | 672.30 |
| First PCM packet → preroll wire ready | 4 | 188.10 | 208.10 |
| Preroll wire ready → worklet playing | 4 | 3.25 | 9.70 |
| First significant packet → worklet threshold signal | 4 | 59.00 | 69.00 |
| First PCM packet → worklet threshold signal | 4 | 540.65 | 679.10 |
| Independent adapter start → first PCM yield | 4 | 811.31 | 896.13 |
| Submit → playback complete | 4 | 6,833.65 | 10,933.30 |

The dominant observed delay is before the first PCM packet reaches the browser. The adapter duration independently corroborates substantial local synthesis/reader startup time. The first significant sample position in the waveform itself has median 300.91 ms (p95 320.79 ms). The worklet begins reading within milliseconds after preroll is available and reaches the significant sample within tens of milliseconds after its packet arrives; keyboard or visual presentation changes will not fix that synthesis bottleneck.

More importantly, synthesis/transport did not keep up with real-time playback. All four completed turns reported after-signal worklet underruns of 1,856–4,693 ms for 2,600–4,600 ms of actual PCM. Adapter elapsed time divided by PCM duration ranged from 2.03 to 2.26. Buffering less would likely worsen discontinuity and is not a demonstrated solution. An improved synthesis recipe or replacement should be compared on the same phrases using first threshold packet, real-time factor, rendered signal and underrun, plus listening evaluation. The four observations are a small lab sample, not a population-level performance guarantee or proof of intelligible human-heard speech.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/test_voice_studio_clock_native.py --attribution --output .vance/<new-disposable-output>
```
