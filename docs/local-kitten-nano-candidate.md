# KittenTTS Nano int8: bounded local feasibility

**Assessment:** potentially small CPU-only whole-phrase renderer, not an
admitted VANCE backend. Acquisition failed before model verification or
synthesis. No production files, runtime defaults, owner data, credentials,
paid service or microphone were changed/used.

## Public artifacts and license

The official [KittenTTS repository](https://github.com/KittenML/KittenTTS)
describes its earlier 15M-parameter Nano ONNX model as CPU-capable and lists
eight stock voices and 24 kHz output. The distinct newer KittenTTS 2 models
have different model license terms and were not selected. The earlier
[Nano 0.8 int8 model card](https://huggingface.co/KittenML/kitten-tts-nano-0.8-int8)
specifies Apache-2.0 independently from the Apache-2.0 code. The official
[0.8.1 release](https://github.com/KittenML/KittenTTS/releases/tag/0.8.1)
has a publisher-provided wheel digest (verified locally). The public model
API reports immutable revision `84781d74e29ee25217551556398b42f80593a813`.

| Exact artifact | Bytes | Published digest |
| --- | ---: | --- |
| `kittentts-0.8.1-py3-none-any.whl` | 22,210 | SHA256 `482a436c4f1f3192153710376e459ff3689517ebcda7c2b051e2fd4187b41851` |
| `kitten_tts_nano_v0_8.onnx` | 24,369,971 | SHA256 `f7b0afcbee92870b32b8e0276d855b954dc25470c9f051b376ac7eee537c76fc` |
| `voices.npz` | 3,278,902 | SHA256 `8aa7cee235abb0739cb51e6559685f65a4dacd95568833d05699b1633f519b3f` |
| `config.json` | 688 | Git blob `8c355969ab588312955926793828b5f5ca273fe1` |

Model + voices + configuration + code: **27,671,771 bytes**, excluding
dependencies. Windows x64 Python 3.11.9 and existing isolated Smart Turn
ONNX Runtime 1.32.0/NumPy 2.4.6 are available on the host. The release
wheel's own dependency metadata also requires spaCy, Misaki (English extra),
espeakng-loader, num2words, soundfile and Hugging Face Hub. Existing ORT and
NumPy do not make that complete dependency closure available. The full
binary-only resolver and a narrower phonemizer-only resolver were stopped
without installing anything; a package-inclusive size below the 100 MiB
study limit was **not** established. A narrowly adapted direct-model test
could avoid the unused high-level imports, but would still require compatible,
verified phonemizer and eSpeak DLL/data artifacts. The official Windows
[espeakng-loader 0.2.4](https://pypi.org/project/espeakng-loader/0.2.4/)
wheel alone is approximately 9.4 MB; [phonemizer-fork
3.3.2](https://pypi.org/project/phonemizer-fork/3.3.2/) is GPL-3.0-or-later.
Distribution obligations therefore need separate review if a product candidate
ever succeeds; model and code's Apache licenses alone do not settle them.

## Actual result and implications

One unauthenticated public wheel download completed, matched its exact
digest, and was inspected as a ZIP archive without importing its code. The
official local class calls `InferenceSession.run` for a complete chunk, trims
the resulting array and concatenates generated chunks. It does not stream
PCM from an unfinished phrase. Its high-level sentence splitter removes
terminal `.`, `!`, and `?` delimiters before adding punctuation; that is a
prosody/semantic-preservation question, not a known quality improvement.
Any future evaluation should use the direct single-phrase path with the
same exact literal (no text normalization introduced into VANCE), and time
full phrase availability rather than claim true first-streamed-frame latency.

One bounded request for the immutable ONNX artifact ended `curl` exit 28:
90.081 seconds, **3,690,756 / 24,369,971 bytes** (15.14%). The incomplete
file is preserved under `.vance/kitten-nano-int8-20261130/` with SHA256
`212692e3e696f5bbdda94e11c038acde96c16d972049a3e740d6dda6703faa81`;
it is not a verified model or a certified checkpoint. No voices or config
were downloaded, no package installed, no native model launched, no audio
generated, no Stop/recovery or intelligibility claim. There was no automatic
retry, no restarted MOSS download and no concurrent native speech workload.

Exact bounded acquisition command (historical attempt, not a suggestion to
retry automatically):

```powershell
curl.exe --fail --silent --show-error --location --max-time 90 --output .vance/kitten-nano-int8-20261130/kitten_tts_nano_v0_8.onnx.part https://huggingface.co/KittenML/kitten-tts-nano-0.8-int8/resolve/84781d74e29ee25217551556398b42f80593a813/kitten_tts_nano_v0_8.onnx
```

**Decision:** keep current Pocket and its verified stock/smooth playback
settings. Kitten remains acquisition-blocked, not a measured improvement or
an integration. Future reconsideration needs reliable transport, exact
asset+dependency lock within the 100 MiB ceiling, then a process-isolated
whole-phrase availability, exact sample/duration/ASR and cancellation/recovery
evaluation on public synthetic speech only. Do not infer human comfort or
naturalness from timing or ASR alone.

## Read-only follow-up before the later 0.2 trial: compatible packaged frontend found

No additional model/voice/body download or install was performed. The
existing isolated `.vance/kokoro-voice-env` has official `sherpa_onnx` and
`sherpa-onnx-core` **1.12.40**, NumPy 2.4.6, a Windows CP311 x64 native
module, ONNX Runtime DLL and its bundled Kitten configuration API. The
admitted Kokoro assets include `espeak-ng-data`. That is not a separately
usable phonemizer DLL. The base, activity and Smart Turn environments have
no phonemizer, Misaki, spaCy, espeakng-loader or soundfile package; no
separate eSpeak executable/default installation was found. The exact
upstream 0.8.1 Python frontend dependency problem remains.

The official [sherpa-onnx release history](https://github.com/k2-fsa/sherpa-onnx/blob/master/CHANGELOG.md)
adds Kitten 0.2 in 1.12.10, but ONNX2/Kitten 0.8 only in
[1.13.2](https://github.com/k2-fsa/sherpa-onnx/releases/tag/v1.13.2).
Consequently the existing `OfflineTtsKittenModelConfig` cannot establish
compatibility with the original 0.8 ONNX merely because it exists. There
is a smaller supported alternative: the official analyzer's
[Kitten Nano 0.2 fp16 export](https://k2-fsa.github.io/sherpa/onnx/tts/all/English/kitten-nano-en-v0_2.html)
with a native phoneme frontend, tokens, voice bank and eSpeak data.
The [upstream model](https://huggingface.co/KittenML/kitten-tts-nano-0.2)
is independently Apache-2.0 and provides eight stock English voices;
sherpa documents 24 kHz synthesis. This is an **older, distinct export**,
not the original Nano 0.8 int8 model or identical phonemizer behavior.
An actual isolated stock-voice test is still required. No Python spaCy or
Misaki install is needed for this documented native API; use the existing
pinned runtime and standard-library PCM WAV output rather than importing
the example's incidental soundfile dependency. Distribution/third-party
license notices remain a separate product gate.

Public release/PyPI metadata establishes these exact new compressed
artifact bytes and SHA256s (not extracted disk size or runtime memory):

| Official immutable-digest artifact | Bytes | SHA256 |
| --- | ---: | --- |
| `kitten-nano-en-v0_2-fp16.tar.bz2` | 26,586,708 | `0345a8a2f4a710cb8f7912c9a731ded8b3e1e69b33a871efa95c2e64651518fe` |
| `kitten-nano-en-v0_8-int8.tar.bz2` | 31,220,690 | `6fa5be852612ce761094ba74ee6123b4fc4acfefa79bf64dc63acae4a83af2fd` |
| `sherpa_onnx-1.13.2-cp311-cp311-win_amd64.whl` | 2,183,415 | `38e3fb0ded228d46eecd3d34c78bf7ee200c0c2220a58ea621449cdcf606a819` |
| `sherpa_onnx_core-1.13.2-py3-none-win_amd64.whl` | 15,665,357 | `34a97701ce754a83cb9c3dee1fe760064e3b65b3c973c9eb51f6fda06f995659` |

The 0.2 export needs only the one 26,586,708-byte archive using the
existing installed runtime. The documented
[0.8 int8 export](https://k2-fsa.github.io/sherpa/onnx/tts/all/English/kitten-nano-en-v0_8-int8.html)
plus the exact Windows CP311
[1.13.2 wrapper](https://pypi.org/project/sherpa-onnx/1.13.2/) and
[1.13.2 core](https://pypi.org/project/sherpa-onnx-core/1.13.2/) would total
**49,069,462 new artifact bytes**, below the 100 MiB ceiling. PyPI metadata
declares the exact wrapper-to-core dependency and no additional core
dependencies. This alternative would need an explicitly isolated pinned
environment, not a replacement of the currently working Kokoro runtime.
The repacked 0.8 is not byte-identical to the original publisher ONNX and
would be a separately attributed experiment.

Read-only HEAD checks (no response-body acquisition) of official public
release model URLs returned 302 then 200, exact published lengths, and
`Accept-Ranges: bytes` for both Sherpa archives. Final ETags:
`"0x8DEAFFB222D5F73"` (0.2), `"0x8DEAFFE96442545"` (0.8). The immutable
original Hugging Face ONNX URL also advertised byte ranges and exact
24,369,971 length; that did not prevent the earlier body timeout. No 206,
Content-Range or sustained chunk transfer was observed in this follow-up.
HEAD alone therefore does not prove transport progress.

**Recovery proposal (subsequently executed below):** the 0.2 single public release archive
is the lowest-new-dependency alternative. Use only the exact official
URL/digest, one task-owned bounded chunk acquisition, validate exact 206
Content-Range and size before each checkpoint, final whole-file SHA before
safe bounded extraction, preserve any valid checkpoint if transport fails.
This is a different delivery endpoint and frontend closure—not another
blind retry of the original failed HF response or stalled MOSS. A later
authorized native test would use only an explicit stock speaker and report
complete-phrase audio availability, exact PCM, intelligibility screen and
actual cancellation/recovery. The native API is offline synthesis; do not
call its whole-phrase output true PCM streaming or assert human listening
quality. No new acquisition, install, default change, native run or spend
was made in this audit.

## Actual isolated Sherpa 0.2 trial — rejected

The distinct official GitHub 0.2 archive acquisition completed through 26
exact 206 byte ranges, all exact `Content-Range`, length and ETag checks
passed, no failures/retries. 26,586,708 downloaded bytes in 379.16 seconds;
the final archive matched the publisher SHA above. Safe allowlisted
extraction produced 360 regular files totaling 41,817,958 bytes (archive +
expanded 68,404,666 bytes). No executable, link or traversal admitted.
Exact archive/model/voices/tokens/directory contents were independently
rechecked before native load, including the Apache-2.0 LICENSE inside
the archive. No package upgrade/install. Acquisition process exit 0.
Private acquisition evidence `.vance/kitten-sherpa-nano-0_2-20261130/`
(`verified.json` SHA256
`337ef0997adcbab22d42832dbc5fa946c7ccb0bb4bd217f8ba2a1f5ec627431d`,
`range-checkpoint.json` SHA256
`f5674da2e430b347bcb38544da30fc043da9dea1effa76c25cacc6ab989c1260`).
The original incomplete Kitten 0.8 publisher ONNX remains unverified and
untouched; no MOSS or HF transfer resumed.

One owned existing Sherpa 1.12.40 process, documented CPU two threads,
stock speaker 0 (`expr-voice-2-m`) generated valid nonclipped mono 24 kHz
signed PCM. No callback/streaming claim; first available PCM is the
**whole completed phrase**. The short and long texts are exact prior
Pocket study literals; explicit time and decimal cases are independent
synthetic heldouts. One same-case repeat in a fresh recovery worker is
separate from the first warmed worker. No model reasoning, provider,
private owner state or physical listener. Raw PCM is in bounded transient
memory only; no audio file saved. The local Vosk screen ran after both
native workers exited.

| Case | First complete PCM | Generated duration | Audio/generation wall | Local Vosk word errors |
| --- | ---: | ---: | ---: | ---: |
| Short | 3,879.7 ms | 3,000.0 ms | 0.773× | 2 |
| Long | 13,557.1 ms | 9,757.2 ms | 0.720× | 1 |
| Time: `2:30 p.m. Central time` | 6,881.8 ms | 5,650.0 ms | 0.821× | 1 |
| Decimal: `3.14` | 3,802.0 ms | 3,125.0 ms | 0.822× | 0 |
| Fresh recovery short | 549.0 ms | 3,000.0 ms | 5.465× | 2 |

The strict synthetic word screen passed only 1/5. Short and recovery
transcripts said “cupboard telescope mound”; long said “telescope mound.”
Time preserved the stated two thirty PM Central time but added “me”;
decimal was exact. A single local recognizer is a screen, not a judgment
of human hearing or naturalness. No gate was relaxed after the outcomes.
Prior exact Pocket direct short/long first-packet times were respectively
122–715 ms and 204–1,257 ms across both modes; complete producer walls
were 553–5,622 ms and 6,060–20,378 ms. Kitten's completed long phrase is
later than both archived int8 complete times (6,060/11,598 ms); different
voice, engine, sample duration and sequential host conditions prevent
causal superiority claims. The fresh recovery short result shows marked
variance, not sustained realtime output.

Stop during a fresh long request, after the started indication and before
complete consumption, retired the exact owned process in 10.8 ms (force
exit 1), reader closed, no late complete PCM received/published. A separate
fresh process loaded (1.03 s vs initial 8.42 s), returned the recovery short
phrase and cooperatively exited 0 in 77.5 ms. This is process-owned
cancellation/recovery, not a native streaming interrupt or measured
acoustic stop. Exact package binaries and probe source unchanged; no
native process left. **Reject this configuration**: intelligibility gate
and robust latency did not pass. No new voice options/runtime/defaults.

Native evidence `.vance/kitten-sherpa-native-0_2-20261130/report.json`,
SHA256 `3330252702cb209950e898aea4b54cbc2b3f6ac58cd5fecfcca6e8d74b1a2c4a`.
Three range/allowlist tests and Ruff/format passed; reproduction requires
existing pinned runtime, exact official verified bundle and no active
owner/warm model. Historical commands (do not re-acquire a passed/rejected
trial without a distinct approved experiment):

```powershell
$env:PYTHONPATH='prototype;ops'
.\.venv\Scripts\python.exe -m unittest ops.test_fetch_kitten_sherpa_nano
.\.venv\Scripts\python.exe ops/fetch_kitten_sherpa_nano.py --output .vance/<new-asset-folder> --budget-seconds 1200
.\.venv\Scripts\python.exe ops/probe_kitten_sherpa_nano.py --assets .vance/<verified-asset-folder> --output .vance/<new-probe-folder>
```
