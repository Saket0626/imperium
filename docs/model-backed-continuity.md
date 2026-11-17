# Model-backed dialogue and work continuity

The status question-table description below is historical. The next increment
replaces it with a model-selected internal read tool; see
[model-selected status](model-selected-status.md) for current behavior and evidence.

The November17 owner direction is explicit: VANCE is an application layer around
a general foundation model. The model generates conversation, clarification and
structured proposals. Application code supplies versioned instructions, relevant
account/context memory, style/voice settings, tool contracts, permissions, durable
execution and verified outcome facts. This increment does not train or fine-tune
foundation weights. The configured base remains the existing local Qwen model.
The current ChatReasoner adapter uses a chat-completions contract; other providers
need a compatible or separate adapter plus approved access/budget. No new commercial
provider has been connected or tested here.

## Dialogue changes

Removed social greeting/named-thanks/name/identity replies from `quick_replies.py`.
Those ordinary requests now call the configured reasoner with the actual profile
instruction and history, in SMS/local voice/phone/company as applicable. Tests
prove the returned wording is the model's supplied text and that profile changes
change the model context. Exact Butler/Robotic/Friend reference SMS fixtures remain
examples/previews/evaluation inputs; they are not a lookup table for conversation.

`reply_guard.py` v2 and correction presentation no longer require English question
openings or extract/rewrite a model question. They preserve whole supported
clarifications, including multilingual punctuation, names and addresses/times with
periods. The finite guard still rejects recognized unsupported work claims, and
actual execution requires validated arguments and current permission. This is not
a semantic guarantee about every possible model statement or language.

Deterministic contact/mute/approval controls, critical receipt facts and exact
clock/arithmetic fast paths remain. The remaining bounded natural-status shortcuts
are read-only host lookups; generalizing them to model-selected `task.status` tool
use is the next model-layer task. Do not expand ordinary conversation through more
literal phrase tables. No second model call is added to each confirmation.

The existing Windows signing-policy failure still blocks the saved local model
DLL. Actual Qwen dialogue, warm/cold timing and human voice quality are unverified
in this increment. Synthetic reasoners below are explicit test fixtures; they are
not VANCE's production brain or evidence of live model quality. The previous
six-case/54-turn social shortcut timing is historical. The current deterministic
benchmark selects only arithmetic/local time:18/18, median44.838/p9575.495ms to
reply text, n18, while project tests ran. Host load is uncontrolled; these are not
model or first-audio timings and are not a before/after speed claim.

Existing explicit endings such as bare thanks/bye can still end a conversation
through channel controls without another model-generated question.

## Context handoff boundaries

An actual Store/shared-channel replay exposed four failures in five initial tests:
normal replies could survive company activation, late playback acknowledgments
could save an unheard tail after on/off, and reprocessing a normal intake could
rebind it into the new private context. The failing `handoff-baseline.txt` remains.

New `normal_turns` records only account/event IDs and the captured company-state
generation. It contains no conversation/audio/expression content. Intake binds
once, aliases only conversation-derived output, and never rebinds old input.
Current-generation checks now fence normal replies as well as company replies.
Returning to normal mode does not revive an old generation. Legacy unbound
conversational output cannot replay across a recorded transition; unrelated action
notifications retain their independent account/contact authority.

The final SMS proposal transaction also checks context before creating a new
proposal/review. Already-approved business actions and their provider journals are
not cancelled by stopping a reply or switching context. Saved receipts remain
inspectable through a fresh authorized status request in the appropriate context.

The signed/PIN phone fixture exposed a separate provider-cache gap: the old
ready reply could still appear in generated TwiML after switching context. A
replaceable read-only `reply_authorized(call_sid, sequence)` contract is now wired
by VoiceRuntime. It rechecks shared context before caching/emission; a stale or
failed context check clears the cached reply and offers a fresh turn without
emitting private old text. Standalone adapters can supply their own callback.
This cannot retract audio already submitted to a carrier. No acoustic or live-call
acceptance is claimed.

An actual authenticated loopback WebSocket test plays a simulated3-character
prefix, switches context from SMS, verifies the context notification/RAM cleanup,
rejects the late full acknowledgment and continues a company game. SQL retains
only that acknowledged normal prefix. Playback is simulated, not human hearing.
The initial new test omitted the required `complete` field; the protocol correctly
closed it. The fixture was fixed without relaxing the protocol.

