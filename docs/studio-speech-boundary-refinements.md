# Local speech: dotted initials, honorifics and closing punctuation

## Problem and bounded candidate

The local browser splits reply text into renderer ranges before actual Pocket or system voice playback. Existing protection for decimals and literal dotted AM/PM remains untouched. An ordinary sentence such as `Dr. Rao checked the U.S. forecast.` is still fragmented after `Dr.`, `U.` and `S.`. Matched prior native timing shows that independent requests can incur significant transport/producer delay; this slice does not assume every reduction guarantees better naturalness or first-audio latency.

`speech-boundary-refinements.js` proposes three additional strictly presentation-only operations:

- Protect internal literal ASCII dots in complete contiguous uppercase 2–6 letter initialisms and the two lowercase Latin forms `e.g.`/`i.e.`. Only suppress their final dot if the same-line clause visibly continues (a lowercase next word, or adjacent comma/semicolon/colon). Before uppercase next text, newline or end, retain the final sentence boundary. This intentionally leaves cases such as `U.S. National Weather Service` as two ranges rather than guessing the sentence continuation. Separate initials `A. B. C.`, malformed/address/URL-like adjacency and ordinary arbitrary lowercase abbreviations are unchanged.
- The small fixed title set `Mr.`, `Mrs.`, `Ms.`, `Dr.`, `Prof.` protects its dot only at a clear clause start or after a limited reference preposition/verb, and when an adjacent same-line title-cased name-like word follows. Sentence-start words, lone initials, all-uppercase next words and ambiguous context such as `became a Dr. Call someone` retain the original behavior. This recognizes only surface structure; it does not identify a person, resolve a contact or reinterpret an action. At the 180-codepoint hard range cap, title + name may still require separate requests.
- Pair opening/closing quotes, brackets and parentheses from the literal text. Immediately after an existing punctuation boundary, consume only positively paired closing delimiters and adjacent punctuation. No unmatched marker or following opening quote is attached. This avoids a trailing quote becoming an entire new renderer request and keeps the source closing punctuation with its actual preceding sentence. Closing curly apostrophe within a word is not treated as a delimiter; ASCII single quotes are deliberately excluded. Delimiter nesting and ASCII double quote pairing are conservative surface heuristics, not parsing of arbitrary markup or quoted speech.

No normalization, pronunciation rewrite, change to alias matching, Unicode receipt offsets, hard renderer/source bounds, playback/Stop behavior, provider selection, model reasoning, user preferences, durable audio or action authority. No new provider access or cost.

## Deterministic matched planner evidence

`ops/test_voice_boundary_refinements_candidate.mjs` extracts the actual planner from pinned Git baseline `22b154503a3e3ec6acc9e71b1ad7edbffb44925b`, adds the exact proposed three calls, and verifies the current source is that exact baseline or helper-integrated planner. This is an executable fixture, not actual audio. 25 target cases changed 71 to 42 renderer ranges (29 fewer); 32 controls retain exact ranges. 360 deterministic mixed/Unicode cases, four hard-cap cases, and old-browser/host-owned alias offsets all passed in the available V8 JavaScript runtime. Exact literal source concatenation, UTF-16 boundary maps, Unicode codepoint range continuity, partial alias nonacknowledgment, and 180-point source/spoken cap passed. Controls include punctuation terminal before uppercase next sentence, URLs and email-like tokens, newline, malformed marker, unchanged numeric/time rules and unmatched delimiters. No Node install was needed.

The browser integration is exactly to serve/load `speech-boundary-refinements.js` before `voice.js`, augment the existing `protectedDots` before sentence-part construction, precompute matched closers, and advance past those closers after the existing punctuation loop but before ordinary trailing whitespace. The old `speechChunks` and `speechLiteralTokens` code remain intact. The old standalone sentence-parts test must exercise its unaffected controls with the helper loaded; its formerly deliberate `Mr. Rao` and `Use e.g.` negative controls become the positive cases above. Do not silently test a different production path.

## Native evidence

