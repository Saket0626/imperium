# Preserve decimals and explicit times during local speech

The original browser sentence planner split every period, including those
inside ordinary numbers and `a.m.`/`p.m.`. This could send different parts of
a single value to independent synthesis requests. The repaired planner
preserves the exact source text and punctuation, not a phonetic rewrite or
interpretation of time. It protects internal ASCII digit-dot-digit periods
(including version-like values) and recognizes an explicitly written
numeric hour 1–12, optional valid minutes, horizontal whitespace and dotted
AM/PM. The final meridiem dot remains a sentence boundary unless the
same-line clause clearly continues (lowercase following word, punctuation
or recognized zone label). A genuine terminal dot, unrelated uppercase
next sentence and line break still terminate the phrase. Ordinary
abbreviations, malformed times, URLs and ambiguous standalone markers keep
their previous behavior. No new pronunciation normalization, model call,
action authority, external operation or displayed wording.

The same sentence planner is used by legacy browser and current host-owned
pronunciation-alias paths. The 180-codepoint renderer and original-range
limits remain in force; a short matched numeric time plus dotted marker
stays together when possible at that boundary. Exact Unicode offsets,
UTF-16 playback mappings, alias atomicity and cumulative played-prefix
rules are unchanged. No speech chunk implies the entire reply was heard.

## Verification

Actual production JavaScript extracted and evaluated in V8: nine corrected
literals, 21 unchanged controls, 240 deterministic mixed punctuation/Unicode
inputs, exact reconstruction, both alias paths, complete original range
coverage and the unchanged bounded word/alias contract in
`ops/test_voice_chunk_boundaries.mjs`. These are deterministic source tests,
not listening evidence.

Actual muted Chromium, signed-in disposable owner Studio and pinned local
Pocket George rendered the same synthetic reply twice:

> The observation starts at 2:30 p.m. Central time. The reading is 3.14.

The first trial is a fixture-local restoration of the two former browser
planner operations; the second uses current production code. All other
renderer, host, text, authenticated media and exact receipt paths are the
same. A deterministic fixture supplies the literal, no actual model
inference. No microphone, carrier, real provider or owner data. The former
planner requested five fragmented ranges (`... p.`, `m.`, `Central time.`,
`... 3.`, `14.`). The repair requested two exact complete sentences.

| Actual measure | Former planner | Repaired planner |
| --- | ---: | ---: |
| Native synthesis requests | 5 | 2 |
| Typed submission → first rendered PCM signal | 4,074.60 ms | 2,747.20 ms |
| Reply received → first rendered PCM signal | 2,937.90 ms | 2,019.80 ms |
| Typed submission → final worklet drain | 24,614.20 ms | 15,647.50 ms |
| Worklet starvation across chunks | 7,674.67 ms | 6,405.33 ms |
| Exact native input concatenation, visible reply and full played receipt | Passed | Passed |

Each range was verified against its exact generation/start/end,
native PCM sample count, wire completion, browser worklet drain and
conservative full durable playback receipt. A third repaired turn was
stopped after the first rendered signal: one native media request started,
the session recorded `interrupted`, a conservative heard prefix of zero,
no complete playback acknowledgment and closed media. All three exact
fixture text replies had no work/action/provider effect. No raw PCM stored.
The actual comparison is **one pair, former-then-repaired**; timing can
vary with warmup and CPU load. This proves fewer native requests and exact
digital lifecycle for this text, not human hearing, intelligibility or a
general latency claim. Streaming starvation remains significant and the
subsecond first-audio target is not yet met.

Evidence: `.vance/studio-sentence-parts-native-20261130-2/report.json`,
SHA256 `36eb0aff08d1876751556b2120f2a6f25564f92d5132f907e094f524ae1cadba`.
Production and fixture source hashes unchanged during the matched run.
The owned Chromium job had 23 total and 13 active processes at cleanup,
then zero active with root wait result 0. The exact Pocket child exited,
its port closed, stock bank and relay port/worker closed. No spending.

The initial fixture at `.vance/studio-sentence-parts-native-20261130/`
failed before any measured turn when newly created Chromium's
`DevToolsActivePort` file was transiently locked on Windows. Its exact
browser job closed 11→0, Pocket child/port and relay/worker closed; no
measured rows. The shared test-only helper now polls the exact owned
profile's bounded, valid two-line endpoint file rather than treating mere
file existence as readiness. Absent, temporarily locked, incomplete,
malformed, oversized and invalid endpoint data remain unready; same
30-second startup deadline, no new browser or foreign endpoint discovery.
Four focused startup/cleanup fixture tests passed; no production cleanup
changes.

```powershell
# Node/V8 deterministic contracts (no browser or microphone)
node ops/test_voice_sentence_parts.mjs
node ops/test_voice_chunk_boundaries.mjs
# Exact actual local native fixture, only with cached pinned assets and
# no active owner/warm Studio; disposable synthetic audio, muted browser
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest ops.test_studio_fixture_process.BrowserStartupBoundaryTests ops.test_studio_fixture_process.BrowserCleanupBoundaryTests
.\.venv\Scripts\python.exe ops/test_voice_studio_sentence_parts_native.py --output .vance/<new-disposable-output>
```
