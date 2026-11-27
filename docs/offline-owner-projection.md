# Credential-free owner Studio

An explicit owner `-Offline` session now works even if the same normal owner
has saved current Canvas, Workspace and GitHub read grants (and a separate
Gmail/Calendar grant). The launcher passes an explicit `--owner-offline` flag;
the child rejects provider-bearing offline configuration and does not open any
protected provider manager. It permits the configured local loopback model and
local exact reminder reviews only. It does not start a general queue worker,
refresh a provider, claim pending external work, send a text or call, or retire
a grant simply because its key is absent. The normal runtime's provider reply
guard remains unchanged.

## Separate offline context

- The offline session has a durable mode marker tied to the same authenticated
  owner route and global owner epoch. A real route change or committed provider
  revocation invalidates the session, including a late model result. A staged
  revoke not yet applied to the journal is safe offline because no provider
  data or execution is accessible in this mode.
- Model history is restricted to the current offline session and current
  normal/private scope generation. Prior connected messages, saved provider
  receipts, work status, calendar/contact/revision focus, and home draft
  payloads do not enter that projection. Heard local assistant prefixes can
  still be persisted and recovered after a short journal contention.
- Explicitly saved owner facts remain available. New authenticated Remember
  and Studio saves have a durable fingerprint proving the specific value and
  source. Older facts are admitted only with surviving exact owner-message or
  Studio save proof. Unknown legacy records and provider imports remain stored
  under their original retention rules, but are withheld offline. A user can
  review and explicitly re-save a genuine legacy fact in normal Studio. The
  offline memory editor cannot overwrite or erase a hidden record by guessing
  its name or presenting an online digest.
- Company uses its existing shared private context identity and recall setting,
  but only scoped explicit private facts and same-session offline history.
  The offline view reports offline link and check-ins off without changing
  their saved settings. Home draft and connected check-in operations are
  unavailable; the wire rejects a draft request before reading content. An
  explicit Company on/off or mute/recall control retains its usual local scope
  semantics, including stopping check-ins on an explicit Company off.
- The existing local reminder journal remains usable, with exact future time
  review, quiet/private policy, and no carrier notification. An on-demand
  local-only briefing reports local reminders and says that Calendar, Gmail
  and connected provider results are not included. The connected scheduled
  briefing and its previous output are not loaded or changed offline.

This is not a guarantee that unrelated, separately authorized online workers
stop when an offline session opens; the offline runtime itself has no such
worker or authority. The current pilot's live worker remains disabled. Ending
the offline session and rejoining normal Studio restores the existing connected
grant availability without reauthorization, provided no genuine intervening
revocation or expiry occurred. Offline history is intentionally not imported
into a fresh offline session: use explicit local facts/reminders for durable
continuity.

## Evidence

Fixture-only tests, no native model invocation or provider credentials:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .venv/Scripts/python.exe -m unittest -q test_pilot_offline_owner
& .venv/Scripts/python.exe ops/test_voice_studio_owner_offline.py --output .vance/studio-owner-offline-company-browser-replay-20261201
```

The actual Chromium replay used three currently connected disposable fixture
grants, one prior verified GitHub receipt and a pending exact local GitHub
approval. It verified the offline banner/provider rows, empty old activity,
local model input exclusion, proven fact inspection and save, connected-read
refusal with no reasoning call, exact reminder approval and durable local
schedule, hidden private home draft UI, disabled check-in controls and refusal
of their direct commands. The prior draft and check-in settings remained
unchanged through offline use; the old external task/result were not modified.
An actual normal online rejoin displayed all three saved authorizations.
Report: `.vance/studio-owner-offline-company-browser-replay-20261201/report.json`;
screenshots include `actual-offline-studio`, `offline-local-reminder-verified`,
`offline-company-connected-controls-disabled`, and
`online-grants-preserved-after-offline`. All provider/carrier effects were zero
during the offline replay; $0 spent. This does not establish live access to a
school, Workspace or GitHub account, native speech quality, or carrier delivery.
