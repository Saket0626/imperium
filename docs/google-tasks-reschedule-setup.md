# Google Tasks reschedule independent setup (fixture-only)

The exact host operation is `tasks.task.reschedule`, **not live-enabled**. This is a separate protected admission, not an extension of the read-only or create grant. No provider consent, real credentials, real account data, task mutation, spending or externally reachable callback was used for this verification.

## Configuration and host boundary

The closed private config section is:

```json
{
  "google_tasks_reschedule": {
    "enabled": true,
    "operations": ["tasks.task.reschedule"],
    "client_id": "<independently registered desktop client ID>",
    "client_secrets_file": "<absolute private path outside state and checkout>",
    "encryption_key_env": "VANCE_GOOGLE_TASKS_RESCHEDULE_ENCRYPTION_KEY"
  }
}
```

This is only an intended future configuration, not a request to register a new app or generate a key. The protected directory is `<state>/google-tasks-reschedule`; exact central admission must be independently initialized, not inferred from another Google grant.

The Google desktop OAuth profile `tasks-reschedule` has unique callback and completion paths (`/tasks-reschedule/oauth/callback`, `/tasks-reschedule/oauth/complete`) and a one-use PKCE proof bound to the profile. It requests the same broad Google Tasks OAuth scope (`https://www.googleapis.com/auth/tasks`) and exact required identity scopes as creation, with explicit disclosure that Google allows creation, editing, organization and deletion of all tasks. VANCE's intended local operation permits only separately reviewed date corrections of previously verified VANCE-created ordinary tasks. The host must separately pin independent client ID, private client file, key reference and decoded protected key material, check reciprocal peers, and verify live conditional semantics before using this profile.

`google_tasks_reschedule_setup.setup_owner_tasks_reschedule(...)` is a trusted fixture seam, requiring an explicitly injected positive reschedule host readiness callback, exact `RescheduleAdmissionFence(owner_epoch, admission_epoch, revision, event)` and protected manager, explicit initial and final reviews, an injected candidate acquisition and HTTP session. The real owner-worker lock is held. It verifies intended email and stable Google subject and reads only the exact admitted list metadata between identity reads; it repeats identity and list metadata after review. It never reads task records or changes a task. Review expiry, misbound peer/client, changed owner/central fence, prior subject mismatch and list change deny publication. The protected manager's on-change callback must implement authoritative owner/revision/admission CAS; the setup helper does not create that authority. Protected publication encrypts credential material and selected admitted IDs; no fetched list title is saved.

No live operator entry can invoke the fixture seam. The Python module directly fails with `tasks-reschedule-live-setup-gated`. The Windows command supports **shape-only** planning:

```powershell
.\ops\vance-google-tasks-reschedule-setup.ps1 -Config <private-config> -Account <owner-id> -ExpectedEmail <intended-google-email> -TaskListId <exact-list-id> -PlanOnly
```

Optional `-ExpectedSubject` and `-ReplaceExisting` are explicit planning values. PlanOnly reports only generic operation, count, scope and gate; it does not open the client file, inspect protected keys or DPAPI, validate the owner journal, launch a browser, initiate consent or call the provider. This is not account availability or verified grant admission. Omitting PlanOnly fails before any config/credential read. The intended private file and existing key must be validated by the future real host; no token paste/manual import bypass is present.

## Validation and remaining gate

`$env:PYTHONPATH='prototype;prototype/tests'; .vance/activity-env/Scripts/python.exe -m unittest test_pilot_google_tasks_reschedule_setup -v`

14 focused tests use actual disposable localhost OAuth callback/token and exact metadata HTTP, isolated encrypted SQLite/CAS, independent same-scope creation and read-only peer grants, and copied Windows launcher PlanOnly proof with unread invalid DPAPI/client fixtures and a secret-reader tripwire. Exact callback state/PKCE/one-use and cross-profile same-scope proof rejection, no refresh token, failed scope/expiry/identity/list/fence/review/worker checks, peer independence and zero task HTTP effects are exercised. The copied launcher also proves non-plan refusal precedes config read and Python direct entry is gated.

Before live setup: authoritative central owner/namespace CAS integration, reciprocal peer key/client isolation in all selected runtime profiles, exact owner Activity review/dispatch, and verified live Google Tasks conditional PATCH/ETag and recurrence/no-related-effects semantics (see [contract](google-tasks-reschedule-contract.md)). Do not activate the write capability on genuine tasks until these gates are met.

**Later integration:** see [Studio exact Activity fixture](studio-tasks-reschedule.md). Central independent admission and an explicitly injected authenticated Studio service now have local disposable HTTP/browser proof; the production configuration, live provider semantics and actual consent remain gated. Earlier standalone scope statements describe the initial contract.
