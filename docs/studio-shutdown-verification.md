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

- November 28 current exact runtime `139dfd9`: existing standard installed
  Offline shortcut recipe, real cold-owned local model and default Pocket,
  no competing native/browser job. Start→private URL41.485s, authenticated
  ready46ms, recognition preparing→ready477.282ms, all four exact stock
  voices, 24k native readiness speech29,760 frames in485ms. Supervisor
  ready40.719s; local reviews/reminders/expressive stream available,
  provider workers0 and carrier/external execution disabled. Actual Stop
  closes/reaps all three owned listener roles, no forced job termination,
  root wait/exit0, URL and stop files removed. No owner utterance, physical
  microphone/browser, provider/account action or spend. Private sanitized
  `.vance/owner-standard-headless-current-20261128/readiness-redacted.json`.
- Reproduction with current existing environment:

  ```powershell
  $env:PYTHONPATH='prototype;prototype/tests;ops'
  .\.vance\activity-env\Scripts\python.exe ops/probe_owner_quantized_readiness.py --speech-mode standard --out .vance/NEW-current-offline-ready
  ```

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
