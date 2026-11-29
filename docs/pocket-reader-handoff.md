# Local expressive speech after an interruption

The exact Pocket adapter previously refused a new narration immediately if
its single reader slot was occupied. That remains correct while the old
consumer is live. But cancellation intentionally waits only 100 ms for the
reader thread to exit. A delayed retiring thread could still hold the slot
when a new corrected reply is ready; immediate `local-speech-busy` then
prevented its selected expressive voice from rendering.

In a controlled actual loopback HTTP fixture of the previous adapter,
the old synthetic PCM read completed while its owned cleanup was held.
Closing the old consumer and immediately requesting a different reply
returned `local-speech-busy` in 0.053 ms, with only one POST observed. The
same exact second reply rendered after manual cleanup release. This is a
reproduced reader-lifecycle race, not a measurement of how often real
native synthesis or an owner conversation suffers it.

## Small bounded handoff

The reader slot now tracks the owned reader's consumer cancellation and
terminal-exit events under a short lock. A new exact current request can
wait **at most 150 ms** for an already-retired reader. A genuinely live
reader remains fail-fast; the grace never queues behind live work. Recheck
current scope periodically (up to 25 ms while waiting) and after acquiring
the slot; stale work or a timeout cannot issue a new synthesis request. The
old selected voice and the new request's selected voice are separately
bound. There is no retry, new request before the old Python reader exits,
speech speculative generation, new dependency, raw audio storage, or
change to the authenticated exact-text/media authority and playback ACK.
The remote (local sidecar) computation after transport cancellation is not
inferred merely from the Python reader's exit. An unreleased slot beyond
the grace still yields the existing honest busy/fallback behavior.

Four new actual loopback adapter fixtures verify:

- a live reader is immediately busy (one POST), then a 50 ms held retired
  reader permits exactly one current corrected POST and exact closed PCM;
- timeout is bounded and never dispatches the waiting request;
- retirement while waiting and immediately after reservation never dispatch
  the stale request, and the slot remains reusable;
- later fresh rendering preserves exact text and bytes.

The new tests plus the existing exact media and stock-voice tests passed
11/11 in 8.261 seconds. The existing WebSocket negative-handshake path
printed expected connection-close diagnostics but passed. Ruff check and
format passed.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest -v test_pilot_local_speech_handoff test_pilot_local_speech test_pilot_pocket_stock_voices
.\.venv\Scripts\python.exe ops/probe_pocket_reader_handoff.py --output .vance/pocket-reader-handoff-NEW
```

## Actual pinned native probe (2026-11-30)

Exact `d6cd8e16` archive:357 matching runtime paths,14 tests7.081s,
wheel SHA256 `ad9f23a2b402839260cd710099a0ecb82e7339d5dd7525bcdc79b8e3d2789f5d`.
Separate broader source regression63 tests51.066s passed.

One existing pinned float32 Pocket process; real selected Alba stock voice;
a synthetic long utterance cancelled after its first frame; the original
transport then exited, but the test deliberately held only its Python
reader cleanup until a timer released it following the corrected request.
One subsequent real short render used the same production adapter and
selected stock. No browser, model reasoning, provider, actual owner input,
physical listener or spend. Exact source pins, verified installed assets,
two expected local adapter calls, and no external requests were checked.
PCM was bounded in RAM and not saved.

| Boundary / output | Observed |
| --- | ---: |
| Original first PCM | 232.79 ms |
| Original consumed samples before cancellation | 1,920 |
| Cancelled consumer return | 104.27 ms |
| Controlled reader release after new request began | 51.16 ms |
| Corrected first PCM | 243.21 ms |
| Corrected full render | 867.17 ms |
| Corrected exact sample count | 58,560 |
| Corrected peak | 19,743 |

The corrected clip's reconstructed WAV contained the exact native PCM,
24 kHz mono signed 16-bit, with a valid frame count; Alba's public embedding
was served once and reused. The owned sidecar handle exited (termination
return code 1) and its port and stock bank both closed. All exact pinned
source hashes matched, and the report completed true. Evidence:
`.vance/pocket-reader-handoff-20261130/report.json`.

This addresses continuity when the previous reader is retiring, not model
generation time, native intermittent producer underruns, acoustic stop time,
or natural observed interruption latency. A controlled 150 ms grace is not
a guarantee of improved human conversational timing. Real listening and
phone acceptance remain separate gates.
