# Voice timing around an approved Calendar read

The follow-up [compact planning comparison](compact-planning-comparison.md)
adds a saved-result regression and binds task IDs to the authenticated owner turn.

The browser voice lab now measures saved work lookups separately from inference
and proposal writing. Both the explicit `Work status <id>` command and the
model's `task.status` selection report `tool_state: saved-status-read` with the
duration of the local lookup using the performance counter. The browser exports
the bounded numeric duration.
It keeps receipt contents in the existing activity view. A saved status lookup
never calls Calendar or changes the task. The Calendar worker's request duration
is measured independently using its usage journal.

## Scenario

An authenticated loopback session uses real Vosk on generated speech. Two
greetings reuse the same audio as the previous model replay. The owner asks about
availability from 8 AM to noon. The host binds the request to November 17, 2026,
in America/Chicago and produces an exact proposal for the primary calendar.
The proposal stays pending, with zero attempts, until a synthetic SMS adapter
supplies the exact approval. The production worker calls the production Google
connector, whose HTTP session is replaced by an in-memory Calendar fixture.

The fixture holds the Calendar response while the same voice session asks for
work status using typed input. The reply reflects the running task with no
verified result. After release, a spoken follow-up asks what the check found.
The result comes from the saved receipt and covers a 9–10 AM busy interval. The
matching follow-up text is submitted only to the SMS fixture. Replaying the
same inbound approval yields a duplicate receipt and one Calendar request.
Generated reply WAVs are retained without playback. The voice journal contains
zero acknowledged audio and retains no unplayed text.

The fixture planner passed 14 checks across five turns. Two earlier attempts
exposed errors in the experiment's checks. The expected Calendar payload omitted
the connector's `calendarExpansionMax` field, and the playback check initially
counted SMS assistant messages as voice history. The corrected run compares the
full Calendar payload and checks voice-specific durable history.

Two later audio replays against the final guard stopped at the cold greeting
with a recognition backlog, including one after the regression had exited.
Both failures are retained. The final text fixture passed all 14 workflow checks
with the same transcripts and the revised guard and status timing.

In that fixture run the proposal appeared 291.183 ms after Finish. The typed
status reply arrived after 91.653 ms while the connector was still held open.
The Calendar worker recorded 156 ms at its connector boundary, including the
intentional hold. The spoken follow-up returned text 242.296 ms after Finish.
These are individual observations from a fixture planner. The deliberate hold
makes the ordering testable and supplies no estimate of real provider latency.

## Actual local model attempts

The first owned speech run reached HTTP readiness in 7.703 seconds. Its first
greeting hit the 60-second inference deadline before a reply fragment. It stopped
before the Calendar request. The next owned speech run reached model transport
readiness in 11.688 seconds. Vosk preparation reported unavailable and the run
stopped before intake. The cause of the preparation failure was not captured.

The text fallback uses the same synthetic transcripts with the same approved
fixture workflow through the authenticated voice connection. It bypasses audio
capture explicitly. The first text fallback run retained a 60-second cold
timeout and observed the native slot processing for about 41 seconds afterward.
A harness bug counted reconciliation against the next reply's receive budget.
Its early disconnect interrupted the second inference observation. The corrected
driver waits for the slot to return idle before submitting another turn.

The corrected text run retained a cold timeout and waited a further 13.2 seconds
for observed idle. It then completed the warm greeting and proposed the exact
Calendar read. Approval, running status, the one fixture read and the verified
receipt all passed their checks. The subsequent natural result turn failed its
grounding check. The model paraphrased an earlier receipt in the conversation as
an actionless result and skipped `task.status`. The test stopped before the
follow-up SMS replay check, which the fixture planner completed independently.

| Turn or stage | Elapsed in the corrected text run |
| --- | --- |
| Cold greeting, timeout | 60.401 s from submission to error |
| Warm greeting | 52.519 s to reply, with 46.229 s prompt evaluation |
| Calendar proposal | 25.628 s to reply, with 7.593 s prompt evaluation and 16.165 s generation |
| Status while the fixture read was running | 387.984 ms to reply, including 25.833 ms for the saved lookup |
| Calendar worker | 688 ms through the connector, including the intentional hold |
| Natural result, grounding failure | 34.756 s to reply, with 14.922 s prompt evaluation and 19.206 s generation |

Each row is one observation. The warm greeting had 3,113 input tokens and a
2,048-token cache hit. The earlier simpler greeting replay advertised only
local and internal capabilities. This suite includes connected tool definitions,
and host conditions were uncontrolled. The two runs cannot isolate an effect
size for adding tools. The Calendar plan's 64 output tokens also took materially
longer to generate than the greetings' 18 tokens.

The reply guard now withholds recognizable result claims such as “the calendar
check found” when they arrive as unverified model prose. An exact replay of the
captured reply passes through the archived guard and is withheld by the current
guard in both SMS and voice. A regression also keeps the current journal
uncertain while the same model output is withheld. Quoted linguistic examples
remain available. This is a targeted fallback. Natural result interpretation
still needs a model run that selects the authoritative lookup reliably.

All four native wrappers exit zero and close their port. Their archived source
hashes verify. The next work is to measure a smaller planning prompt against
the same exact-action and current-receipt cases, including natural result
phrasing, then repeat with audio preparation and actual speech. Batch B voice
and the full VANCE goal remain open.

## Verification

The initial timing change passed all 56 tests in 47.124 seconds. The suites exercise
work status under different account and context states, both status timing paths,
and the existing voice and benchmark contracts. Ruff, formatting and targeted
typing checks passed. The two affected status tests passed again after switching
the lookup timer to the performance counter. The final regression, including
the new result-claim case, passed all 57 tests in 367.074 seconds.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_reply_evidence test_pilot_status_benchmark test_pilot_voice_timing test_pilot_intake_settings test_pilot_context_handoff -q
```

The private experiment records fixture inputs, audio hashes, status and receipt
checks, per-turn timings, provider-shaped request data and the exact model run
source. `probe-voice-calendar.py` drives the sequence. The pinned local model
is owned by `profile-voice-calendar-native.py`. The only provider boundaries in
this scenario are fixtures, and total spending is $0.
