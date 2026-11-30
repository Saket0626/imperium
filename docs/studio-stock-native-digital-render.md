# Native stock voice comparison — Windows digital output

The earlier comparison fixtures used pinned WAVs and muted Chromium to verify
exact controls, timing, optional listener reports and explicit saving. This
separate actual probe uses the **shipping fixed A/B preview endpoint**, freshly
synthesized with the existing pinned local Pocket renderer and actual stock
voice assets (George and Alba), an authenticated disposable owner Studio, and
an owned, unmuted Chrome process. It confirms the audio reaches Windows' digital
render path rather than merely decoding a browser object. No microphone,
system-wide capture, user audio, provider/model request, gain or OS-volume
change, or physical-listener claim. The fixed public reference phrase and
only aggregate process-scoped packet levels/timestamps are used; no PCM is
saved. The short literal 440 Hz Web Audio tone verifies the capture route.

Actual run `.vance/studio-stock-render-20261202-a/report.json`, SHA256
`194120934466185bcb87c27b82cd9b0fb3fe9308800f3930acdcc6e6c9f41082`
completed both real native syntheses and actual browser playback, no preference
change, zero provider calls, closed capture worker, owned browser/renderer and
stock asset bank ports. Renderer shutdown return code 1 is retained rather
than described as a normal zero exit; its child was reaped and port closed.

| Actual stock voice | First native PCM | Click to first digital signal | Signal span | Median non-silent packet RMS | Peak |
|---|---:|---:|---:|---:|---:|
| George | 165.1 ms | 1,807.7 ms | 4,720 ms | 770.8 | 18,219 |
| Alba | 212.0 ms | 1,593.4 ms | 4,160 ms | 2,409.1 | 19,154 |

Native original output samples 118,080 / 104,640 at 24 kHz, both exact fixed
preview phrase and distinct PCM SHA256. Windows process loopback captured 435 /
388 above-threshold 44.1 kHz stereo render packets. Tone 23 packets, 230 ms,
median RMS1852.5. The sample measures digital levels in the current environment,
not physical speaker sound pressure or intelligibility. Difference in median
packet RMS is a useful observed distinction, not a general loudness calibration
or recommendation to increase volume; no audio setting was changed. One actual
sample each, not a human preference or generalized latency claim. The A/B
comparison intentionally preserves original sample levels and separate existing
voice Apply. If the user cannot hear an otherwise completed preview, use the
existing explicit Audio setup and output route recovery; no automatic gain or
settings change is introduced.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -B ops/probe_studio_stock_render.py --output .vance/studio-stock-render-new
```

Existing browser fixture helper remains muted by default; this explicit probe
opts out only for one owned test browser and captures that exact owned root's
render process tree. Report evidence contains no raw PCM. A later test must
still exercise actual user listening, real microphone, real carrier and
optional Hume separately. $0.

## Exact in-RAM preview replay

Actual local Studio renderer now caches only the fixed public stock preview phrase per admitted voice and renderer lifetime (not ordinary reply/owner audio). First request renders normally; completed current WAV under the existing 20-second bound can be reused in RAM, maximum admitted stock voices. Exact current authorization is rechecked and cached replay requires a current healthy loopback sidecar; stale/unavailable/unknown voice denied, no persistent PCM. Normal narration and explicitly uncached fixture renderers are unchanged.

Actual authenticated native/unmuted Windows render pair plus replay `.vance/studio-stock-render-cache-20261202/report.json` SHA256 `028419b7ec78d3e3c406093353c94d305f14c7b1dfa1e2ffa0bf7d8849afa612`:

| Voice | Fresh click→digital signal | Exact cached replay click→signal |
|---|---:|---:|
| George | 1780.7 ms | 99.0 ms |
| Alba | 1475.9 ms | 102.3 ms |

Each replay reused the same native PCM SHA256 and length; no new native stream invocation and actual digital signal/browser completion. Same signal spans 4720/4160 ms; tone control and process/bank/native/port closure verified, no setting change, owner data, raw PCM saved, provider/model or physical hearing. One matched sample each; this is public preview latency only, not general conversational first-audio timing. Three cache contract tests plus three existing local speech tests passed. `ops/probe_studio_stock_render.py --cached-replay --output .vance/<new>` with the activity env. $0.
