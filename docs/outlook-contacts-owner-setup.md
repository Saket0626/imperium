# Outlook Contacts owner-local consent and exact admission

This setup is a private local operator workflow, not an assistant action. It
requires an existing eligible Outlook personal or work/school mailbox, permission
to use an independently registered Microsoft public-client desktop application,
and known exact immutable contact IDs. It does not discover or search contacts,
create an account/app, purchase a license, import recipients, or infer identity
from a display name. No actual registration, consent or provider account was
used during implementation.

Before an operator runs setup, the normal Studio runtime must support
`outlook-contacts-read` with transient-only metadata delivery and an independent
protected key. Configure the existing registered client according to Microsoft's
[authorization code + PKCE flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow)
and [registered desktop redirect URI guidance](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url):
register the exact local desktop callback `http://localhost/vance-outlook-contacts`
(public-client, authorization-code flow) in the separate app. Runtime OAuth uses
an ephemeral loopback port and this exact path, with one-use state/nonce/PKCE,
fixed Microsoft endpoints, signed ID-token issuer/audience/tenant/object ID,
and exact token response scope verification. Only `openid`, `profile`,
delegated `User.Read` and `Contacts.Read` are requested — no `offline_access`,
application permissions, admin/write scope, client secret, token paste, or refresh.
The Graph scope covers mailbox contacts; the host's independent grant restricts
actual use to exactly selected IDs and fixed metadata fields. A school/company
administrator or mailbox subscription may gate consent. Do not upgrade or enable
any paid resource for this setup.

The ignored private owner configuration must include the following closed fields
with actual previously established values (not fictitious example GUIDs):

- `outlook_contacts.enabled: true`
- `outlook_contacts.operations: ["outlook-contacts.contact.get"]`
- `outlook_contacts.metadata_retention: "transient-only"`
- `outlook_contacts.client_id`: independent registered public desktop app ID
- `outlook_contacts.tenant_id`: exact tenant GUID (personal tenant constant
  `9188040d-6c67-4c5b-b112-36a304b66dad` for consumer accounts)
- `outlook_contacts.expected_subject`: exact intended Microsoft object ID GUID
- `outlook_contacts.encryption_key_env`: independent protected key reference
  matching `VANCE_OUTLOOK_CONTACTS_*ENCRYPTION_KEY` (no raw key or tokens)

Close any normal owner Studio or worker first. This command uses a private TTY
and the existing worker lock, not a publicly exposed callback. Given actual
eligible app/tenant and known immutable contact IDs, run in PowerShell from the
repository root:

```powershell
.\ops\vance-outlook-contacts-setup.ps1 -Account <owner-account> -ClientId <registered-client-id> -TenantId <tenant-id-or-consumer> -ExactContactIds -Config .\pilot.local.json
```

Replace angle-bracketed placeholders with actual private values. The wrapper
loads the existing independent DPAPI-protected key into the scoped child
process only; the optional `-InitializeEncryptionKey` explicitly creates a local
key only in new empty independent state (never replace an existing key). Use
`-ReplaceExisting` for explicit replacement of an existing revision, not a
silent rebind. These controls do not grant provider consent. Direct Python
setup also checks the independent client/config and private terminal.

Type the exact immutable contact IDs as requested in the private terminal;
there is intentionally no broad discovery or mutable-ID transformation. Type
`READ ONLY` to explicitly open Microsoft consent. Following consent, the host
verifies the signed expected subject/tenant, then exact fixed metadata reads of
only those IDs. Every contact GET requests `Prefer: IdType="ImmutableId"` and
the fixed projection in [the read contract](outlook-contacts-portable-read.md).
Review the exact local account, client, principal/tenant, scopes, expiry, IDs,
and basic literal metadata; type the exact displayed `ADMIT <digest-prefix>`
to publish. On confirmation the setup rechecks the same metadata and identity,
current owner/normal Company generation/admission/revision, and commits the
independent protected grant using the existing CAS. Cancel, expiry, changed
metadata/identity, changed scope, lost worker exclusion or stale publication
must not be treated as a successful connection. Only admitted IDs, subject,
tenant, exact scopes and protected finite token are persisted; raw reviewed
contact names/company/job data are not persisted by this setup. Protect the
private terminal from screen capture or transcript logging. Setup verifies
identity and metadata, not runtime connector acceptance, human identity, contact
ownership outside the mailbox, or permission to send or invite anyone.

## Fixture evidence

Eight setup tests passed (5.123s) with signed synthetic OAuth tokens, actual
private loopback callback and disposable provider HTTP; seven copied Windows
DPAPI launcher tests passed (19.768s). Coverage includes state/nonce/PKCE and
callback rejection, exact immutable ID/header/mask and local digest review,
metadata recheck, expected-subject/personal/work tenant, no extra fields/scope,
expired review, revoke and private context fencing, replacement and peer
independence, noninteractive/worker-active refusal, explicit consent and
cancellation, DPAPI-only process key forwarding and reverse sibling wrapper
checks. No actual owner account, live consent, credentials, external provider
request, new app or spending occurred.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_outlook_contacts_setup test_vance_outlook_contacts_setup_launcher
```
