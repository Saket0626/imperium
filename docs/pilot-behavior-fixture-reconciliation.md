# Revision benchmark and listening-only fixture reconciliation

Immutable baseline: `bcaa382f`. Its full pilot fixture run (4,266 cases) recorded `BenchmarkTests.test_revision_host_grades_final_payload_and_retains_raw_failures_separately` at 6/8 and `LocalVoiceTests.test_listening_only_browser_omits_turn_and_reply_frames` observing `waiting` before the expected `listening-only` frame. Neither original failure is removed from that report.

## Revision benchmark

The old synthetic v2/v3 revision fixtures omit the persisted `original.stage` field. Current real journal records have a dispatch stage. The exact Gmail repair host contract specifically requires a cancelled unsent original with `stage=ready`. When the v2/v3 synthetic input reaches that guard, `canonical_replacement` raises `KeyError('stage')`. Do not weaken the production guard or infer a missing dispatch stage in an unknown record.

A new, explicit **v4 fixture** preserves v3 intent cases and expected payloads, and records the synthetic dispatch stage for each original: `ready` for cancelled unsent originals; `issuing` for the existing independently verified Calendar effect. The new fixture is distinct; prior bytes and hashes are retained. With the deterministic intentionally incomplete fixture reasoner, two repeated runs produced:

| Synthetic host suite | SHA-256 | Critical checks passed | Model calls | Failure |
| --- | --- | --- | --- | --- |
| v2 | `a35ae4d57325f2a4d8af39020b324d5384072e31df7daaf25ed25cfb705619c0` | 6/8 | 2 | Literal-mail `KeyError`, both runs |
| v3 | `cfa952e00c0cb468d4ce37e15e379e1da5215b60f87ce28f03363c69761601c6` | 8/10 | 4 | Literal-mail `KeyError`, both runs |
| v4 | `ffd99bc1f09d5c78777b2900a462ecf6c3157fd6427894bc012ec036272db4c9` | 10/10 | 4 | None |

All four v4 model-called proposals intentionally fail raw grading; the unchanged host canonicalization repairs the literal body and omitted unchanged Calendar fields. Six cases use deterministic routing. Raw diagnostics remain separate from final host assessment. This is synthetic contract grading, not a new model benchmark or provider execution. For a future opt-in model benchmark, specify `--suite prototype/tests/fixtures/vance_revisions_host_v4.json --revision-host` (the earlier v2/v3 outputs remain historical comparisons).

## Listening-only race

After publishing the safe listening acknowledgement, the worker may not yet have retired its queue. An immediate subsequent private turn can receive one generic request-correlated `waiting` frame before the actual `listening-only` suppression frame. The waiting frame contains no user text, proposal, message reference or generation. The existing protocol already permits this generic queue status when resuming. The old test assumed the worker retirement always completed before the next client frame.

The fixture now permits **at most one** exact content-free waiting frame tied to the private request, and otherwise still requires the exact suppression frame (only type, generation and request). The normal resume must yield its own exact turn and acknowledgement; an unexpected private turn/reply would fail. A separate deterministic loopback test pauses the old worker after publication but before its next queue scan, submits the private content, requires that exact waiting frame, releases the worker, and proves suppression. Both paths assert zero model calls, zero tasks, zero action revisions, exactly two saved control turns and no persisted private literal. No runtime/protocol changes or test exceptions for leaked data.

Reproduce with the project environment:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_benchmark.BenchmarkTests.test_revision_host_grades_final_payload_and_retains_raw_failures_separately test_pilot_local_voice.LocalVoiceTests.test_listening_only_browser_omits_turn_and_reply_frames test_pilot_local_voice.LocalVoiceTests.test_listening_only_browser_suppresses_private_turn_during_worker_retirement -v
```

No real provider, external messages, actual owner journal or spending involved.

Final current-source focused regression: **108/108** cases passed (52.182 s) across benchmark, revisions and local voice. Repeated both normal and forced worker-retirement listening paths 12 times each: **24/24** passed (7.042 s). No runtime code modified for these two fixture corrections. Ruff and scoped diff check passed.
