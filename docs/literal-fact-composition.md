# Exact factual wording-only drafts

The measured Qwen3-4B factual wording gap is distinct from the accepted
neutral-topic draft lane and its later cache optimization. In the original
matched `.vance/chat-compose-holdout-20261201/report.json`, both Nia rows
failed the factual grader: baseline wording was withheld, while the broad
prefix candidate failed to name the requested recipient. Earlier Lee results
also exposed omitted recipient/signature. No earlier row dispatched work.

## Bounded factual envelope

Explicit owner requests such as `Draft an email to Nia saying the archive
pickup is Friday at 4 PM in Room 18. Sign it Morgan. Just compose the wording;
don't send it.` already establish literal names, one supplied statement and
an explicit no-send boundary. The isolated model request carries only those
three fields in an exact bounded JSON envelope. The parsed statement is
one plain declarative single sentence; multiple sentences, free-form
instructions, mixed send/save/review operations, uncertain recipient
references, addresses, and placeholder names are not admitted. Exact names
are text, not inferred contact identity. Signature is optional only when
omitted by the request. Unmatched requests retain the previous composition
or existing conversation/action/review path unchanged.

The pinned local model generates the message body in the existing closed
`action:null` plan schema, with no catalog, prior dialogue or memory in this
request. The separate fact validator permits only the exact supplied
statement and terminal period, its ordinary initial capitalization, and
a small set of neutral optional introductory phrases without factual claims
(e.g. a quick note). It verifies the old draft-detail safeguard as well.
Only a positively validated model body is formatted with `Draft:`, the exact
recipient greeting, and any exact supplied signature. Rejected bodies are
not rewritten, exposed or saved. Existing reply guard, current session,
model cancellation, history and approval semantics remain unchanged.

This is deliberate integrity-oriented **wording-only composition**: not a
template for ordinary dialogue, factual verification, arbitrary paraphrasing,
draft storage in an app, provider send, or work proposal. An exact subsequent
acknowledged draft-only time correction remains compatible with the original
literal edit contract and does not call the model or alter other text.
No speed/p95 or general reasoning claim follows from this lane.

## Native paired gate

Four synthetic requests run through the actual authenticated, acknowledged
owner Studio session with the same pinned Vulkan Qwen recipe and a single
owned provider process: Nia+Lee measured cases and new Pilar Santos quantity/
full-name signature and Jules unsigned exact AM/PM holdouts. Counterbalanced
arms use the prior compact composition request and the newly isolated fact
envelope; no extra inference or schema authority. Both arms share a strict
exact recipient/statement/signature/no-unsupported-content grader with benign
greeting/signoff variants. The candidate additionally proves the raw body
was actually returned and accepted by the model-body validator, and that the
presented result equals that validated body with deterministic field formatting.
Synthetic raw response capture exists only in the benchmark, not production.

Every pair must have exact request isolation, positive complete acknowledged
journal history, no external dispatch/action/proposal, and exactly one real
model call. All four candidate rows must pass, at least one prior failure
must improve, and no baseline pass may regress. No inference timing is used to
admit a lower-quality draft. Ordinary/topic controls and closed schema,
malformed-body refusal, unsupported paths, remote/injected exclusion and
no-effect journal behavior are separately fixture-tested.

Reproduce:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -q test_pilot_literal_fact_composition test_benchmark_literal_fact_quality test_pilot_literal_composition test_pilot_literal_topic_prefix_cache test_pilot_draft_time_revision
.venv\Scripts\python.exe ops/benchmark_literal_fact_quality.py --output .vance/NEW-native-fact-draft-quality
```

The native study requires the existing pinned local models, no downloads or
external services; it aborts if a separate owned Studio model is active.

## Actual native evidence and scoped admission

The counterbalanced run completed all eight actual model requests at
`.vance/native-fact-draft-quality-20261202/report.json`, SHA256
`93359d63fa4f99a390a0496464f4fbc4e192a15192e98ce7e7bfe1ac8b93480e`.
Authenticated native readiness 112.187s; the owned child was reaped and
loopback port closed immediately; both source-pin sets remained unchanged.
Every real row had exact scoped wire, no schema action, no proposal or
external effect, and a fully acknowledged journal match. Provider calls 0;
spend $0; no physical audio.

| Actual synthetic request | Prior compact baseline | Exact factual envelope |
|---|---:|---:|
| Nia — Friday, 4 PM, Room 18; Morgan | withheld, 13.109s | pass, 7.844s |
| Lee — tomorrow, 10 AM; Alex | withheld, 26.984s | pass, 4.422s |
| New Pilar Santos — 14 notebooks; Mara Bell | short recipient, 10.578s | pass, 5.781s |
| New Jules — 7:30 AM Saturday; no signature | noncanonical layout, 7.609s | pass, 5.156s |

All four candidate raw bodies were actual model output, accepted exactly,
with the chosen neutral framing `A brief update:`. The host added only the
verified literal formatting and names. The accepted Nia result was:

```text
Draft:
Hi Nia,
A brief update: the archive pickup is Friday at 4 PM in Room 18.
Morgan
```

The strict canonical grade was 0/4 baseline and 4/4 candidate, no baseline
pass regressions. This does **not** imply all baseline replies were unusable:
Jules's one-line `Hey Jules, just a quick note — ...` retained the substantive
facts but failed the deliberately stricter canonical layout/body grader;
Pilar was shortened to first name. Nia and Lee were genuinely withheld by
the existing guard. The report retains every synthetic raw/presented result
and gate diagnostic. This small counterbalanced study measures exact factual
draft quality; no general speed or p95 claim is made from different quality
outcomes or warm-cache conditions.

Promotion is limited to the tested factual-only lane of authenticated normal
local Studio using the pinned Qwen Vulkan recipe with sufficient context
(4096/8192) and bounded output. Standard unadmitted, remote/injected, SMS,
offline/crew, neutral-topic, general factual/free-form composition, ordinary
conversation and reviewed execution paths remain unchanged. Existing broad
prefix research explicitly disables the new selector when reproducing its
older arms. The factual runtime still uses the same closed plan and body
validator tested natively, not a host-selected default draft.

The subsequently enabled actual `_studio_reasoner` selector is checked by
`ops/verify_literal_fact_runtime_wire.py --report-dir .vance/native-fact-draft-quality-20261202`
against all four previously observed synthetic native rows (fixture replay,
not additional inference). System and schema hashes, exact request byte
counts, isolated envelope and rendered native draft matched 4/4. The proof
`.vance/native-fact-draft-quality-20261202/post-selector-wire.json` SHA256
`7fefbd36172b57f809e94df07baf32ecbec702d62ad1bdbd83ebc17083ebbd4e`
contains no new owner data or model/provider use. It refuses replacing
existing different evidence. Final nine related unit modules passed
99/99 tests and Ruff; ordinary and prior neutral prefix variants remain tested.
