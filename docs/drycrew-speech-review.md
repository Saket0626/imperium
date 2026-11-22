# Shared-room speech review in the dry-crew analog

## Retire in-flight phone media when context changes

The streaming host checks the saved context before admitting a media
packet and on idle socket ticks. A context switch retires the old
recognition, readback, queued reply, expression capture and clock prompt.
The host clears carrier playback if audio was submitted. An open utterance
or returned playback needs the existing 720 ms quiet boundary before
capture resumes in the new context. An idle switch drops the prior
buffer and the single resampler overlap pair, then accepts fresh speech on
the same authenticated call. Priority mute and shared-room review still
retire the carrier session and require a fresh call.

In three signed local loopback cases, the previous package kept feeding an
old utterance, attached earlier buffered samples to a new utterance, and
left the last submitted playback packet without a clear on an idle socket.
The updated cases fed recognition only in the new context, discarded the
old buffer and submitted one context-related clear. The caller could ask
a fresh question on the same connection. The only saved spoken turn in the
open-utterance case was that question. Clearing finished playback left
separately queued external work unchanged.

A paired signed loopback with local Vosk and Windows SAPI replayed identical
synthetic input through the previous and current wheels. Each run processed
four turns, corrected a proposed appointment, produced one Calendar fixture
write after exact SMS approval, and returned the verified result. Four of
five openings were recognizable from the returned packets in both runs.
The first review was interrupted before the grader had enough words.

| Loopback observable | Previous wheel | Current wheel |
| --- | ---: | ---: |
| Clock reply, speech end to first recognized word packet | 1,178 ms | 1,069 ms |
| Estimated interruption onset to clear, two events | 623, 723 ms | 600, 691 ms |
| Maximum local media lag | 43 ms | 58 ms |

