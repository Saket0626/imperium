# Evaluate a local timing-only cadence cue before deployment

This is a study, not a runtime feature. It deliberately avoids emotional,
identity, speaker-count, urgency or clinical inference. The earlier local
VAD/rhythm experiment correctly detected six authored repeated-pause cases,
but also changed cadence on all three unflagged synchronized mixed-speaker
fixtures. The mono mic did not provide a reliable independent source gate.
That experiment remains disabled (`.vance/local-acoustic-cadence-fixtures-final.json`).

The new experiment asks whether **final, accepted recognition word times**
can support a narrower reversible adjustment. It never changes how an input
turn ends, what an interruption means, what the assistant says, or permission
and action state. A source gate must be independently established; ASR
confidence is not evidence of identity or single-speaker capture.

## Frozen decision before evaluating clips

- At least six final accepted, chronological, high-confidence word timings;
  minimum confidence 0.75, median confidence at least 0.90, 1.6–20 seconds
  of first-to-last recognized speech, valid bounded timing and rate.
- At least three distinct recent trusted prior turns (bounded to five), same
  session/source/context/transport epoch. Current pace must be at most 70% of
  the median and include at least two 320–950 ms internal recognized gaps.
  Trailing silence, quiet volume and one isolated hesitation do not directly
  trigger adaptation. A cue's only possible effect is 0.9× delivery speed.
- Explicit saved speed, including explicit 1×, or an explicit user direction
  overrides the cue. Future, stale (over 1.5 seconds), changed speaker/source,
  context, session or transport epoch, unavailable calibration, conflicting
  timing and uncertain source all produce neutral delivery.
- No personal calibration, text, audio or derived scores are written to durable
  state. All cases use only synthetic public voice clips, with no real speaker
  audio, upload, model planning, provider request, or cost.

## Matched experiment

The input is the actual locally generated, hash-verified public Pocket stock
PCM in `.vance/stock-voice-bank-dynamic-1`, four stock voices, two authored
phrases of at least six words, two repetitions each. The held-out source clip
is excluded from its same-stock baseline. Actual local Vosk word timings and
confidence are recomputed on every changed clip. Authored words grade exact
recognition independently; that oracle is **not** a decision input. The shorter
five-word phrase is excluded by the predeclared timing floor.

Each of the 16 source clips has twelve matched conditions: normal, quiet,
noisy, one inserted hesitation, three inserted pauses, quiet and noisy
three-pause equivalents, known mixed, known echo, deliberately mislabeled
mixed, echo and speaker-change. The known source labels come from synthetic
fixture construction, not an acoustic detector. The altered PCM and decoded
words are not saved. Only synthetic aggregate rates, fixture labels, exact
recognition grades and neutral/changed decisions enter the private report.

## Result: reject this candidate, do not reduce the confidence gate

All 192 matched Vosk inputs completed. None admitted a delivery adjustment:
**0/48** authored three-gap positives and **0/144** neutral/uncertain negatives
changed. This is not evidence of reliable adaptation; clean calibration itself
failed. The held-out baseline needed three suitable prior measurements, but
only 2/4 clean long clips each for George, Alba and Anna and 1/4 for Marius
passed even before excluding the held-out clip. In the 48 slowed conditions,
33 failed recognition confidence and 15 lacked calibration. Across all 192,
110 had low confidence, 49 lacked calibration, 32 were independently gated
known mixes/echo, and one had out-of-study timing. The frozen thresholds were
not tuned to make this corpus pass.

| Synthetic case (16 each) | Exact final words | Changed |
|---|---:|---:|
| Clean normal | 9 | 0 |
| Quiet normal | 9 | 0 |
| Noisy normal | 2 | 0 |
| One hesitation | 9 | 0 |
| Three gaps | 8 | 0 |
| Quiet three gaps | 6 | 0 |
| Noisy three gaps | 2 | 0 |
| Known mix / known echo | 0 / 0 | 0 / 0 |
| Mislabeled mix / mislabeled echo | 0 / 0 | 0 / 0 |
| Mislabeled speaker swap | 15 | 0 |

The five pure tests separately demonstrate that a well-formed authored slow
pattern *could* produce 0.9×, but explicit speed, stale cues, unknown source,
reconnect/context changes and malformed or duplicate references all suppress it.
The 192-case evaluation did not observe a calibrated case, so its zero changes
with 5-second delay or explicit speed add no real adaptation evidence.

**Do not ship automatic pace adaptation.** The real model often takes longer
than the cue's short lifetime, a mono mic lacks independently verified source
separation, and mechanical gap detection does not establish that a slower reply
would feel more comfortable. Keep explicit pace and patience controls, existing
interruption policies, and the local expressive voice unchanged. A future
independently admitted source and diverse same-session participant evaluation
would be required before reconsideration. Evidence:
`.vance/local-word-timing-matched-20261127.json`. No real audio, external action,
provider call or spend.

```powershell
$env:PYTHONPATH='prototype;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_local_word_timing_study
& .vance/activity-env/Scripts/python.exe ops/probe_local_word_timing.py --input .vance/stock-voice-bank-dynamic-1 --output .vance/NEW-local-word-timing.json
```
