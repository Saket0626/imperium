# Managed voice capture timing and spoken Calendar

The preceding [startup and voice checks](startup-canary-speech.md) reached
managed model readiness but stopped on recognizer preparation and then a stale
capture. This follow-up records timing on both sides of the local decoder and
reuses the same synthetic greeting and Calendar audio.

The recognition worker exposes the most recent media age at queue admission,
feed queue wait and completed host acknowledgment wait, with maxima for both
waits. These are in-memory observations. The existing sample timestamp still
determines whether a frame is fresh enough to decode. Queue limits, decode
ordering, interruption checks and cancellation still apply. On capture failure,
the lab saves one in-memory snapshot of the ingress and recognition stages before
cancelling. It keeps the fixed error code and numeric counters without keeping
audio, transcripts, or account identifiers in the snapshot.

A controlled unit test queues a fresh frame behind an unacknowledged result.
When the clock advances by 1,100 ms, acknowledgment releases the decoder and
the second frame is rejected. Both queue wait and acknowledgment wait show the
delay. The actual WebSocket integration test holds the decoder and separately
verifies that the failure snapshot contains the queue wait and produces no
history or model request. These prove the stale-frame mechanism under controlled
conditions.

## Initial managed trace

The first traced managed launch passed its startup proof in 134.937 s and
prepared the recognizer in 1.720 s. It completed both the greeting and the
Calendar proposal. The workflow harness stopped before approval because the
transcript contained `am` where the comparison expected `A M`. The next test
normalizes spacing in those meridiem tokens only for grading, and leaves the
actual transcript and exact action fields unchanged. The initial run retains
the mismatched check and the unapproved proposal in the fixture journal.

| Local stage | Median | p95 | Max | Samples |
| --- | ---: | ---: | ---: | ---: |
| Audio frame age at decode | 205 ms | 497 ms | 528 ms | 54 |
| Feed queue wait | 94 ms | 359 ms | 422 ms | 54 |
| Native feed time | 0 ms | 250 ms | 469 ms | 54 |
| Host acknowledgment wait | 31 ms | 62 ms | 125 ms | 56 |

These stages use the trace's Windows monotonic-clock resolution and nearest-rank
p95. The feed table excludes the ten preparation frames. The acknowledgment
table includes flushes. No stale dequeue occurred during this run, so these
figures leave the cause of the earlier intermittent managed failure unproven.

## Spoken Calendar replay

The corrected full-catalog run passed all 16 checks across four turns over an
authenticated loopback voice WebSocket. The managed startup proof took 138.938 s
from launch, and Vosk prepared in 1.479 s. All three prerecorded turns matched
their expected transcripts after grading the written meridiem spacing. The
running-status question was typed while the fixture connector held the read.

The proposal preserved the exact Calendar and 8 AM–noon window. The worker
waited until the fixture SMS approved that exact proposal. It issued one
Calendar read, reported pending work before the fixture released its response,
and saved the verified receipt. The result question used the current journal
and matched the follow-up fixture SMS. A duplicate approval caused no second
read. The voice journal retained no unplayed assistant reply. The recording is
synthetic input, and synthesis produced local WAV files without playback.

| Turn | Finish or submission to final transcript | Finish or submission to reply text | WAV synthesis |
| --- | ---: | ---: | ---: |
| Spoken greeting | 70.958 ms | 10.556 s | 13.073 ms |
| Spoken Calendar request | 408.862 ms | 19.771 s | 17.193 ms |
| Typed pending status | — | 198.012 ms | 9.740 ms |
| Spoken Calendar result | 143.864 ms | 26.508 s | 41.138 ms |

Each row is one sample. The read took 204.378 ms at the fixture connector,
including the intentional hold. The pending status reply used no model call.
Synthesis ran after collecting the turn replies. First intelligible audio and
acoustic Stop still require playback measurements.

Eighty feeds in the final trace remained within the one-second freshness
window. Feed queue wait measured 78.5 / 609 ms median/p95, peaking at 687 ms.
Audio was 181 / 719 ms old at decode, peaking at 794 ms. Native feed time was
0 / 235 ms with a 422 ms peak at the trace resolution. Host acknowledgment wait
was 31 / 63 ms, peaking at 141 ms across 83 feed and flush results. Host load and
case count differed between runs, so the table does not demonstrate a speedup.

The 53 baseline and 55 final source hashes matched the archives. The inputs
matched by PCM hash across both runs. The managed stacks shut down cleanly and
released the native port. No owner runtime activation, real provider writes or
spending occurred. The earlier stale trace remains part of the record.

## Verification and next step

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_recognition_worker test_pilot_recognition_control test_pilot_recognition_preparation test_pilot_voice_capture test_pilot_voice_endpoint test_pilot_voice_interruption test_pilot_local_voice test_pilot_voice_timing test_pilot_voice_activity -v
```

The 118 focused tests passed in 21.060 s. Ruff, formatting, targeted typing,
compilation and dependency checks passed. Private `managed-capture-timed-*` and
`managed-capture-calendar-spoken-*` archives preserve the two managed attempts,
stages, media hashes and fixture journals. Next exercise a spoken correction with
timing under phone-quality jitter and verify interruption on local playback.
Native handset messaging, actual calls, Hume and human listening, offline crew
and production-scale gates remain open.
