# Optional local speech timing — partial Batch B evidence

This adds speech/activity instrumentation to the existing shared voice harness.
The previous [recognition gate](recognition-interruption.md), action executor,
wording profiles and permissions remain authoritative. All A/B/C milestones and
the full goal stay open. Automatic voice interaction is still unaccepted.

## Local provider and lifecycle

`voice_activity.py` loads an explicitly supplied pinned Silero ONNX graph on CPU.
There is no runtime download, remote fallback, account/key or audio upload.
Model commit `066409f3d9db45a30d21dfcbf9147826ffdd7052`, model SHA256
`1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3`.
The initial download verified the official pinned Git tree's blob hash and size;
the reusable setup script verifies exact bytes/SHA256 and refuses mismatched files.
The MIT notice is saved beside the local asset and in
`third-party/silero-vad-LICENSE.txt`. No model binary is bundled in Git/the wheel.

ONNX Runtime1.32.0 and NumPy2.4.6 are optional `voice-activity` dependencies,
installed for this experiment only in ignored `.vance/activity-env`. The existing
owner `.venv`, settings, credentials and runtime have not been upgraded/activated.
The model uses one inter/intra-op CPU thread and independent recurrent state for
each capture. Actual calls to this new local model are counted separately from
language-model calls and external-provider calls.

The model consumes512 samples/32 ms of16-kHz mono s16le, with64 samples of context.
Actual phone μ-law uses the existing decoder/resampler before this boundary.
Partial detector windows are dropped, never padded or sent back to recognition.
The current observational policy reports speech after96 ms at probability≥0.5,
and silence after192 ms below0.35. Neither probability nor activity establishes
interruption intent, speaker identity, emotion, urgency, clinical state or consent.

The worker accepts at most three100-ms frames and retains at most eight
observations. It checks binding, sample/timestamp continuity, media freshness and
freshness again after inference. Backlog, gaps, stale results or provider failure
disable only timing for that capture. New captures get fresh state. An unfinished
old worker prevents replacement workers, including across private connections;
close does not wait for a blocked prediction. Such a call can retain bounded audio
in RAM until it returns; late output is fenced and cleanup status stays inspectable.
No raw audio, probabilities or recurrent state enter durable memory/routine logs.

## Integration

`--activity-model PATH` explicitly enables shadow timing in the local lab. Without
it the component is off; optional packages are not imported. Microphone activation
and open-mic interruption still require the existing controls. Shadow events only
update timing measurements; they never stop playback, cancel generation, submit
transcripts or authorize work. The same recognition confirmation and manual Stop
remain in charge. Provider loss leaves recognition/text/priority mute usable.

The browser accepts only matching-capture, valid shadow metadata and bounds the
timing export to100 records containing phase/source sample positions/receipt time.
No audio or probabilities are exported. Private context change, erase and private
session exit clear this new timing history. The final native browser recheck is
still unverified after the earlier CUA URL-confidence safety stop; source-VM
tests do not bypass or replace it.

## Measured comparison

The preserved seven waveform hashes from the RMS/recognition comparison are reused.
All four fixed detector settings are recorded: thresholds0.5/0.8 crossed
with96/160-ms sustain. The96-ms setting produces:

| Synthetic input |0.5 source boundary |0.8 source boundary |Interruption-intent outcome if used alone |
| --- | --- | --- | --- |
| Quiet request |256 ms |256 ms |Matches |
| Wait / Friday correction |224 ms |224 ms |Matches |
| Names / time question |192 ms |192 ms |Matches |
| Code-switch fixture |256 ms |256 ms |Matches |
| Backchannel |192 ms |224 ms |Unwanted stop |
| Injected assistant echo |224 ms |224 ms |Unwanted stop |
| Seeded continuous noise |No speech |No speech |Matches |

Intended source positions have median240/p95256 ms, n4. Increasing sustain to160
ms shifts them to256–320 ms and still flags both unwanted speech cases. All four
settings therefore fail2/7 interruption-intent fixtures, despite detecting speech
quickly. These are signal-window positions, not acoustic playback-stop latency or
evidence that VANCE meets the roughly300-ms interruption target. Shadow mode
preserves recognition gating because activity alone does not resolve these cases.

The final report records constructor load/import217.91 ms and first inference
0.838 ms, each n1; warm window median0.168/p950.208 ms, n700. It also checks independent
fresh recurrent state, short-window rejection and zeroed state on close. Actual
loopback tests add real Vosk and shadow activity to ten PCM/four phone cases.
They preserve heard-prefix/late-ack checks and0 tasks/language-model usage; the
reply is an injected fixture. The prior second-speaker/repeated-reply failures
remain explicit. Phase events include source positions and separate client receipt
deltas; those deltas start at the first replay packet, not physical speech onset.

The artifacts are ignored private synthetic evidence: `activity-initial.json`,
`activity-loopback-initial.json`, `activity-loopback-verified.json` and final
`activity-loopback-final.json`. The final comparison counts2,214 local detector
inferences (701 timed windows,two contract checks,1,511 loopback windows), zero
language-model/connected-service calls and zero spending. Four additional graph
inferences verify the actual packaged ZIP. Initial/final evidence stays separate.
This is no owner microphone, actual phone
carrier, real multi-speaker/AEC, human comfort, first intelligible audio or live
Hume acceptance. Raw probabilities are not treated as human labels or permissions.

## Reproduction and next gate

The isolated research environment and assets are already prepared. For a new
environment, reuse the repository and run:

```powershell
.\.venv\Scripts\python -m venv .vance/activity-env
.\.vance\activity-env\Scripts\python -m pip install -e ".[voice-lab,voice-activity]"
.\.venv\Scripts\python ops/setup_voice_activity.py
.\.venv\Scripts\python ops/setup_voice_activity.py --verify-only
.\.vance\activity-env\Scripts\python ops/probe_voice_activity.py --activity-model .vance/assets/silero-vad-066409f/silero_vad.onnx --synthetic-waveforms .vance/interruption-baseline-waveforms.json --asr-model .vance/assets/vosk-model-small-en-us-0.15 --output .vance/FRESH-activity.json
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p test_pilot_voice_activity.py -q
```

The optional live local harness takes the same `--activity-model` argument, plus
its existing config/account/local-model/ASR/private-URL arguments. Do not enable
the owner account worker or infer permission for live microphone/Hume/provider
testing from a successful synthetic probe. The first binary-only research install
failed because Vosk's `srt` dependency is source-distributed; the normal isolated
install succeeded. Both logs are preserved; the owner runtime was not changed.

Frozen regression480 collected:478 passed/two existing scheduler skips,116.388 s;
20 new Python tests and41 source-VM groups (five new). Nine-module mypy/lint/build
pass; full mypy retains57 normalized old diagnostics in six files,32 modules.
All37 packaged Python/HTML/JS files match source. Isolated ZIP import runs the
real graph/worker, verifies cleanup and three assets. Wheel SHA256:
`20a7c960869f06296f328977776ef0069b5f40a8b0ce349682afe24541cb559f`.

Next: measure whole-turn timing/patience with this separate timing source and the
same recognition/action gates. A fast speech boundary alone cannot satisfy safe
interruption. Real overlap, echo, shared-speaker and listening tests remain needed,
alongside the existing exact live-provider dependencies and $0 limit. Full-suite,
build/ZIP checks and implementation commit are in `../PROJECT_STATE.md`.

Sources: [pinned provider interface](https://github.com/snakers4/silero-vad/blob/066409f3d9db45a30d21dfcbf9147826ffdd7052/src/silero_vad/utils_vad.py),
[model and MIT source repository](https://github.com/snakers4/silero-vad).
