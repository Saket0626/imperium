# Exact wording-only draft time correction

The native benchmark (see [current-model-threads.md](current-model-threads.md)) found a successful otherwise routine literal correction taking 41.328 seconds with a near-complete prompt-cache miss. The new local path is intentionally only a document edit: an exact user-authorized edit of one unique literal AM/PM time in an immediately preceding, fully presented, explicitly no-send draft. This does not replace natural language responses or add model execution authority.

The host positively verifies an authenticated normal/offline owner Studio session, current account epoch and focus, bound journal order, acknowledgment of the complete previous displayed/spoken reply, explicit prior wording-only source and current no-send instruction, matching recipient/signature and unique old time. A material action/review link cannot take this path. Other times, recipients, mixed requests, lost context, truncated playback and ambiguous details do not silently alter text. At intake the positive exact case is bound as ordinary conversation rather than an action revision, so unrelated approved queued work is not cancelled. The response rechecks journal provenance and current generation. It preserves every other character of the previous draft and makes no model or provider call. It does not make any claims about actual scheduling or sending.

## Evidence

The actual pinned native report generated a draft for Lee (`10 AM`) signed Alex, then a corrected draft (`11 AM`) leaving all other wording intact. Replay uses that exact saved prior native output, authenticates a fresh disposable fixture session each time, fully acknowledges the previous text, and submits the original correction through the integrated normal turn routing. A model tripwire detects any additional inference; the provider fixture and action table remain empty. All three independent replays exactly matched the prior native correction, with two played-complete and one displayed-complete acknowledgments (simulated, not audio-listening evidence).

| Evidence | Time to completed text |
|---|---:|
| Actual prior native correction, n=1 | 41.328 s |
| New integrated replay, n=3 | 43.245, 47.276, 48.772 ms |
| Sample median / nearest-rank p95 | 47.276 / 48.772 ms |

No new native inference, outbound provider call or spend. This compares one difficult actual-natively-generated correction with repeatable fixture-based runtime replay of the exact same source transcript, not a general model speed claim or phone first-audio measurement. Report `.vance/draft-time-revision-native-source-replay-20261201/report.json`, SHA-256 `f428c38da5187a668b4e5d82103c497bab0beb7252ded13c6c5042c1dd9e0829`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_draft_time_revision test_benchmark_current_model_threads -q
.venv\Scripts\python.exe ops/replay_native_draft_time_revision.py --source .vance/current-model-threads-20261201-2/report.json --output .vance/draft-time-revision-reproduction
```

Eleven focused tests passed, including exact replacement, ambiguous/mixed inputs, full display and play, withheld partial acknowledgment, interposed context, action revision ownership, and preservation of the exact state, approval binding, deadline, digest and attempts of unrelated approved work. Ruff passed. The strict Company prompt candidate described in the native report is rejected and unchanged. The next quality task is expanding measured natural conversational grounding and cache/performance testing without undoing the authority separation.

### Actual owner Studio presentation proof

`.vance/studio-draft-time-revision-20261201/report.json`: source-pinned Chrome with the previous actual native draft replayed through the fixture reasoner, genuine full text-display receipt, same exact no-send correction, exact expected native-correction body, host reasoning/proposal time 55.752ms, no additional model/HTTP or action. Three stages, owned Chrome and fixture relay closed; actual screenshots. This corroborates the runtime lane rather than asserting a generic 735x native model speedup. Reproduce `python ops/test_voice_studio_draft_time_revision.py --chrome <existing Chrome> --source .vance/current-model-threads-20261201-2/report.json --output <new path>`.
