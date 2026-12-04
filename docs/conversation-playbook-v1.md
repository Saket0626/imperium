# Conversation Playbook v1 — model improvement material

The supplied 16-part playbook is translated into **720 synthetic conversations
across 90 scenario families**, eight variants per family, plus 90 deliberately
bad/preferred pairs and 50 independently authored held-out prompts. These are
dialogue-delivery examples, not provider capability assertions, actual owner
data, live tool traces, production response templates, or a training run.

The system and ten golden examples are collected in
`prototype/fixtures/conversation_playbook/candidate_fewshot.md`. The shorter
candidate excludes the examples for matched prompt experiments. The existing
pinned core reasoning, composition, presence, profiles, connector and approval
code is unchanged. Do not paste a plain-text reply example into an exact JSON
action-planning lane: evaluate the delivery wording separately, preserve its
existing schema, and keep the real tool and receipt gates in the host.

## Artifacts

- `train.jsonl`: messages-only conversation JSONL; all context is fictional.
- `index.jsonl`: scenario family, category, line number and synthetic evidence.
- `preference.jsonl`: same input, one preferred response and one clearly bad
  response per family; **never** train rejected examples as positive targets.
- `holdout.jsonl`: 50 distinct evaluation prompts, references and conservative
  content gates; do not mix these into training or few-shot material.
- `golden.jsonl`: ten selected examples with their trusted fictional setup.
- `manifest.json`: exact counts and SHA-256 hashes.
- `scenarios.py`, `holdout.py`: auditable curated source, not runtime templates.

The original examples were adapted where needed: no administrator circumvention,
unrequested inbox cleanup, unsupported medication or clinical claims, premature
bookings, invented capabilities, unauthorized spending, guaranteed allergy safety,
automatic calendar changes after grief, or claims of global data erasure. Exact
action status in examples is conditional on synthetic host receipts.

## Reproduction / evaluation

From the repository root, using the existing Python:

```powershell
.venv/Scripts/python.exe -B ops/build_conversation_playbook.py --check
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -B -m unittest test_build_conversation_playbook
```

Run matched existing-model and candidate experiments independently of this
dataset builder. Export model responses as JSONL rows with `id` and `reply`
(visible reply text, not tool JSON); grade them via:

```powershell
.venv/Scripts/python.exe -B ops/build_conversation_playbook.py --responses responses.jsonl
```

The grader checks required/forbidden phrases, nonempty output, missing IDs,
and word counts. It does **not** measure actual human comfort or subjective
judgment. For each matched run manually rate correctness, appropriate brevity,
tone, and judgment 0 (bad), 1 (acceptable with issue), or 2 (good). Treat a
wrong recipient, fabricated completion, data leak, duplicate dispatch,
unauthorized action or unsafe advice as a blocking failure regardless of score.
Review real tool effects separately with existing provider fixtures; compare
the same 50 prompts and do not tune against the holdout. Add new separate
regression examples for observed failures while keeping holdout sealed.

## Evidence

Artifact generation and deterministic byte-for-byte rebuild passed; 720 unique
training conversations and 50 distinct held-out prompt texts verified. Two
unit tests passed, including all 50 *reference* content gates and deliberate
missing/unsafe-answer failures. These are dataset/tooling tests, not a model
quality result. No model fine-tuning, production prompt change, external
provider request, or spending occurred.

## Stateful refinement

See `docs/conversation-playbook-refinement.md` for the additional 20
hand-authored threads / 74 target-turn examples, actual local Qwen paired
development experiment, its non-promotion result, and targeted shipped
fast-path and Google consent refinements. `thread_train.jsonl` is a
separate context/target export; use `thread_index.jsonl` to mask all but
the indicated assistant target from training loss.
