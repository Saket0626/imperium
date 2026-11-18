# Operation-specific calendar planning

This increment continues the full [updated goal](VANCE_UPDATED_GOAL.md) from
implementation14e14cc/checkpoint02f2f9b. It does not establish a handset path,
human listening result or completed Batch A/B/C. Research baseline d36b563,
original uncertain SMS, provider403 and the $0 cap remain unchanged.

## Change

The model-only calendar.plan contract now has a closed schema branch per
connected operation. Availability, event listing, creation and update each have
their own allowed fields. Create cannot emit event_id/etag; update retains exact
identifier, attendee and other required provider fields. Unavailable operations
remain absent. Host compilation/permission/receipt checks still own execution;
malformed recorded proposals remain rejected rather than silently sanitized.

SYSTEM v16 distinguishes availability/free-busy from event-detail listing.
Each operation carries its connected provider description. This is model/tool
instruction, not an ordinary-conversation response table or a new action router.
The existing local Qwen weights and approved runtime remain unchanged.

Repeated day schemas are shared in the prompt's catalog_parameters copy. A test
expands its local definitions and compares the complete result with the actual
parameters schema. The response_format wire grammar stays fully expanded, with
no new reference-resolution dependency or fallback to unconstrained output.
The compact copy never reaches the executor or grants authority. Request-level
tests verify both representations, unchanged capability inputs and the ordinary
catalog fallback. Upstream background on native conversion remains the official
[grammar documentation](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md);
the actual pinned runtime must still pass its own inference checks.

Date cross-checking now distinguishes date-bearing clauses from unrelated
negative event settings. An unquoted non-temporal summary label and “Do not send
attendee updates” do not suppress the owner's explicit tomorrow request. Quoted
payload text remains data; a model field still cannot hide source instructions.
Date negation, competing absolute dates and temporally ambiguous unquoted
payloads stay outside this narrow cross-check. The new regression preserves the
raw wrong-day proposal while compiling the correct date before any approval.
This does not establish universal natural-language understanding. Old records
that fail recomputation require fresh review; their approved dates are not moved.

## Experiments and rejected variant

The first expanded operation schema, v15, regressed to16/24 Friend,0/4 selected
Butler/Robotic and4/4 negated/competing-date holdout turns. It stopped create from
emitting update-only IDs, but chose calendar.list for availability and sometimes
today instead of tomorrow in the literal-description case. That variant is not
accepted. Its33 actual neural requests include three startup probes, the first
two reaching their60-second deadlines. Sources, raw plans and failed grades are
preserved in the ignored calendar-schema-v15-native artifacts. Its owned process
exited0/port closed without forced termination.

Fake-transport request construction measures21485 system-prompt bytes for v15
versus16704 for v16, a22.3% text reduction; this is not a measured latency result.
Expanded response schemas are13636 and14021 bytes respectively. The extra
descriptions improve semantic guidance without weakening the actual grammar.
Actual v15 startup prompt usage is5064 tokens. Actual v16 inference results,
prompt counts and startup/turn timings are recorded below; final test results
belong in the completed checkpoint.

The v16 experiment uses a three-case gate (New Year, Spanish availability,
literal content) before a complete same-fixture sweep. A failed gate is retained
and stops that sweep. The full sweep repeats the existing11 calendar cases,
selected Butler/Robotic cases and two negated/competing-date holdouts. Existing
ambiguous-contact/exact-mail-correction and changing-journal status controls check
that the shared catalog has not been judged only on calendar tasks. All accounts,
addresses, provider state and played acknowledgments are synthetic; there are no
external connectors or business writes in these proposal runs.

V16 results: gate3/3, Friend24/24 over two runs, selected Butler/Robotic4/4,
date holdouts4/4, mail controls3/3 and changing-journal status2/3. The status
failure is a60-second reasoning deadline immediately after the scoped mail
correction catalog; the following two status reads pass. It blocks acceptance
of that transition. The timing and catalog change are observed; a cache/prefill
explanation is an inference that needs a controlled comparison. No deadline,
retry, permission or production media limit was relaxed.

