# Verify owner Studio shutdown without a false network conclusion

Two distinct issues surfaced in an actual bounded owner-offline Studio
verification: a successful authenticated model/speech launch but the previous
one-shot port check reported cleanup unverified; a local recognition warmup
later reported unavailable. This change fixes the cleanup proof only. ASR
preparation is investigated separately; do not claim the whole voice path
passed because the browser or renderer was ready.

The former 0.2-second `connect_ex` treated every nonzero result as closed,
including ambiguous timeout. On the actual Windows host a disposable closed
port returned WSAEWOULDBLOCK for short timeouts and explicit refusal only at
approximately two seconds. The launcher now reads the selected port using
the Windows documented IPv4/IPv6 LISTEN table, restricting evidence to a
selected-port boolean rather than names/PIDs of other listeners. If that
observation is unavailable, only explicit local refusal proves closure.
Timeout/other errors remain indeterminate. Never kill an unattributed listener.

First reap owned children, then confirm two consecutive absent/refused
observations of each actually started role within four seconds, recording
role, attempts, transition, elapsed time and optional reappearance. A
persistent open/reappearing/indeterminate role fails closed and retains the
owned kill-on-close job. Unstarted reservations are not claimed closed; an
independent warm model lease is released and verified by its own contract,
not killed or expected to close as an owned Studio listener.

## Actual evidence

- Original `.vance/studio-offline-owner-check-20261127-resume/report.json`:
  ready, 116.2s under concurrent regression load, all children reaped but
  closure unverified. Old report lacked per-role evidence; preserve it.
- Recheck `.vance/studio-offline-owner-check-20261127-resume2/report.json`:
  ready, 133.5s under concurrent load; all three actual children reaped.
  Native model port was initially open and became absent twice after a
  bounded 3.016s cleanup, other listeners absent, all ports closed, `stopped`.
  This demonstrates why a single immediate probe was insufficient. No
  external provider worker, no owner-message submission or spend.
  The sanitized authenticated `auth.json` confirmed offline mode, no external
  execution/carrier, local reviews/reminders, four expressive voices and work
  media; ASR prepared then became unavailable. No claim of mic readiness.
- 25 launcher tests cover actual disposable Windows IPv4/IPv6 listener
  observation, delayed close, persistent unowned listener, indeterminate and
  reopened states, strict fallback, graceful cold/warm ownership and lease
  behavior. Six separate benchmark-driver tests passed in the same invocation;
  Ruff passed. No native model was launched by the fixture tests.

These timings are under concurrent regression CPU load, not normal user
launch performance. The actual old and new private reports remain unchanged.
