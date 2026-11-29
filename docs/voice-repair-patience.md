# Keep a bare speech correction opening together

The existing ASR endpoint already suggests 800 ms of bounded additional
silence for unfinished clauses. Before this change, `I meant`, `Wait, I
meant`, `No, I meant` and `Make that` each finished after ordinary 1,100 ms
silence in a stable transcript fixture, unlike the established `Wait,
actually` opening. That can submit an empty repair fragment before the
owner supplies its date/referent. It is a cadence issue separate from the
[exact Studio date correction](studio-explicit-date-repair.md).

The policy now matches only the *whole* normalized bare `I meant` or
`Make that` opening with an optional narrow nasal/filler and explicit
No/Wait/Hold on/Actually prefix. It uses the same existing `unfinished-phrase`
suggestion: ordinary default 1,100→1,900 ms, same maximum 3,000 ms and
bounded retry interval. A complete “That is what I meant,” “I meant
Friday,” a lexical mention, or a completed replacement gets no new delay.
Explicitly selected patience and manual Finish remain authoritative;
there is no inferred emotional state, model call, text normalization,
action interpretation, new cancellation behavior or durable audio.
This is an advisory endpoint heuristic, not proof of a user's intention.

## Verification

- Seven bare-openings and six completed/lexical holdouts; same explicit
  patience and 3-second cap; stale decision rejected after ASR revision.
- Actual authenticated loopback WebSocket with a synthetic decoder and
  paced 100 ms PCM frames. In the same capture `Wait I meant` remained
  open after 1,100 ms reported quiet, a full Friday replacement arrived,
  old check became stale, and the complete transcript returned to ordinary
  patience. Manual Finish also returned the exact partial transcript for
  review when requested early. No model, saved conversational history or
  external work before review.
- The first transport fixture sent too much synthetic audio ahead of the
  host's existing ±1 s ingress timing boundary and received the expected
  media-budget failure. The test now paces the same fixture frames at
  their source duration. No production budget was loosened.

Full `test_pilot_voice_endpoint` suite **32/32 passed** (13.228s),
Ruff and formatting checks passed. The test uses actual endpoint/host
protocol with a synthetic recognizer, not acoustic Vosk performance,
physical timing, user microphone or human listening. No native inference,
provider or spending. Earlier real synthetic phone recognition of the
`I meant` opening remains an independent limitation.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_endpoint
```
