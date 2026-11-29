# Explicit “I meant” date correction in local Studio

Concrete current-host negative fixture: after an independently approved
Thursday Calendar action was waiting, “No, I meant Friday December 4,
2026, same time.” and the same `Wait, I meant` form fell to ordinary
model reasoning and left Thursday waiting. Existing “Actually, Friday…”
behaved correctly. This narrow repair adds the missing explicit
self-correction cue, not a model-generated authority or general date guess.

The closed new grammar accepts `I meant` with optional single `No`,
`Wait`, or `Hold on` prefix, a full absolute ISO or named calendar date
(including year), and an explicit unchanged clock time (`same time` or
`keep the time`, optionally keep all other details). Raw utterance and
fingerprint are persisted exactly. Only the derived date clause is passed
in memory to existing revision interpretation. Inferred weekday/date,
missing year, changed time, additional recipients or work, quoted speech,
compound requests, unqualified `No`, and other material corrections retain
their existing routes. No new carrier/SMS/unmarked/private scope.

Admission requires positive live marked normal Studio origin in the
authenticated transaction, exact raw owner message, current epoch and
literal immediate eligible same-focus Calendar create/update work link.
No search across older actions. Later exact planning/reconciliation also
requires the positively marked persisted turn, same session/owner/epoch,
generation and original raw content. Existing privacy/currentness,
stage, approval and exact date/window/zone rules apply. Proposed/waiting
or pre-dispatch leased work may be retired as before; a potentially
accepted write is reconciled rather than declared cancelled. The new
replacement always needs its own review and approval. Newer topic/drop
or detail changes keep the existing stale-replacement fence.

## Focused evidence

Eight actual source/host fixture tests passed (2.224 s):

- Four explicit literal parser positives and 15 malformed/ambiguous/mixed
  controls; no inferred date, no carrier or general revision grammar change.
- Positive marked origin/raw/epoch/live/actual persisted event proof; an
  unmarked session, carrier fixture and older unrelated work link denied.
- Both `No, I meant …` and `Wait, I meant …` retire the approved waiting
  Thursday action, clear its approval, produce the exact Friday payload
  as a fresh proposed action, no extra model and no external effect before
  new approval. Exact original journal text retained. Only new approval
  allows one exact synthetic connector write.
- Proposed and leased-but-not-dispatched original actions retire without
  writes, replacement still proposed.
- Crash after synthetic provider acceptance: initial write stays existing
  and is verified by reconciliation, exact same-event update is proposed
  for fresh review; after approved update one existing Friday event,
  no duplicate create.
- Newer “Let's drop it” before reconciliation completes prevents a stale
  replacement, while the previously accepted effect remains verified.

These are real Store/LocalVoiceSession/fixture-connector executions with
synthetic proposals and no live provider, physical microphone, carrier
connection, paid use or model inference. Actual spontaneous ASR of “I
meant” remains unverified; earlier synthetic phone evidence misrecognized
that opening, so no new carrier recognition claim. The fixture correction
preserves underlying receipt, date and authorization semantics; it does
not establish general natural speech or live provider reliability.

The broader exact source regression across `test_pilot_studio_date_repair`,
`test_pilot_revisions` and `test_pilot_calendar_plan` passed **154/154**
(288.736 s), including existing stale/out-of-order, authorization, date,
reconciliation and carrier-related correction contract coverage.

Actual disposable authenticated **Chrome** fixture additionally passed
all four stages on the first run. Typed initial Thursday proposal, typed
exact “No, I meant Friday December 4, 2026, same time.”, new Friday review
with changed digest and old action cancelled (old button detached, stale
click produced no effect), visible original text, no second model fixture
call, fresh exact approval only, one actual Google connector fixture
`GET/POST/GET` with Friday 2–2:30 PM Central, same attendee and `sendUpdates`
`all`; exactly one event and verified receipt, no SMS. End retired the
session and associated review worker. Strict owned Chrome job 11→0,
root wait 0, relay/worker closed, source hashes unchanged. This is actual
browser/host/provider-fixture evidence, **not** a real Calendar account
write or a physical spoken correction.

Private evidence `.vance/studio-explicit-date-repair-20261130/report.json`,
SHA256 `dfe5871e1955780471981f330c0bb7f448fff166b0068934222784046e1c07dd`.
Screenshots `01-thursday-original-review.png`,
`02-friday-fresh-exact-review.png` and `03-verified-friday-receipt.png`
capture the synthetic exact review/receipt journey; the Friday review
was visually inspected. No real provider, microphone, model inference or
spending. No failed browser attempt or retry.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest -v test_pilot_studio_date_repair
.\.venv\Scripts\python.exe -m unittest test_pilot_studio_date_repair test_pilot_revisions test_pilot_calendar_plan
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_date_repair.py --output .vance/<new-disposable-output>
```


## Wait for the date to arrive

At the default 1100ms silence boundary, the prior endpoint policy cut off bare “I meant”, “Wait, I meant”, “No, I meant”, and “Make that” before their referent. The exact whole-utterance repair opener now receives the existing bounded +800ms unfinished-phrase allowance (1900ms default, capped at 3s overall). A full correction or completed lexical phrase such as “That is what I meant” uses its original endpoint behavior. Explicit saved patience and manual Finish are unchanged; a stale advisory check cannot terminate a capture after a new referent arrives. This rule controls only endpoint timing, never selects or authorizes an action.

Actual authenticated loopback ASR fixture with paced synthetic PCM preserved one capture across the bare opener and full Friday target, plus manual early Finish returning the exact reviewed transcript without model/history. The initial fixture burst exceeded the existing ±1s media timing budget; test-only pacing corrected it without changing production media admission. All 32 endpoint tests passed (13.228s), including seven openers, six lexical/complete holdouts, explicit patience and cap, stale revision and actual transport. No physical microphone, native ASR accuracy or human comfort claim; no external effect/spend.

See [speech repair patience evidence](voice-repair-patience.md) for the endpoint policy and transport details.
