# Native neutral-topic draft prefix reuse

The full chat/draft/chat candidate remains **rejected**. A second actual,
counterbalanced pinned Qwen run used two previously unseen three-turn threads
and the exact prior benchmark transformation. Its report
`.vance/chat-compose-holdout-20261201/report.json` has SHA-256
`da6e2889da42079421644436259561f63433269afb654ca09fb830b37cbb320c`.
Twelve actual model turns, closed no-action draft schema, positive history
acknowledgments, no external action/provider, model and holdout source stable,
owned child reaped and port closed. Cold readiness 107.141s; not a comparison
of startup versions. Both fact-draft variants failed the exact recipient
grader; the unchanged baseline was withheld and the candidate omitted Nia.
The combined candidate failed its preregistered gate; do not promote it to
general wording requests or imply factual drafting quality was fixed.

The separately existing **literal neutral-topic body lane** has stronger
evidence: its two distinct positively graded matched native threads each
pass all six rows, while keeping exact recipient/topic, no context sharing,
no invented times and no action. Model output is still independently validated
by the existing topic-body guard and host formats the recipient greeting.

| Native neutral-topic thread | Baseline | Same-prefix candidate |
|---|---:|---:|
| Sam: total, 3/3 in both | 63.641s | 39.468s |
| Sam: neutral draft | 9.641s | 12.531s |
| Sam: subsequent recall | 42.750s | 18.718s |
| Mira: total, 3/3 in both | 60.391s | 40.686s |
| Mira: neutral draft | 8.375s | 12.359s |
| Mira: subsequent recall | 43.453s | 18.734s |

This motivates a **narrow alternative**, chosen after observing the separately
positive lane, not a retroactive claim the broad study passed. Only the
authenticated normal local Studio owner, existing exact admitted Qwen
Vulkan recipe with 4096/8192 context and bounded output, and exact validated
neutral-topic composition following a retained owner/assistant exchange
reuse the existing byte-identical core instruction prefix. Opening drafts,
factual/free-form composition, ordinary conversation, remote/injected,
offline, Company and crew are unchanged. No extra call, history, memory,
catalog, tools or execution authority is introduced. The existing closed
`action:null` schema, envelope and body validation remain unchanged.

The draft itself was slower by 2.9–4.0s in the two matched examples, so this
optimizes **return to conversation** after a draft, not raw drafting speed.
Measured full-thread improvements were 38.0% and 32.6%; subsequent recall
improved about 56–57% in these two small synthetic threads. They are not a
general latency, p95, production handset or subjective voice claim. Other
context sizes/device settings have not received separate speed claims.

The production integration regression directly compares the **actual
`_studio_reasoner` outgoing request** with the exact earlier benchmark
transform for both matched neutral topics: schema, owner message, all
parameters and prefixed system bytes equal; no prior conversation content
in that draft request. It also tests standard nonadmitted mode unchanged,
opening/fact draft unchanged, malformed body rejected. This wire-equivalence
proof is not a third native model run. Eighteen related unit tests passed;
Ruff passed. Reproduce:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -q test_pilot_literal_topic_prefix_cache test_pilot_literal_composition test_benchmark_chat_compose_holdout test_benchmark_chat_compose_prefix
.venv\Scripts\python.exe ops/benchmark_chat_compose_holdout.py --output .vance/NEW-chat-compose-holdout
```

The last command is the preserved broad research transformation; when run
after the production change its baseline must explicitly disable the narrow
selector to compare against the original compact prompt (see the harness
compatibility guard). The original recorded results predate that change.
Next quality gap: source-grounded composition of supplied facts, including
exact recipient and signature, without fabricated context or a withheld reply.
