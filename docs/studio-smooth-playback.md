# Smooth playback — an explicit local speech delivery choice

The recent [actual Pocket timing study](pocket-studio-latency-attribution.md) found substantial producer-side underflow rather than a slow browser start: four short matched local replies reported 1.856–4.693 seconds of post-signal worklet underrun. Lowering the preroll or automatically changing the selected voice was not justified.

## Owner control

In authenticated normal/Offline Studio, open **Voice → Smooth playback** when the selected saved local expressive voice is available. Off is the default: stream compatible speech as it becomes available. Enable to synthesize each existing exact phrase completely before playing it. This avoids playing an unfinished phrase and sacrificing continuity to producer stalls, at the cost of a potentially significantly later first audio and gaps between successive phrases. It is not a general claim that VANCE speaks more naturally or that full multi-phrase responses have no gaps.

The choice lives only in the current browser session, separate from Butler/Robotic/Friend wording, selected stock voice, language, accent, speed and Marius balance. It uses the same already-approved bound `/speech` media endpoint and exact ranges for compatible ordinary replies and optional compatible work updates. There is no second model call, provider access, new capability, new asset or payment. System-voice fallback, unavailable voices and unsupported locale retain their established behavior. Changing the checkbox is allowed while idle and affects subsequent eligible playback; no in-progress media route changes. Stop, mute and End retain their established playback cancellation semantics, separate from external work. Only fully completed media ranges contribute playback acknowledgments; no hearing or external completion is inferred.

## Evidence

Exact `4d33e277` archive:357 matching runtime paths,31 tests41.735s;
wheel SHA256 `14db823e10c196fb50ffc02cb45dc91ec0b570837b6a321d2019e153a85ff758`.

Four deterministic V8 groups and 28 related host/media regression tests (42.448s) and five actual Chromium acceptance stages passed (`.vance/studio-smooth-playback-20261130-2/report.json`): normal default stream and explicit exact buffered HTTP range/full played acknowledgment, 390px responsive control, Stop during pending buffer without complete ACK or late tail, injected 503 existing installed fallback invoked then Stop (no invented playback completion), switch-back streaming, Company-ineligible/End reset and new Offline session default plus explicit buffer. Saved account settings unchanged, owned Chrome 12→0 and relay closed, exact source hashes unchanged. First earlier fixture waiting for unattended system fallback's end callback was inconclusive; fixed the test to check invocation then Stop, not physical hearing.

A distinct actual authenticated Chromium work fixture (`.vance/studio-smooth-work-20261130-2/report.json`) passed two stages: exact local reminder review with no reminder before approval; one saved reminder and same original action verified. One actual HTTP 200 bound work-grant request for exact generation/range 1/0–140 produced one exact buffered renderer call and complete software media; no stream call for that work narration, no extra model/provider, primary journal unchanged. Owned Chrome 19→0/relay closed and hashes unchanged. Earlier primary playback readiness failure was a fixture startup issue, repaired with the existing explicit worklet prepare user gesture.

### Actual matched native route comparison

Final `.vance/studio-smooth-native-20261130-2/report.json` (SHA256 `39af437a110c7073d114bbce21f2a25b0ac54be3ba4e504136bf50787d2d4b3`): one pinned float32 Pocket process, George selected, two exact source clock/date questions with opposite route order. Each of four turns receives the correct local sourced answer, one native render and full exact played acknowledgment; both buffered WAV byte digests matched exact native PCM and the complete file arrived before playback. This is actual muted Chromium digital playback, no human hearing/microphone. One observation per phrase/mode; host variability and naturally different stochastic synthesis are not controlled. Strict Chrome 9→0, native child/port, bank, relay closed; source hashes unchanged. Zero model, provider, work actions or spend. First generic native fixture had local-review availability false and produced zero observations; corrected fixture uses the existing disposable owner runtime.

| Exact phrase / mode | Submit to playing | Submit to threshold signal | Submit to end | Streaming post-signal underrun |
| --- | ---: | ---: | ---: | ---: |
| Time, stream | 2.288 s | 2.858 s | 8.988 s | 3.461 s |
| Time, smooth | 7.692 s | 7.985 s | 10.608 s | Not a streaming worklet; complete 70,080-sample WAV first |
| Date, smooth | 9.856 s | 10.084 s | 14.460 s | Not a streaming worklet; complete 110,400-sample WAV first |
| Date, stream | 1.630 s | 1.860 s | 10.781 s | 4.240 s |

Smooth avoids producer starvation *within that fully generated phrase*, but onset was 5.127 and 8.224 seconds later in the observed pairs. Playback route event/meter methods differ; no naturalness, human hearing, zero acoustic gaps or population guarantee. Keep default streaming and present the explicit trade-off, not a general latency improvement.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe ops/test_voice_studio_smooth_playback.py --output .vance/smooth-fixture-NEW
.venv/Scripts/python.exe ops/test_voice_studio_smooth_native.py --output .vance/smooth-native-NEW
.venv/Scripts/python.exe ops/test_voice_studio_smooth_work.py --output .vance/smooth-work-NEW
```