`ops/test_voice_studio_boundary_refinements_native.py` compares the exact pinned previous `speechSentenceParts` code with the exact integrated helper candidate when present (or explicitly fixture-injected candidate when not yet present; report distinguishes them). A disposable owner fixture supplies the same short literal, `Dr. Rao checked the U.S. forecast. “Any questions?” I can explain.` No actual model, microphone, external work, paid provider or listener. One actual pinned local George Pocket process with muted Chrome exercises the current whole local host/HTTP/WS/worklet/playback chain. It checks exact source ranges and irreversible receipt state, validates native PCM samples equal browser wire/worklet drain, and interrupts a fresh candidate turn after its first significant digital signal. It records onset, total drain, underrun, and the sum of measured worklet-finish-to-next-significant-signal inter-range gaps. Measurements are not human audibility, acoustic quality, general speed superiority, or evidence that the speaker said any particular word.

Reproduce only with existing pinned assets and no active owner Studio/warm model:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
node ops/test_voice_boundary_refinements_candidate.mjs
.\.venv\Scripts\python.exe ops/test_voice_studio_boundary_refinements_native.py --output .vance/studio-boundary-refinements-NEW
```

### Actual matched result (integrated source)

All three deterministic V8 suites passed with current exact integrated helper: the 25/32/360 candidate suite, prior revised sentence/time suite (11 protected cases, 21 controls, 240 mixed), and all eight prior word/hard-cap/alias groups. Evidence `.vance/studio-boundary-refinements-v8-integrated.json`, SHA-256 `0af5dc45f95ed1ae1c5ffdc8d3e6239e97a8ab416e458d4891c7fc465704c0e0`. The old sentence and chunk source-test harnesses now load the actual production helper, not a test-only fake.

Actual muted Chromium and pinned native George Pocket completed one paired synthetic literal, baseline first then **actual integrated** refinement (`candidate_is_runtime: true`; exact prior sentence function restored in baseline-only disposable browser). The same local renderer, assets, owner host, actual authenticated media transport, worklet and durable receipt protocol ran in both trials. All exact source pins remained unchanged. Each native input matches its planned original range, every selected-voice PCM stream completed, native/wire/worklet sample counts matched, all ranges produced a significant digital signal, and the exact complete played receipt was persisted. The only changed input to the renderer was regrouping punctuation and literal text without rewriting any part of the reply.

| Actual matched digital metric | Prior sentence planner | Integrated refinement |
| --- | ---: | ---: |
| Synthesis requests | 6 | 3 |
| Submit → first significant PCM signal | 830.7 ms | 842.6 ms |
| Reply frame → first significant PCM signal | 656.3 ms | 754.1 ms |
| Submit → final worklet drain | 11,160.4 ms | 7,122.1 ms |
| Sum of previous-range finish → next significant signal gaps | 3,091.1 ms | 1,043.2 ms |
| Largest individual measured inter-range gap | 740.1 ms | 859.6 ms |
| Within-range underrun | 0 ms | 0 ms |

This single pair reduced total digital completion by 4,038.3 ms and aggregate measured inter-range gaps by 2,047.9 ms, with first-signal timing 11.9 ms slower and the largest individual gap 119.5 ms longer. Both first digital signals happened under one second on this fixture; neither proves intelligible audio within one second in actual conversation. It is not a counterbalanced latency benchmark, acoustic listening test, general voice smoothness claim or proof of literal word intelligibility. In particular no first-response improvement is claimed.

A third candidate turn stopped after the actual first digital signal: exactly one native request had started, media was closed, durable state `interrupted` with conservative heard prefix zero and no complete playback acknowledgement. Zero tasks, schedules, model inference or external HTTP/provider effects; three fixture literal reply calls only. Chrome owned job closed, native process exited (cleanup return code 1, loopback port closed), voice bank and relay ports/worker closed. No raw PCM files or spending.

Final evidence `.vance/studio-boundary-refinements-native-20261201/report.json` (complete true; source unchanged; SHA-256 `3aee39b2874f4207b98600d74c4a63b739b46fc5ebf08d3a937f990eb7905623`). The narrow default presentation repair is accepted based on exact contract and native lifecycle evidence, not on human sound quality. Human listening and representative cold/warm/phone comparisons remain open; original stationary-noise candidate remains rejected, unrelated acoustic-cadence work untouched.
