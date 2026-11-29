# Review an uncertain local speech correction without rewriting it

Existing local Vosk emits final word scores, and the carrier interruption
path already uses aligned weak-word evidence to request a readback. The
browser local host previously discarded these scores and could auto-submit
the same weak interrupted correction. One archived **synthetic** signed
phone replay in `.vance/phone-delayed-readback-updated-candidate.jsonl`
(SHA256 `a6e53fe4cb21b7a0881a864d77dc96cf7143dc256d844e85ce43b1d68f6c1a65`)
recognized `wait i'm in friday afternoon` instead of the intended
correction. Its exact aligned scores `[1.0, 0.65981, 0.42938, 1.0, 1.0]`
triggered the existing phone readback. Reusing that exact synthetic text
and score tuple in an actual browser-host loopback fixture reproduced
`review_required: false` before this repair.

## Local behavior

Each capture retains only bounded, accepted **final** segment scores in
memory; partial scores or discarded watch frames do not enter the
accumulator. The full final transcript must reconstruct exactly from the
same segments, each space-delimited decoded word must align to one token,
and every score must be finite and within [0,1]. Missing, invalid or
misaligned metadata disables this optional signal rather than guessing.
No score is applied to any later capture. Clear immediately after the
final decision or on capture retirement; never persist scores or raw
audio, pass them to the model, publish them in a transcript frame, or
derive an action/date from them.

Only a confirmed interruption or existing explicit repair cue (plus a
narrow `I meant` opening with a literal date/time token) can activate
the existing weak-word heuristic: aligned non-filler detail below 0.75.
Ordinary uninterrupting dialogue, high-confidence corrections and manual
review keep their prior behavior. This is a fallible ASR signal, not
confidence in the user's intent or current state. The sole effect is to
withhold otherwise automatic submission and use the existing final
`transcript` frame with `review_required: true`; the browser already shows
“Review the transcript, then send it.” The displayed result remains the
literal decoded text. The owner may edit or abandon it; no work approval,
model, conversation save or external effect occurs merely because of
this advisory review. No carrier/SMS, interruption detection, endpoint,
permission, provider or playback semantics changed.

## Actual fixture evidence

All five focused tests passed (1.164 s), including the preserved
baseline negative (before fix, `review_required` false in the exact
archived-score transport test) and final positive. Actual authenticated
WebSocket/local host with synthetic recognizer:

- Confirm playback interruption using the original lexical gate;
  finish exact capture with the archived weak `wait i'm in friday
  afternoon` words. The new result requires manual review and exposes
  no confidence fields; the model and history do not receive the
  uncertain words. An explicit owner-edited replacement is the only
  subsequent submitted text.
- A weak explicit ordinary-microphone correction similarly waits for
  review; a fresh ordinary low-score turn and a fresh high-score
  correction retain automatic submission. Score state does not bleed
  across captures.
- Pure alignment tests additionally cover exact split/empty flush,
  stale changed transcript, invalid or missing metadata, manual mode,
  complete/high-score controls and the existing threshold.

The test scores above come from a recorded **synthetic** fixture, not
an individual's current voice. Final integration transports those exact
known results through the actual host, not a new acoustic replay.
Human comfort, actual spontaneous speech and general ASR accuracy remain
unverified; no current microphone, live handset/provider, native inference
or spending was used. No new UI request or user-facing raw score.

Combined confidence/endpoint/interruption/transcript-shadow/recognition
control/worker regression **105/105 passed** (63.776 s). Ruff and
format checks passed for the exact three Python source/test files.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest -v test_pilot_studio_transcript_confidence
.\.venv\Scripts\python.exe -m unittest test_pilot_studio_transcript_confidence test_pilot_voice_endpoint test_pilot_voice_interruption test_pilot_studio_transcript_shadow test_pilot_recognition_control test_pilot_recognition_worker
```
