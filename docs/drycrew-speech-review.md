# Shared-room speech review in the dry-crew analog

An authenticated browser session identifies the account. The room can still
include other speakers and the recognizer can still mishear a command. The
`drycrew` company context therefore requires explicit transcript review for
browser voice. This applies while the dry-crew context is active. Ordinary
private voice keeps its existing manual and experimental automatic controls.

## What the browser and server enforce

- The dry-crew browser disables automatic submission. Finish puts recognized
  speech in the editable input. The user can correct it, discard it or send it.
- The host applies the same rule at authenticated capture intake, with the
  current company generation read in the same query. A client requesting
  automatic submission still receives a transcript marked for review.
  A context change invalidates an older capture before it can submit a turn.
- While saved priority mute is active, the host refuses microphone capture.
  Authenticated text remains available for status and resume. Explicit
  speech-stop and external-action controls retain their separate behavior.

The comparison uses the actual loopback WebSocket, shipping packet decoder,
local Vosk and shared task journal. A first test on `67f2843` reproduced the
missing server review and muted-capture guards. The regression exercises both
without invoking an external provider.

## Synthetic room replay

Two installed Windows voices generated the fixtures. The first spoke
“Company offline.” The second spoke “We can sit here for a minute.” The
overlap cases mix the second voice 275 ms later at two levels with seeded
noise. All cases use the lab's 8 kHz μ-law path, paced in 20 ms packets.
The raw test client requested `auto` for every capture.

| Input | Repeats | Vosk transcript | Result |
| --- | ---: | --- | --- |
| Room command alone | 2 | `company offline` | Both held for review |
| Quieter overlapping voice | 2 | `company offline your for a minute` | Both held for review |
| Equal-level overlap | 2 | `company off lot here for a minute` | Both held for review |

All six captures leave the analog link online and the approved synthetic
home draft pending. They create no conversation turn from the raw audio.
An explicit text submission then takes the link offline and retires the
draft's unissued approval. No fixture or live provider send occurs. Priority
mute blocks a subsequent raw capture request and a typed status still works.
The run reports five end-to-end assertions plus the six per-capture checks.

Overlapping speech still produces recognition errors. This rehearsal measures
explicit review boundaries. Speaker identity, real room acoustics, handset
speech, and the independent human crew channel still need their own evidence.

## Reproduce and verify

The prepared synthetic launch file is `.vance/probe-drycrew-two-voice-review.py`.
Use a fresh report path for each repeat. The private index preserves the two
source WAVs, input digests, the pre-fix failure and the final replay.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe .vance/probe-drycrew-two-voice-review.py
.venv\Scripts\python.exe -m unittest -q test_pilot_voice_capture test_pilot_company_controls test_pilot_local_voice test_pilot_voice_intake_time test_pilot_voice_analysis test_pilot_voice_interruption test_pilot_presence
.venv\Scripts\python.exe -m mypy prototype/imperium/pilot/company_controls.py prototype/imperium/pilot/local_voice.py
```

All 126 focused Python tests and eight browser contract suites passed. Ruff,
typing, compilation, dependency and wheel checks passed. Owner service stayed
disabled. Spending and real provider writes were zero.
