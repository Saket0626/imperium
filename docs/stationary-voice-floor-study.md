# Stationary background noise and automatic end-of-turn

Current optional automatic end-of-turn uses the browser's RMS threshold of `0.025` before recognition and `0.003` after a confirmed/recognized fragment. A stationary signal above the latter threshold can keep resetting silence, even after all words have been recognized. Prior endpoint tests supplied annotated silence to the policy and therefore did not establish performance with this acoustic condition.

This research candidate does **not** change the Studio runtime. It admits a single tightly stable, low RMS estimate over the first 320 ms of an unrecognized capture. Recognition onset, other initial activity, variation or invalid observations cause abstention; the candidate retains the established pre-recognition threshold and caps any later threshold at `0.006`. It cannot transform the PCM decoded by Vosk, rewrite words, interrupt playback, authorize work, infer speakers/emotion or retain user audio. The initial capture estimate is discarded when settled. Manual Finish remains the independent control.

## Matched replay and predeclared gate

`ops/probe_stationary_voice_floor.py` reuses the already rendered synthetic David and Zira WAVs from `.vance/asr-endpoint-matched-20261126`. Seven phrase families include ordinary complete utterances, short and 1.45-second unfinished clauses, hesitation/correction, and a complete-sounding prefix followed by `In Chicago.`. Six matched conditions: clean, quarter-volume, stationary ±200 PCM noise, quiet with the same noise, stationary noise without pre-speech lead, and a varying noise envelope. There are 84 distinct inputs, with exact input waveform hashes and source pins in the report.

The actual existing local Vosk recognizer produces the full combined text/positions and separately decodes at each proposed stop. The replay reconstructs 128-sample/48 kHz RMS worklet blocks from 16 kHz PCM using repeated samples, applies the current browser late-activity and silence logic against current server `EndpointPolicy`, and compares baseline and candidate on the same observations. This is a synchronous source-clock replay, **not actual browser/AEC/device timing**. No new audio files were written, no owner audio used, $0.

Predeclared acceptance: recover at least half the stationary impaired traces with exact full-vs-stopped transcript and no source cutoff; no new cutoff or raw transcript mismatch; no changed clean/quiet timings. Four standalone contract tests passed before inference.

## Actual result — rejected

All 84 replays completed and source hashes matched. No automatic-end setting or production runtime changed.

| Condition | n | Baseline finished / early cutoff | Candidate finished / early cutoff | Candidate exact full-vs-stopped Vosk text |
| --- | ---: | ---: | ---: | ---: |
| Clean | 14 | 14 / 2 | 14 / 2 | 12 |
| Quiet | 14 | 14 / 2 | 14 / 2 | 12 |
| Stationary | 14 | 0 / 0 | 14 / 2 | 12 |
| Quiet + stationary | 14 | 0 / 0 | 14 / 2 | 4 |
| Stationary without lead | 14 | 0 / 0 | 0 / 0 | n/a |
| Varying noise | 14 | 0 / 0 | 0 / 0 | n/a |

The candidate recovered 16/28 impaired stationary traces under the strict raw-text metric. All 28 clean/quiet timings were identical; those controls still contain four existing complete-sounding-prefix cuts. The candidate abstained on all 28 no-lead/varying inputs. However, on the same complete-sounding-prefix noise condition it introduced four new premature finishes, losing the continuation `In Chicago.`. Twelve new strict raw transcript mismatches occurred in total. Eight non-cut quiet/noisy cases removed only a spurious trailing `huh` recognized on the full four-second noise tail; this is not evidenced authored speech loss, but remains a mismatch under the frozen grade. The four early cuts are genuine enough to block this candidate independently of the raw-text caveat.

Retain the existing policy: faster automatic completion under stationary energy cannot justify premature truncation. Residual background-noise stalls, complete-sounding continuation timing, and human speech/noisy-room/phone acceptance remain open. A different deliberately conservative recovery bound or manual review would need its own predeclared independent holdouts; do not tune on this failed corpus to claim acceptance.

