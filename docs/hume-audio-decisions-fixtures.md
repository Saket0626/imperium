# Hume Audio Decisions: structured blinded evaluation fixtures

**Status:** a local, replaceable evaluation-only contract and Hume-shaped
response fixture adapter. There is no live Audio Decisions request, real
audio upload, credential access, billable inference, human listening or
clinical/authority inference. The conversation and Expression Measurement
cue paths are unchanged. This fills the missing structured comparison
contract; it does not establish Hume account access or acoustic benefit.

## Current official contract, separate from live access

The [Audio Decisions overview](https://dev.hume.ai/audio-decisions/docs/overview)
describes a file evaluation `POST /v0/decisions/file` with an ordered
question JSON part and a WAV/MP3 file part, authenticated separately from
Expression Measurement. The [limits](https://dev.hume.ai/audio-decisions/docs/limits)
describe bounded audio durations, payload size and question count. This original
response fixture adapter deliberately accepts no audio or HTTP transport. It
validates successful JSON answer shape and comparison semantics with synthetic
responses only. A separate [strict local multipart wire rehearsal](hume-audio-decisions-multipart.md)
now verifies exact authored synthetic clips over numeric loopback, without any
live endpoint or credential. Neither fixture establishes provider hearing.

The [primitive definitions](https://dev.hume.ai/audio-decisions/docs/primitives)
establish that `noul` is an estimated yes-share of raters, not a degree or
model certainty. `score` includes a distribution over ordered levels,
mean level and returned legend. Confidence estimates rater agreement,
not certainty that a judgment is true. The local adapter validates and
then discards confidence. No value is interpreted as a person's actual
emotional state, intent, identity, consent, urgency or diagnosis.

The [writing-question guidance](https://dev.hume.ai/audio-decisions/docs/writing-questions)
and [answer comparison guidance](https://dev.hume.ai/audio-decisions/docs/interpreting-answers)
explain why each judgment should be focused and role-bound, scales and
question order kept identical across clips, missing/unclear human judgments
handled separately, and repeat identical requests not averaged as independent
evidence. No cutoff or threshold for automatic adaptations is established here.

Current product entitlement, independent key, verified zero-cost eligibility,
and product/account retention/deletion remain open as recorded in
[the existing Hume integration record](hume-integration.md). Published trial
credit is not permission to add billing. The provider's
[run documentation](https://dev.hume.ai/audio-decisions/docs/runs) describes
stored run metadata and request records; it is not evidence of an independently
verified deletion policy. Do not send genuine audio until those gates are
actually resolved. Local fixtures remain completely usable without Hume.

## Versioned blinded rubric and narrow fixture contract

`prototype/imperium/pilot/audio_decisions.py` defines
`vance-audible-conversation-v1`, with the same fixed context and four
questions in the same order for every clip:

| Dimension | Primitive | Judgment and scale |
| --- | --- | --- |
| Interruption | noul | Estimated share hearing the assistant interrupt a still-speaking caller, excluding brief acknowledgments |
| Rush | score | Five levels from not rushed to extremely rushed, audible speaking pace |
| Patience | score | Five levels from not patient to extremely patient, audible opportunity to finish and pause |
| Conversational fit | score | Five levels from very poor to excellent fit, audible turn timing |

Only authored caller-first synthetic dialogue descriptors (opaque existing
listening-bundle style IDs and SHA256, 5–120 seconds) enter the adapter; no
audio bytes/path, transcript, name, condition label or account context are
accepted. The identical ordered request has SHA256
`ad5d4e2bcb9bea151f1de16acf85dc0eb9a63b78a338a32d338eb7b2ffd06ed3`. A one-use
explicit local opt-in permit binds the exact clip and rubric, expires
within five minutes of monotonic claim, and is revocable. Mismatched,
expired, duplicate or late revoked responses produce no evaluation. This
does not grant any provider consent or action authority.

The fixture transport accepts only in-memory responses tagged to the exact
descriptor and rubric, consumes each response once, and cannot send an
audio file or contact a provider. The adapter checks exact answer IDs/types,
bounded JSON, duplicate keys, finite probabilities, exact legend and mean
consistency with the distributions (small explicit rounding tolerance).
It discards the synthetic run ID, billed-token field, raw response and
confidence. Unexpected fields, missing questions, invalid values and
errors fail closed with bounded category only. No retry, raw-score log,
file write, personal memory or delivery/permission control is added.

## Same-clip rater comparison (synthetic evidence only)

The provider-neutral `EphemeralEvaluation` and `DecisionEvaluator` interface
allow another fixture evaluation provider to return the same rubric's
probability distributions. `FixtureRaterPanel` accepts anonymous pretend
ordinal votes against the same exact clip/rubric, with `None` for a
dimension a rater cannot judge. These are **not human ratings**. The
comparator rejects missing, duplicate, cross-bundle, altered digest, changed
rubric or mixed-provider clips; it joins exact opaque identities only
after both fixture panels are present and does not receive the condition
mapping. For each dimension it returns only aggregate paired clip count,
vote count, unscorable coverage, mean total-variation distance between
estimated and empirical rater distributions, and mean absolute expected
level difference on the dimension's own scale. It withholds the numeric
aggregate when fewer than two clips are scorable. It does not export
per-clip scores, IDs, vote rows, run IDs or recommendations. The module
contains no durable writer; the in-memory evaluation/vote objects should
be discarded rather than stored or logged.

The existing [blinded listening bundle](voice-listening-evaluation.md) and
its comfort/listening/task-success evidence remain independent. No existing
human export is treated as this new rubric's answers. Future actual
comparison needs the **same full conversational clips** and exact four
questions collected from human raters (with not-applicable option),
separate provider access and approved media gating, then aggregate
comparison on the matched blind IDs before unblinding. Single-speaker,
unidentifiable-role, priority-silence and otherwise unscorable clips must
remain visible as missing/unscorable rather than receiving invented votes.
Comfort, perceived listening, bad adaptations, response time, completion
and the value of the with/without analysis conditions still need independent
human and task evidence. A good structured rating is not a demonstrated
benefit, a clinical measure or permission to take an action.

## Focused verification

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_audio_decisions -v
```

Fixtures exercise fixed question order, opt-in absent/expired/wrong/revoked,
one-use response consumption, late and mismatched results, malformed wire
data and numeric/legend consistency, no live media/transport interface,
same-clip aggregate arithmetic, unscorable coverage, and fixture-only
provenance. Seven focused tests passed (0.089 s); Ruff and Mypy passed.
No native model or browser run is needed. Cost $0.
