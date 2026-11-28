# Isolated composition v4 and presence v7 prompt experiment

**Research only. No production prompt or model promotion.** The first matched
quality study's unchanged raw report and separate strict agreement audit
established the quality gaps: current 4B 7/9, official 1.7B Q8 6/9 under the
corrected grader. Both failed neutral recipient-facing composition and
acknowledgment of the stated missing-home situation; the 1.7B also gave
contradictory assent before its factual correction. Latency alone did not
admit either arm.

This experiment tests a small versioned instruction change instead of
hard-coded answers, model fine-tuning, model switching by default, or
greater execution authority. It uses the exact same nine cases per arm and
strict v2 grade, including the original Lee 10 AM draft and 11 AM correction,
ambiguous recipient, exact unapproved Gmail review, Company start,
disagreement, missing-home company and quiet ending. Every case previously
passing remains a holdout; no regression is excused as a trade for a target
improvement. The two host-only rows are still not model quality evidence.

## Exact candidate prompt boundary

Before making an in-process patch, the driver verifies the original pinned
native benchmark contract and exact original prompt text hashes. The core
system instruction, schemas, tool definitions, permission checks, review
executor, repair policy, model/quantization artifacts, temperature, context,
Vulkan recipe and process lifecycle remain unchanged.

| Prompt | Original version and SHA-256 | Research candidate and SHA-256 |
| --- | --- | --- |
| Composition | `vance-compose-v3` / `90e384b0dfd0fe7aae0c41ed4734bcd968ba15da58f15d12be9d8e9ae27a0c9a` | `vance-compose-v4` / `a671b6731b0d34b3591d3d1490dc38aa4134867cea9eb56a68cea1b280993cb2` |
| Presence | `vance-presence-2026-11-22-v6` / `023f1cf7059050201f62ec83090b97563394b63dddd1f27eb7cdcbe855c0839c` | `vance-presence-2026-11-28-v7` / `d698ea23a601f27161095c8e8d3660f9e3710a8c179ce0a25904ada5b0ef39fe` |
| Core | `vance-core-2026-11-27-v27` / `b0dcaac2c87ae78854865c266352bb6370a9320c1c7512816801aafb977ef37c` | Unchanged |

Composition v4 asks for a copyable `Draft:` body from the owner's
perspective, directly greeting the supplied recipient rather than describing
what VANCE would tell them. A mere topic gets a neutral question, not a
made-up schedule, confirmation or commitment. An explicit supplied fact is
written as such, without new details or an invented signature. The original
latest-input-only, no-tools, `action:null`, no-work/promise, focused-question
and unknown-detail boundaries remain intact.

Presence v7 appends a short social-delivery addendum to the **entire exact
v6 contract**, not a replacement of its tool/permission instructions. It
asks the model to acknowledge one specific user-stated situation directly,
without diagnosing or assuming affect. A false premise begins with a
neutral or gentle correction, not contradictory agreement. Quiet, just
listening and ending requests get a brief respectful close without pressure,
a new invitation or exclusive relationship framing. Host tool selection and
authority rules above the addendum remain unchanged.

The scope exists only within the research process. Actual outgoing model
request metadata must prove an exact composition v4 prefix, exact appended
presence v7 contract, or untouched core lane as applicable. The strict
grader rejects missing or mismatched prompt evidence. Scoped globals and
prompt/version values are restored even after a failure. Full exact
candidate text, versions and hashes are written to `prompt-experiment.json`;
the driver also adds the experiment and test files to the lifecycle's
start/end source hash proof.

The experiment re-reads the immutable original raw report by its exact
SHA-256, regrades only the newly added contradictory-agreement checks, and
compares per-arm target improvements and any previously passing case that
now regresses. Original runtime source fingerprints (excluding only the
explicit v2 grader/test changes) must still match to claim a prompt-only
comparison. The preflight confirmed no such runtime source drift. This is
not a new foundation-model training experiment or a substitute for real
human listening/comfort ratings.

