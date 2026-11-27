# Preserve a thought across a pause

Studio's optional automatic end-of-turn policy previously treated a phrase
ending in “if”, “whether”, or a bare “could you please” as finished after
ordinary silence. The existing policy already held boundaries like “and”,
“to”, “actually” and “I was thinking” a little longer. Extend that same
bounded hold to a small set of clause-opening words (if, whether, unless,
although, until) and bare polite modal requests. A complete “send it please”
does not get the new hold. This is an advisory lexical heuristic, not a
conversation answer, inference of intent/emotion, or action authority.

No new UI or protocol: `vance-asr-endpoint-v1` stays compatible; the
experimental automatic-end switch remains off by default. The adjustment
is at most 800 ms, within the existing 3-second adaptive ceiling; manual
Finish and the existing explicit session patience override remain available.
A cursor older than the most recent recognized-text change is stale even if
session patience is explicit; the old suggestion cannot settle later words.

## Matched synthetic whole-turn measurement

`ops/probe_asr_endpoint_quality.py` rendered 22 authored cases with two
installed Windows synthetic voices (David and Zira), three variants per
voice (clean, quarter-volume, deterministic mild noise), and replayed 132
distinct 16 kHz PCM inputs through the installed real local Vosk recognizer.
It supplied the *authored source-clock silence* to each policy on the same
100 ms ASR observations, before evaluating their suggestions, and independently
decoded the PCM truncated at each suggested end. It did **not** supply a
scripted recognition, idealized transcript, or rewritten actual transcript.
The baseline comes from frozen local Git commit `423c173`. No public ingress,
owner speech/data, tool execution, LLM, provider or cost was involved.

| Source-clock metric | Frozen baseline | Candidate |
| --- | ---: | ---: |
| Premature end during 84 authored gaps | 48 | 18 |
| Retained full originally-cut continuation (exact suffix after real ASR stop) | — | 30/30 |
| Newly introduced cutoff | — | 0 |
| Missing finish across 132 trials | 0 | 0 |
| Complete-turn source-end-to-suggestion median (48 deliberately varied cases) | 1,160 ms | 1,560 ms |
| Complete-turn maximum | 1,980 ms | 1,980 ms |

The median change in this equal-weight edge-case corpus is explained by
only the six elliptical complete “Could you please?” trials moving from
ordinary to extended patience (+800 ms); the other 42 completed turns had
identical timing. This is a deliberate latency/continuity tradeoff; it is
not a measured median for ordinary participant speech. All 30 recovered
suffixes matched their authored suffix token-by-token in the stopped
recognition, e.g. “let me know if **Thursday works for Joe**”. Both policies
made exactly the same explicit-500-ms decisions on all 132 traces.

Remaining early finishes include 6 cases where Vosk heard `unless` as
`less`, 6 with a complete-sounding first question, and 6 with a 2.3-second
gap beyond the default extended wait. We do not guess or rewrite “less”
to “unless” to make an endpoint benchmark pass. The alternative of removing
the extra hold from apparently complete questions ending in a preposition
made 11 new early endings on matched continuations, so that shortcut is
rejected. It is a useful negative result: “What is that for?” can be the
beginning of a longer turn, not necessarily its end.

Raw ignored report: `.vance/asr-endpoint-matched-20261126/report.json`;
additive actual-stopped-transcript grading:
`.vance/asr-endpoint-matched-20261126/summary-regraded.json`. Candidate
policy source SHA256 in the report:
`73b4ac0e931879961bff1cd0c48b4d9c9a9ee047fdaa5878ae0f32593fc563a6`.
The original report remains unchanged. Re-run from the repository root:

```powershell
$env:PYTHONPATH = 'prototype;ops'
& .vance/activity-env/Scripts/python.exe ops/probe_asr_endpoint_quality.py --output .vance/asr-endpoint-new --variants clean quiet noise
```

Focused checks include the actual authenticated endpoint transport and
pure probe grading. Run them without a model or browser:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
& .venv/Scripts/python.exe -m unittest -q test_pilot_voice_endpoint test_asr_endpoint_probe
```

## Actual Chromium capture and persisted turn

`ops/probe_asr_endpoint_browser.py` then compared the same two policy
implementations in eight real muted Chromium fake-microphone sessions
(four matched inputs, each policy separately). It loaded the frozen staged
Studio's production HTML, controller, AudioWorklet, authenticated loopback
WebSocket and local Vosk; only the policy and isolated fixture response were
substituted. The browser's actual RMS/silence and capture logic were used,
not the source-clock replay's annotated silence. The final transcript
arrived through the normal decoder flush and was written as the user turn
in a disposable account journal. Each journal's user text matched the
actual final browser transcript exactly. Zero external requests, tasks,
model calls or provider credentials; all sessions/recognizers closed.

| Identical synthetic input | Frozen baseline final | Candidate final |
| --- | --- | --- |
| Ordinary finished question | what time is the meeting | what time is the meeting |
| Conditional request, 1.45s artificial gap | let me know if | let me know if thursday works for joe |
| Polite request, 1.45s artificial gap | could you please | could you please send me the calendar summary |
| Existing hesitant phrase, 1.45s artificial gap | i was thinking about friday | i was thinking about friday |

The control-case browser capture-start-to-finish observations were
3,262.4/3,266.7 ms (ordinary), 5,538.9/5,560.7 ms (existing hesitation),
baseline/candidate respectively. These include captured speech and lead
silence, not end-of-speech or first-intelligible playback latency; n=1 per
case/policy. The two recovered turns are longer because the user's full
authored continuation is now captured. No physical hearing test occurred.

The first concurrent native attempt failed closed with
`capture-recognition-backlog`; its record is preserved at
`.vance/asr-endpoint-chrome-20261126/failure.json`. Once the offline decode
benchmark finished, a separate retry passed all eight. CPU contention is
a plausible explanation, not a proven cause. Do not widen capture queues
or remove the fail-closed behavior based on this observation. The passing
report includes exact asset/policy hashes and cleanup evidence:
`.vance/asr-endpoint-chrome-retry-20261126/report.json`.

```powershell
$env:PYTHONPATH = 'prototype;ops'
& .vance/activity-env/Scripts/python.exe ops/probe_asr_endpoint_browser.py --corpus .vance/asr-endpoint-matched-20261126 --output .vance/asr-endpoint-chrome-new
```

For the recorded run, `prototype` in `PYTHONPATH` instead referred to the
already extracted staged Studio source snapshot; this isolated the browser
assets from concurrent edits. The probe records the actual hashes of the
imported browser assets, so a later run can identify its own source exactly.

## Acoustic cadence experiment not promoted

The previous isolated local Silero acoustic cadence experiment found all six
expected repeated-pause suggestions and 21/24 true negative fixture cases,
but it falsely adapted in all three unflagged synchronized mixed-source
cases (30 trials total). Ordinary mono capture cannot establish speaker
count or reliably admit a source as single. The isolated adapter, tests and
probe therefore remain untracked experiments, not a new enabled Studio
capability. The prior report is preserved at
`.vance/local-acoustic-cadence-fixtures-final.json`. No inference of speaker
identity or internal emotion is claimed, and no owner audio was recorded.

This result and the lexical hold address only the timing boundary. Human
listening/comfort, physical interruption, spontaneous speech/noisy-room
evaluation, actual phone calls and the independent live Hume gates remain
open. Neither synthetic source-clock decisions nor automated transport
tests show how the user feels about the conversation.