Each build ran once. The clears still exceeded the 300 ms lab target.
These measurements end at VANCE's socket. Carrier playback stop and what a
caller hears require a live listening test.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-context-switch
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/phone-context-switch/*.whl).FullName
$parser = (Resolve-Path .vance/mac-typedstream).Path
$env:PYTHONPATH = "$wheel;prototype/tests;ops;$parser"
& $python -m unittest -q -k phone_context_switch -k phone_analysis_cannot -k playback_clear_filters test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_context_handoff test_pilot_company_controls test_pilot_voice_contention test_pilot_local_voice test_pilot_voice_analysis test_pilot_twilio_media test_pilot_voice_interruption
& $python -m unittest -q test_pilot_privacy test_pilot_bandwidth_integration test_pilot_presence test_pilot_revisions test_pilot_sms_parts
foreach ($build in 'expression-context', 'phone-context-switch') {
    $artifact = (Get-Item ".vance/wheels/$build/*.whl").FullName
    $env:PYTHONPATH = "$artifact;prototype/tests;ops"
    & $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
}
```

The wheel matched all 158 runtime files. All 600 distinct packaged tests
passed, including 167 in the phone group, 216 in the voice and context
group and 217 in the action and privacy group. Six focused tests passed
four packaged runs. Ruff, targeted mypy, compilation and dependency
checks passed.

Spending was $0 and the owner runtime stayed disabled. Physical listening
and a live owner carrier call remain open. Confirm outbound access and
number eligibility on the existing Bandwidth trial using the saved 403
correlation before a new handset probe. Run details are indexed in
`.vance/phone-context-switch-evidence-index.json`.

## Require a fresh carrier call after mute or shared-room review

Applying priority mute or selecting `drycrew` expires that account's
existing carrier call sessions in the same transaction as the policy
change. Resume and later context selection leave those call IDs expired.
Carrier callbacks can no longer add speech from those calls to the
conversation. The transcript transaction requires a live session even
when an earlier callback check succeeded. A new call with a fresh PIN
can proceed once the current policy permits speech.

Three local regressions reproduced the gap on `1ecc397`. The prior package
admitted a Twilio callback after mute and resume, returned a poll for a
delayed Bandwidth `Company offline` transcript after changing from
`drycrew` to `habitat` and reopening the service, and accepted a transcript
when given a stale successful session check. The updated fixtures left the
Habitat link unchanged and stored no blocked speech. A fresh signed call
answered a short arithmetic question. The wheel passed 582 distinct tests.
All 158 runtime files matched source. The results and package hash are in
`.vance/retired-carrier-sessions-evidence-index.json`.

A separate read-only Bandwidth check returned HTTP 200 for the application,
the number in its associated location and the account product catalog.
Messaging settings, general number details and the location's SMS feature
still returned HTTP 403. The original journal hash matched and the saved
authenticated owner text was still present. The next live SMS gate is
confirmation of the minimum Build trial grant and SMS eligibility for the
existing number using the saved send correlation. No message or call was
placed. Spending was $0. Real carrier media needs handset verification.
[Build trial prerequisites](https://dev.bandwidth.com/docs/messaging/build-free-trial/).

```powershell
$python = './.venv/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/phone-capture-policy/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v -k gather_resume test_pilot_bandwidth_voice test_pilot_voice_service
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/retired-carrier-sessions
$wheel = (Get-Item .vance/wheels/retired-carrier-sessions/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -v -k gather_resume -k gather_capture_policy test_pilot_bandwidth_voice test_pilot_voice_service
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_context_handoff test_pilot_company_controls test_pilot_voice_contention test_pilot_local_voice test_pilot_voice_analysis test_pilot_twilio_media test_pilot_voice_interruption
& $python -m unittest -q test_pilot_privacy test_pilot_bandwidth_integration test_pilot_presence test_pilot_revisions test_pilot_sms_parts
.\ops\vance-local.ps1 -PilotArguments @('bandwidth-sms-access-check','aarav','--read-products')
```

## Apply the capture policy to carrier speech

The shared phone runtime checks the saved capture policy before opening a
call, accepting a PIN, admitting a speech callback or returning a reply.
Priority mute and the `drycrew` review requirement both block carrier
speech. Use the private browser to review a dry-crew transcript before
sending it. Authenticated text still works. The journal checks the same
policy inside the transaction that would persist carrier speech, using the
same snapshot as the capture generation.

The previous package produced a speech Gather after a valid PIN in the
shared room, returned a poll after a muted Bandwidth speech callback, and
allowed the Twilio speech route in `drycrew`. It also accepted a transcript
when a stale session check succeeded after mute. Four local regressions
cover those cases with authenticated fixture callbacks and a journal race.
Blocked speech produced no conversation turn, action or message send.
The wheel passed 579 distinct tests across the Bandwidth phone, voice
control, privacy and messaging suites. All 158 packaged runtime files
matched source. Commands, package identity and the replay report are
indexed in `.vance/phone-capture-policy-evidence-index.json`.

A packaged loopback call with local Vosk and Windows synthesis still
handled a mid-sentence Calendar correction, a clock question during the
tool wait, one approved fixture write for the corrected time and a
matching follow-up text. Four of five reply openings met the local
recognition check. The caller interrupted the remaining opening. The
warm clock's first verified word ended at about 1,069 ms, and the two
clear submissions followed estimated interruption onset by 622 ms and
711 ms. Both lab targets remain open in this run.

This check applies at the VANCE boundary. If a carrier is already gathering
speech under a previously issued response, it may transcribe before VANCE
refuses the callback. Carrier-side capture and physical playback timing
still need live verification. The owner runtime stayed disabled and the
fixtures cost $0.

```powershell
$python = './.venv/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/bandwidth-rejection-recovery/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v -k gather_capture_policy test_pilot_bandwidth_voice test_pilot_voice_service
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-capture-policy
$wheel = (Get-Item .vance/wheels/phone-capture-policy/*.whl).FullName
$env:PYTHONPATH = "$wheel;prototype/tests;ops"
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_context_handoff test_pilot_company_controls test_pilot_voice_contention test_pilot_local_voice test_pilot_voice_analysis test_pilot_twilio_media test_pilot_voice_interruption
& $python -m unittest -q test_pilot_privacy test_pilot_bandwidth_integration test_pilot_presence test_pilot_revisions test_pilot_sms_parts
./.vance/activity-env/Scripts/python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --analysis off --grade-openings --progress-audio-ms 1400 --endpoint-ms 720
```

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
