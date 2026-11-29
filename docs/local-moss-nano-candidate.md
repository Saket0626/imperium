# Next local expressive voice candidate: MOSS Nano

Research only. The existing Pocket voice and optional Smooth playback remain
unchanged. No new model is a production renderer, and there is no real
listener or owner audio in this study.

**Terminal acquisition update:** the owned downloader and child exited with
`range-blocked`. Four of 18 exact files verified (1,890,119 bytes); the large
shared TTS data file has a preserved 103,809,024-byte range checkpoint,
658,587,652 remaining bytes. The process transferred the checkpoint in
2,174.95 seconds (47,729.3 bytes/s average), then three consecutive curl28
timeouts at that offset. The original `.vance/moss-nano-onnx-probe-20261130/`
progress/checkpoint and verified files remain untouched. No native probe was
run; no listening, latency or speech evidence exists. Do not restart against
the unchanged repeatedly stalled transport; resume only if a distinct viable
public free transport opportunity appears and retain all exact hash checks.

## Why a different producer is justified

The actual pinned Pocket comparison observed 3.46/4.24 s of streamed producer
underrun for two short clock/date replies. Complete buffered WAV playback
avoids the producer starving that phrase, but first signal was about 8–10 s
instead of 2–3 s. Existing direct studies rejected thread tuning and clause
splitting; int8 remains a separately selected trial, Kokoro's callbacks are
sentence-level and its cancellation gate failed, and the audio-native LFM3
experiments are not the shared exact text-to-speech executor. This candidate
must provide actual incrementally decoded samples *before* generation ends.

Local inventory: Intel i7-13620H (10 physical cores, 16 logical processors),
15.7 GiB RAM, Intel UHD graphics, approximately 171.9 GiB free disk at
preflight, Python 3.11 only. Existing private activity environment has
ONNX Runtime 1.32.0 and NumPy 2.4.6; no SentencePiece, Torch, Hugging Face
Hub client, or alternative candidate assets. The existing Pocket, Kokoro
and LFM3 assets are preserved. No system setting/package is changed.

| Candidate | Official capability and readiness | Decision |
| --- | --- | --- |
| MOSS-TTS-Nano official ONNX CPU | Autoregressive token generation, streaming codec-step graph; public 100M TTS plus 20M codec; English and other languages; official built-in presets; 48 kHz stereo. Apache-2.0 source and model cards. Requires exact 764 MB public artifacts and a small verified dependency. | First isolated candidate. |
| Tontaube V1.1 Flash, release v1.2.1 | Windows CPU, true 133 ms audio frames, append-only HTTP after unplayed pitch redraws, 24 kHz mono supported, single English Marcus voice. Public Apache-2.0 Flash assets about 671 MB at 24k; native release libraries publish checksums/provenance. | Strong second candidate, not acquired: new release, Python 3.12/uv absent, native library and cancellation/provenance admission needed. |
| Flock Speech / KittenTTS | Small on-device voices, but official streaming yields complete text chunks/sentences; Flock currently lacks written number/date normalization. | Not a distinct solution to the previous sentence-only callback failure. |
| Supertonic | Fast on-device ONNX, but the official repository is archived and the Python guidance does not claim real-time streaming. | Not selected. |

