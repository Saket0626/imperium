# Microsoft To Do create — separate setup/admission and host integration plan

The provider contract and source documentation are in [microsoft-todo-create.md](microsoft-todo-create.md). This is a new reviewed capability in the existing Microsoft To Do surface, not an additional app or a broader read grant.

## Fixture-only setup

Existing eligible Microsoft personal or work/school account, separate registered public desktop application, independently granted delegated scopes `User.Read` + `Tasks.ReadWrite`, and actual explicit owner consent remain live prerequisites. [Microsoft desktop application registration](https://learn.microsoft.com/entra/identity-platform/scenario-desktop-app-registration), [PKCE authorization code flow](https://learn.microsoft.com/entra/identity-platform/v2-oauth2-auth-code-flow) and [redirect URI loopback rules](https://learn.microsoft.com/entra/identity-platform/reply-url) underlie the exact closed OAuth test profile. The independent configuration callback is `http://localhost/vance-microsoft-todo-create`; an ephemeral loopback port is captured by existing private state/nonce/PKCE and one-use signed ID-token verification. No generic custom scope, secret, refresh token, consent callback reuse or token paste. The provider write scope is broader than the only admitted action: it can permit other task operations that this VANCE adapter never exposes.

The setup fixture class requires exact synthetic client/subject/token identities, disposable designated local state root, authenticated enabled/provisioned owner, separate manager, explicit fixture flag, injected disposable session/browser and existing worker exclusion lock. It verifies independently captured current central owner/admission/revision plus Company scope generation. No actual browser or real token can pass the setup fixture gate. `ops/vance-microsoft-todo-create-setup.ps1` and Python setup main are deliberately unavailable before any config or key access; do not advertise a live command.

Future independent runtime profile key `microsoft_todo_create` and dedicated protected key reference `VANCE_MICROSOFT_TODO_CREATE_*ENCRYPTION_KEY`, exact sole operation `microsoft.todo.task.create`, distinct Microsoft client ID, expected subject and tenant. No existing To Do read, Mail, Calendar, Contacts, Teams, OneDrive or OneNote credential reuse. The pure closed runtime validator returns canonical client/tenant/subject/key/operation fields and refuses any embedded credential or unknown profile field. The exact runtime directory is microsoft-todo-create; its separate grant and operations SQLite files must be unlocked only by the independent protected key. Existing launcher peer checks reject shared client/key reference/value; setup host must bind protected manager callback to the exact owner epoch at the start of the operation, not before another provider publication.

Setup has two explicit one-use digest confirmations:

1. Exact owner, client, tenant, subject, chosen list IDs, broader provider scopes, create-only local operation and replacement revision before requesting consent.
2. Signed account and tenant identity, exact privately owned/unshared list metadata, unchanged reviewed list IDs/names, provider scopes, expiry, operation and revision. Fresh bracketed GET/recheck before the protected publication CAS. No task content, task creation, list discovery, recipient or membership data during setup. A currently bound existing subject/tenant cannot be silently replaced. Local grant revocation must not claim server-token deletion or undo any accepted action.

The central `todo_create_admission` boundary is separate from all read namespaces and Google Tasks create. It must be migrated by the Store host transaction, revoke/route changes must cancel unissued tasks and mark issuing tasks uncertain, and runtime unbound manager recovery may only recognize an exactly already-committed publication. Do not treat an encrypted token by itself as authority.

## Host integration and acceptance matrix

Implement only a normal authenticated owner-local Studio form for exact selected write-admitted list, literal title (1–200 characters), optional explicitly resolved `due_utc` ISO UTC timestamp. Show the user the local time/calendar date and UTC conversion before review when a local IANA zone is supplied. Date-only or ambiguous time is not enough for this initial provider contract. No default list, inferred title/recipient, model execution, SMS, carrier, crew/private/Company/offline action. Exact source is `microsoft_todo_create_plan.command(args)`, closed JSON and immutable approval payload, masked entirely from model history. Do not turn instructions about the task into an outgoing title.

Use an independent `TodoCreateApproval` bound owner/tenant/subject, original operation ID, task/admission epochs, grant revision, exact session/review ID, title/list/due, approval digest and expiry. Recheck all at proposal, review, dispatch, and receipt publication. The primary broker must persist issuing before invoking adapter's mandatory `before_insert()` reservation proof; protected journal separately persists issuing before one POST. Never retry a post after uncertainty. Central generic historical outcome must exclude raw provider IDs/metadata; protected accepted ID remains available only in current exact owner Activity/recovery scope.

Required host tests before promotion:

| Case | Required objective result |
| --- | --- |
| Exact normal form, explicit standard review | No network before approval; same exact POST body and admitted private list; one actual synthetic side effect and exact GET verification |
| Optional UTC versus missing due | Clear human review; exact provider payload/return; no guessed date/time or invented reminder |
| Revoked/expired/replaced grant or changed owner/tenant/list/zone/source/session | No external write; current exact permission and same digest revalidated |
| Wrong title/list/date or model/SMS/private/offline input | Cannot dispatch, even if proposal exists |
| Primary broker crash, journal crash, timeout, malformed/redirect/missing ID | Preserve exact issuing/uncertain state and duplicate blocks; no second POST/title search |
| Provider 201 accepted ID then read fails or connection closes | Persist protected accepted ID; user sees truthful uncertainty, not completion |
| Explicit fresh reconciliation of known ID after original write approval expires | Same current exact grant/owner/review source required; GET-only exact ID, no mutation; atomically CAS central original action to verified; preserve former uncertainty/cancel audit |
| Unknown ID or task moved/deleted | No reconciliation lookup or title search; no retry and uncertainty remains |
| Revoke/stop/private/close during pending result | Drop late presentation; external effect may remain; never assert cancellation undid it |
| Duplicate and concurrent same unresolved literal across sessions | At most one POST/effect; protected HMAC literal fence plus central replay policy |
| Peer Microsoft To Do read and other grants | Existing independent grants survive write setup/revoke; no broadened read scope |
| Strict receipt erasure | Explicit owner-terminal local deletion retains replay tombstone; no remote deletion or full-history claim |

Use existing architecture instead of a second executor/model. The fixture provider and separate setup now have a local host workflow and actual disposable browser acceptance, including approved creation, uncertainty and explicit accepted-ID recovery. Real setup remains hard-disabled. Actual external provider identity, title-only or explicit UTC semantics and permission still require a distinct eligible app/owner consent and authorized live test.

## Evidence

Eleven signed synthetic localhost setup and runtime-profile tests exercise exact profile/PKCE/OIDC, scope drift, wrong principal/token, private owned list, expiry, exact final recheck, owner/company/revoke gates, prior identity and worker exclusion, peer isolation and hard-disabled entry. Copied peer wrapper test verifies six existing Windows setup launchers refuse shared app/key; five owner-launcher tests exercise existing disposable DPAPI key, strict profile/peer reference, equivalent decoded key alias, offline and combined 24 independent DPAPI keys. Nine owner-review Python selection regression cases passed, including minimized transient host profile metadata preservation. No real account, key or spend.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe -m unittest test_pilot_microsoft_todo_create test_pilot_microsoft_todo_create_setup test_vance_microsoft_todo_create_setup_launcher
```
