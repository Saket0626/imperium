# Local vocal-cue options: evidence review and one recording-quality experiment

Reviewed 2026-11-28. This is a local research track, not a new Hume product
integration or owner-facing emotion detector. Hume account/media/retention/$0
gates remain separate; no local alternative can establish feelings, identity,
consent, clinical state, urgency, or external work authority.

## Existing work we should not repeat

The [expression sidecar](expression-adapter.md), [Hume record](hume-integration.md)
and [voice activity](local-speech-activity.md) already distinguish current scoped
cues from authorization and reject stale, interrupted, mixed or noisy evidence.
Local Vosk recognition, Pocket public stock synthesis, and pinned MIT Silero
VAD run independently of Hume. The cached 2,327,524-byte Silero graph at
066409f3d9db45a30d21dfcbf9147826ffdd7052 uses local NumPy and ONNX Runtime.
The [acoustic cadence experiment](asr-endpoint-quality.md#acoustic-cadence-experiment-not-promoted)
already found 6/6 expected repeated-pause suggestions but false adaptations
in all three synchronized unflagged two-source cases (21/24 true negatives).
Do not promote it; mono VAD/energy cannot establish speaker count.
The [learned timing experiment](native-voice-lab.md#optional-learned-timing)
already tried Pipecat Smart Turn v3.2, a BSD-2-Clause 8.68 MB ONNX graph,
cached and verified locally. It called one incomplete prefix complete with
0.96–0.99 probability and combined Vosk checks took 2.2–4.8 seconds. Its
cached model and published source are not evidence of better live timing.
[Model card](https://huggingface.co/pipecat-ai/smart-turn-v3)
· [Local implementation](https://github.com/pipecat-ai/pipecat/blob/main/src/pipecat/audio/turn/smart_turn/local_smart_turn_v3.py).
Preserve the previous negative experiments and normal production endpointing.

## Candidate comparison

| Candidate | License, resources, limitation |
| --- | --- |
| GTCRN streaming speech enhancement | Author [repository](https://github.com/Xiaobin-Rong/gtcrn), [MIT license](https://github.com/Xiaobin-Rong/gtcrn/blob/main/LICENSE), publicly supplied [gtcrn_simple.onnx](https://github.com/Xiaobin-Rong/gtcrn/blob/main/stream/onnx_models/gtcrn_simple.onnx), 523 KB. Author reports 48.2k parameters and 33 MMAC/s, CPU RTF 0.07 on their i5-12400, not this laptop. Local 16 kHz mono, 512 FFT/window and 256-sample hop documented in [Sherpa example](https://k2-fsa.github.io/sherpa/onnx/java-api/maven-speech-enhancement.html). Existing cached Sherpa-ONNX 1.12.40 statically exports OnlineSpeechDenoiser and related config, with exactly this model in its [version-matched example](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/python-api-examples/online-speech-enhancement-gtcrn.py). Sherpa code Apache-2.0. Neither new model file nor actual denoising tested yet. Useful candidate for a quality veto, not an emotion or overlap detector. |
| DTLN | [Author implementation](https://github.com/breizhn/DTLN) MIT code and published pretrained models, fixed 16 kHz, 32 ms window/8 ms shift, two ONNX stages with external state; additional graph/FFT integration. Possible next candidate, but no current asset and GTCRN smaller/already-supported host runtime. |
| RNNoise | [Xiph repository](https://github.com/xiph/rnnoise) BSD-3-Clause, compact real-time noise suppression. Full-band 48 kHz path means unnecessary resampling from the existing 16 kHz microphone/8 kHz carrier boundary (cannot restore lost audio). No current pinned model/library. Not preferred for this experiment. |
| Silero v6.3 | [Current release](https://github.com/snakers4/silero-vad/releases) claims improved short pauses and non-speech false positives relative to 6.2. A measured existing-fixture A/B could be useful later; VAD still does not distinguish synchronized mixed speakers. Not a solution to the failed cadence experiment. No new download. |
| YAMNet | [Author implementation](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet), [official model description](https://blog.tensorflow.org/2021/03/transfer-learning-for-audio-data-with-yamnet.html) 16 kHz and 0.96s windows, 0.48s hop. Broad 521-label environmental classification plus embeddings and heavier/noncached framework; labels can reveal unrelated private activities, and conversation/noise classes cannot prove count of voices. No need to collect broad labels or embeddings; not selected. |
| TEN VAD/openSMILE | [TEN license](https://github.com/TEN-framework/ten-vad/blob/main/LICENSE) adds anti-competitive and direct-user restrictions to Apache terms; [openSMILE license description](https://github.com/audeering/opensmile/blob/master/doc/sphinx/about.rst) prohibits commercial product use without a separate license. Not genuinely permissive $0 product dependencies. Reject despite relevant signals/features. |

Speech enhancement results are not speaker separation, affect recognition,
or quality ratings. The proposed signal is a recording-reliability **veto
only**, not a diagnosis or positive evidence of who spoke or how they feel.
Do not use speaker embeddings, voiceprints, expression-labelled classifiers,
identity, or clinical models. A local acoustic model cannot replace Hume's
structured evaluation/human blinded comfort rating.

## Proposed single fixture study: GTCRN shadow quality veto

1. Before loading, pin one exact public author-compatible GTCRN Simple model
   using official release metadata, size/SHA-256, source license and runtime
   versions; use only the already installed Sherpa CPU runtime, one thread,
   16 kHz mono PCM. Validate source-clock alignment and bounded streaming
   output including startup delay, tail/flush and 8 kHz μ-law converted at the
   existing boundary. If graph/shape/metadata/hash mismatches, reject instead
   of falling back to a network service. No network during inference.
2. Use the existing approved synthetic Pocket-generated clips from
   .vance/pocket-tts-v4.0.1/loopback and previous deterministic pause/noise/mix
   fixture design, not real mic/owner/carrier audio. Preserve the original
   30-trial results as baseline. Independently held-out public stock synthetic
   utterance pairings, shifts, quiet/normal voice, clipped input, stationary
   noise, intermittent keyboard-like synthetic impulses, echo/mixed sources
   including synchronized speech and phone-format conversion are predeclared.
   Separate development vs held-out source/seed, freeze one cutoff after
   development and never tune on held-out outcomes.
3. Compare raw + existing Silero/rhythm cue versus same raw cue AND a GTCRN
   quality veto. Align denoised and raw samples; measure residual-energy ratio
   and raw/clean VAD disagreement as uncertain recording-quality observations.
   Invalid alignment, short or uncertain window, excessive alteration, mixed
   source known by fixture, stale generation, disconnect or missing analysis
   imply neutral delivery. These features can only suppress an existing
   cadence suggestion, never add speed/silence, accelerate endpoint or trigger
   interruption. Do not alter production ASR/playback, synthesize emotion
   labels, or expose scores to model/work executor. In real unverified
   mono capture, independent source reliability is still not established.
4. Measure each held-out expected adaptation/neutral outcome, exact false
   positives on unflagged synchronized and other overlap, clean quiet and
   repeated-pause retention, stale/window/cancellation behavior, processing
   median/p95/max and N per condition, first cue age, producer offer p95,
   queue/drop/cleanup. A candidate fails if any held-out unflagged mixed-source
   case adapts, if neutral clean/noisy cases produce changes, if any explicit
   preference/fence is violated, or if existing expected clean repeated-pause
   suggestions are lost. Also fail if one CPU cannot sustain the 16 ms sample
   hop (target compute p95 <8 ms, actual full source-clock deadline <16 ms)
   or measurement is not independent of queue/race. Passing synthetic trials
   is not proof of reliable single speaker, listening comfort or deployment.
5. Keep the only candidate output a transient neutral or allowed prior
   suggestion in the same turn, source, generation and bounded freshness
   envelope. Retire on gap/opt-out/overload, never block conversation, never
   re-enable stale cues. Raw and denoised PCM plus feature windows stay in
   private RAM and are cleared on close; fixture reports include only synthetic
   case names, exact hashes, counts and aggregate timing/outcome, no scores,
   feature arrays, audio, personal memory or provider content. No real upload,
   account, credentials, provider request, consent or spend.

This proposal is independently local and leaves Hume expression and Audio
Decisions readiness gates unchanged. Asset metadata acquisition and CPU
fixture inference still need coordinated execution; no model downloaded,
installed or launched in the research step.
## Bounded public artifact acquisition

After the research proposal and explicit coordination, one official Sherpa
asset and author license were obtained into ignored
.vance/gtcrn-quality-shadow-20261128. Public GitHub metadata pre/post:
release 204637858, asset 236067657, name gtcrn_simple.onnx, 535638 bytes,
updated 2025-03-10T03:29:50Z. The [official release asset](https://github.com/k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/gtcrn_simple.onnx)
has no publisher SHA-256 field. Exact size was bounded and local SHA-256 is
e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534.
The author repo's current exact revision
[502ebfab64da7c4a9af78dcb9c6ceef1ebb01c73](https://github.com/Xiaobin-Rong/gtcrn/tree/502ebfab64da7c4a9af78dcb9c6ceef1ebb01c73)
contains MIT LICENSE Git blob 39f9700cbb8e4e8a26de5f7cb6fafd12ac62d246
(1069 bytes, verified after download) and upstream model Git blob
015454eef64bd4328e6ff4946c231d4a4a632e93 (535190 bytes). The release asset
is 448 bytes larger; it is a documented Sherpa-compatible export, not
asserted byte-identical to the author graph. The cached Sherpa 1.12.40
package is Apache-2.0. Manifest, exact model and license are local; no
new dependency installed, no remote scripts executed, no user audio,
provider credential or paid resource used. Native graph validation and
inference await a coordinated quiet slot.

The private fixture harness is .vance/gtcrn-quality-shadow-20261128/probe.py.
Ruff and compilation pass. It requires the exact local pin, checks graph
input/output names, shapes/dtypes and sample-clock metadata via cached CPU
ONNX Runtime, then uses the existing Sherpa runtime only in that private
study. The prior 30-case baseline is replayed before threshold choice.
A distinct 26-trial holdout uses other previously generated synthetic
Pocket and Kokoro voice clips, phone conversion, mixed synchronized
speech, impulses and clipping as well as ordinary/quiet speech. Quality
must be based only on denoised samples already emitted at the same source
clock; initial/tail delay and padded data are not used as future evidence.
No production source or settings change.
## Actual local result: rejected, not promoted

The local isolated process completed and exited 0; the **quality acceptance
gate failed**. Existing ONNX Runtime 1.32.0 loaded the exact graph on CPU and
confirmed documented float32 input/output/cache names/shapes and 16 kHz,
256 hop, 512 FFT/window metadata. The cached Sherpa 1.12.40 online denoiser
processed its exact 256-sample hops; four independent synthetic clean
alignment calibrations were all 0 samples. The raw rhythm replay reproduced
all 30/30 previous baseline adaptation decisions, including all three
synchronized unflagged mixed-source false positives. This establishes a
matched synthetic comparison, not physical microphone or human listening.

Development alone selected the predeclared grid's most conservative offered
pair (residual-energy ratio <=0.08 and activity disagreement <=0.05), frozen
before held-out replay. Do not tune those bounds on failures.

| Measure | Development 30 | Held out 26 |
| --- | ---: | ---: |
| Prior expected adaptation retained | 6/6 | 6/6 |
| Candidate expected adaptation retained | 3/6 | 6/6 |
| Prior unflagged false adaptations | 3/24 | 4/20 |
| Candidate unflagged false adaptations | 2/24 | 4/20 |
| Largest per-case denoiser hop p95 | 2.9832 ms | 2.7009 ms |
| Largest observed denoiser hop | 15.2952 ms | 12.7219 ms |

The candidate suppressed one development synchronized overlap case but
missed the other two and lost all three quiet repeated-pause suggestions.
Both held-out synchronized mixtures and both phone-format mixed cases
still falsely adapted. Ordinary/noise test classifications did not recover
this fundamental single-source ambiguity. Denoiser compute met the isolated
hop timing bound, but that is not worker-offer, real-time end-to-end, phone
or acoustic acceptance. The offline research replay does not establish
production queue/cancellation performance, and there is no reason to attach
or build that worker after the quality gate failed.

No new production adapter, audio enhancement, cadence or endpoint adjustment
is enabled. Preserve ordinary neutral operation on ambiguous mono audio;
external Hume and human listening gates remain separate. No score, raw or
enhanced audio, environment/speaker label, user memory or provider data is
stored in the report. The candidate and previous negative are preserved as
independent private research artifacts. No actual user audio, credential,
service call, install, purchase, or spend.

Reproduce only with already acquired pinned local artifacts and synthetic
fixtures during a coordinated idle CPU slot:

    $env:PYTHONPATH='prototype;ops;.vance/kokoro-voice-env/Lib/site-packages'
    .\.vance\activity-env\Scripts\python.exe -u .vance/gtcrn-quality-shadow-20261128/probe.py --output .vance/gtcrn-quality-shadow-20261128/FRESH-report.json

Recorded report .vance/gtcrn-quality-shadow-20261128/report.json SHA-256
9f3ef829a65408264acc7b5c1697910f2b194fb9e5bde727610c22ce110a6299.
Private probe SHA-256 a970b466091d7ef07f6405303dcabd84210e368fa4ca724761ac3eef8194bc24;
previous measure source SHA-256 3c4da24864f524d9d1ebfba1935a2f20998372f20fcb9ee966dbdaeffc2fde5d;
previous preserved report SHA-256 90d6cf3d49ab5bd92ab477d19245d795641a6b755041bf30778e3eb7477cc7ae.
Ruff/compilation passed; actual report records source and model pins,
case names and aggregate hop/timing results, not per-window cues or PCM.
