# Local speech tail grouping

This candidate reduces avoidable renderer restarts on a narrow set of ordinary short declarative sentences. It preserves the existing first speech request exactly, including the original-to-spoken Unicode offset map, then groups at most two adjacent later sentences when both have an explicit same-line sentence boundary and pass a closed plain-prose predicate. A pair is at most 100 original codepoints and 100 spoken codepoints; each original planned part is at most 60. These constraints are below the existing hard 180-codepoint renderer/source limit. The first chunk, actual text, punctuation and pronunciation guide map are never rewritten.

No grouping for questions, exclamations, paired or unmatched quotes, paragraphs/newlines, bullets, one-word emphases, colon/semicolon, dotted times, hard splits, conflicting/punctuated aliases or noncanonical spacing. The helper cannot authorize a speech request or acknowledge an unheard word. A stopped grouped native range retains only the prior fully drained original range, not inferred words inside the interrupted pair. This may result in a coarser conservative acknowledged prefix for the grouped tail than the former individual sentence boundaries.

Proposed integration is only at the current `speak` default local neural-stream route, after `useNeural` is known. Installed/system speech, non-default speed, optional whole-phrase buffering, Marius gain balancing, low-speed delivery, and work-status narration retain the unchanged planner; existing fallback remains unchanged. There is no new synthesis service, voice/model weight, permission, provider, or cost.

## Deterministic exact text / offset proof

`ops/test_voice_speech_tail_grouping.mjs` uses the actual production `speechChunks`, existing punctuation-boundary helper and the new candidate. V8 executed it successfully: 8 positive replies, exact ranges reduced **26 → 17**; 24 deliberate-break controls unchanged; 2 host alias expansion/compression cases; 507 generated combinations of mixed punctuation and Unicode with unchanged first range, exact concatenated spoken text and flattening of every original-offset map. Invalid offset plan passes through unchanged. This is not a speech or latency claim. Report `.vance/studio-tail-grouping-v8-20261201.json`; Node absent from PATH in this environment, exact exported suite was executed in V8 with source hashes.

## Native matched validation

`ops/test_voice_studio_tail_grouping_native.py` runs actual authenticated muted Chrome, real browser WS/media/worklet, pinned local George Pocket, and a disposable synthetic owner account. It uses two literal reply fixtures in counterbalanced baseline/candidate/candidate/baseline order, checking exact renderer input, original ranges, PCM/wire/worklet counts, full played receipts, and Stop after the first significant digital signal of the merged second range. There is no model inference, microphone, physical listener, provider or spending. Baseline and candidate use the same actual current `speak` code except the one narrow regrouping line; if not yet integrated, the browser injects that exact candidate locally only. Report records candidate runtime vs fixture-only injection and exact relevant source hashes. No raw PCM persisted.

Existing environment reproduction (do not start against a running owner's Studio or warm model):

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
node ops/test_voice_speech_tail_grouping.mjs
.\.venv\Scripts\python.exe ops/test_voice_studio_tail_grouping_native.py --output .vance/studio-tail-group-native-NEW
```

Initial proof `.vance/studio-tail-group-native-20261201/report.json` completed one matched pair before the expected second, work-status-style fixture literal failed its exact reply assertion (the mismatch suggests reply guarding but the returned text was not recorded); all owned Chrome, local relay, bank and native processes closed. The second fixture was changed to ordinary informational prose rather than weakening any guard. A separate rerun `.vance/studio-tail-group-native-20261201-2/report.json` hit an in-progress shared Calendar conversation integration mismatch (the caller supplied a not-yet-existent `require_fresh` keyword); it timed out cleanly with no measured pair and all owned components closed. The unrelated integration was fixed before rerun. These attempts are not passing matched suites.

### Complete actual matched result

`.vance/studio-tail-group-native-20261201-3/report.json`, SHA-256 `01b5dbc8cf067ad27506321d6b7dbbd66a574afc608e04d005cd319d96ad6310`: **complete** counterbalanced matched n=2; `candidate_is_runtime: false` explicitly means the exact proposed production `speak` line and helper were injected into the owned disposable browser, not yet deployed. All source hashes stayed unchanged. Every exact range completed, every native PCM count equals media/wire/worklet count, every range had a significant digital signal, every complete original reply had a full played receipt.

| Actual digital metric | Reply A: current | Reply A: candidate | Reply B: current | Reply B: candidate |
|---|---:|---:|---:|---:|
| Renderer requests | 5 | 3 | 3 | 2 |
| Submit → first significant PCM signal | 678.3 ms | 783.6 ms | 652.1 ms | 641.5 ms |
| Submit → complete worklet drain | 10,979.1 ms | 9,063.6 ms | 7,931.5 ms | 7,080.9 ms |
| Sum of measured range-finish → next-significant-signal gaps | 2,064.5 ms | 744.3 ms | 1,209.4 ms | 540.1 ms |
| Within-range underrun | 0 ms | 0 ms | 0 ms | 0 ms |

The candidate reduced digital full-drain time by 1,915.5 and 850.6 ms, respectively, and removed three of eight renderer requests across the pair set. First-signal timing worsened by 105.3 ms in A and improved by 10.6 ms in B; the first planned range was unchanged. No overall onset improvement is claimed. Actual Stop during the first merged tail range of a fresh A turn retained the prior exact first 21 codepoints and `interrupted` journal state, no complete ACK, exactly two native requests begun, no late continuation or claimed heard partial pair. Five literal fixture reply calls, no real model inference, no work or external provider effects, $0; the owned Chrome job, relay worker, local stock bank and native process closed (cleanup process return 1, port closed). The V8 proof report SHA-256 is `34aa6348af34b2441bc6c7f7a41f989df5159881ab41324630fd37d910f54392`.

This narrow candidate is acceptable for activation based on exact text/offset, lifecycle and both matched digital completion results. It does not prove acoustic quality, intelligibility, naturalness, p95/median performance at scale, physical hearing or live phone behavior. Human listening and real turn-taking studies remain necessary; the coarser conservative interrupted-tail receipt is an explicit tradeoff.

### Activated production-path smoke

The exact static helper, script and single guarded `speak` integration were activated for default-speed streaming stock Pocket only, excluding balanced/smooth and special pacing. Actual owned Chrome/Pocket `.vance/studio-tail-group-native-20261201-integrated/report.json` (SHA256 `52514ef024c7b127e4d7738c54b381148343fa48064d4d8bde2275033e0d4d9d`) exercised the shipped path without overriding `speak` or its helper: 3 exact ranges, first significant PCM 706.5ms, full digital drain 9297.1ms, aggregate gaps 794.3ms, zero underrun, positive full receipt. Actual Stop on merged second range retained prior exact 21 characters, no full ACK, two requests began; all owned Chrome, relay, bank and native processes closed. Two fixture replies, no model/provider/work or spend. Reproduce via existing harness with `--integrated-smoke` and a new output directory. This is a separate one-candidate production smoke, not a new matched comparison or a human naturalness claim. Later unrelated Calendar host edits did not change the speech helper or integration line.
