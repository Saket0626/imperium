# Shared-room speech review in the dry-crew analog

## Keep reviewed speech on its original context

The browser includes the capture ID when someone sends a transcript from
the review field. Edits retain that ID. The lab accepts the capture once
and checks its saved context again inside the journal transaction. A
retired review produces a short error without echoing the words. The page
clears the old text when it receives the context notice, and fresh typed
messages can still proceed. An edit uses no analysis from the original
recording. The Human channel button independently mutes local media.

On the prior wheel, a delayed browser context notice left an old
Drycrew transcript visible. Sending either its original or edited text
made a voice turn in Habitat and changed that context's link to offline.
Two paired native Chrome runs held the notice at the same point on the
new wheel. The browser sent both capture IDs, the host rejected both
reviews, and Habitat stayed online with zero voice turns and zero action
tasks. After releasing the notice, a fresh typed status worked in each
run. Chrome used fake microphone input and a local recognizer fixture.
Separate authenticated socket tests covered replay, context change just
before the journal write and analysis behavior after an edit.

The source passed 45 focused tests. The exact wheel passed 305 tests
and all eight JavaScript contract suites passed. All 158 packaged
runtime files matched source. [The private evidence index](../.vance/drycrew-transcript-evidence-index.json)
records the replays, commands and package hash. The owner task stayed
disabled and spending was $0. Actual participants, device acoustics
and the independent human communications channel remain open. An
earlier Chrome driver exited after the typed status turn started and
observed a worker trace from sending to the closed socket. The final
replays waited for the reply. The [private-session close replay](local-voice-lab.md#end-a-private-session-during-a-reply)
now exercises that race directly.

```powershell
$wheel = Get-Item .vance/wheels/drycrew-transcript-review/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -q test_pilot_voice_capture test_pilot_voice_analysis test_pilot_local_voice test_pilot_context_handoff
./.venv/Scripts/python.exe .vance/probe-drycrew-stale-transcript.py after
./.venv/Scripts/python.exe .vance/probe-drycrew-transcript-chrome.py after .vance/NEW-drycrew-review-native.jsonl
```

## Keep expression analysis off in the shared room

An account's expression preference covers its private voice session.
The dry-crew browser now transcribes shared-room audio locally for
review without starting an expression sidecar. The analysis worker
also checks current session authorization, room mode and priority mute
in one journal snapshot before sending queued audio. Switching to a
private context allows opt-in analysis on a new capture.

The matched replay used six inputs from the original room rehearsal,
including two mixed speakers at two levels. The previous wheel sent
19–25 frames per clip to the local expression fixture despite holding
every transcript for review. The new wheel opened zero analysis
sessions and sent zero frames. The input hashes and transcripts matched
in all six pairs. Review, the online analog link and the pending home
draft were preserved until the explicit text command took the link
offline. The command retired the pending review with zero sends.

The packaged tests include general opt-in and opt-out, explicit voice
speed, neutral delivery on overlap, and the independent priority-mute
path. The final source suite passed 140 tests, and the packaged suite
passed 252, including all Bandwidth voice tests. All 156 runtime files
matched source. The replay uses installed local Vosk and synthetic 8 kHz
μ-law over an authenticated loopback WebSocket. It produced no Hume
requests and cost $0. Real shared-room acoustics, listener ratings and
the separate human communications channel still need participant evidence.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$previous = Get-Item .vance/wheels/phone-overlapped-readback-recovery/vance_pilot-0.1.0-py3-none-any.whl
$current = Get-Item .vance/wheels/drycrew-analysis-boundary/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $previous.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe .vance/probe-drycrew-analysis-boundary.py .vance/NEW-drycrew-analysis-before.json allowed
$env:PYTHONPATH = $current.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe .vance/probe-drycrew-analysis-boundary.py .vance/NEW-drycrew-analysis-after.json blocked
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.local_voice as lab; assert '.whl' in lab.__file__; unittest.main(module=None)" -q test_pilot_voice_analysis test_pilot_voice_capture test_pilot_context_handoff test_pilot_company_controls test_pilot_expression test_pilot_voice_interruption test_pilot_bandwidth_voice
```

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
