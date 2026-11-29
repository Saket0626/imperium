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