Evidence `.vance/stationary-voice-floor-20261130/report.json` (complete true, candidate_pass false, source_unchanged true) and `partial.json`. The latter includes progressive raw synthetic rows. Existing Vosk and WAV assets reused; the native probe exited zero. Reproduce with an unused directory:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_noise_floor -v
.\.vance\activity-env\Scripts\python.exe ops/probe_stationary_voice_floor.py --output .vance/stationary-voice-floor-NEW
```

No connected provider, model reasoning, physical microphone/listener, live carrier, cost, authority inference or production speech-quality claim. Synthetic source-clock timing cannot establish the human experience.

## Non-destructive fallback candidate

Instead of raising the RMS threshold, a separate standalone browser helper `studio-finish-wait.js` can advise an owner to use the already existing manual Finish control. It changes no automatic-end decision, input audio, recognition text, request, execution, or silence threshold. A capture-local helper sees only bounded RMS window statistics and explicit recognized-text revision signals from its caller; it has no method that can finish a capture or send a turn. The neutral advisory is “Auto finish is waiting for a quiet moment. Choose Finish my turn when you’re ready.” It requires at least 3.5 seconds since a recognized-text revision and at least three seconds of narrow stable low RMS; new strong activity, changed text, invalid input, non-recognized input or reset retire it. Host/browser integration must restrict it to the eligible active optional-auto-end owner capture, hide on capture retirement, mute, priority, scope, End or hidden page, and keep the ordinary Finish button as the only manual transition. No durable audio or scores.

The **standalone** exact JavaScript contract passed five groups in V8. Then `ops/probe_finish_wait_stationary_inputs.py` reconstructed 24 four-second RMS tails on the same previously verified full waveform hashes (two complete phrases × two voices × six variants). The exact JavaScript helper showed its advisory on all 12 stationary tails including no-prelead conditions, each at 3501.33 ms, and none of 12 quiet, clean and varying controls. This is a controlled unchanged-recognized-text condition, **not** a new actual Vosk trace or evidence that real ASR leaves every prefix unchanged that long. The negative automatic threshold report remains untouched. No new audio, native inference or browser launched for this adjunct check. Report `.vance/stationary-voice-floor-20261130/finish-advisory-replay.json` includes each matched source hash and exact helper/test/probe hashes. Reproduce with the existing local assets and a new output path:

```powershell
$env:PYTHONPATH='prototype;ops'
.\.vance\activity-env\Scripts\python.exe ops/probe_finish_wait_stationary_inputs.py --output .vance/stationary-voice-floor-20261130/finish-advisory-rms-NEW.json
node ops/test_studio_finish_wait.mjs .vance/stationary-voice-floor-20261130/finish-advisory-rms-NEW.json
```

Node was unavailable on PATH for this run; the exact exported test and helper source were invoked in V8 instead. Actual host/browser presentation, real human reaction, and device/noisy-room acceptance remain separate integration gates.

## Actual Studio advisory integration

The actual browser host and helper now present an unobtrusive manual Finish suggestion only during a matching normal microphone capture. The advisory cannot submit or change the endpoint threshold. It clears on stop, finish, scope, mute, visibility and automatic-end changes. Source-pinned `.vance/studio-finish-wait-20261201-3/report.json` passed three stages: generated browser MediaStream through actual worklet and local Vosk; sustained stationary noise displayed the suggestion without auto-submit; real browser control activation produced exactly one transcript `what time is the meeting`; owned browser closed. Original PCM SHA-256 `360245597457a81443e98de85a2ec0a752508556a8dbfe8c134f9dee01aa50ae`; generated browser source `4463b991e0154a898c87be1e18af2d36333d841b358959b9350da1ccbe56e681`. Desktop and 390px mobile screenshots; no physical microphone, listening, actual provider, or spend. Earlier two harness attempts did not acquire microphone because a JavaScript click was not a browser user gesture; genuine Chrome mouse activation corrected the harness. Automatic candidate remains rejected, with original negative evidence intact.