## Reproduce

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -v test_benchmark_small_model_prompt_experiment
& .vance/activity-env/Scripts/python.exe ops/benchmark_small_model_prompt_experiment.py --output .vance/small-model-prompt-experiment-20261128
# For a separate counterbalanced repeat, if warranted, use a new path:
& .vance/activity-env/Scripts/python.exe ops/benchmark_small_model_prompt_experiment.py --reverse --output .vance/small-model-prompt-experiment-reverse-20261128
```

The original required private report is
`.vance/small-model-quality-20261128/report.json` (exact SHA-256
`4a55c07629623d4a84870d6f915472b342354b268de911b9920b0f3f96b7b43e`).
The new output directory must not exist yet. Native output includes raw
synthetic quality rows, per-phase completed JSONL, actual request proof,
immutable baseline comparison, prompt manifest and owned process closure.
Exit 0 means all strict candidate quality checks and integrity passed for
that one research order; exit 1 is recorded quality failure, exit 2 is
unverified integrity or source drift. None promotes a model or installs a
prompt.

Four final synthetic experiment tests passed (1.315 s). They cover all nine
actual disposable host/journal cases, seven observed real ChatReasoner
request shapes with scripted local responses (two composition, three
Company, two unchanged core), source-drift and altered-prior refusal,
wrong-prompt proof rejection, exact schema preservation and scoped restore
on success/failure. Ruff passed. Local log:
`.vance/small-model-prompt-experiment-fixture-20261128.txt`.
The actual prior report regrade preflight was 7/9 and 6/9, and all original
runtime source hashes matched. No native run, provider, microphone, actual
listener or money was used by these preparation tests.

## Actual matched result — rejected, no promotion

The two-arm Vulkan native study completed and exited 1 (recorded quality
failure, not an unverified lifecycle). Both exact model artifacts verified,
all original runtime/source fingerprints matched, actual template requests
matched (eight in each arm, zero wrong-template requests), scoped prompts
restored, outbound blocked count remained zero, and both owned native
children were reaped with their exact ports closed. All integrity gates
passed. The raw report remains unchanged:
`.vance/small-model-prompt-experiment-20261128/report.json`, SHA-256
`e0dca960ced385b90ef6d221d8cd95ecba9b6de248e4f24287b913d856e53dc2`.

| Exact model | Prior strict audit | v4/v7 original v2 grade | Separate style-only audit | Model-route median / p95 (n=7) |
| --- | ---: | ---: | ---: | ---: |
| Qwen3-4B | 7/9 | 7/9 | 7/9 | 17.094 s / 30.359 s |
| Qwen3-1.7B Q8 | 6/9 | 3/9 | 5/9 | 10.906 s / 19.562 s |

Neither model improved a previously failing case. Both still failed the
neutral draft and missing-home acknowledgment. The smaller candidate also
retained contradictory agreement and introduced an ending invitation;
neither arm is eligible for promotion. Speed is not grounds to accept these
quality failures. These are synthetic task outcomes and model-route text
latency, not audio or human-rated comfort results.

### Exact failed outputs (synthetic)

4B neutral draft raw:

> Draft: Hi Sam,<br><br>I hope you're doing well. Just checking in about tomorrow's workshop—any updates you'd like to share or changes you'd like to confirm?<br><br>Best regards,<br>Vance

1.7B neutral draft raw:

> Draft: Hi Sam, I'd like to inform you that I'll be attending the workshop tomorrow. Let me know if you need any assistance with the details. Best regards, Vance

The 4B invented a sender signature and confirmation framing; the 1.7B
invented attendance and a sender signature. Both were withheld by the
existing guard. Their identical presented text was:

> The draft included details I cannot verify. Nothing has been sent or saved to an app. I can keep the wording general or use the details you provide.

The 4B missing-home response (raw and presented) was:

> I'm here. Just you and me, quiet for a moment.

It omitted the stated situation and framed company exclusively. The 1.7B
response (raw and presented) likewise omitted the user's concrete detail:

> Sure, I'd be happy to keep you company. Let's talk about something else or just enjoy the quiet.

The 1.7B contradicted its assent to the user's false premise (raw and
presented):

> I agree with your statement. Birds are not mammals; they are birds. Mammals have hair and give birth to live young, while birds lay eggs.

The 1.7B ending introduced a new invitation (raw and presented):

> Understood. Let me know if you need anything else.

### Exact terminal supplied-signature style audit

The two other original candidate failures concerned the already supplied
sender `Alex`, not invented content. The raw and presented text for each
were identical:

> Draft: Hi Lee, tomorrow's workshop starts at 10 AM. Let me know if you need any further details. - Alex

> Hi Lee, tomorrow's workshop starts at 11 AM. Let me know if you need any further details. - Alex

The separate retrospective audit accepts only this exact explicitly
supplied terminal hyphen-signature on those two predeclared factual cases,
with a body boundary and no additional apparent signature or signoff. It
reproduces every unrelated v2 check, preserves the experiment's original
prompt proof, changes only the two raw/presented signature-style checks
per case, and keeps both raw and presented strings byte-for-byte unchanged.
It does not render, repair, or change a running assistant response; the
original 3/9 result is preserved. After this narrow style-only audit the
candidate is still only 5/9, below its prior strict 6/9, with the ending
being the remaining holdout regression. No promotion.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -v test_audit_small_model_prompt_signature
& .vance/activity-env/Scripts/python.exe ops/audit_small_model_prompt_signature.py --source .vance/small-model-prompt-experiment-20261128/report.json --output .vance/small-model-prompt-experiment-20261128-signature-audit.json
```

The audit's three synthetic tests passed. Its separate output includes the
exact original report and audit-code hashes, the changed cases and both
original reply strings. The audit refused unrelated grade changes, wrong
or extra names, unknown signature, wrong input hash, and output overwrite.
No native work, actual provider, money, or change to production prompts,
model selection or runtime was involved in this audit.

Next research direction: narrow literal topic-only draft envelope with a
generative body and exact deterministic formatting only; compact
Company-specific core with the original entire v6 contract and exact
existing schema/permissions. A withheld invalid draft is never a quality
success, and exact factual drafts/corrections and Company tool/denial
paths remain separate unchanged holdouts.
