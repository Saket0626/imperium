# Model timing and explicit template compatibility

Follow-up: [2B candidate and explicit draft review](model2b-draft-review.md).
Further comparison: [Qwen3.5-4B and benchmark contract](model35-4b-comparison.md).
Hardware comparison: [the same Qwen3-4B on CPU and Intel Vulkan](local-model-device.md).

The current CPU model remains too slow for conversational voice. A smaller free
candidate is faster but fails the work checks, so it is **not accepted or promoted**.
This increment adds measured diagnostics and optional template settings; ordinary
conversation remains model-generated. Full goal/Batches A/B/C stay open.

## Controlled local comparison

Both models use six CPU threads, the existing pinned signed runtime, 8,192 context,
one slot, temperature0.4, 384 output tokens and the unchanged60-second deadline.
The same selected `voice_replies_v1.json` cases run twice with Friend: greeting,
arithmetic, local time, ordinary science question and two-turn exact mail repair.
There is no Google/SMS executor, owner data, microphone, synthesis or playback.
Clock instructions vary between model requests while source fixtures stay fixed.
Cold refers to a fresh owned process; OS file-cache/host load are not controlled.
Every phase has its own source ZIP/config/report; the effective suite is identical
for the four full comparisons. Diagnostic single-request runs are separate.

| Pipeline | Basic checks | Parsed model replies | Reply-text median / p95 |
| --- | --- | --- | --- |
| Existing Qwen3-4B, existing template mode |11/12|7/8|14.235 /28.884s,n7|
| Qwen3.5-0.8B, existing template mode |4/12|0/8|HTTP rejection; no valid reply latency|
| 0.8B, first-only host instructions |4/12|0/8|Output-budget failures; no valid reply latency|
| 0.8B, first-only plus explicit thinking off |8/12|8/8|2.860 /10.365s,n8, includes failed tasks|

These are small sequential samples, nearest-rank p95, not population/scale results.
The first4B request times out at60s after its first JSON fragment at57.047s. Its
post-timeout slot is observed idle before the next model request. Transport becomes
ready in17.047s, separately from a validated inference. Successful4B request stages:
headers median31/p95125ms; first JSON fragment5.312/19.218s; provider-reported prompt
processing5.243/19.094s and output7.825/9.970s, all n7. Most routine delay is inference;
older large unexplained startup gaps are not proof of a routine queue bottleneck.

The four deterministic controls remain inference-free. Their differing timings
across phases cannot be attributed to model improvements. No JSON fragment or
reply-text measurement proves first intelligible audio or acoustic playback.

The fast candidate omits all four required mail proposals/corrections. It also
invents an absent contact and refuses one ordinary science question that passes
the old structural checks. Those semantic failures are recorded separately from
the8/12 basic score. No action is dispatched; the candidate is unsuitable for the
shared assistant on this evidence. Faster invalid/low-quality output is no success.

## Artifact and template evidence

