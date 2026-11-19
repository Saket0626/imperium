# Stable tool reference, scoped proposals

## Managed startup and provider disconnect

The managed startup probe now uses the public catalog from the pilot's
configuration. A pilot configured without Google starts with the local tools
and journal selector. For a configured Google pilot, the startup probe
prepares the full public reference. Each managed request keeps that
reference while using its own connected capabilities and correction scope
for the response schema. A disconnected account cannot propose Google
actions even when the public descriptions are present. The Company path
continues to use its separate empty tool catalog.

The readiness probe still has no owner data or tool executor. It records
bounded prompt and cached token counts when the local server reports them.
The ordinary inference deadline remains 60 seconds. The startup probe
retains its separate 170-second budget and generation checks.

Transport fixture tests compare the actual initial system message bytes
from startup and owner requests for a local-only pilot and a configured
pilot with a disconnected account. They inspect the restricted response
schema and confirm that parsing rejects a returned Google action on the
disconnected path.

In one isolated run of the real supervisor, Qwen3-4B published readiness
after 86.015 seconds. The single startup proof used 3,858 prompt tokens
with zero cached. The first signed text then used a confirmed contact
and an independent standing grant. Its exact Gmail request verified in
the fixture sent mailbox, with one submission. The managed model proof
remained active during the run.
The driver used separate synthetic accounts and fixture adapters. The
supervised runtime supplied the local inference service and readiness proof.

| Fixture turn | Model time | Cached / evaluated prompt tokens | Gmail outcome |
| --- | ---: | ---: | --- |
| First signed named-contact text | 14.39 s | 3,699 / 213 | One exact verified fixture send |
| Disconnected voice text with stable reference | 20.01 s | 3,699 / 194 | No Gmail action |
| Same disconnected question with the previous reference | 24.59 s | 1,680 / 580 | No Gmail action |

The disconnected turns used fresh fixture accounts and the same question.
Their response schemas allowed only the local actions, and both produced
ordinary answers. The stable request reused the first signed turn's system
message bytes. The previous reference ran second on the same owned process.
This is one sequential comparison. Output length and host load varied,
and the times measure model work through local text rather than actual
audio or network delivery.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_readiness test_pilot_reasoning -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/managed-mail-catalog
.\.venv\Scripts\python.exe .vance/managed-mail-catalog-local.py
```

The last command uses an isolated fixture directory and the existing pinned
model assets. Its private report preserves model timings, scope hashes,
fixture mail evidence and clean supervisor shutdown. It needs a fresh
output directory for replay. Live handset, capture and carrier gates remain
open. The local-only startup route is verified structurally and has no
separate native timing sample in this run.

The full pilot runtime passed 771 tests with two existing scheduler skips.
All 66 packaged readiness and reasoning tests passed. Lint, format,
compilation, dependency and wheel checks passed. The same three typing
diagnostics appear in the baseline and current configuration module.

## Earlier catalog comparison

This increment continues the full updated VANCE goal from102812c/85f67cf. Owner
runtime stays disabled, outbound SMS allowance zero and public ingress absent.
The original uncertain SMS, provider403, d36b563 baseline and $0 limit remain.
No provider credential, consent, external business write or runtime promotion is
part of this experiment. All Batches A/B/C remain open.

## Interface

SYSTEM v17 separates public tool reference from the contract allowed for a
particular proposal. ChatReasoner accepts an optional catalog_capabilities map.
It uses that map only for the common prompt text. Actual capabilities still
determine the fully expanded response schema and returned-action name checks.
The host executor, canonical replacement, exact review and dispatch permissions
remain independent and unchanged.

The caller may keep identical contracts or select a nonempty subset of existing
closed anyOf variants. Unknown tools, changed descriptions, invented variants
and empty variant sets are rejected before HTTP. A late system instruction lists
allowed actions and, when necessary, narrowed parameter variants. It follows
retained untrusted history and precedes the fresh clock/latest owner turn.
It explicitly grants no execution permission. Equal explicit catalogs preserve
the ordinary request exactly. Company mode still rejects nonempty tool reference.

SMS and local/phone voice obtain connected definitions once per reasoning context
and derive both maps from that snapshot. Only correction turns pass the public
catalog separately. Existing fake/custom reasoners retain the scoped capabilities
argument; no new tool becomes an allowed proposal merely because it is visible
in reference text. No extra model request, provider switch, fine-tuning or new
ordinary-conversation reply table is introduced. The existing Qwen weights,
runtime, request deadline and retry policy are retained.

```mermaid
flowchart LR
    C[Public catalog] --> M[Model]
    S[Scoped proposal schema] --> M
    U[Owner turn and relevant context] --> M
    M --> P[Proposed action]
    P --> V[Host validation and approval policy]
    V --> E[Durable executor]
    E --> R[Provider evidence]
    R --> T[Receipt-based reply]
