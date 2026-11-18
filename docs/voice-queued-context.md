# Queued voice context and worker storage boundaries

This continues the full updated VANCE goal from6bec910/43703b1. All Batches A/B/C
stay open. Owner runtime remains disabled, SMS allowance zero/public origin empty.
No foundation-model inference, provider write, real audio, consent, ingress or
spending is part of this increment. The uncertain SMS/provider403 remain intact.

## Reproduced failures

Two pre-fix loopback tests expose a silent blocked start and a missing queued-context
notification. A separate SQL-graded race demonstrates the stronger problem: the
worker can finish before polling notices a context change, and queued synthetic
private text is stored in personal generation1. That failure blocks acceptance of
the affected path. Preserve all original negative logs and the43703b1 reference;
this is a synthetic isolation failure, not evidence of a real owner's data leak.

The old start and ready-publication transactions also hold control locks while
waiting for ordinary SQLite writes. An exception's journal cleanup can retain the
worker while it waits. Changes below address those boundaries without allowing
inference or actions from an unpersisted message.

## Contract

```mermaid
flowchart LR
    I[Authenticated intake and current context generation] --> Q[One bounded RAM message]
    Q --> J[Write transaction rechecks context]
    J -->|same context| D[Persist input before inference]
    J -->|changed| X[Reject and ask to resend]
    D --> M[Existing model and host action policy]
    M --> R[Durable ready record before voice reply]
```

Each pending message carries a host-read intake context generation. The snapshot
is not a permission grant or text supplied by a model. Polling can discard a stale
pending message promptly; begin also rechecks the snapshot inside its actual write
transaction before inserting any user text. A switch away and back still changes
the generation. Old queued text cannot silently acquire a new context. Fresh text
received in the new context remains usable and runs once.

Start and ready-publication writes use the existing50 ms local-control SQLite busy
allowance. Failed starts roll back before input, inference reservation or proposal
creation and emit a request-correlated error without an unpublished generation
that the browser would ignore. There is no autonomous retry or delayed replay.
Busy failure cleanup is bounded and recorded as pending; other cleanup failures
are recorded as failed without replacing the original reply failure.

Usage reservation/accounting remains durable with its existing Store behavior.
It can keep the old worker waiting for storage, but does not hold the voice-control
lock. Stop can fence the generation/token while that accounting completes. The
reservation stays consumed and the returned token usage is retained, with no
second model request or free retry. This is not an assurance that every operation
continues normally while storage is unavailable.

A voice failure is not an external-action cancellation. A late model proposal
after Stop creates no task. A proposal already committed before voice publication
fails remains proposed, with the same exact payload, approval requirement, waiting
review and zero dispatch attempts. No completion or provider delivery is inferred.

Context-change errors are correlated with the active browser request. Old errors
cannot clear newer work. Valid context changes stop playback/capture and clear the
old thread, draft and partial transcript. Presentation facts, profiles, Google
contracts and action/approval/dispatch permissions remain unchanged.

## Verification

- Eight new regressions cover busy start/publication, context switches, transaction
  rechecks, late proposals and valid new-context recovery. The transition matrix
  includes work→personal, personal→normal, normal→crew and away→back.
- Broad653 collected:651 pass/two existing opt-in scheduler skips,354.792 seconds.
  Runtime Python stays byte-identical throughout and after that run. Test-only
  strengthening afterward waits for token-accounting entry before Stop, checks
  the exact usage receipt and includes the already-committed proposal case.
- The strengthened eight methods repeat three times:24/24 in23.188 seconds,
  including the transition subcases. ChatReasoner is patched to reject unexpected
  inference; zero calls occur. Actual SQL state, exact payloads and model-call
  counts grade the fixtures rather than the assistant's wording.
- Affected57 tests pass20.705 seconds before the final test-only strengthening.
  Six browser VM suites pass62 named groups on final resources. Two-file Ruff/
  format and local_voice typing pass; whole pilot retains57 old diagnostics.
- Compile/dependency/build checks pass. All43 packaged files byte-match; actual
  isolated wheel-ZIP smoke verifies context pinning, busy controls/close, expiry,
  scope and blank-reply contracts. Source archives retain broad-start, final
  resources and strengthened tests separately. No discarded failure is relabeled.

Commands use the existing Python environment and PYTHONPATH=prototype;prototype/tests:
focused unittest modules, full test_pilot*.py discovery and three repeated worker
suites; Ruff/format, targeted/whole typing, compile, pip check, isolated pip wheel
and actual -I ZIP smoke. Existing Node REPL imports the six VM modules; no runtime
installation or owner upgrade. Commit/hash/continuity details are in PROJECT_STATE
and the private voice-worker-storage evidence index.

Next check intake-time anchoring for queued calendar requests across midnight:
context is now pinned, while begin currently timestamps the journal at dequeue.
Grade the actual canonical date before deciding whether another change is needed.
Retain the original sporadic watch and analysis stale-media failures as unresolved.
Cold startup/slow model turns, actual mic/handset/native/carrier conversation,
Hume access/retention/consent, human comfort/offline crew and scale gates stay open.