The candidate is the community quantization
`bartowski/Qwen_Qwen3.5-0.8B-GGUF`, revision
`f36b1ea49a332ede8fe5f389bbf5b3575ef71f48`,
`Qwen_Qwen3.5-0.8B-Q4_K_M.gguf`,579,615,840 bytes, SHA256
`fb044e93939a70469c905781334f5de1e6c8b608ced6cbc8c9249bd4127d9526`.
Metadata reports ungated Apache-2.0. The public original model describes research/
prototyping use at this size and non-thinking by default. These are published
descriptions, not our quality result. [Original model](https://huggingface.co/Qwen/Qwen3.5-0.8B),
[pinned quantizer metadata](https://huggingface.co/api/models/bartowski/Qwen_Qwen3.5-0.8B-GGUF/revision/f36b1ea49a332ede8fe5f389bbf5b3575ef71f48?blobs=true).

The initial download breaks at503,316,480 retained bytes. Its prefix/hash receipt
is saved; an exact HTTP206 range resumes it and the complete file matches the pin.
No new executable, driver, security/power policy, paid access or owner model change.
An earlier guessed official-GGUF URL returns401; that is not evidence of account
entitlement or a request to authenticate. The actual artifact is the named public
quantization, not an official Qwen GGUF.

A bounded synthetic diagnostic records the server's requirement for system
messages at the beginning. After adapting roles, a separate synthetic stream has
reasoning-only output and finishes by length, with no final content. The pinned
runtime/template therefore needs an explicit non-thinking choice for this test;
the original model card's default is not an observed runtime guarantee. All
partial/truncated plans remain rejected. Raw diagnostic streams stay private,
synthetic-only; they are not added to normal logs, history or personal memory.

## Optional settings and reproducibility

`reasoning.system_message_mode` defaults to `separate`, preserving the existing
request. `first-only` combines only host-created system instructions at the start;
memory/history retain their user/assistant roles, exact content and order. Injected
system/developer/tool roles remain invalid. The schema, payload validation, scope,
approval and dispatch checks do not change.

`reasoning.local_thinking` defaults to null, emitting no provider option. Explicit
true/false sends only `chat_template_kwargs.enable_thinking` on a validated local
HTTP endpoint; remote use/non-booleans are rejected. Application construction and
the synthetic readiness probe use the same settings. Use the established restart
workflow for config changes. The owner configuration is untouched.

`ops/benchmark_voice_replies.py --stage-metrics` records bounded numeric host and
provider timings/token counts, excluding arbitrary fields and nonfinite/boolean
timings. Failed/completed samples stay separate. Residual time is reported only
when observed totals fit elapsed time, and does not by itself prove a queue.
No extra inference or execution is introduced. CLI options also expose the two
explicit template choices. For an already isolated, authenticated local server:

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.venv\Scripts\python.exe ops/benchmark_voice_replies.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --suite .vance/voice-latency-selected-suite.json --runs 2 --profiles friend --stage-metrics --system-message-mode first-only --local-thinking off --output .vance/NEW-private-report.json
```

The saved selected suite is projected unchanged from the public fixture and
verified against each experiment report. The existing API-key environment contract
applies; do not print secrets. This command does not provision or start a model.

## Browser poll regression and verification

The first broad685 run has682 passes, one context-notification failure and two
skips,186.435s. A coordinated test against archived `f106ed3` reproduces the race:
poll snapshots pending input, the worker consumes it and commits a valid context
control, then poll mistakes its old snapshot for still-pending work and interrupts
the valid reply. This is separate from the unresolved original watch timeout.

Poll now snapshots only published starts under the existing worker lock, performs
Store reads outside it, then rechecks pending-object/event identity before fencing.
Genuine external context changes still invalidate the same work. The first new
fixture armed its barrier too early; that harness failure remains, followed by a
correctly coordinated archived-baseline failure and59 passing affected tests.
Deadlines, privacy fences and existing bounded control writes are unchanged.

Final frozen686:684 pass/two existing scheduler skips,220.891s. Eleven new
methods plus the original context case repeat3times:36/36,7.138s, provider/model
HTTP forbidden/zero. Nine-file lint/format/four target typing pass; whole mypy
retains57 prior diagnostics. Final49 source hashes match; all43 package files match
the wheel and actual isolated ZIP tests template/config/default-contract and poll
race behavior. Commit is in PROJECT_STATE and private `voice-latency-*` evidence. Original failed runs are kept.
Owner task Disabled/SMS0/public origin empty/$0 and original uncertain SMS/403 stay.
All six model wrappers exited0 with their ports closed. No live provider action,
audio transmission, Hume use or owner runtime promotion occurred.

Next inspect a more capable free candidate's license/pin and run the same suite,
then broader calendar/status/companion controls before any route change. Carry a
quality-passing configuration into existing ASR/synthesis timing. The one-second
first-audio target, actual mic/handset/native/carrier/Hume/human/crew/scale gates and
original watch/stale-media causes remain open. The smaller candidate stays rejected.
