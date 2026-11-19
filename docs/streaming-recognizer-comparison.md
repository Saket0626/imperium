# Offline streaming recognition comparison

This Batch B comparison tests faster recognition before changing VANCE's
interruption behavior. The new `ops/probe_streaming_recognizers.py` replays
explicitly synthetic media through the shipping interruption gate. It produces
timing and transcript evidence without opening a mic or playback device, running
the assistant model, or issuing work. The primary comparison used the same
100 ms PCM frames and tested model candidates in alternating order.

## Full recognizers

The comparison uses the existing Vosk English model and two upstream English
Zipformer transducers through sherpa-onnx 2.0.1 on CPU. The candidates are
quantized 20M and the June 2023 model with chunk size 16 and left context 64.
The pinned model revisions and sizes came from the repositories linked by the
project. All ONNX bytes matched the upstream LFS hashes. PyPI wheel SHA-256
hashes matched before installation into an ignored lab directory. The replay
uses existing NumPy and Vosk installations. [Upstream model documentation](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/zipformer-transducer-models.html) · [20M model revision](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-en-20M-2023-02-17/tree/d42f2d9f7ca24806fb667456a18a9f1b60f70d16) · [Chunk-16 model revision](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-en-2023-06-26/tree/672fbf1b30579d6585301139bb363f42a0ad4a24)

Every recognizer processed 17 clips three times. These include seven original
watch cases, two deliberately relabeled clips, one one-sample tail, four
8 kHz μ-law analogs decoded by the shipping audio adapter, and three synthetic
Calendar turns. The one-sample tail and relabeled clips are diagnostic. Decision
counts below use the same 14 primary cases repeated three times. Final Zipformer
text gets a bounded 500 ms right-context flush for transcript grading. That flush
can never score a watch decision. Successful decision times count source media
admitted before the first accepted partial, including leading silence.

| Recognizer | Correct gate decisions | False cutoffs | Missed stops | Correct stop source position median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Vosk | 42/42 | 0 | 0 | 900 / 900 ms, n=27 |
| Zipformer 20M | 27/42 | 9 | 6 | 2,100 / 3,000 ms, n=21 |
| Zipformer chunk 16 | 36/42 | 6 | 0 | 1,200 / 2,100 ms, n=27 |

The two candidates used less CPU time per feed in the first rehearsal. Median
per-clip p95 compute was 84.8 ms for Vosk, 8.6 ms for 20M, and 17.3 ms for
chunk 16. The quicker compute still delivered useful partials later. On the
original Friday correction Vosk confirmed at 900 ms, 20M at 3,000 ms, and chunk
16 at 2,100 ms. Chunk 16 transcribed a vocalized backchannel as `M M`, which the
shared gate interpreted as a request. The same failure
occurred on phone-format audio. The 20M model truncated leading words and
interrupted on assistant echo in both formats. It also missed phone-quiet and
Calendar status. These results apply to the tested artifacts and configuration.

The strict Calendar comparison folds case and punctuation and preserves token
spacing. Vosk's lookup contracted `A M` into `am`. Chunk 16 inserted `the` in
the Friday repair. Both retained the date and time references. The 20M lookup
lost the beginning of the request and transcribed `eight A M` as `MAY A M`.
Final text was graded without dispatching Calendar work. The relabeled examples
remain diagnostic because identical waveforms carry no evidence about who spoke.

## Dedicated keyword detector