Actual startup prompt tokens fall5064→3819 (24.6%) between these variants. V16's
first startup request still times out; the second takes39.159 seconds. Friend
reply-text median23.161/p9527.127 seconds,n22; selected profiles26.716/29.083,n4;
date holdouts24.143/32.462,n4; mail controls23.697/45.337,n3. Successful status
replies median17.010/p9518.942,n2 exclude the failed60-second attempt. These are
observations, not clean-load causality, first-audio, human comfort or speed
acceptance. One short synthetic voice trace ran beside the model.

V16 makes41 actual neural requests, including two startup probes. Together v15
and v16 make74 requests: five startup and69 evaluated. Two deterministic calendar
repairs in each main sweep and one injected status-fixture seed remain separate.
Both owned wrappers exit0/close the model port without forced termination.
Source archives and at-start hashes distinguish the rejected and retained code.

## Verification and remaining scope

Focused contracts, corrections and reasoning tests pass97 cases before native
v16 evaluation. Native sources are zipped/hashed before launch; v15 keeps its
loaded frozen modules while v16 is prepared separately. Raw failures and source
versions must remain distinguishable. The completed PROJECT_STATE checkpoint
records actual final results, commands, commit, artifact hashes and next step.

The prior concurrent voice stale-media failure remains open. Static inspection
shows a one-second capture-age fence and synchronous capture/analysis preference
checks, but the old event list lacks the stage timing needed to assign a cause.
Do not infer that a larger timeout fixes it. Follow-up should measure ingress,
capture age, recognition, analysis/preference checks and model work separately,
keeping raw audio/derived scores out of routine durable logs. Owner microphone,
carrier, Hume, comfort, latency and scale gates remain distinct.

An ignored instrumented harness runs the affected synthetic WebSocket test three
times beside the actual v16 inference process. All three pass;24 capture frames
have a maximum observed entry age of440 ms. Analysis delivery has median12.923 ms
and maximum146.967 ms (n=30); account lookup median3.613/max54.899 ms (n=169).
These stages nest and their totals must not be summed. No raw media, transcripts
or expression scores enter the trace. It does not reproduce the prior failure,
identify its cause or establish acoustic/phone latency. The matching idle trace
is a separate follow-up, not a reason to relax the one-second media guard.

The matching idle trace also passes3/3 tests/24 frames, with maximum capture age
110 ms. Idle analysis-delivery median9.452/max30.140 ms,n30; account lookup
median2.648/max34.913 ms,n165. Both small traces leave the original concurrent
full-suite stale-media failure unreproduced and unresolved.

Next model-runtime gate: compare the same mail-correction→status transition with
a stable public tool-catalog prefix and separately scoped proposal grammar.
Preserve the original dispatch/canonical-replacement/permission checks and the
60-second budget. A short catalog-switch control should precede the full sweep;
do not repeat a known failing long experiment solely to obtain a green summary.

## Completed checks and reproduction

Final portable suite:623 collected,621 pass/two existing scheduler skips in
531.304 seconds; eight new contract/request/source tests. Focused97 pass. Six
changed Python files pass Ruff/format; changed calendar/reasoning and the new
diagnostic tool pass targeted typing. Whole-pilot typing retains the same57
preexisting diagnostics in six files/38 modules. Compile/dependency/build checks
pass. All43 packaged pilot Python/HTML/JS files byte-match the checkout; actual
isolated wheel-ZIP import exercises operation fields, expanded wire schema,
source/review binding and expiry. No runtime is promoted by these checks.

The public stage diagnostic wraps the existing synthetic WebSocket test in one
process and restores its instrumentation on exit. It reports sample counts,
medians, nearest-rank p95s, maxima and bounded numeric rows; nested stages are not
additive. Output paths are exclusive; skipped prerequisites cannot count as a
passing measurement. The label is supplied by the caller and does not itself
prove a live model or real load. Current CLI smoke passes one fixture test;
the original loaded/idle comparison remains three tests per condition.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot*.py' -v
.venv\Scripts\python.exe ops/benchmark_voice_stages.py --label idle --runs 3 --output .vance/new-stage-idle.json
```

The stage command never launches a model, opens an owner microphone or connects
to a carrier/Hume account. A controlled loaded comparison must independently
record the owned model's live handle and active interval. Model-suite reproduction
uses the existing benchmark_voice_replies.py with the unchanged public fixture,
an approved loopback model endpoint and a new output path, as documented in
[the intent contract](calendar-intent-contract.md). Exact implementation commit,
private artifact index, remaining failures and next step are in PROJECT_STATE.
