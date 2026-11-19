# Dry-crew contact loss and private reconnect

The subsequent [shared-room speech review](drycrew-speech-review.md) adds a host
boundary for automatic capture and tests two overlapping synthetic speakers.

The browser lab combines actual Chrome playback, local Vosk, authenticated
loopback traffic and an isolated Store. The dry-crew fixture rehearses human
contact, priority mute, private reconnect and the protected home draft. The
crew link and its three-day outage are simulated. The only emitted speech is
from synthetic fixtures in an isolated browser. No carrier or microphone is
used.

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