The upstream GigaSpeech Zipformer 3.3M detector tests a separate hypothesis.
It heard only explicit keywords in shadow mode. Its source was the project's
official release asset. GitHub reported a byte size and no published digest.
The lab checked the size before opening flat regular model files and recorded
the downloaded archive and file digests. SentencePiece 0.2.3 tokenized the
five command words locally and the vocabulary was checked against the model.
[Upstream keyword detector API](https://k2-fsa.github.io/sherpa-onnx/c-api/html/keyword_spotting.html) · [Official release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models)

Each configuration saw 28 synthetic clips, including 14 new clips made with two
installed voices. The tests looked for `wait`, `stop`, `pause`, `actually`, and
`no`. With 100 ms frames and default trailing blanks, the detector spotted
`wait` at 800 ms on the earlier correction, ahead of Vosk's 900 ms. Both voices
triggered `wait` on a sentence using `weight`, and it recognized the actual word
`stop` inside assistant echo in both original and phone formats. Three intended
commands were missed. Moving to 25 ms frames preserved all seven failures.
Raising the threshold to 0.5 and requiring two trailing blanks eliminated the
homophone triggers in this sample. It preserved both echo triggers, missed five
commands, and moved correction detection to 1,125 ms. All three settings matched
21 of 28 cases. This detector has no playback control.

## Reproduction and next step

Use the pinned assets and synthetic manifests in the local `.vance` directory.
The main replay command uses the existing Python environment. The `runpy`
wrapper appends the previously prepared NumPy path after the main environment
so the Vosk baseline comes from the normal installation. Pick a fresh output.

```powershell
$env:PYTHONPATH = '.vance/zipformer-lab/deps;prototype;ops'
@'
import runpy, sys
from pathlib import Path
sys.path.append(str(Path('.vance/activity-env/Lib/site-packages').resolve()))
sys.argv = [
    'ops/probe_streaming_recognizers.py',
    '--vosk-model', '.vance/assets/vosk-model-small-en-us-0.15',
    '--zipformer-model', '.vance/zipformer-lab/20m',
    '--zipformer-model', '.vance/zipformer-lab/chunk16',
    '--synthetic-waveforms', '.vance/interruption-baseline-waveforms.json',
    '--synthetic-calendar-fixtures', '.vance/managed-phone-correction-inputs',
    '--output', '.vance/zipformer-lab/FRESH.json',
]
runpy.run_path(sys.argv[0], run_name='__main__')
'@ | .venv\Scripts\python.exe -
```

The private reports preserve timings, exact failures, model provenance and
synthetic fixture hashes. The keyword driver uses its existing sealed keyword
file and a fresh shadow report location. All 67 focused Python regressions
passed. Ruff and compilation passed for the repeatable runner. Owner service
stayed disabled. Spending and provider writes were zero.

Keep Vosk on the live control path. The next comparison should evaluate a
recognizer with a shorter acoustic window or output-aware, reversible attenuation
in the lab. A candidate must handle echo containing an actual command, a brief
backchannel, a homophone and a quiet genuine correction before it can affect
playback. The 300 ms spoken target and actual device listening remain open.
Bandwidth outbound authorization continues to gate live handset acceptance.

## Shorter Vosk control windows

The existing Vosk model was tested with its normal streaming partials,
a streaming grammar restricted to four common interruption words plus
an unknown token, and fresh decoders finalized on short audio prefixes
with and without that grammar. Every method saw identical audio bytes.
Finalization advances decoding with input marked complete, so a short
prefix result is a separate hypothesis. The real transcript still
needs the streaming recognizer. [Vosk recognizer source](https://github.com/alphacep/vosk-api/blob/master/src/recognizer.cc).

The 35 synthetic inputs include quiet speech, backchannels, echo that
contains a real control, ordinary speech with the homophone “weight,”
two installed synthetic voices, and phone-format variants through the
existing μ-law boundary. Fourteen contain an intended early control.
The other 21 are graded for false control words. An ordinary utterance
can still qualify as a conversational interruption through the normal
gate. The grade here is for adding an early lexical control path.
All 140 case/method decisions and source positions repeated on the
same hashed inputs in a second run.

| Method | Correct controls | False controls | Source median / p95 among correct calls |
| --- | ---: | ---: | ---: |
| Current streaming | 12/14 | 0/21 | 900 / 1,200 ms |
| Restricted streaming grammar | 14/14 | 12/21 | 400 / 650 ms |
| Finalized prefix, full vocabulary | 12/14 | 0/21 | 600 / 750 ms |
| Finalized prefix, restricted grammar | 14/14 | 7/21 | 400 / 600 ms |

Only the restricted finalized prefix produced correct hypotheses by
300 ms, in two cases. It also misheard assistant echo as “wait” at
250 ms in both PCM and phone-format inputs. The ordinary and the
full-vocabulary prefix methods missed both versions of one synthetic
“pause,” which the current stream heard as “pass” on PCM. The full
prefix gained media position but spent a median 410 ms on the winning
decode alone in the first run and 449 ms in the repeat. This excludes
earlier prefix attempts. Other local checks overlapped the repeat.
These source positions and decode measurements leave audible
interruption latency unmeasured.

None of the tested candidates gets playback control. Next compare
short-context candidates against actual overlapping output and speech,
with silence and confusable words preserved. Device audio measurement
still needs an allowed isolated capture path. The separate
[text-only echo correction](recognition-interruption.md#text-only-replies-and-echo)
uses browser presentation evidence with the existing recognizer.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_early_voice_controls.py --asr-model .vance/assets/vosk-model-small-en-us-0.15 --synthetic-interruptions .vance/interruption-baseline-waveforms.json --synthetic-keywords .vance/zipformer-lab/keyword-fixtures --output .vance/NEW-early-controls.json
```

The runner only opens supplied local synthetic fixtures and an existing
model. It records hashes, restricted command grades, source position and
decode time. The output requires a fresh path. No microphone, browser,
connected service, spend or user paths are involved in the comparison.
