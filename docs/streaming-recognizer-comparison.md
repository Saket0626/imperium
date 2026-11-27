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

## Compare the Vosk acoustic chunk size

The new comparison changes the model's acoustic chunk size while keeping
the unrestricted vocabulary, model weights and 100 ms host inputs. It
uses private copies of the local Vosk model with `frames-per-chunk` added
to the copied configurations. Vosk registers the acoustic computation
options before reading the model configuration. [Vosk model loader](https://github.com/alphacep/vosk-api/blob/master/src/model.cc).

The initial PCMU sweep tried 3, 6, 9, 12, 18 and 30 frames against the
pinned default. Three and nine frames briefly turned a backchannel into
“mm how” and caused a clear decision in the existing gate, although both
finished with “mmm.” Thirty frames reached a code-switch interruption
later than the default. The larger comparison used identical PCM and
PCMU speech, including quiet requests, Calendar speech, names,
backchannels and echo. It ran the default, six and twelve frames over
the same cases in both orders, with 34 graded decisions per configuration.

| Acoustic chunk | Original gate matches | Interrupt source position median / p95, n=22 | Strict Calendar transcript matches, n=6 |
| --- | ---: | ---: | ---: |
| Default | 34/34 | 900 / 900 ms | 4/6 |
| Six frames | 34/34 | 600 / 900 ms | 4/6 |
| Twelve frames | 32/34 | 800 / 900 ms | 4/6 |

All three contracted “A M” to “am” in the same lookup. The twelve-frame
misses were two repeats of the transient backchannel in PCM. The new
gate waits on an unfinalized filler followed by one ordinary word.
Resolved speech and explicit stop words retain their existing paths.
Both regressions failed on the previous wheel. The signed socket
regression also reproduced the false clear on the previous wheel and
verified the entire reply arrived in order after the fix. Only the
original caller question entered the journal.

Replaying the saved hypotheses through the final gate withdrew both
twelve-frame false decisions. The default and six-frame decisions kept
their original source positions. A fresh decode with the updated gate
matched all 17 graded cases for both the default and twelve-frame
models. The existing Zipformer command also completed with its own
previously observed recognition errors. For new runs, the report records
changes in finality even when the text stays the same, so reviewers
can distinguish partial and resolved observations.

The packaged six-frame candidate also passed the signed PCMU loopback
with real Vosk and Windows speech. Quiet speech and the Friday
correction both cleared playback. The backchannel, returned assistant
speech and noise let the reply finish byte-for-byte. All five input
and rendered-reply hashes and the saved transcripts matched the prior
wheel with the default model.

| Local socket replay | Default wheel median / p95 | Six-frame wheel median / p95 |
| --- | ---: | ---: |
| Two interruptions with returned reply audio | 893 / 963 ms | 745 / 885 ms |
| Two interruptions in the same Calendar call | 839 / 850 ms | 687 / 721 ms |

The Calendar inputs matched the pinned PCMU hashes. The full replay
verified one Friday fixture event and its follow-up text after exact
approval, and the earlier Thursday proposal stayed cancelled. These
are paired synthetic inputs under varying local load with two
interruptions per row. Timing ends at clear submission. The experiment
does not measure handset silence, and the 300 ms target remains open.
The six-frame profile is available through the existing local
`vosk_model` path. These runs used it in the lab while the owner
runtime stayed disabled. Live carrier and handset acceptance remain open.
In the six- and twelve-frame copies, only the configuration differed
across 14 model paths. Final source passed 35 focused checks and the
exact wheel passed 153. All 156 packaged runtime files matched source.
Lint, formatting and targeted typing passed. The probes spent $0.

```powershell
# Use fresh ignored directories for a new comparison.
@'
from pathlib import Path
import shutil

base = Path(".vance/assets/vosk-model-small-en-us-0.15")
config = (base / "conf/model.conf").read_bytes()
for frames in (6, 12):
    target = Path(".vance/vosk-acoustic-window") / str(frames)
    shutil.copytree(base, target)
    (target / "conf/model.conf").write_bytes(
        config + f"\n--frames-per-chunk={frames}\n".encode("ascii")
    )
'@ | .\.vance\activity-env\Scripts\python.exe -
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/probe_streaming_recognizers.py --vosk-model .vance/assets/vosk-model-small-en-us-0.15 --compare-vosk-model .vance/vosk-acoustic-window/6 --compare-vosk-model .vance/vosk-acoustic-window/12 --synthetic-waveforms .vance/interruption-baseline-waveforms.json --synthetic-calendar-fixtures .vance/managed-phone-correction-inputs --phone-all --repeat 2 --output .vance/NEW-acoustic-window.json
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-backchannel-partials
$wheel = Get-Item .vance/wheels/phone-backchannel-partials/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/vosk-acoustic-window/6 --waveforms .vance/interruption-baseline-waveforms.json --playing-onset --return-echo --finish-reply --case quiet --case correction --case backchannel --case injected-assistant-echo --case continuous-noise
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_voice_interruption test_pilot_bandwidth_voice test_pilot_phone_echo test_pilot_recognition_worker
```

### Compare 40 ms and 100 ms host packets with the six-frame model

The same local host, six-frame Vosk model and synthetic PCMU clips ran
twice with each packet size. For each arm, quiet speech and a Friday
correction each cleared twice. Backchannel, returned assistant speech
and continuous noise each finished the reply twice without a clear or
a new caller turn. The loopback returned a quiet copy of the outgoing
audio over the same socket.

| Host packet size | Genuine clears | False clears | Median / p95 to clear submission |
| --- | ---: | ---: | ---: |
| 100 ms | 4/4 | 0/6 | 768 / 885 ms |
| 40 ms | 4/4 | 0/6 | 713 / 853 ms |

The timing starts at estimated voiced input. The recognition source
position for the correction was 600–620 ms and for quiet speech it was
780–800 ms. Time from result readiness to sending clear was much
smaller. The runner at that checkpoint also changed the shared minimum
ASR stability window with packet size. The follow-up below holds that
window fixed and exercises the complete approved Calendar workflow.
Neither original arm met the 300 ms lab target.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
foreach ($packet in 100,40) {
    .\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model .vance/vosk-acoustic-window/6 --waveforms .vance/interruption-baseline-waveforms.json --playing-onset --return-echo --finish-reply --repeat 2 --decode-ms $packet --case quiet --case correction --case backchannel --case injected-assistant-echo --case continuous-noise
}
```

### Full Calendar calls and jitter at reply onset

The current comparison keeps the backchannel stability window at 100 ms
for both decoder packet sizes. The earlier runner varied both. Each arm
used the same six-frame Vosk model, synthetic 8 kHz μ-law conversation,
Windows synthesis, and authenticated local media socket. The Calendar
and messaging responses came from fixtures.

| Full call | 100 ms median / p95 | 40 ms median / p95 |
| --- | ---: | ---: |
| “Wait” then a paused Friday correction | 676 / 723 ms | 672 / 672 ms |
| Backchannel then a Friday correction as the reply starts | 1,232 / 1,748 ms | 1,187 / 1,703 ms |

Each row has two interruptions per arm from one call. Times start at the
first voiced frame of the capture and end at clear submission. The second
row includes the backchannel and deliberate 600 ms gap on the correction
turn. All four calls used identical input hashes by scenario, kept four
caller turns, cancelled Thursday's proposal, and required a fresh review
for Friday. Each continued through a spoken tool-wait update, one verified
fixture Calendar write and the same exact fixture follow-up text.
The 40 ms backchannel call also repeated from the exact wheel with the
same input hashes, four turns, two clears, one write and the same text.

The during-synthesis replay added repeating packet timing offsets of
0, 5, 17 and −4 ms to the nominal send times. Both sizes handled three
intended interruptions. The quiet request and direct correction sent
zero stale reply samples. A backchannel followed by a correction yielded
to the new speech and cleared 547 ms after the resumed input at 100 ms,
and 500 ms at 40 ms. Backchannel alone, continuous noise and a click
after a backchannel each let the reply finish.

Both arms accepted the prerecorded assistant speech injected before any
current reply was submitted. The 100 ms arm recorded one false clear and
one extra caller turn. The 40 ms arm recorded two false clears and two
extra caller turns. This case represents independently audible speech
that matches VANCE's words before there is an outgoing reply to compare.
It is a separate condition from echo returned during actual playback.

The exact wheel also replayed the same five inputs under jitter while
the reply was already playing. Both arms caught two interruptions and
let all three negative cases finish byte-for-byte, including injected
echo. The five input and rendered reply hashes match between arms.

| Decoder packet | Median / p95 to clear submission | Missed / false clears |
| --- | ---: | ---: |
| 100 ms | 745 / 870 ms (n=2) | 0 / 0 |
| 40 ms | 736 / 822 ms (n=2) | 0 / 0 |

The 100 ms default stays in place. The shorter mode remains available
in the probe, with no consistent timing advantage across the full calls
and an extra false clear on the recording injected before playback.
The roughly 300 ms lab target and carrier timing still need evidence.
The next comparison should replay the same clip as returned audio and
as independent room speech, grading interruptions and transcripts separately.

The new stability regression reproduced early release on the previous
wheel. The updated source and wheel each passed 55 targeted checks.
All 156 runtime files in the wheel matched the source. Owner disabled,
no live requests, and $0 spent.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
$model = '.vance/vosk-acoustic-window/6'
$waveforms = '.vance/interruption-baseline-waveforms.json'
foreach ($packet in 100,40) {
    .\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --source source --model $model --decode-ms $packet --analysis off
    .\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --source source --model $model --decode-ms $packet --analysis off --acknowledged-correction $waveforms --resume-during-reply
    .\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model $model --waveforms $waveforms --decode-ms $packet --during-render --return-echo --finish-reply --jitter --case quiet --case correction --case backchannel --case injected-assistant-echo --case continuous-noise --backchannel-gap 600 --backchannel-impulse
}
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-short-packets
$wheel = Get-Item .vance/wheels/phone-short-packets/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
foreach ($packet in 100,40) {
    .\.vance\activity-env\Scripts\python.exe ops/probe_bandwidth_interruptions.py --model $model --waveforms $waveforms --decode-ms $packet --playing-onset --return-echo --finish-reply --jitter --case quiet --case correction --case backchannel --case injected-assistant-echo --case continuous-noise
}
.\.vance\activity-env\Scripts\python.exe ops/probe_phone_work_conversation.py --source wheel --model $model --decode-ms 40 --analysis off --acknowledged-correction $waveforms --resume-during-reply
$voice = 'test_pilot_bandwidth_voice.BandwidthVoiceTests.'
$tests = @('test_pilot_voice_interruption', 'test_pilot_recognition_worker')
$tests += @(
    $voice + 'test_shorter_decoder_packets_preserve_backchannel_stability'
    $voice + 'test_backchannel_release_needs_stable_words_and_decoded_quiet'
    $voice + 'test_guessed_word_after_backchannel_does_not_cut_streamed_reply'
    $voice + 'test_reply_ready_during_backchannel_resumes_without_a_clear'
    $voice + 'test_streamed_correction_after_backchannel_keeps_exact_calendar_approval'
    $voice + 'test_streamed_correction_and_calendar_receipt_use_the_bound_rcs_thread'
    $voice + 'test_streamed_correction_clears_playback_and_keeps_exact_calendar_approval'
)
.\.vance\activity-env\Scripts\python.exe -m unittest -q @tests
```
## Reuse a warmed decoder for short interruption prefixes

`ops/probe_warm_voice_prefix.py` compares ordinary streaming Vosk with
full-vocabulary checks at 300, 450, 600 and 750 ms of the same input. The
fresh arm constructs a decoder for each check. The warm arm initializes
one decoder with silence before the fixture starts and resets it between
checks. It attempts explicit leading controls and uses the existing
text comparison against the assistant's reply. Each observation uses
only audio available at its checkpoint. The shipping call still uses
ordinary streaming to decide when to clear playback.

The first comparison replays 35 synthetic PCM and phone-format fixtures.
It measures decoder work and places each observation on a serial worker
timeline, including earlier unsuccessful checks. A second replay runs
streaming and the warm worker concurrently, with the same wall clock and
the first 1.5 seconds of each fixture. Both preinitialize before starting
that clock. The median warm setup took 199 ms in the concurrent run.

| Replay and arm | Correct commands | False commands | Worker ready after estimated onset, median / p95 |
| --- | ---: | ---: | ---: |
| Serial estimate, streaming | 12/14 | 0/21 | 730 / 1,042 ms |
| Serial estimate, fresh prefixes | 12/14 | 0/21 | 1,332 / 1,553 ms |
| Serial estimate, warm prefixes | 12/14 | 0/21 | 522 / 655 ms |
| Concurrent paced replay, streaming | 12/14 | 0/21 | 755 / 1,047 ms |
| Concurrent paced replay, warm prefixes | 12/14 | 0/21 | 528 / 603 ms |

The p95 uses nearest rank. All arms missed the same synthetic `pause`
in its PCM and phone variants. No correct command was ready by 300 ms.
The 227 ms median gain in the concurrent run measures recognizer output
availability without transport or playback time.

In a separate signed phone loopback, the harness captured the existing
echo filter's residual from seven calls and replayed it in memory. The
warm arm found `wait` on both Friday corrections at 359 and 404 ms
of estimated worker time after caller onset. In the concurrent replay of
new signed captures it found them at 363 and 412 ms. The streaming arm
exposed no leading explicit command in the same captured prefixes. The four
acknowledgment, key, returned-audio and noise controls had zero false
commands. A quiet request also produced no explicit command. The actual
call gate asked for a repeat on all three overlapping requests and kept
playing on all four controls. The warm arm did not drive those outcomes.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
$probe = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json')
$keywords = @('--keywords','.vance/zipformer-lab/keyword-fixtures')
& $python ops/probe_warm_voice_prefix.py @probe @keywords --output .vance/NEW-warm-voice-prefix-baseline.json
& $python ops/probe_warm_voice_prefix.py @probe @keywords --paced --output .vance/NEW-warm-voice-prefix-paced.json
& $python ops/probe_warm_voice_prefix.py @probe --signed-overlap --output .vance/NEW-warm-voice-prefix-signed-base.json
& $python ops/probe_warm_voice_prefix.py @probe --signed-overlap --paced --output .vance/NEW-warm-voice-prefix-signed-paced.json
& $python -m unittest -q test_pilot_voice_interruption test_pilot_phone_echo test_pilot_voice_timing test_pilot_recognition_worker test_pilot_recognition_preparation test_pilot_voice_capture test_pilot_voice_activity
```

The four `.vance/warm-voice-prefix-*.json` reports preserve measured decode
times, command decisions and inputs by hash. The lab persists no raw audio.
All 120 related packaged tests passed, along with Ruff, formatting, typing,
compilation and dependency checks. Next, run the bounded warm
worker alongside recognition during a signed call and measure callback
readiness and mailbox lag with fresh echo, backchannel and ambiguous-word
controls. Actual play/clear and handset timing remain separate acceptance
checks. Owner runtime disabled, $0.

## Run the warmed decoder beside the signed phone stream

`ops/probe_phone_warm_shadow.py` starts one decoder before the synthetic
call. An observation point on the signed phone server receives only the
current playback generation's echo-filtered frames. It copies a bounded
prefix at four checkpoints through 750 ms and offers it to a one-slot
mailbox. A newer prefix replaces queued work if the decoder is busy.
The worker retires its mailbox at clear receipt or call teardown. The
existing streaming decoder owns the clear, transcript admission and tool
authority.

Ten cases ran with and without the shadow worker and repeated after the
retirement fix, for 40 calls in all. The paired stimulus,
returned prefix and original reply hashes matched, as did the clear
counts, saved caller turns and repair outcomes. All three overlaps asked
for a repeat. All seven controls preserved playback, including a brief
affirmation, a literal `wait` returned from playback and the returned
homophone `weight`. The shadow produced no command on those seven
controls or on the quiet request.

| Signed phone fixture | Caller onset to shadow command | Caller onset to streaming clear receipt | Shadow lead |
| --- | ---: | ---: | ---: |
| Friday correction with an aside | 359–372 ms | 615–623 ms | 251–256 ms |
| Friday correction with equal overlap | 407–472 ms | 845–855 ms | 383–438 ms |

The clock is shared by the fixture sender, server worker and local clear
receiver. Onset is the send timestamp at the first voiced fixture
packet. In the repeated 38-job run, queue delay was 0.22 ms median and
68 ms p95. The decoder warmed in 202 ms at the median, before call start.
Neither ordinary A/B run replaced a pending job.

A 550 ms stall on the first decode filled the mailbox and replaced two
pending checkpoints. Before the retirement fix, the 750 ms checkpoint
decoded after the call had already cleared. The corrected probe discarded
that queued checkpoint on clear and joined the in-flight decode at teardown.
Its late result supplied no command. The existing phone gate still sent
the full repeat prompt in both arms.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
$probe = @('--model','.vance/assets/vosk-model-small-en-us-0.15','--waveforms','.vance/interruption-baseline-waveforms.json')
& $python ops/probe_phone_warm_shadow.py @probe --output .vance/NEW-phone-warm-shadow-stream.jsonl
& $python ops/probe_phone_warm_shadow.py @probe --case friday-correction-with-aside --stall-first-ms 550 --output .vance/NEW-phone-warm-shadow-stall.jsonl
& $python -m unittest -q test_pilot_voice_interruption test_pilot_phone_echo test_pilot_voice_timing test_pilot_recognition_worker test_pilot_recognition_preparation test_pilot_voice_capture test_pilot_voice_activity test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_clears_playback_and_keeps_exact_calendar_approval test_pilot_bandwidth_voice.BandwidthVoiceTests.test_streamed_correction_after_backchannel_keeps_exact_calendar_approval
```

All 122 related packaged checks passed, including both exact Calendar
approval corrections. The four `.vance/phone-warm-shadow-*.jsonl` reports
retain synthetic text, hashes, timestamps and playback or journal grades.
No raw PCM is written.
The next experiment needs to grade a reversible playback handoff against
more echo, homophones and natural speakers. The 300 ms goal, actual
speaker timing and live handset delivery remain open. Owner disabled, $0.
## November 25 matched final-recognition replay

The previous actual Studio France recording was incorrectly recognized as
"friend(s)" by Vosk. A reproducible matched local corpus used 33 synthetic
source recordings (SAPI voices, existing local neural samples, the original
France waveform, silence, names, times, hesitations and interruption/echo
cases), four mic/8 kHz phone/noise variants and two repeats: **1,056 actual
recognitions** across four already-installed engines (264 per engine).
These are synthetic recordings, not real owner audio, diverse human accent
acceptance or actual carrier delivery.

| Engine | Correct critical fields / 264 | Exact transcripts | WER |
| --- | ---: | ---: | ---: |
| Vosk baseline | 172 | 127 | 16.7% |
| Whisper Tiny English, final-only | 208 | 128 | 17.4% |
| Zipformer chunk 16 | 174 | 138 | 16.5% |
| Zipformer 20M | 86 | — | — |

Whisper recovered the existing France waveform, including noisy phone
variant, and had 44/66 correct critical phone-noise cases vs Vosk 26/66.
Overall exact text and WER were not uniformly better (20 Vosk-only
correct, 56 Whisper-only, 36 both wrong; names failed all 16 tests for
all engines). Whole disagreement caught 90/92 Vosk critical errors, with
62 benign disagreements where both were critical-correct; weak-confidence
Vosk caught 80/92. Corrected scoring handles attached `8am`/`2.30pm` as
conventional time notation; original faulty grade preserved and regraded
the same 1,056 raw transcripts without re-running inference. Vosk actual
gate 150/152 (two noisy echo false stops); chunk 16 152/152 here, but slower
source median and prior failures. Vosk remains the live recognition and
interrupt authority; no automatic substitution by Whisper.

`--asr-final-review` is an opt-in local final-only candidate. It stores
bounded contiguous PCM in RAM, runs one pinned Whisper decoder only after
manual final Vosk capture, binds exact session/capture/generation/context/
epoch/primary text, and presents an alternate only while that exact review
remains open. Edit, submit, interruption, private/mute, expiry, reconnect
or revocation drops the alternate, with no durable raw audio or scores.
It cannot choose a recipient, approve/run work or control end-of-turn.

Actual isolated Vulkan Studio + Chrome + Vosk + Whisper + Pocket: the
original synthetic France question yielded Vosk `what did the capital of
friends` 172 ms after Finish; Whisper `What is the capital of France?`
was visible 1,234 ms after Finish. Composer remained unchanged and thread
empty. Explicit Use copied only, still no submit; explicit Send passed
only the corrected text to actual Qwen (Paris, model 8.156 s) and streamed
Pocket speech. The isolated DB contained only the corrected user text,
no unsubmitted original, no tasks or non-model usage. All child processes,
ports and one-time URL closed. Startup 94 s for this run, not a general
latency measurement. Actual browser synthetic capture and muted render,
not acoustic listening or owner consent evidence. $0.

Reproduce with existing pinned local assets:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops;.vance/zipformer-lab/deps'
& .vance/activity-env/Scripts/python.exe ops/benchmark_asr_quality.py --output .vance/asr-quality-replay --repeat 2
$env:VANCE_ASR_NATIVE_FIXTURE='1'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_asr_final_review test_pilot_asr_capture_review
Remove-Item Env:VANCE_ASR_NATIVE_FIXTURE
& .vance/activity-env/Scripts/python.exe ops/run_shared_voice_studio.py --device vulkan --asr-final-review --context-size 4096 --minutes 30
```

Private evidence `.vance/asr-quality-matched-1/report.json` (prior
grading), `.vance/asr-quality-matched-1-regraded/report.json` (corrected),
`.vance/studio-shadow-browser-1/report.json`, `journal.json` and screenshots,
`.vance/studio-shadow-live-1.json`. Do not confuse word/field results with
physical listening, speaker identity or clinical/emotional assessment.
