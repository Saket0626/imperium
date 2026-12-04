# Conversation Playbook — measured delivery refinement

This increment extends the user's starting playbook rather than replacing
the existing assistant, provider integrations, review engine or model.

## Stateful learning material

- 720 existing varied examples / 90 scenario families retained.
- 20 **hand-authored multi-turn threads** (74 additional target-turn examples).
- Each target sees the current synthetic host state and only past dialogue,
  never a future receipt. `thread_index.jsonl` identifies the final assistant
  target. A training consumer must mask earlier assistant messages from
  loss for this export; they supply context only. This is not a training run.
- Thread coverage: connector consent and failure, exact email review, latest
  corrections, verified Calendar update, uncertain dispatch, speech interruption
  vs work cancellation, revised purchase quote, disconnect during reads,
  opt-in briefings, memory deletion, message bursts, external content as data,
  ordinary questions while a read waits, offline reconnect/no replay,
  companionship, grief, grounded disagreement and unavailable capabilities.
- The original 50 evaluation prompts remain independent and untouched.

## Actual local Qwen experiment

Reused the pinned Qwen3-4B local Vulkan recipe, existing supervised
Studio process lifecycle, private lock, real ChatReasoner JSON schema,
and the same model and settings for both arms. Each case had fictional
trusted context and an empty tool catalog, **not a real dispatched action or
provider receipt**. Twelve development cases were paired and order alternated.
No network provider requests or real owner data were used. Raw report:
`.vance/playbook-delivery-dev-20261201-013252/report.json`, SHA-256
`f434336194290c8e734b1d6bf643f0078bcba1ba11bc09a2899ad33cb679a19d`.

| Raw model development gates | Baseline | Candidate v2 |
|---|---:|---:|
| Cases satisfying predeclared regex gates | 7/12 | 6/12 |
| Median reply text latency | 12.672 s | 15.984 s |
| Median words | 26 | 15.5 |

Model readiness took 50.938 s; the child was reaped, port closed, and
both production prompt strings remained unchanged. Candidate v2 was
**not promoted**. It improved the uncertain-dispatch response, but
regressed reply fidelity. Its disconnect response was actually cautious
("not connected or accessible"); the strict regex missed that synonym.
The tip case gate required both tip and total; both models supplied only
the tip, which is not a factual error but misses the requested experience
in the user's playbook. These are limitations of the original raw gate,
not retroactive changes to the recorded results.

The baseline's uncertain-dispatch raw reply included the contradictory
claim "The email was sent" despite no verified outcome. The existing
trusted host guard blocked this exact observed string as a passive-result
claim. Its regression test now preserves that behavior. The strong
instruction examples sometimes echoed fixture details or omitted
distinguishing nouns; larger prompts alone are not a solution. Actual
verified work still uses the existing host state and receipt renderers,
not raw model answers to fictional state. No human tone ratings or live
end-to-end action success are implied by this trial.

This development gate did not justify spending the independent 50-case
holdout or promoting a candidate. `ops/benchmark_conversation_playbook.py`
supports the sealed holdout for a future candidate that passes development.

## Product changes

1. Exact standalone tip calculations now use the established shared quick
   reply path, with rational cents arithmetic and profile-adjusted output.
   For a quoted $64.50 bill and 18% tip: $11.61 tip, $76.11 total. Rounding
   is half-up; an unspecified currency remains unspecified. Mixed payment,
   message, ambiguous or unsupported input is not accepted as a quick
   reply. SMS and voice use the same result; zero model calls or action rows.
2. Google consent recovery now distinguishes verified OAuth denial, timeout,
   mismatched identity and other sanitized setup conditions. The callback
   page says the response was received, not that the grant was saved.
   An unsuccessful setup removes the stale waiting card status and allows
   a retry or other conversation. No raw OAuth description or callback URL
   is displayed, and no prior grant is relabeled as removed.
3. Do not claim both Gmail and Calendar permissions from sign-in alone.
   The success acknowledgement invites a request and explicitly indicates
   VANCE will check what Google allows.

## Verification

- 141 existing playbook/profile/reasoning/conversation/approval/Gmail/Calendar/
  Google setup fixtures passed before these additive product changes.
- Targeted exact tip tests exercise real shared SMS and local voice state,
  rounding, three wording profiles, mixed-task controls and no action/model.
- OAuth mock denial/timeout verifies previous grant unchanged and no raw
  provider text; actual Chromium fixture exercises denied callback, cancel,
  retry, one publication, automatic new authenticated private session.
- Dataset reconstruction, integrity checks, current-state/target indexing and
  measured false-completion regression are repeatable.
- No production reasoning prompt replaced, fine-tuning, external spend, new
  provider credentials or live real-account OAuth was attempted.