## Abrupt crash and read-only outcome recovery

`ops/probe_recovery_handoff.py` uses the existing intercepted GoogleHTTP transport,
real GoogleConnector, encrypted durable journals and shared worker. A file-backed
synthetic mailbox is independent of the child. The child has only a filtered OS
environment and a temporary synthetic key; no owner configuration or provider
credential is loaded. It exits through `os._exit(23)` during verification after
the accepted API ID is durable, without Python cleanup.

Six cases (three profiles × two runs, three correction phrasings) passed. In each:

- One exactly approved MIME message survives in the synthetic mailbox, with exact
  To/Subject/body. The provider rewrites RFC Message-ID; accepted API ID recovery
  still succeeds. The old executor is running/issuing until its lease expires.
- Status reports uncertainty, company on/off invalidates the old normal reply,
  and the existing correction workflow queues a read-only reconciliation job.
- A fresh Store/connector resumes the original operation. Every recovery request
  is GET; the mailbox still has one send and the action table one original action.
  There is no replacement send or changed recipient. Model fixtures are called
  once for the original proposal; no actual inference is performed.
- The original task becomes verified from its persisted provider receipt. A fresh
  status shows the saved result and keeps recipient delivery unconfirmed.
- A core SMS delivery callback can beat local acceptance persistence. Duplicate,
  contradictory/out-of-order and wrong-ID callbacks yield reconciled/duplicate/
  refused/refused; late acceptance cannot overwrite delivery. Notification delivery
  never changes the Gmail receipt's unknown recipient-delivery state.

This is the existing correction-initiated read-only workflow, not a new automatic
recovery service. The callback exercise tests core state ordering, not provider
authentication or real handset delivery. No network provider, SMS adapter, actual
language model, microphone or carrier session is attached to this probe.

## Reproduction and evidence

```powershell
.venv/Scripts/python.exe -m unittest discover -s prototype/tests -p test_pilot_context_handoff.py -v
.venv/Scripts/python.exe ops/probe_recovery_handoff.py --runs 2 --output .vance/new-recovery-report.json
.venv/Scripts/python.exe ops/probe_reply_claims.py --output .vance/new-dialogue-report.json
.venv/Scripts/python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
```

Fourteen new tests. Final545 collected:543 passed/two existing scheduler skips,
156.441s. V3 dialogue/claim replay156/156 across26 cases/three profiles/two channels
preserves full model clarifications and rejects the tested unsupported claims.
V1/V2 corpora/reports remain unchanged. Initial540 regression had2 failures/28
errors because isolated transport tests assumed the removed greeting shortcut;
their shared harness now supplies an explicit synthetic conversational reasoner.
Cancellation tests use factual controls to avoid invoking their deliberately
action-producing fixture for an unrelated new greeting. No production guard was
relaxed to satisfy an obsolete fixture assumption.

Nine changed modules pass targeted mypy; whole mypy retains57 normalized existing
diagnostics in six files,36 modules. Lint/format/compile/dependency/build checks
pass. All41 packaged Python/HTML/JS files match source, and an actual isolated ZIP
import checks social→model routing, factual replies, context invalidation, phone
callback contract and assets. Wheel SHA256:
`9609afe462301a5d5742ea3c7d68e93ee56b96ed04e7585d69d9da77017967f9`.

Private reports: `handoff-baseline.txt`, `handoff-phone-baseline.txt`,
`handoff-regression-{initial,verified}.txt`, `handoff-mypy-verified.txt`,
`handoff-package-verified.json`, `recovery-matrix-initial.json`,
`dialogue-claims-v3.json`, `dialogue-facts-only.json` and the source/artifact index.
The whole goal stays active/all A/B/C open. Owner task Disabled/SMS0/public origin
empty/original uncertain SMS hash/recorded403 preserved. No signing-policy bypass,
model/provider switch, real provider action, new live access, public ingress or
spending. Model/handset/native messaging/call/Hume/human/scale acceptance remains
open. Next: model-selected internal status tools and legitimate trusted-runtime
feasibility, preserving every execution/receipt/context boundary.
