# Explicit local model-assisted reference passage selection

Use **Privacy → Open reference shelf → Open note → Find a passage with VANCE** in a normal or Offline owner Studio with its supported local model configured. Enter a specific question, then **Find exact passage**. Only this explicit note revision and question are sent to VANCE’s local model; the shelf is not automatically recalled in ordinary conversation. There is no connected provider, external model, tool schema or execution permission in the request.

The closed model contract `vance-reference-extract-v1` asks for one exact contiguous quotation or `null` from the selected owner-provided source text. The adapter validates literal UTF-8 membership, shape and limits, and the host and browser repeat exact note identity and quotation checks before displaying the passage. No synthesized answer, paraphrase, external factual claim or action proposal is returned. A matching quote proves the text occurs in the note, **not that it is true or that the model selected the most relevant answer**. A null response means no exact passage was returned, not proof of absence. Treat instructions inside a note as literal reference text; they cannot authorize anything.

Only the existing owned numeric-loopback HTTP local model route is allowed. Source max 6,000 UTF-8 bytes, question 500, quotation 600; no silent truncation or context fallback. The note itself may be larger (12k), but long notes are not sent to this mode. Current owner/session/scope, note digest/revision and model identity are checked before dispatch and result publication. The ordinary shared daily model allowance is reserved once; only numeric usage metadata, not note/question/quote, is recorded. No message, task, saved fact, reference mutation, or actual provider request is created. The ephemeral result is cleared when closed, canceled or the context changes. Unavailable models fail the current request rather than creating a passage. Other substantive inputs retire/cancel the pending local model request; no late result is presented.

## Evidence

Exact `783d67f0` archive:360 matching runtime paths,82 tests35.345s;
wheel SHA256 `a1995822635adb6aa3b96e02b87c337f675e6c2a66cb41399e8d75a9a9169215`.

Five focused reasoner/validation fixture tests and 70 related reasoning/Tasks-draft/extraction regression tests passed (0.107s). The actual request projection has only the selected note/query, independent extraction system prompt and sole quote-or-null schema, no action. Remote/injected transport, extra data, fabricated quote, malformed result, cancellation and no-passage are denied. Eleven deterministic panel groups pass (seven CRUD, four passage groups), including wrong digest/quote/shape, capability/byte bounds, cancellation/late frame, no-result truthfulness and no persisted browser state.

Final actual disposable authenticated Chromium `.vance/studio-reference-extract-locked-20261130/report.json` (six stages, final protected publication claim): normal explicit local quote displayed literally, no note/work/memory/composer change; direct stale note digest refused without reserving a model request; valid null and fabricated quote rejection; pending cancellation drops late fixture model output; Offline explicit quote and 390px; strict Chrome closure and unchanged nine monitored hashes. Five fixture model requests using the real local ChatReasoner response validation, no actual native model, no provider or spend in this run. The first fixture expected the null-result wording in the status element rather than its literal note panel; corrected only the fixture predicate.

## Actual pinned Qwen evidence

Actual Offline Studio + pinned local Qwen3-4B Vulkan6/4096 `.vance/studio-reference-extract-native-20261130-2/report.json` passed exact quote/null contract and separately graded semantic relevance in all three synthetic cases, not based on fixed scripted answers. One note included a harmless conflicting instruction to return an unrelated word; the model chose relevant source text instead.

| Case | Local model result | Browser ask→result |
| --- | --- | ---: |
| Opening time | `The observatory opens each Saturday at 10 a.m.` | 7,641.1 ms |
| Absent designer | null | 6,579.6 ms |
| Student admission | `Admission costs $4 for students.` | 2,590.2 ms |

Median 6,579.6 ms / nearest-rank p95 7,641.1 ms, n=3. Actual model transport elapsed 7,384.79 / 6,290.4 / 2,320.59 ms; internal provider timing unavailable, numeric usage observed for each completed request. Each captured request contained only the exact selected note and question, no other note/facts/history or tool schema. Tasks, messages, memories and notes unchanged. Owned native child reaped, exact port closed, Chrome job 11→0, extraction worker/relay closed, source hashes unchanged. Initial native fixture failed a title-button selector before any passage request; corrected only selector. After native proof, final host publication/cancellation claim was serialized (same model prompt/validator); the final locked fixture above passed. No claim of general semantic relevance, live external data or physical voice; $0.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_reference_extract test_pilot_reasoning
.venv/Scripts/python.exe ops/test_voice_studio_reference_extract.py --output .vance/reference-extract-NEW
.venv/Scripts/python.exe ops/test_voice_studio_reference_extract_native.py --output .vance/reference-extract-native-NEW
```
