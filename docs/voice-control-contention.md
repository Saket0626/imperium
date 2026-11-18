# Voice controls during local storage contention

This continues the full updated VANCE goal from7094adb/0fb1bed. All Batches A/B/C
remain open. Owner runtime stays disabled, SMS allowance zero and public origin
empty. No real audio, model inference, provider write, new consent or spending is
part of these fixtures. Preserve the original uncertain SMS and provider403.

## Evidence and limits

The previous coverage had one voice-watch acknowledgment timeout plus its SQLite
cleanup error. Three isolated repeats passed. Its original cause remains unproved.
A separate controlled writer-lock probe reproduces a concrete blocking path:
voice-select holds the same loop that must process interrupt. Neither acknowledgment
arrives within500 ms; both arrive after releasing the injected writer lock. That
does not establish that a writer lock caused the original sporadic failure.

Two pre-fix regressions also reproduce blocked controls and cleanup skipping later
resources when closing a session raises. The first candidate exposes another wait:
the played-prefix acknowledgment acquires a writer even for an already-closed
session or a turn with no reply. Stop's own journal update can wait too. All these
local control writes now have a50 ms SQLite busy-wait allowance. Ordinary Store
operations retain their existing10-second allowance. This limits lock waiting,
not operating-system scheduling, disk IO or every operation's total wall time.

The intermediate100 ms allowance measured active-reply interrupt acknowledgments
at342.213 ms median/344.123 ms p95,n3. The50 ms candidate measures212.334/213.534 ms,
n3 in the initial50 ms trial. Final-source repeat:209.410/218.513 ms,n3; an
interrupt behind a failed voice-choice save measures109.601/115.189 ms,n3.
The writer stays held through each acknowledgment. These are synthetic loopback
server acknowledgments, not acoustic playback-stop, carrier or human results.

## State and behavior

- Voice preferences validate the session and read/write settings in one transaction.
  A busy write reports failure, restores the last confirmed browser choice and does
  not clear an independent pending reply. There is no automatic queued retry.
- Acknowledge only persisted played prefixes. Busy writes report uncertainty;
  they never add unverified text to history. A later cumulative acknowledgment can
  save once after contention clears. Redundant completed acknowledgments require
  no new writer and do not turn a known saved prefix into an uncertainty warning.
- Interrupt fences generation, cancellation and reply RAM before its journal write.
  Stop still means speech interruption, not cancellation of external work. If local
  persistence is busy, the response distinguishes context/journal persistence from
  the live fence. Current-generation warnings tell the user when context could not
  be saved; stale warnings cannot replace the current browser status.
- Close similarly fences private RAM first. Pending local journal cleanup is not
  represented as persisted. Explicit later close can reconcile interrupted local
  turns and expire that session once unlocked; it never dispatches external work.
- Each cleanup stage is attempted even when an earlier stage raises. Bounded RAM
  diagnostics distinguish closed, pending and failed resources. An unclosed analysis
  transport is not declared closed. This is not live-provider deletion evidence.
- Store connections close even if a setup PRAGMA fails. No foreign-key, durability,
  approval, account/context, media-freshness or external execution fence is relaxed.

## Repeatable stage tracing

The existing benchmark_voice_stages.py retains its default analysis scenario and
adds --scenario watch for the exact120-round-trip case. It records bounded numeric
database-open/commit-close, voice-preference, session, client send and acknowledgment
durations; no SQL parameters, audio, transcript, expression score or secret. Watch
sample time is synthetic; perf_counter measures the real stage durations. A caller
load label alone is never proof of a model or other load.

Three final idle runs pass:363 total waits, median5.627/p957.783 ms. Three runs under
an independently observed bounded three-thread hash load also pass:363 waits,
median5.254/p956.540 ms. The load process is live throughout the2.453-second trace,
its CPU work is capped at20 seconds, then it exits0 after the parent closes its pipe.
The smaller loaded numbers do not establish a causal speed improvement. Neither
trace explains the original intermittent failure or verifies phone conversation.

Commands use the existing Python environment and PYTHONPATH=prototype;prototype/tests:
focused unittest modules; full test_pilot*.py discovery; benchmark_voice_stages.py
--scenario watch --label idle --runs 3 with an exclusive output path; the private
bounded-load driver; Ruff/format, targeted and whole-pilot typing, compile/pip,
isolated wheel build and actual wheel-ZIP smoke. Six existing browser VM suites
run through the available Node REPL with no Node installation or owner upgrade.

Final test/source/commit records and any remaining failures are in PROJECT_STATE.
The original watch timeout, older analysis stale-media failure, cold startup and
slow model corrections stay open unless their own acceptance evidence exists.
Physical listening, handset/native channels, Hume access/retention/consent, human
comfort, offline crew scenarios and production scale remain separate gates.

## Final verification scope

Broad portable discovery completes645 tests:643 pass/two existing opt-in scheduler
skips,415.577 seconds. This run uses the archived50 ms candidate before the final
no-reply acknowledgment shortcut. That final shortcut prevents a redundant played
acknowledgment from trying a writer or reporting false uncertainty after its prefix
already persisted. All103 affected voice/capture/endpoint/handoff tests then pass
on final sources,44.211 seconds. The eight new tests cover contention, live fences,
retry/prefix idempotency, revoked access, setup failure and independent cleanup.
The original negative run, first incomplete fix and earlier source versions remain
preserved; no failure is silently overwritten.

Six browser VM modules pass61 named groups, including voice-save rollback and
current-generation persistence warnings. Four-file Ruff/format and targeted
local_voice/stage-benchmark typing pass. Whole pilot retains the same57 previous
diagnostics. Compile/dependency/build pass;43 package files byte-match, with actual
isolated wheel-ZIP tests for busy controls, closed-session fences, expiry, scope
and blank-reply contracts. The initial smoke omitted a required fixture argument,
then an import patch missed a CRLF boundary; both harness failures and the final
passing smoke are preserved without rebuilding or changing product code.

The v2 source archive contains final files and a hash-verified broad-run module.
The first archive's reconstructed broad-run copy missed a colon and is explicitly
rejected as source proof; the exact runtime files in that archive were unaffected.
A normalized path lookup also initially failed before writing the replacement.
Final-source probes and the v2 archive hash-match the checked-out runtime/tests.
No acceptance is inferred from the failed collector/harness attempts.
