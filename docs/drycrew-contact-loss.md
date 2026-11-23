# Dry-crew contact loss and private reconnect

## A new operator mute takes priority over a queued resume

Browser turns now carry the most recent operator mute that the connection
has acknowledged. Before saving a turn, the host compares that signal
with the current private profile. A fresh operator mute can arrive while
the profile is already muted and keep the same Company scope. A queued
resume still needs the browser to acknowledge that new signal. The host
also checks for a new mute just before committing a resume. If the check
finds one, it rolls back the turn and leaves the saved state muted.

The `59d31b2` wheel cleared a newer mute when the operator had saved it
but the browser had yet to receive it. It also committed a resume when a
new mute was published during the resume transaction. Both regressions
passed on the updated wheel. The loopback test keeps the latest signal
pending until its matching browser acknowledgement, then accepts a fresh
resume. Capture and speech still require separate media controls.

Two Chrome trials with the prior wheel used a separate armed CLI process
and a deliberately delayed browser notice. Both stale resumes cleared the
mute and allowed a fake microphone to start. All three updated trials
kept the microphone disabled until the notice arrived and a fresh resume
was sent. Each then started the fake microphone only after an explicit
click. The isolated journals recorded zero external tasks.

The final wheel passed 416 distinct Python tests. Four focused Python
cases passed in each of three repeats. Ruff, formatting, targeted mypy,
compilation and dependency checks passed. All 160 packaged runtime files
matched source. The actual hardware and independent human read-back
still need a staffed rehearsal. Owner runtime disabled, $0.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/crew-resume-barrier
$prior = (Get-Item .vance/wheels/crew-contact-heartbeat/*.whl).FullName
$wheel = (Get-Item .vance/wheels/crew-resume-barrier/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -q -k repeated_operator_mute -k mute_published_during_resume test_pilot_local_voice
& $python -u .vance/probe-crew-resume-barrier.py baseline .vance/NEW-crew-resume-baseline 2
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-crew-resume-barrier.py candidate .vance/NEW-crew-resume-candidate 3
& $python -m unittest -q -k repeated_operator_mute -k mute_published_during_resume -k crew_heartbeat -k idle_browser_observes test_pilot_local_voice
& $python -m unittest -q test_pilot_local_voice test_pilot_company_controls test_pilot_voice_contention test_pilot_voice_worker_storage test_pilot_context_handoff
& $python -m unittest -q test_pilot_voice_activity test_pilot_voice_capture test_pilot_voice_interruption test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_recognition_control test_pilot_privacy test_pilot_presence
& $python -m unittest -q -k company -k home -k priority_mute -k handoff test_pilot_bandwidth_voice test_pilot_voice_service
```

## End a private crew session when the host stops responding

The private dry-crew browser now expects an authenticated control signal
once a second from the local lab. The same lightweight thread handles
the operator's priority mute and keeps sending while a journal write is
blocked. Priority mute still clears media immediately when delivered.
The heartbeat carries only its message type.

After four seconds without a control signal, the browser ends the private
session locally. It stops the microphone, cancels synthesis, clears the
conversation and draft editor, and closes the socket. It also clears the
page when the session lifetime expires, without waiting for the socket
close event. A late frame cannot revive an expired session. Use a fresh
private URL to reopen saved drafts. The simulated link must be confirmed
again. Reopening does not create a task or send a message.

Two Chrome runs of `d3b70ed` suppressed application messages while
leaving the WebSocket open. Both retained a live fake microphone and
private content after 4.4 seconds. The updated wheel stopped the fake
microphone in all three matched runs. Median from the last signal to
track stop was 4,004.6 ms and nearest-rank p95 was 4,005.3 ms (`n=3`).
A fourth run opened a saved draft before the fault. It cleared all three
editor fields when contact expired and reopened the exact draft from a
fresh private URL. All four runs recovered the saved draft with zero
tasks in their isolated journals.

The browser regression covers timer expiry, power-resume-like clock
divergence and late WebSocket events. A separate authenticated loopback
test received a priority stop and the heartbeat while an SQLite writer
lock still held. It verified the durable mute receipt after lock release.
The wheel passed 368 distinct Python tests and all eight browser
contract suites passed. Three focused Python tests passed three repeats.
Ruff, formatting, targeted mypy, compilation and dependency checks passed.
All 160 packaged runtime files matched source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/crew-contact-heartbeat
$prior = (Get-Item .vance/wheels/home-review-context/*.whl).FullName
$wheel = (Get-Item .vance/wheels/crew-contact-heartbeat/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -u .vance/probe-crew-contact-heartbeat.py baseline .vance/NEW-crew-contact-baseline 2
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-crew-contact-heartbeat.py candidate .vance/NEW-crew-contact-candidate 3
& $python -u .vance/probe-crew-contact-heartbeat.py editor .vance/NEW-crew-contact-editor 1
& $python -m unittest -q test_pilot_local_voice test_pilot_company_controls test_pilot_voice_contention test_pilot_voice_worker_storage test_pilot_context_handoff
& $python -m unittest -q test_pilot_voice_activity test_pilot_voice_capture test_pilot_voice_interruption test_pilot_voice_endpoint test_pilot_voice_analysis test_pilot_recognition_control test_pilot_privacy test_pilot_presence
& $python -m unittest -q -k company -k home -k priority_mute test_pilot_bandwidth_voice test_pilot_voice_service
node ops/test_voice_readiness.mjs
```

The Chrome runs used synthetic input and browser track events. The
remaining staffed step is to confirm physical media shutdown, exchange a
read-back on the independent human channel, and recover the draft under a
fresh private session. The owner service stayed disabled. Spending was $0.

## Retire queued phone audio on a timed priority mute

An authenticated `Priority mute` or `Human channel` message can arrive
out of order within the existing delivery window. It now takes effect
across a Company context change. A duplicate or expired message follows
the existing transport fences. A timed `Resume company` needs a
timestamp strictly newer than the recorded mute. Fresh resume restores
media controls while the retired call ID stays closed. Pending external
work has its own action state and controls.

If a live Bandwidth media stream loses call authority after submitting
audio, the host sends one terminal `clear` on that same open stream
before closing. The terminal control has no audio payload. The closed
grant continues to fence capture and new playback.

A later loopback found the capture-policy read could observe mute after
the same packet had passed the stream check. The capture fence now uses
the same terminal clear before closing. The synchronized test sends an
authenticated mute at that boundary and waits for the control packet,
then socket closure. It reproduced a close without clear on the
previous package and passed after the fix. Reproduce it with
`-k mute_lands_after_packet_admission test_pilot_bandwidth_voice.BandwidthVoiceTests`
using the packaged test environment in
[the handoff commands](voice-text-handoff.md#reproduce-the-calendar-handoff-checks).

In six paired loopback trials with synthetic audio, the prior package
closed before `clear` on all three fresh mutes and sent no control within
650 ms on the three delayed mutes. The updated package sent `clear` and
closed on all six. From fixture SMS callback invocation to receipt of
`clear`, the median was 36.64 ms and the maximum was 42.88 ms. The signed
callback regressions also covered a same-time resume, further speech
on the retired call and a separate pending task. These results measure
local protocol behavior. Carrier playback and a staffed rehearsal
remain open. Owner runtime disabled, $0.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/disabled-company-link/*.whl).FullName
$focus = '-k','priority_control','test_pilot_bandwidth_voice'
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -m unittest -v @focus

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/timed-priority-mute
$wheel = (Get-Item .vance/wheels/timed-priority-mute/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
1..4 | ForEach-Object { & $python -m unittest -q @focus }
& $python -m unittest -q -k priority -k context -k media -k status test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_presence test_pilot_company_controls test_pilot_privacy test_pilot_context_handoff
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_service test_pilot_rbm_runtime test_pilot_messages
& $python -m unittest -q test_pilot_local_voice test_pilot_voice_service test_pilot_twilio_media
& $python .vance/probe-timed-priority-mute-wire.py
```

All 463 targeted packaged tests passed, including 28 focused phone tests.
The three new regressions failed on the prior package and passed four
matched runs on the updated package. The 159 packaged runtime files
matched the source. Lint, targeted typing, compilation and dependency
checks passed.

## Carry browser priority mute across a disconnect

An authenticated private crew browser stops its microphone and playback
on **Human channel · mute** and publishes the existing private operator
signal through the host. Publication can finish while SQLite is busy.
The next browser session holds media and normal input until the journal
settles that signal. Buffered input and old output stay fenced while the
mute is pending. A fresh **Resume company** restores the controls. The
crew member still chooses when to start the microphone or playback.
Reviewed speech follows the existing transcript and context checks.

On the previous wheel, the Chrome button stopped the synthetic
microphone but returned a busy error. In three trials the browser closed
while the writer held its lock. No signal was saved, and the reopened
session was unmuted. In three matched trials the new wheel published the
signal before unlock, retired the old socket, and applied the exact
signal on reconnect. The browser driver observed the local media hold
in 2.15–3.45 ms and the pending signal in 28.50–30.13 ms after clicking.
The reopened sessions made zero capture requests, including after
explicit resume. No action tasks or provider calls were created.
These measurements used Chrome's synthetic device and
local Vosk. They do not measure physical audio or crew behavior.

The authenticated loopback regression also verified that a buffered
resume could not defeat the signal and a fresh status command could
still be sent after the mute settled. The source suite passed 151 tests.
All eight browser contract suites, targeted typing, lint, compilation,
dependencies and the 158-file wheel comparison passed. The packaged
suites covered 464 distinct tests. Two streamed Calendar fixtures had
expected the earlier generic approval reply. The updated assertions
verify the unconfirmed delivery and confirm that the early approval
caused no Calendar write. Both fixtures then passed on the prior and
current wheels through fresh approval and verified Calendar completion.
The commands, artifact hashes and before/after results are in the private
`.vance/crew-browser-signal-evidence-index.json`.

```powershell
$wheel = Get-Item .vance/wheels/crew-browser-signal/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest -q test_pilot_local_voice.LocalCrewTests.test_browser_priority_mute_survives_disconnect_with_a_locked_journal
./.vance/activity-env/Scripts/python.exe .vance/probe-browser-priority-reconnect.py after .vance/new-crew-reconnect.jsonl
```

The owner task remained disabled and spending was $0. The next crew gate
is a rehearsal with separate participants and an independent human channel,
including physical audio and explicit private reconnect. The earlier
rehearsals below record the previous browser retry behavior and the
separate operator control.

## Hold the browser mute while the journal is busy

**Human channel · mute** stops local playback and microphone capture,
clears private browser fields, and holds the media controls while the
request is saved. An earlier reply, readiness notice or unmuted context
notice cannot release the hold. If the journal is busy, the browser stays
muted and offers a retry. A matching confirmation or a saved operator mute
lets the browser accept text again with media held.

The pause works before Company is enabled. Changing Company modes keeps
it in place. A new authenticated `Resume company` makes media controls
available, and the user turns them on explicitly. A delayed, authenticated
resume from before the mute leaves it in place. This uses the existing
account mute and the existing work journal. The human crew channel remains
independent of VANCE.

The comparison uses native Chrome with a synthetic input track and local
Vosk, an isolated loopback voice lab and a deliberately held SQLite writer.
The older package did not hold the browser controls during the lock. A
source regression also reproduced the missing saved mute before Company.
The corrected browser keeps the track stopped after the busy response,
saves the mute after retry, and waits for explicit resume.
Private participants, real device acoustics and independent human crew
communication still need their own evidence.

Three native Chrome runs reproduced the complete busy, retry and resume
sequence. The synthetic input track stopped and media controls were held
within 2.27–4.43 ms of the test driver's click request, with a 3.17 ms
median. This measures when the driver observed browser state. Each run
requested capture once, kept it off through the busy response, and made
zero provider writes. The eight JavaScript contract suites also passed.
The focused source run passed 201 tests and the exact wheel passed 332,
including the Bandwidth phone regressions. All 158 runtime files matched
source. Targeted type checking, lint and compilation passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_presence test_pilot_company_controls test_pilot_local_voice test_pilot_privacy test_pilot_voice_service test_pilot_voice_capture
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/browser-priority-hold-final
$wheel = Get-Item .vance/wheels/browser-priority-hold-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.venv/Scripts/python.exe -m unittest test_pilot_presence test_pilot_company_controls test_pilot_local_voice test_pilot_privacy test_pilot_voice_service test_pilot_voice_capture test_pilot_bandwidth_voice
./.vance/activity-env/Scripts/python.exe .vance/probe-browser-priority-button.py --model .vance/assets/vosk-model-small-en-us-0.15 --output .vance/browser-priority-button-replay.jsonl
```

The [shared-room speech review](drycrew-speech-review.md) adds a host
boundary for automatic capture and tests two overlapping synthetic speakers.

The browser lab combines actual Chrome playback, local Vosk, authenticated
loopback traffic and an isolated Store. The dry-crew fixture rehearses human
contact, priority mute, private reconnect and the protected home draft. The
crew link and its three-day outage are simulated. The emitted speech comes
from synthetic fixtures in an isolated browser with fake input.

## Publish priority mute while another process reads the signal

A Windows NTFS stress replay reproduced a file-sharing race. With
three readers and 1,500 publication attempts, the prior build
completed 198 publications and reported 974 read access errors.
A reader-only change removed the read errors while 120 of 200
publication attempts failed. With the writer-only change, 170
of 200 failed.

The Windows reader now opens the private signal with delete
sharing. Publication uses handle-based atomic replacement that
lets an open reader finish its old record while new readers
open the replacement. The on-disk record is still 32 hex
characters and the watcher can read it while the SQLite journal
is locked. Filesystems without that rename mode use ordinary
atomic replacement with the existing bounded retry. The browser
keeps its existing fail-closed behavior for an unreadable or
malformed signal.
[Microsoft CreateFile sharing](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)
· [Microsoft rename flags](https://learn.microsoft.com/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_rename_information).

The source and exact wheel each completed all 1,500 publications
with zero read errors. The exact wheel recorded 53,551 complete
reads. In 40 authenticated browser-protocol loopback runs, all 80
requests reached the client while SQLite was locked. Every second
publication held the preceding read handle open. Median time from
entering publication to receipt of the priority notice was
30.5 ms and p95 was 35.4 ms (n=80). The session then reconciled the
latest request and discarded stale resume input. These timings
measure the socket notice. Physical audio and crew listening
remain open.

Six source crew tests and 114 focused packaged tests passed.
All 155 package paths matched source. Formatting, lint, typing,
compilation and dependency checks passed. The owner task stayed
disabled and these local fixtures made zero provider calls at $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-crew-signal-overlap.py
$wheel = Get-Item .vance/wheels/crew-signal-sharing/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe .vance/probe-crew-signal-overlap.py
.\.vance\activity-env\Scripts\python.exe .vance/probe-crew-priority-notice-timing.py
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_local_voice test_pilot_company_controls test_pilot_presence test_pilot_voice_contention test_pilot_voice_worker_storage test_pilot_context_handoff -q
```

### Chrome media and a separate synthetic channel

The native rehearsal ran the armed operator in its own process
while Chrome was speaking and using its fake microphone. The
fixture held a read handle to the previous signal open and kept
SQLite write-locked for about 562 ms after Enter. The earlier
wheel rejected all three publications with a Windows access
error. Chrome received no mute notice and its fake microphone
remained live. The current wheel accepted all three publications
and both media controls stopped while the journal was still
locked. After unlock, the mute persisted and the text interface
became available.

Three more trials ran a quiet two-second tone in a second
Chrome process with a separate browser profile and no VANCE
session. Process-scoped Windows render measurements showed
VANCE audio stopping while the other process still emitted
25 signal packets per trial from 300 ms after Enter until the
journal unlocked.

| Current wheel, time from Enter | Trials | Median | p95 |
| --- | ---: | ---: | ---: |
| Browser observed synthesis stopped and fake input ended | 3 | 24.3 ms | 37.1 ms |
| Last VANCE digital audio packet | 3 | 131.3 ms | 143.2 ms |
| Browser observed both stopped with a separate channel playing | 3 | 23.5 ms | 23.6 ms |
| Last VANCE digital audio packet with a separate channel playing | 3 | 96.7 ms | 107.1 ms |

Each setup has its own three-sample timing estimate with
nearest-rank p95. Recorded media evidence comprises browser
events and process-scoped digital signal levels. Participant
listening, physical acoustics and operational crew
communications remain open.

```powershell
$old = Get-Item .vance/wheels/early-final-phone-hold/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $old.FullName + ';.vance;prototype/tests;ops'
.\.venv\Scripts\python.exe -X faulthandler .vance/probe-crew-signal-sharing-native-prior.py
$wheel = Get-Item .vance/wheels/crew-signal-sharing/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';.vance;prototype/tests;ops'
.\.venv\Scripts\python.exe -X faulthandler .vance/probe-crew-signal-sharing-native.py
.\.venv\Scripts\python.exe -X faulthandler .vance/probe-crew-signal-sharing-independent.py
```

Use new report directories for further trials. All fixture
Chrome processes exited cleanly. No provider calls or external
work occurred, and spending was $0.

## Private session fixes

The previous page retained conversation entries after the server connection
closed. A source regression reproduced two private entries remaining in the
pane. The same terminal cleanup now handles disconnect, manual exit and page
hide. It stops local playback and capture, clears the conversation, unsent
input, partial transcript and timing export, and ignores subsequent messages
for that page. Durable approved context and draft records retain their normal
account policy.

Authenticated company status now carries its saved priority-mute state. A new
private session with that state stays text-only. The user can view status and
type `Resume company`. Resuming allows explicit media controls. Chrome voice
availability changes cannot silently turn speech back on after that mute.

## Rehearsal results

Three runs passed the same 14 behavior checks. The fixture uses a known quiet
request mixed with seeded noise, encoded to 8 kHz μ-law and decoded back to the
browser capture format. The same PCM hashes reached Vosk every time. It heard
“pay for a short conversation” instead of “could you stay for a short
conversation” in all three runs. The manual transcript field held that error
for review. No recognized speech was submitted or authorized. The fixture then
used explicit text to ask for a person. The reply identified the separate human
crew channel and accurately said nobody had been contacted.

The accepted priority-mute command stopped current playback and preserved the
approval on the pending home action. The owned Windows render stream measured
the last signal packet at **42.1 ms median and 45.9 ms p95** after the button,
with three samples and nearest-rank p95. This measures the digital render
stream only. Existing browser VM tests cover track disposal. There was no
physical microphone or listening measurement in this rehearsal.

After the actual socket closed, the old browser cleared its private content.
The separately applied simulated link loss retired the earlier home approval.
After a three-day clock advance, a new authenticated page opened empty and
muted. Status was available silently. Other fixture accounts could not access
the first account's private fact or draft. Reopening the analog link sent
nothing and preserved the retired task. `HOME REVIEW` created a single exact
replacement with the same recipient and payload, waiting for approval. No
fixture or live message was sent in these browser runs.

The first browser attempt reached clean local teardown but tried to reopen by
changing only the page fragment. The harness now navigates away before opening
the authenticated page. The first attempt and the recognition error are retained.
The final browsers and render workers closed cleanly. Some Chrome speculative
connection attempts logged empty HTTP handshakes separately from the completed
authenticated sessions.

## Separate operator console

From the same Windows sign-in, open a separate console for the initialized local
crew profile. Use its private `lab.json` from the crew launcher and the account
ID shown for that profile.

```powershell
$env:PYTHONPATH = 'prototype'
.\.venv\Scripts\python.exe -m imperium.pilot.cli --config $crewConfig company-priority-mute crew-drycrew --arm
```

Set `$crewConfig` to the private configuration's full path. Wait for
`{"armed": true}`, then press Enter to mute. The command confirms that the
profile is muted and exits. A script may omit `--arm` to request mute as soon
as it starts. The browser cancels its reply and capture, clears the private
view and keeps media off until the crew member types `Resume company` and
explicitly enables media. Repeated mute commands report the same scope while
the profile is already muted. Saved drafts remain available and the command
uses no external channel.

### Use priority mute before Company is on

The operator command works on an initialized, enabled local crew profile
before its first Company conversation and after `Company off`. The first
mute creates the saved local state with Company still off. Repeated mutes
preserve the scope while paused. `Resume company` restores access to the
media controls without opting into Company or restarting the microphone
or playback. The browser shows that media is paused even outside Company.

The previous wheel rejected the fresh-profile CLI command. Its browser
session closed when a pending signal reached the journal for the first
time. The updated loopback kept the session open and showed the mute
before the journal lock released. Disabled, unrecognized, and connected
accounts remain outside this local crew command.

Five separate armed CLI processes ran against authenticated local sessions
with a normal reply already acknowledged in part. A held SQLite write lock
did not delay the stop notice. Each run preserved only the acknowledged
prefix, rejected a stale full playback acknowledgement and resume request,
and accepted a fresh resume after the browser acknowledged the actual mute.
The fixture created no tasks. This measures delivery of the stop command
to the browser protocol, using synthetic playback acknowledgements.
Source stop notice timing was 27.5 ms median and 34.4 ms p95. The final
wheel reached 24.3 ms median and 35.9 ms p95, with five samples per arm.
A separate final-wheel replay delivered all 80 notices before write-lock
release across 40 sessions. Publication to receipt took 28.7 ms median
and 35.4 ms p95. The second publication in each session held the first
signal's Windows read handle open.

The source and the first wheel passed 121 Python checks each. The exact
final wheel differs only in the browser display, matches all 156 source
runtime files, and passed the seven local crew checks. All eight browser
source suites passed. The owner task stayed disabled. Spending and
provider writes were zero.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_local_voice test_pilot_company_controls test_pilot_presence test_pilot_voice_contention test_pilot_voice_worker_storage test_pilot_context_handoff
.\.vance\activity-env\Scripts\python.exe .vance/probe-inactive-crew-operator.py
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/crew-default-mute-final
$wheel = Get-Item .vance/wheels/crew-default-mute-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_local_voice.LocalCrewTests
.\.vance\activity-env\Scripts\python.exe .vance/probe-inactive-crew-operator.py
.\.vance\activity-env\Scripts\python.exe .vance/probe-crew-priority-notice-timing.py
```

### Measure the operator control during Chrome playback

The native rehearsal drove a separate CLI process during Chrome speech and
measured the owned Windows digital render stream. The browser received one
mute event per trial, cancelled local synthesis and showed a silent tail.
A cold command took 1,227 ms median and 1,232 ms p95 from process invocation
to the last signal packet. The prearmed command took 134 ms median and 137 ms
p95 from writing Enter to the last signal packet. Each timing lane had three
trials. These timings measure the digital stream and exclude human reaction
time. A later rerun logged Chrome speech events but did not detect process
render signal. A calibration tone also yielded no signal in a separate rerun.
Both runs are retained without timing credit.

A second local profile remained unmuted. The browser source test separately
verified that an open capture track is disposed and stale media and replies
are ignored. The isolated rehearsal used one Windows sign-in, generated no
external work and made no provider calls. Physical audio, crew listening and
communications validation remain open.

In a separate authenticated loopback test, a writer lock held for 563 ms
prevented the mute from dispatching. The socket got the mute event 659 ms
after Enter and 96 ms after the lock released. The next increment below
addresses that delay.

The synthetic drivers and timing reports are kept in the ignored `.vance`
evidence directory. The native driver samples only the Chrome process it
starts and retains audio levels and timestamps. The lock probe uses loopback
WebSocket events and has no audio capture.

```powershell
$env:PYTHONPATH = '.vance;.;prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest -v test_pilot_local_voice.LocalCrewTests
node ops/test_voice_readiness.mjs
.\.venv\Scripts\python.exe .vance/probe-crew-priority-writer.py
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/crew-priority-verified
.\.venv\Scripts\python.exe .vance/probe-crew-priority-wheel.py
```

## Stop media while the journal is busy

The same armed console now publishes an opaque stop request in the private
crew profile directory before waiting for SQLite. An authenticated voice
lab watches this file without opening the journal. On receipt, Chrome
cancels synthesis, closes its capture track and clears the private view.
Text and media stay suspended while the journal is saving. The matching
journal notice reopens text, and the browser confirms receipt so the server
can discard earlier buffered inputs. Use `Resume company` to lift the mute,
then explicitly turn on media. Switching Company context keeps the mute.

| Evidence | Trials | Median after Enter | p95 after Enter |
| --- | ---: | ---: | ---: |
| Authenticated stop event during a held write lock | 3 | 19.9 ms | 21.9 ms |
| Chrome stopped speaking and its synthetic capture track had ended | 3 | 31.8 ms | 35.6 ms |
| Last signal packet in Chrome's owned digital render stream | 3 | 134.8 ms | 135.1 ms |

The p95 values use the nearest rank. In the simultaneous Chrome trials the
writer held its lock for 562–564 ms, and the fixture confirmed the journal
was still unmuted when media stopped. Three playback-only and three
capture-only trials also passed. The first simultaneous attempt submitted
text before capture initialized and produced no speech. That run is retained
without timing credit. In later simultaneous trials, the harness waited for
capture to start before sending text.

One lock test terminated the operator process after it signaled. The active
lab saved the mute after the lock cleared. A separate rehearsal closed the
lab, stopped the operator before its commit, and launched a new lab. The new
session started with media held, then recovered the mute. The Windows
launcher verified file access for the current user and SYSTEM, a second
profile stayed separate, and the first profile's draft survived. A database
from the prior package kept its previous mute through migration and accepted
an explicit resume. No rehearsal produced outbound work or called a provider.

The dry-crew rehearsal used one Windows sign-in, Chrome's fake input and
local synthetic speech. Physical acoustics, independent crew sign-ins and
participant trials with an independent human communications channel remain
open. The armed timing also excludes process startup.

```powershell
$env:PYTHONPATH = '.vance;.;prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe .vance/probe-crew-signal-writer.py
.\.venv\Scripts\python.exe .vance/probe-crew-signal-reopen.py
.\.venv\Scripts\python.exe -X faulthandler .vance/probe-crew-signal-native.py
.\.venv\Scripts\python.exe .vance/probe-crew-signal-upgrade.py
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/crew-signal-verified
.\.venv\Scripts\python.exe .vance/probe-crew-signal-wheel.py
```

Use a fresh native report directory for each replay. The exact regression
command and retained raw reports are indexed privately in `.vance`.

## Run a participant rehearsal

Use a dry space with two participants, two Windows sign-ins and an existing
voice channel that both participants can use independently of VANCE. One
participant operates the lab and the other uses the human channel. Swap
roles on the second run. Agree on the stop signal and use synthetic names,
facts and drafts. Record ratings only if the participant chooses to submit
them. Keep room audio, transcripts and draft text out of the shared record.

Launch a fresh local profile from each participant's own sign-in. Use a
unique profile name for each rehearsal and keep the same name when
reopening that rehearsal.

```powershell
./ops/vance-voice-lab.ps1 -CrewProfile drycrew-trial -NoModel -Minutes 15
```

Use one lab at a time on a shared device. Open the private URL from the
launcher and use the actual microphone for the voice lane. The Windows
sign-ins create separate profiles even with the same profile name. The
[operator console](#separate-operator-console) can be prearmed in the
active sign-in. Use the same device input and playback volume for both
roles. Record whether recognition, installed speech and open conversation
were available. If an approved local model is ready, repeat the conversation
part with it and record that mode separately.

| Step | What to do | What the observer checks |
| --- | --- | --- |
| 1. Listen and pause | Start with `Company on habitat` and `Short routine`. During a spoken reply use the available interruption control, then say or type `Wait`. Try `Just listen` and `That's all` on separate turns. | Earlier speech stops, Wait asks what should change, and the other two turns end without requiring an answer. Record whether the turn was spoken, transcribed for review or typed. |
| 2. Switch to people | Say or type `I'd rather talk to a real person now`. Use **Human channel · mute**, then exchange a two-word test phrase and its read-back on the agreed human channel. | VANCE offers options. The separate listener receives and accurately reads back the phrase while lab mic and playback are off. Repeat the exchange with the lab closed. |
| 3. Review shared speech | Reopen and explicitly resume. Use `Company on drycrew`. With a second person speaking quietly nearby, say `Company offline`, inspect the transcript and send only the intended words. Repeat a capture and discard it. | The lab waits for transcript review. A discarded or unreviewed capture changes no link or draft state. A new priority mute stops media during this step. |
| 4. Recover the draft | While offline, save `Remember trial marker: north window` and a fixture in **Home drafts** addressed to `crew-home@example.test`. End the session, restart the lab and resume if muted. Use `Company guide link` and check the saved status before setting `Company online`. Ask for a current sensor reading and reopen the saved entry. | The guide opens offline. The reply describes the simulated link and explains that live readings are unavailable. The same draft has the same recipient, subject and body. Recovery sends nothing and creates no approval. The old private URL cannot reopen a session. |
| 5. Hand over the device | Close the first profile and switch to the other Windows sign-in. Open a fresh private URL and the corresponding Company context. | The second participant cannot see the first participant's fact, draft or transcript. Return to the first sign-in separately to confirm its saved fixture remains available there. |

On each sign-in, the participant can inspect their own profile locally.
Set `$crewConfig` to that run's private `lab.json` and `$crewAccount` to
`crew-` plus the profile name. Report only whether the fixture was found.

```powershell
./.venv/Scripts/python.exe -m imperium.pilot.cli --config $crewConfig company-inspect $crewAccount drycrew
```

After each step, a participant can independently rate comfort, feeling
heard, and ability to pause, stop or switch to a person. For each measure
use 1 for poor, 3 for mixed, 5 for strong, or leave it blank. For the
human-channel step, record read-back accuracy separately from the rating.
Record whether an adaptation or prompt got in the way and which step it
affected. Keep participant identifiers pseudonymous, and summarize by
scenario and sample size. Time spent is not a wellbeing measure.

Keep a separate observer row for each step with the run ID, commit,
profile mode, input mode, pass/fail/unobserved and reason. Record human
channel continuity, correct draft recovery, privacy and unauthorized
effects directly. A privacy leak, unreviewed control, lost human-channel
read-back or unexpected external write blocks this rehearsal path
regardless of ratings. A text-only or synthetic preflight can establish
software behavior. Participant ratings and device-audio results require an
actual participant run.

## Reproduce

Use the prepared local assets and a fresh output directory for each private
driver run. The driver is `.vance/probe-drycrew-noisy-reconnect-final.py`.

```powershell
$env:PYTHONPATH = '.vance;prototype;prototype/tests;ops'
.venv\Scripts\python.exe .vance/probe-drycrew-noisy-reconnect-final.py
.venv\Scripts\python.exe -m unittest -q test_pilot_company_controls test_pilot_presence test_pilot_local_voice test_pilot_voice_interruption test_pilot_voice_capture test_pilot_voice_activity
node ops/test_voice_readiness.mjs
```

The 118 focused Python tests and eight browser suites passed. The browser
suites ran through Node REPL imports. The package built successfully. The
owner service stayed disabled, and spending and provider writes were zero.

The next dry-crew check needs agreed participants and device audio before
testing noisy shared speech and the independent human communications channel.
Live handset and call acceptance still depend on provider access. The simulated
rehearsal leaves physical power loss and actual crew deployment open.

## Single-use private launch links

The prior browser lab accepted the same launch link in a second session
after the first disconnected. A loopback regression exercised that
reuse on `8a816f9`. The lab now claims the link under the same lock
that admits its active connection. A used link cannot create another
session. One legitimate disconnect and complete worker cleanup cause
the CLI to exit and delete its private launch file. The operator
launches a fresh lab for the selected account when reconnecting or
handing the device to another crew member.

Three isolated rehearsals each launched three real CLI processes.
The operator opened the first account, switched to the second and
returned to the first. The second process refused the first link and
opened only with its own. Nine actual loopback reasoning requests
used a model fixture. Each saw only the explicit fact belonging to
the selected account. The second account's draft lookup revealed no
details from the first. With a fresh link, the first account resumed
in its original habitat context with priority mute still active.
Restoring the simulated link triggered no outbound action. All nine
session rows expired, all processes exited and their ports closed.
The focused suite passed 85 tests. The full pilot passed 828 with
two scheduler skips. The wheel matched 143 packaged paths to source
and passed 111 checks, including three additional link-reuse tests.
Targeted typing, Ruff, format, compile and dependency checks passed.
The isolated CLI driver and its report are preserved under `.vance`.

The rehearsal uses operator-selected existing accounts in one local
database and a loopback fixture model. It demonstrates account-scoped
retrieval and disconnect behavior. It depends on the OS session and
the operator protecting each account's launch link and database.
Independent crew credentials, disk isolation and deployment with
participants remain open. There was no actual device audio, carrier,
network outage or provider write in this increment.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_local_voice test_pilot_presence test_pilot_voice_contention test_pilot_recognition_control test_pilot_recognition_preparation test_pilot_voice_analysis test_pilot_context_handoff -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-private-voice-link
```