Official sources: [MOSS repository](https://github.com/OpenMOSS/MOSS-TTS-Nano),
[MOSS code license](https://raw.githubusercontent.com/OpenMOSS/MOSS-TTS-Nano/dc75ef90620157bc73cd2950614c79b4eba3ee01/LICENSE),
[TTS ONNX model card](https://huggingface.co/OpenMOSS-Team/MOSS-TTS-Nano-100M-ONNX),
[codec ONNX model card](https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX),
[Tontaube exact release](https://github.com/craitech/tontaube/releases/tag/v1.2.1),
[Flash model card](https://huggingface.co/TontaubeAI/TontaubeV1.1-Flash),
[Flock official README](https://github.com/flockspeech/flockspeech),
[Kitten official README](https://github.com/KittenML/KittenTTS),
[archived Supertonic README](https://github.com/supertone-oss-archive/supertonic),
[Python streaming limitations](https://github.com/supertone-oss-archive/supertonic-py/blob/main/llms.txt).
Author performance figures are not tests on this Windows host.

## Exact free acquisition and source

Publisher APIs returned public, non-private, ungated Apache-2.0 models.
Only anonymous public artifact GETs are used, not cloud inference, API
credits, account authentication, model training or voice cloning.

- Source revision `dc75ef90620157bc73cd2950614c79b4eba3ee01`; exact
  `ort_cpu_runtime.py` Git blob `0b9e5d2c95b0e20d7044123b2e4515f1a76f96a6`.
- TTS ONNX revision `1a901c370ea95b087bb36ed0b6e227c51c9801ef`.
- Codec ONNX revision `ceff0d0749bfb3fa2d61149794ec6feef0d1e1ae`.
- SentencePiece 0.2.1 exact CPython 3.11 Windows x64 wheel, 1,054,617
  bytes, SHA-256 `82d9ead6591015f009cb1be1cb1c015d5e6f04046dbb8c9588b931e869a29728`.
  Only that verified wheel is installed into a private trial `deps` directory,
  `pip --no-index --no-deps --no-cache-dir --disable-pip-version-check`.
- All 18 exact expected public files, 764,286,795 bytes including the
  source/dependency, are enumerated by `ops/probe_moss_nano_assets.py`
  with publisher LFS SHA-256 or Git blob ID, exact size and immutable URL.

The official high-level ONNX CLI imports Torch/Torchaudio unconditionally
despite its documented torch-free inference path. The [pinned lower-level
official ORT core](https://raw.githubusercontent.com/OpenMOSS/MOSS-TTS-Nano/dc75ef90620157bc73cd2950614c79b4eba3ee01/ort_cpu_runtime.py)
directly uses only NumPy and ONNX Runtime. It exposes frame callbacks and
the streaming codec's distinct decode-step graph. Thus the direct lab can
use the exact official source with the already cached ORT runtime and the
small wheel; no Torch installation or remote code resolution. Package
continuity verified against existing installed RECORDs:

| Package | Existing version | Hash-bound file count | SHA-256 of ordered path/digest manifest |
| --- | --- | ---: | --- |
| ONNX Runtime | 1.32.0 | 326 | `208c87e97344c6ee8c0793547c6d6f966ef881fbc000caaaca1fdc813a3aad84` |
| NumPy | 2.4.6 | 1,064 | `3708f71ba30d0c8b68ea254991903045fe71f6ff6514b036a5d7d4518378a478` |

Before running, verify every model/source byte and the exact extracted
SentencePiece package files, and require the same existing runtime pins.
This verifies installed continuity, not an independent publisher signature
for the existing packages. The only synthesis preset is the official
generic English male **Nathan** from the hash-bound manifest. No real
person reference waveform, upload, celebrity or character voice, arbitrary
style/voice input, or impersonation is used. The model's internal request
builder's historical `voice_clone` name refers to conditioning with the
already published stock code sequence, not a new clone in this trial.

## Acquisition state and controlled recovery

The initial full-response download did not finish; three large CDN
responses yielded no completed bytes after 311–405 s. Only the exact
owned acquisition wrapper and worker were terminated; both verified absent.
Eleven verified small artifacts remained (3,868,239 bytes); no large model
data or native inference occurred. Exact private record:
`.vance/moss-nano-onnx-probe-20261130/acquisition-attempt1.json`.
The historical full downloader is not the recommended retry path.

A bounded 1 MiB HTTP 206 Range diagnostic returned all 1,048,576 bytes in
12.97 s. A separately bounded 16 MiB Range returned only 2,417,944 bytes
before 30.026 s, about 80.5 kB/s. The download is slow but can make exact
bounded progress. A background single-owner resumable acquisition was
therefore started, not a full-response replay. Each request is one 1 MiB
range with exact 206 `Content-Range`, byte count and approved public HTTPS
origin; only complete validated chunks are appended, with local chunk
digests and a final publisher SHA-256 before promotion. At most three
attempts per chunk, 35 s curl deadline, four-hour run budget, exclusive
acquisition lock and owned process lifetime. A crash tail beyond the last
checkpoint is discarded, not trusted. Progress and hashed checkpoint are
separate from final artifact verification. The first 10 MiB completed in
about 129 s with zero failures; expected duration is several hours,
not a guaranteed throughput. No native model has been run.

```powershell
$env:PYTHONPATH='prototype;ops'
# Check the existing task before attempting to start a second process:
Get-Content .vance/moss-nano-onnx-probe-20261130/progress.json
# Resume only after the prior task exits, with the existing exact checkpoint:
.\.venv\Scripts\python.exe -u ops/fetch_moss_nano_resume.py --output .vance/moss-nano-onnx-probe-20261130 --budget-seconds 14400
```

The private `stop-acquisition` file requests cooperative stop between bounded
requests; no automatic external work or spending. Six source-only fixture
tests passed: exact response range and destination, complete publication,
final hash failure, interruption/resume without replay, uncommitted crash
tail handling and tampered partial rejection, explicit stop. These are not
native speech evidence. The current task's progress can be monitored while
other independent build work continues.

**Terminal update:** the bounded acquisition ended `range-blocked` after
2,174.95 s with 103,809,024 bytes (99 exact 1 MiB chunks) checkpointed in
the TTS global weights file. All 99 saved chunk hashes were rechecked
against the actual partial file after the owned process closed. Three
consecutive `curl-28` timeouts at the next offset exhausted the planned
retry bound. The owned acquisition wrapper/child are absent. No retry or
native run was started. Independent initial full-response partial files
also remain (11,534,336 and 12,582,912 bytes); unlike the 99 checked chunks,
these are **not** range-checkpointed or final-hash verified and must not
be promoted. Preserve all exact partial evidence. The authoritative
`progress.json` SHA-256 is
`4984b6eb3836c1e48f5cd82729940d469326a2f775c29871d03f41e9fb47773a`;
`range-checkpoint.json` SHA-256 is
`e664d6b00d8ee402b3487c2e18ab167296c4b43902dca71a52127bcd6aeAd7d7`
(hex case immaterial). This is a real distribution-path limitation, not
a measured model quality or performance failure.

## Predeclared actual direct probe after acquisition

Only after `acquisition.json` is complete and the acquisition lock is free,
coordinate the exclusive native slot and run:

```powershell
$env:PYTHONPATH='prototype;ops'
.\.vance\activity-env\Scripts\python.exe -u ops/probe_moss_nano_direct.py --output .vance/moss-nano-onnx-probe-20261130
```

The probe runs a separately owned bounded child, forces CPU and four threads,
uses direct official token-frame callbacks and the existing codec budget
function, and measures first actual generated PCM and first significant PCM
while the remaining frames are still being produced. Two short literals
(including actual clock wording), one long telescope literal matched to
the prior Pocket producer study, and one callback-bound Stop after the
first significant native audio, followed by a fresh complete trial. Native
48 kHz stereo is measured as produced; no fake full-buffer stream or
production 24 kHz mono adapter is claimed. Optional local Vosk screen uses
bounded synthetic mono/resampled PCM in RAM only; all PCM is discarded.
The ordinary clock wording is passed exactly without arbitrary number
normalization, so the actual transcript must be checked carefully.

Record cold load, warm-up, first PCM, full render wall time, actual sample
rate and duration, sustained audio/wall ratio, interchunk gaps, true EOS
before the 20-second bound, cancellation and fresh recovery, source pins
and owned child exit. A useful future integration candidate should achieve
meaningful first audio without waiting for completion, exceed realtime
robustly, preserve spoken facts and demonstrate cancel/recovery—not just
produce non-silent samples. The first clear screen should target ≤500 ms
first PCM, sustained ratio ≥1.5 and no unexplained >300 ms arrival gap on
the matched simple/long native samples. Any semantic or cancellation
failure blocks promotion. A single direct run, when available, still cannot
establish listening quality, human comfort, shared full-turn timing or
loaded-host speed superiority. Keep Pocket independent and default.
