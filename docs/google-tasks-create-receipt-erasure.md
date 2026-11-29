# Owner-local removal of one protected Google Tasks create receipt

VANCE's separate create-only Tasks capability keeps the exact Google-created ID,
original protected approval binding, and verification details in its encrypted
operation journal. An owner can now remove that local content while retaining the
permanent operation/review replay tombstones and central action history.

This is a private local operator command, not an assistant/tool action. Close
Studio and any managed VANCE worker first. Use the exact local action ID from
Activity, not a Google task ID. From the repository root in an interactive
PowerShell terminal:

```powershell
.\ops\vance-google-tasks-create-receipt-erase.ps1 -Config .\pilot.local.json -Account <owner-account-id> -ActionId <local-action-id>
```

The angle-bracketed placeholders are values to replace, not literal syntax.
The operator sees the exact local action ID and historical outcome (`verified`
or `uncertain`), then must type `ERASE LOCAL RECEIPT <local-action-id>` exactly.
No recipient, task title, subject, tasklist ID, Google-created ID or key is
printed by the erasure command. Ctrl+C or any other confirmation cancels.
Noninteractive use is rejected by the Python CLI. The Windows wrapper uses only
the existing independent DPAPI-protected Tasks create journal key (or its
existing process-local reference); it does not generate a key, require an OAuth
client file, read a grant, renew a token, contact Google, or send anything.

The configuration needs version 1, the existing owner state directory and
`google_tasks_create` with `enabled` (true or false),
`operations: ["tasks.task.create"]` and the independently named
`VANCE_GOOGLE_TASKS_CREATE_*ENCRYPTION_KEY` reference. A prior client setup file
may be absent. Both the central and encrypted journals must already exist.
The current owner must be enabled, provisioned and in normal unmuted scope.
The command holds the existing worker lock; no live Studio or dispatch may race
the deletion. It verifies the immutable exact action, original authenticated
normal source, approval digest, historical protected binding, and central
terminal status. Current connection revision/expiry is deliberately irrelevant:
a receipt can be removed after consent expires or after explicit local revoke.
A changed owner or scope, invalid source, active action/lease, revision hold,
missing/corrupt protected journal or wrong key prevents content removal.

## What changes and what does not

- The protected operation becomes an `erased` tombstone, with encrypted payload
  set to NULL. Exact operation and review replay fences survive. The generic
  local deletion audit `tasks-create-receipt-erased` records only source and
  erasure flag, not provider ID, scope, title or digest. A repeated exact command
  reports already erased without another destructive confirmation; if a crash
  occurred between tombstone and audit commits, an exact retry completes only
  that audit. A missing or mismatched tombstone is not proof of erasure.
- The original central verified/uncertain outcome, its audit, owner-authored
  literal form/title and central structured action remain. They are not a
  remaining protected provider ID and are not newly exposed to the model. The
  verified provider reference is no longer available from the active journal.
- An uncertain action remains uncertain, including one with a previously known
  accepted ID. Erasure deliberately makes that provider-ID reconciliation
  unavailable. The unresolved exact duplicate block stays intact; deletion is
  never permission to resubmit. No provider write, read, or Google task deletion
  is performed. No full conversation deletion, secure forensic erasure, external
  backup deletion, or Google server-side consent revocation is claimed.

## Reproducible verification

Windows project environment, from repository root:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_tasks_create_receipt_erase
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/tasks_create_receipt_erase.py prototype/tests/test_pilot_tasks_create_receipt_erase.py
```

Ten tests passed against isolated synthetic owner stores, real encrypted
SQLite journals, disposable Google HTTP fixtures for the *prior* creation
and a copied Windows CurrentUser DPAPI wrapper. During erasure the tests forbid
provider requests and grant loads. Coverage includes unchanged historical
outcomes/messages, one-use tombstone/review fences, idempotence and cross-DB
audit repair, known/unknown uncertainty, revoked/expired grant, wrong owner or
proof, cancelled prompt, changed scope, live worker lock, private Company scope,
noninteractive terminal, wrong key, invalid tombstone, and only the exact
protected key passed to the copied launcher. These are fixture proofs, not a
live Google test or deletion of actual owner data.

## Actual owner Activity integration

A current admitted normal owner can reopen the historical action after protected erasure. Both exact tombstone and one generic deletion audit are required before the renderer says the protected content was removed; no provider task ID, new provider verification or recovery offer. Original action state and owner-authored literal details remain historical. Missing/corrupt receipt without exact erasure proof is not described as deleted. Actual Chromium with disposable verified task and explicit local erasure showed the historical-only note, exact central action unchanged, no provider requests after erasure, no provider ID or Check accepted task. Strict owned Chrome11→0, report `.vance/studio-tasks-receipt-erase-20261129/report.json`. No actual owner data deleted.