```

## Controlled experiment

The previous v16 result had one60-second status deadline following a scoped mail
correction. The first new comparison exposed a confound: voice_replies_v1 declares
three Google capabilities, while the status benchmark installs all eight. Its
cross-phase prefix assertion failed as designed. Preserve its14 actual requests,
raw outcomes, source ZIP and separate diagnostic audit; it is not a causal
acceptance comparison and its journal is not rewritten.

The corrected comparison uses the same ordered Google registry in both phases.
It changes only the control fixture's declared capability envelope; owner text,
expected payloads/status states,60-second deadline and permission checks remain.
The original fixture hash and effective envelope/hash are recorded separately.
The reference uses archived v16 request construction with the new catalog keyword
ignored and the current shared host. The candidate uses v17. Baseline benchmark
module tags describe the current host; per-request variant/prefix hashes and the
frozen reference identify actual request construction.

Requests record only public system-prefix hashes/byte counts, wire action names,
scope presence and the existing numeric latency/token metrics. No auth header,
raw owner audio or real account data enters the trace. Reference controls run
once; candidate controls repeat twice. Candidate mail-correction wire actions
must remain exactly gmail.send, and its public prefix must stay identical through
both mail/status phases before the longer sweep starts.

These phases use separate synthetic benchmark sessions. They measure inference
cache/scope behavior, not same-user memory continuity, real sending or handset
delivery. Status states are fixture journal observations, not newly verified
provider outcomes. Initial warmup failures remain counted; no action is retried
because a model request failed. The exact case inputs and expectations are the
existing public voice/status fixtures. Calendar canaries and the unchanged
repeated calendar/profile/date suites follow only if candidate controls pass.

The coherent reference reproduces the first status deadline: mail2/2, status2/3.
Its system-prefix hash changes at the scoped mail request and changes back for
status. The candidate passes two cycles: mail4/4 and status6/6, with identical
public prefix hashes throughout. Each mail correction's wire action list stays
exactly gmail.send and carries the late scope instruction. Candidate first status
requests take13.729 and14.038 seconds versus the reference's60-second failure;
they report3697 cached/230 evaluated prompt tokens. This controlled trace supports
prefix invalidation as a contributor in this fixture, not a general production
latency guarantee. Correction itself remains slow (about28 seconds).

## Verification scope

Focused reasoning/correction/calendar tests pass103 cases, including six new
scope/input/isolation checks. Request construction proves stable first-message
bytes and separately scoped wire schemas. A model response naming a reference-
only tool is rejected. The complete native results, final regression, commit,
commands and evidence index belong in the completed PROJECT_STATE checkpoint.

A distinct calendar_scope_threads_v1 fixture changes both date and clock time so
the deterministic date-only repair cannot bypass the model. Its transport-level
tests verify the unchanged public prefix, create-only variant, old-proposal
cancellation and fresh approval. A noncompliant provider response attempting an
update is rejected independently of the response grammar. Initial test-adapter
failures are retained separately from product failures; no real provider is used.

The first real-model calendar scope run passes2/4: both initial proposals pass,
but both corrections reach60 seconds. Repeating the full narrowed schema after
variable history costs too much on this machine. The retained implementation
uses a small intersection filter only when existing variants have a provably
unique required constant tag. Other shapes keep their complete constraints.
JSON-aware comparison prevents True from matching1. Full expanded wire schemas,
argument checks and approval policy remain unchanged.

The new calendar filter passes4/4 over two runs. Actual scoped requests remain
create-only, keep the identical public prefix and take52.138/49.001 seconds, with
3695 cached and552/554 evaluated prompt tokens. Whole-turn reply-text median is
43.144 seconds/p9553.089,n4. This is near the budget, not voice latency acceptance.
The generated late scope is264 bytes versus2041. Injected request construction
proves identical public prefixes and wire schemas; full/mail/equal/Company request
bodies remain byte-identical. Only the calendar scope instruction changes.

Across four managed research processes there are78 actual model requests:
12 warmup and66 evaluated. Initial diagnostic comparison14, coherent experiment52,
verbose calendar scope6 and retained filter6 remain distinct. Five benchmark
fixture seeds/two deterministic date-only repairs are separate; injected request
construction is not neural inference. All four model wrappers exit0/close the
port without forced stops. The diagnostic driver's assertion failure and all
deadline failures stay preserved. The coherent repeated calendar24/24,
selected profiles4/4/date holdouts4/4 and calendar canary3/3 remain recorded.

This work spans November17/18. The final calendar filter uses the final source;
earlier sweeps retain their archived source and request-equivalence evidence.
No power policy was changed and no causal hardware-speed claim follows from
these sequential small samples. The previous voice-under-load failure stays open.

No final acceptance is inferred from pending work, a cached prefix or a model's
wording. The prior voice stale-media case, physical microphone/carrier listening,
Hume access, companionship comfort, offline/habitat/dry-crew validation and scale
remain separate gates. A read-only Windows inventory reports Intel UHD Graphics
and no nvidia-smi on PATH; that is not a Vulkan capability/performance result or
permission to change drivers or purchase hardware.

## Final checks

Final portable run633 collected:631 passed/two existing scheduler skips in
671.681 seconds, with ten new tests. Focused113 and selector-focused50 pass.
Six-file Ruff/format, changed reasoning/voice typing, compile/dependency/build
checks pass; whole typing retains the same57 preexisting diagnostics. All43
packaged pilot sources/resources byte-match, and actual isolated ZIP imports
exercise scope filters, full wire schema, source/review binding and expiry.

Next measure the slow repair's prompt/output costs, including unused model
proposal commentary. Preserve generated ordinary conversation, exact receipt
rendering, all approval/dispatch fences and the60-second budget. Current model
latency does not meet the voice target; the earlier under-load media failure
remains unresolved. Detailed commit/artifact/continuity record is in PROJECT_STATE.
