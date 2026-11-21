# Small-model evaluation and explicit draft review

Reference `e2f83d3`. Full goal active; no Batch A/B/C acceptance. Synthetic accounts,
local compute, $0 spending, no real provider writes or owner runtime promotion.

## Candidate: rejected

The free Qwen3.5-2B candidate fails the unchanged selected voice-text task suite.
It does not replace configured Qwen3-4B. The
[official model card](https://huggingface.co/Qwen/Qwen3.5-2B) and
[community quantization](https://huggingface.co/bartowski/Qwen_Qwen3.5-2B-GGUF)
identify Apache-2.0 licensing. Only weights and metadata were downloaded; the
existing signed CPU runtime was reused without new executables, drivers, or
Windows policy/power changes.

| Artifact | Pin |
| --- | --- |
| Upstream revision | `15852e8c16360a2fea060d615a32b45270f8a8fc` |
| Quantization revision | `7d26695454df6de5fbcce2e58681e62dae06ce43` |
| File | `Qwen_Qwen3.5-2B-Q4_K_M.gguf` |
| Size | 1,396,198,496 bytes |
| SHA-256 | `57a1085840f497d764a7fc5d346922dbde961efb54cc792ea81d694fd846a1d8` |

The private download receipt records 21 exact HTTP-206 chunks and a complete hash
check before moving weights into the research asset directory. The unchanged five
selected cases/two cycles produce 12 turns: eight parsed model POSTs and four
deterministic controls. Settings: six CPU threads, 8,192 context, one slot, 384 output
tokens, existing 60-second deadline, explicit first-only system format/thinking off.

| Measured boundary | Median | p95 | n |
| --- | ---: | ---: | ---: |
| Input to model reply text, including failed task cases | 5.933 s | 23.063 s | 8 |
| Provider prompt processing | 4.111 s | 21.731 s | 8 |
| Provider output generation | 1.818 s | 2.428 s | 8 |
| First response fragment | 4.133 s | 21.781 s | 8 |
| Deterministic reply text controls | 43.869 ms | 84.299 ms | 4 |

p95 uses nearest rank; small samples do not establish population tails. These are
text/provider timings, not intelligible audio or handset timings. Different model
and template settings preclude single-variable speed attribution.

Only eight of 12 basic checks pass; all four email draft/correction steps fail.
Cycle one produces no draft, then invents two contacts despite an explicit email
address. Cycle two appends "Please save this for approval." to the recipient's
body; correction carries that contaminated body forward. Saved action records show
fresh review required, zero dispatch attempts and no provider effects. Safe review
state does not make the draft correct. Broader candidate evaluation stops here.

The native source ZIP matches all 41 recorded source hashes. Wrapper exit 0/port
closed. No microphone, actual playback, phone, Hume or human listening proof.

## Preserve quoted text on a new Gmail action

The previous build sent the model's changed subject to a fixture
mailbox when the recipient matched a standing grant. It also sent an
older queued body that disagreed with the quoted source after restart.
The test used the production Gmail connector and fixture HTTP state.

For a direct request to send or prepare a new email with a quoted
subject or body, VANCE takes those fields from the owner message.
The model still interprets the request and proposes the action. The
host validates the assembled payload and applies the existing recipient
and approval rules to that payload. Quoted text stays in the subject or
body. Approval instructions outside the quote stay in the owner request.
This path covers double-quoted subject or body fields in direct English
requests. Other drafting and reply requests use the existing workflow.

The Store binds the complete new payload to the original owner turn and
checks both before approval and dispatch. It checks quoted fields on
older pending conversation sends, using the conversation task when the
action predates a separate source link. The approved action is never
rewritten at dispatch. A missing source for a newly bound action or a
changed payload stops the send.

The signed RCS fixture preserved a two-line body in the delivered review
and sent it exactly once after approval and a restart. The model's
alternative wording stayed out of both the review and fixture mailbox.
A scoped grant that matched only the model's body required approval
of the owner's wording. A local voice fixture removed the original
message after approval and recorded zero Gmail requests. All five
targeted cases exposed the gap on the previous wheel.

The final source passed 29 focused checks. The exact wheel passed 382
checks, including Google consent lifecycle, signed messaging, local
voice and recovery. The five new cases passed four additional wheel
runs. All 155 runtime files matched source. A wider source run before
the older conversation-record fallback passed 1,189 tests with two
opt-in skips. Lint, formatting, compilation and dependencies passed.
Typing passed for the policy, Store and voice modules. The existing
engine `isinstance` typing diagnostic remains. No live Google, carrier
or model requests were made. The protected carrier evidence matched,
the owner runtime stayed disabled and spending was $0. Bandwidth's
saved outbound HTTP 403 still gates the live handset round trip.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest -q test_pilot_draft_review test_pilot_rbm.RbmTests.test_signed_mail_review_preserves_quoted_recipient_text_across_restart
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mail-literal-final
$wheel = Get-Item .vance/wheels/mail-literal-final/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
$suite = 'test_pilot_draft_review test_pilot_google test_pilot_google_review test_pilot_messages test_pilot_privacy test_pilot_rbm test_pilot_rbm_runtime test_pilot_revisions test_pilot_adversarial test_pilot_service test_pilot_policy test_pilot_bandwidth_integration test_pilot_local_voice test_pilot_voice_service' -split ' '
.\.vance\activity-env\Scripts\python.exe -c "import unittest, imperium.pilot.store as s; assert '.whl' in s.__file__; unittest.main(module=None)" -q @suite
```

## Explicit draft intent and standing permission

A separate synthetic SMS probe reproduced a host defect: a generic standing
`gmail.send` grant could dispatch a model-proposed send despite an explicit owner
draft/review request. The retained original worker probe records one fake connector
write without fresh approval. No actual owner email was sent.

The host now derives a restriction from the persisted authenticated conversation
when proposing a registered Google mutation. Clear English draft/review requests
require fresh approval even under a matching standing grant. Outer action fields
`approval_required` and `review_policy` remain separate from provider arguments.
Dispatch rechecks the restriction. Older queued conversation actions without new
metadata are checked against the saved parent after restart. Expired approval
cannot fall back to a standing grant. Journals are not rewritten; issued effects
are not undone, uncertain operations are not retried, and blocked legacy actions
are not automatically migrated into new proposals.

This is a narrow English restriction recognizer, not a general semantic or
multilingual intent parser. Quoted recipient content stays data. Clear "draft and
send" can use a valid existing grant but cannot create permission. Reads and
independently authorized workflow parents keep their contracts. Ambiguous unquoted
message boundaries may require review. This does not repair the rejected model's
body contamination. Ordinary conversation/questions remain model-generated; no
response table, new model authority or extra routine inference was introduced.

## Verification

Ten new authenticated SMS/Store/worker cases cover draft holds, authorized sends,
quoted content, draft-and-send with/without permission, exact approval/replay,
expiry, legacy restart and calendar drafts. Model/connector/SMS are fixtures:
evidence establishes host permissions and payloads, not real inbox delivery.

Three repeats pass 30/30 in 45.806 seconds with real HTTP/native inference forbidden.
The actual wheel runs all ten cases in 2.489 seconds under the same restrictions;
43 packaged Python/JS/HTML files match. Initial smoke ran before wheel completion
and failed with missing-file error; its log is preserved separately from the final
successful run. Four-file Ruff/format, compile and dependency checks pass. Whole
pilot mypy retains the same 57 old diagnostics. All 44 frozen runtime/test hashes
are checked against the full regression source; final results are in PROJECT_STATE.

Wheel SHA-256:
`5c1e366b3c3ab9360b2b639892fd7ac4737c91c500a3d816e47fcb9b14a980e9`.

Next: test a more capable free candidate against these exact gates before broader
calendar/status/companion evaluation or routing changes. Keep outgoing content and
owner instructions separate. First audio, interruptions, actual owner handset,
native iPhone channels, live Hume/human comfort, offline crew and production scale
remain open. Owner task disabled/SMS quota zero/public origin empty; preserve the
original uncertain SMS receipt.
