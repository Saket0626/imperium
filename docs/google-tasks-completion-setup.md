# Google Tasks status completion: separate protected setup (fixture-verified; live gate retained)

Completion has its own namespace and credentials. Google does not offer a completion-only OAuth permission: the documented task PATCH scope is `https://www.googleapis.com/auth/tasks`, a broader permission that can create, edit, organize and delete tasks. The local VANCE contract allows only separately reviewed exact task completion. Do not reuse a read, create, or reschedule credential, client, protected key, or consent proof.

The future private configuration profile has exactly these fields. It is not accepted as production activation today:

```json
{
  "google_tasks_completion": {
    "enabled": true,
    "operations": ["tasks.task.complete"],
    "client_id": "<separate desktop client ID>",
    "client_secrets_file": "<absolute independent private path outside checkout and state>",
    "encryption_key_env": "VANCE_GOOGLE_TASKS_COMPLETION_ENCRYPTION_KEY"
  }
}
```

Test-only setup validates the separate profile, exact identity and selected list IDs, OAuth online token (no refresh), and unique profile-bound PKCE S256 loopback callback `/tasks-completion/oauth/callback` and completion path. Two separate explicit reviews frame the exact metadata-only verification. Two rounds of identity–list–identity checks bracket final review; no task listing, task record read, or write is reachable by setup. The protected store uses its own encrypted `google-tasks-completion/google-tasks-completion.sqlite3` payload and independent central owner/admission-epoch/revision CAS. It rejects another namespace, owner/route changes, stale/reused approval, key/client/file aliases and any unapproved staged publication.

## Local lifecycle

- `revoke_owner_tasks_completion(...)` requires exact current owner and explicit revision confirmation, the owner worker lock, and a purpose-specific protected manager callback bound to the reviewed owner epoch. It deletes the local credential payload and advances only the completion admission; the global owner context is retired. Other provider grants are not revoked. Undispatched completion work is cancelled; issuing remains uncertain. An abandoned encrypted pending-connect or pending-revoke can only be explicitly superseded by local revocation (not silently admitted). This does **not** revoke consent at Google.
- `tasks_completion_receipt_erase.erase_receipt(...)` is a separate explicit local operation, available after local revocation if the exact owner, verified central approval and terminal protected receipt are still provable. It removes the encrypted provider identity/review/version content, preserves the permanent hashed review/source/operation fence, generic historical outcome and owner audit, and does not read or mutate Google. An interrupted local audit may be repaired from the exact tombstone, never by repeating completion. Issuing, unresolved/uncertain or wrong/private receipts are refused; no claim of forensic backup erasure or deleting a Google task is made.

## Operator plan (only)

```powershell
.\ops\vance-google-tasks-completion-setup.ps1 -Config <private-config> -Account <owner-id> -ExpectedEmail <expected-email> -TaskListId <exact-list-id> -PlanOnly
```

PlanOnly verifies config shape and explicit independent client/key references, without opening the client file, reading secret material, contacting Google, launching consent, opening the actual journal or implying availability. Non-plan invocations refuse before touching configuration. The direct Python setup entry is also hard-gated. Trusted setup/revoke/erasure seams are exercised using isolated local fixtures only; no production construction of the completion Service or real consent is exposed.

## Evidence / remaining boundary

- Official [Task PATCH scope and method](https://developers.google.com/workspace/tasks/reference/rest/v1/tasks/patch), [Task resource](https://developers.google.com/workspace/tasks/reference/rest/v1/tasks), [Google native-app OAuth](https://developers.google.com/identity/protocols/oauth2/native-app), [conditional request guidance](https://developers.google.com/workspace/tasks/performance). The documents describe status and ETag, but do not independently demonstrate this application's exact conditional completion behavior on live Google data.
- Reproducible tests: from repository root set `$env:PYTHONPATH='prototype;prototype/tests;ops'`, then `.venv/Scripts/python.exe -m unittest test_pilot_tasks_completion_admission test_pilot_google_tasks_completion_setup test_pilot_studio_tasks_completion -v`. Coverage includes actual disposable OAuth callback/token and exact metadata HTTP, real central CAS + separate credential storage, copied Windows launcher PlanOnly/no-secret proof, independent read/create/date grant fences, abandoned-stage revoke and terminal erasure after revoke, no re-send of unknown effect, actual verified completion readback.
- Browser regression: `ops/test_voice_studio_tasks_completion.py --chrome <Chrome executable> --output <new directory>` tests the authenticated normal Studio selection with the actual protected manager/central admission and loopback provider.
- The production configuration/runtime remains deliberately gated pending genuine independently authorized owner consent and separately approved live conditional behavior verification against an approved disposable task. Do not enable ordinary owner task mutation before that evidence and operational review. No genuine money, provider access, credential, or task change was used.
