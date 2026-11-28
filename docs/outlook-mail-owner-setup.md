# Owner-local Outlook Mail setup (fixture proven; live consent not performed)

Outlook Mail is independent of Microsoft To Do and Gmail. Its runtime exposes
only exact admitted visible folder metadata and a bounded recent basic-message
metadata page. The local setup does not read messages at all. No automatic
refresh, token import, browser-token paste, mailbox-wide runtime search, body,
attachments, sending, importing, or inferred recipient authorization.

## Before setup

1. Use a separately registered Microsoft Entra public-client desktop application,
   not the existing To Do app. Microsoft Graph delegated permissions are
   **User.Read** and **Mail.ReadBasic**; the fixed authorization request also uses
   OpenID Connect identity scopes **openid profile**. Do not add Mail.Read,
   Mail.ReadWrite, Mail.Send, Tasks.Read or offline_access. Personal Microsoft
   accounts are supported by the documented delegated permissions; organization
   tenant and mailbox policy may still deny access. See [Microsoft Graph
   permissions](https://learn.microsoft.com/en-us/graph/permissions-reference#mailreadbasic),
   [desktop app registration](https://learn.microsoft.com/en-us/entra/identity-platform/scenario-desktop-app-registration),
   and [redirect URI restrictions](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url).
2. Register the mobile/desktop redirect URI
   http://localhost/vance-outlook-mail (the ephemeral loopback port is selected
   by the setup process). No public listener or web ingress: the setup host
   binds only 127.0.0.1, checks the exact localhost Host/path, unique state,
   PKCE S256 and one-use code with the signed client/tenant/profile binding.
   Identity proof is Microsoft RS256 OIDC signature, issuer, audience, nonce,
   tenant, object ID and finite lifetime; then exact Graph /me and, for
   organizations, /organization. Consumer tenant uses Microsoft consumer
   authority and signed fixed consumer tenant attestation.
3. In the existing private owner configuration, enable an independent
   outlook_mail profile with a public client_id UUID and exact desired
   operations. Example (illustrative only, not a credential):
   - enabled: true
   - client_id: public GUID of the separate Outlook application
   - operations: ["outlook.folder.get", "outlook.messages.list"]
   - encryption_key_env: VANCE_OUTLOOK_MAIL_ENCRYPTION_KEY

   If microsoft_todo is enabled, also record its own exact public client_id
   in that private profile. The two must differ. No token is supplied in a
   config file, command argument, chat or browser paste. New setup cannot
   exchange the other profile's proof or accept the other's scope.
4. Stop the existing owner Studio/worker cleanly. Use the existing local
   eligible enabled/provisioned owner, not a synthetic local route. The
   setup CLI requires a private terminal and exclusive worker lock. The
   Windows wrapper loads/forwards only its own configured DPAPI protected
   key, not peer provider credentials.

## Explicit setup choices

Existing protected key, personal Microsoft account, optional one-page root
folder picker (run in a private local PowerShell terminal):

    pwsh -File ops/vance-outlook-mail-setup.ps1 -Config <private-config> -Account <owner-id> -ClientId <outlook-public-client-guid> -TenantId consumer -DiscoverFolders

Use -TenantId <organization-tenant-guid> for a work/school account.
Use -ExactFolderIds instead of -DiscoverFolders to enter exact opaque Graph IDs
privately; never an alias like Inbox. The optional -InitializeEncryptionKey is
only for a new empty state and absent protected key; no rotation. Use
-ReplaceExisting explicitly if there is a previous grant revision, including
expired/revoked revisions. Replacement of an existing current grant must
retain its signed principal/tenant. An expired/revoked old record cannot prove
that prior identity; explicitly review the new signed account and folder IDs.

The terminal requires READ ONLY before sign-in, LIST FOLDERS before discovery
(if selected), explicit numbered choices even for one candidate, and a final
ADMIT <digest prefix> after exact signed account/tenant/client, selected
folder IDs/names/parent, scopes, expiry, and replacement revision are displayed.
Blank/cancel is not consent. Labels are escaped literal terminal data.
Picker does one root /me/mailFolders GET with fixed fields, top 20,
includeHiddenFolders=false; no child enumeration, continuation traversal,
message reads, lookup by names, or automatic import. Known hidden/search
folders are excluded; malformed or mismatched selected visible metadata
fails closed. See [list mailFolders](https://learn.microsoft.com/en-us/graph/api/user-list-mailfolders?view=graph-rest-1.0)
and [get mailFolder](https://learn.microsoft.com/en-us/graph/api/mailfolder-get?view=graph-rest-1.0).

Selected metadata is rechecked immediately before review and after final
confirmation, with identity bracketing. Counts can naturally change; exact
ID, label, parent and visible normal folder identity must match. One-use
private review expires after five minutes; overall setup after fifteen.
Owner epoch/admission/revision fence all operations, and protected grant
publication is CAS and verified against current local mirror. A fresh review
is required after any failure. The grant expiry is finite; no refresh token
accepted. The protected record contains only subject, tenant, exact permitted
scopes, exact admitted folder IDs, access token and expiry. Names and discovery
results remain transient; no continuation or unselected candidate is persisted.

Successful local setup receipt is sanitized and explicitly says
provider_message_read_verified=false. Real separate consent/application and
mailbox entitlement remain unverified. No provider calls, app registration,
consent, actual credentials, public ingress or spending were used during build.

## Evidence and reproduction

Fixture suite exercises actual local callback HTTP, real disposable loopback fixture provider
HTTP with synthetic RSA signed ID tokens, exact scope/profile/callback and
one-use code, consumer/organization identity, bounded root picker with excluded
hidden/search and opaque continuation, exact final recheck and current mirror
CAS, rename/revoke failure, existing peer grant unaffected, explicit replacement
and current identity pin. Copied Windows launchers use a disposable synthetic
DPAPI key and stub child; no external request. Existing To Do default public API
and setup flags preserved.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_outlook_mail_setup test_pilot_microsoft_todo_setup test_vance_outlook_mail_setup_launcher test_vance_microsoft_todo_setup_launcher -q

Result: 29 passing fixture tests (10 Outlook setup, 11 existing To Do setup,
5 Outlook copied DPAPI launcher, 3 existing To Do launcher); focused Ruff/mypy pass.
