# Guided Notion connection (owner-local OAuth)

Status: source/fixture verified; no real Notion OAuth client, consent, provider
token, account or live page access has been created by this work. The setup
boundary is independent of the assistant, carrier, model and ordinary task
executor. It does not make a page, change a workspace or send a message.

## Before connecting

Use the [Notion Developer portal](https://app.notion.com/my-integrations)
to configure a standard OAuth integration for the intended workspace(s).
Notion's [authorization guide](https://developers.notion.com/guides/authorization/overview)
describes its scoped/public installation model, provider-native consent
and page picker, registered redirect and code exchange. A Marketplace listing
isn't a prerequisite for the documented OAuth flow.

1. Configure **Read content** only. Disable update/insert content, comment,
   agent and user-information capabilities. Do not configure a template
   (template duplication can create content in the workspace). Review the
   [capability matrix](https://developers.notion.com/reference/capabilities).
2. Register the **exact** loopback redirect, for example
   http://127.0.0.1:8765/notion/oauth/callback. Choose a free registered
   port 1024–65535. Current official docs require registered redirect
   matching but do not expressly guarantee HTTP loopback registration;
   confirm that this integration accepts the exact address in the portal.
   If it doesn't, stop. This implementation does not create a public
   tunnel, substitute another redirect or weaken the callback.
3. Copy the UUIDs of the specific page(s) you intend VANCE to read, not
   links or titles. Enter no tokens into the assistant. The provider
   page picker must share the same pages. A selected ancestor may share
   children at the provider, but VANCE's grant remains limited to the
   exact reviewed IDs and supported direct-block operation.
4. Configure the OAuth client ID and client secret using your trusted
   local secret manager or secure local terminal. Preserve a separate
   Fernet encryption key for the Notion grant. Never put the token,
   client secret, or encryption key in Git, command-line arguments,
   model context or chat. Use an existing protected key if the Notion
   grant database exists; don't recreate a missing key to fix a login.
   The existing Windows provider-secret helper can securely store local
   values with CurrentUser DPAPI; a secret-manager/launcher must supply
   the relevant environment values to the setup process.

In the **local** pilot configuration, add a profile with environment
references only, for example:

    "notion": {
      "enabled": true,
      "operations": ["notion.page.read"],
      "encryption_key_env": "VANCE_NOTION_ENCRYPTION_KEY",
      "oauth_client_id_env": "VANCE_NOTION_CLIENT_ID",
      "oauth_client_secret_env": "VANCE_NOTION_CLIENT_SECRET",
      "oauth_redirect_uri": "http://127.0.0.1:8765/notion/oauth/callback"
    }

The key references must be distinct from other providers. VANCE validates
the Notion-specific environment names; the normal Studio launcher
forwards only the encryption key, **not** OAuth client credentials or app
secrets. No config or key values are included in this documentation.

## Windows protected local launcher

The Windows PowerShell 7.2+ launcher wraps the same Python workflow and
uses the existing CurrentUser DPAPI provider secret helper. It loads only
the three configured Notion references into the child; no parent/machine
environment is changed, ambient unrelated credentials are not forwarded,
and the child is the existing VANCE Python environment. No secret values
are accepted as command-line arguments.

First-time setup, only when the dedicated Notion grant key/state do not
already exist (the helper uses secure local prompts for the OAuth client
values):

    .\ops\vance-notion-setup.ps1 -Config <local-config> -Account <owner-id> -PageId <exact-page-uuid> -InitializeEncryptionKey -SaveClientCredentials

The local key initialization generates 32 random bytes, encodes a Fernet
key and uses the existing helper to save it under CurrentUser DPAPI in
the Windows LocalApplicationData Vance secrets directory, outside Git.
It refuses to replace an existing key, or generate one beside existing
Notion state; restoring the original key is required in that case.
SaveClientCredentials prompts only for absent client values; no existing
value is overwritten or silently rotated. The provider secret helper
also supports separate explicit credential rotation.

For a subsequent setup/review with the already-protected values:

    .\ops\vance-notion-setup.ps1 -Config <local-config> -Account <owner-id> -PageId <exact-page-uuid> -Hours 24

PowerShell accepts an array of page IDs for multiple selected pages.
Use ReplaceExisting only for an explicit intended replacement. An
alternate SecretDirectory may be used for trusted existing compatible
DPAPI files, outside the checkout; initialization and secure prompt save
use the default existing helper directory.

The wrapper does not automatically start Studio and does not forward
OAuth client credentials to its normal runtime. Launching normal Studio
must unlock the same dedicated Notion encryption key through the existing
protected runtime key mechanism (the Python runtime receives only the
configured encryption-key environment reference). Do not reinitialize
a key when entering Studio. The normal Windows owner launcher now loads the
existing Notion-specific encryption key from the exact configured process
reference, or the matching CurrentUser DPAPI file in the default Vance
secret directory. `-ProviderSecretDirectory` selects a compatible trusted
alternate directory if used during setup. Missing/corrupt/wrong keys fail
closed; offline startup bypasses all provider-key loading. The copied
disposable Windows launcher verified actual DPAPI decryption and exact
child key filtering for Notion and To Do without opening an owner session.

## Interactive connection

Run from the existing VANCE Python environment in a trusted, interactive
owner-local terminal. The owner account must already be enabled and
provisioned. Close the local Studio/worker first; the setup takes the
same worker exclusion lock without enabling or altering the account.

    python -m imperium.pilot.notion_setup --config <local-config> --account <owner-id> --page-id <exact-page-uuid> --hours 24

Repeat the page-id option for up to 20 exact pages. 24 hours is the default
VANCE admission period (1–168 hours allowed); this is not a claim about
Notion's bearer-token lifetime. For an explicitly desired replacement of
a current local grant, use the additional replace-existing switch; setup
never changes an existing identity or page grant silently.

The terminal shows the expected local owner/page IDs and callback
before opening the browser. Verify the Developer portal's capabilities and
the exact scope, then type READ ONLY only if they match. Notion's native
consent page opens with a random expiring state. Choose the intended
workspace/account and listed pages, decline any unexpected capability
or template request. The permission prompt is provider-controlled;
a successful login is not yet a saved VANCE grant.

The callback accepts one exact local GET on the registered host/port/path,
with matching random state (180-second session); returns the browser to a
clean local completion path and never renders state/code or provider error
detail. No public ingress, token paste, redirects to unrelated URLs or
automatic retries. The [token exchange](https://developers.notion.com/reference/create-a-token)
uses the documented confidential-client Basic authentication and exact
redirect at the fixed Notion HTTPS origin. OAuth authorization does not
offer runtime capability selection in the documented URL; the
developer-configured capabilities and user's provider consent are
authoritative. Notion's [introspection endpoint](https://developers.notion.com/reference/introspect-token)
documents optional opaque scope text, not a reliable mapping to all
permission toggles. The workflow therefore does **not** claim it remotely
proved absence of write capability. A separate pre-consent owner review
of the read-only app configuration is mandatory.

After token exchange, the setup GETs the current bot and metadata of
each exact page; confirms bot/workspace and authorizing user's stable
UUIDs against the OAuth response. The
[official SDK bot model](https://github.com/makenotion/notion-sdk-js/blob/main/src/api-endpoints/common.ts)
and [OAuth response model](https://github.com/makenotion/notion-sdk-js/blob/main/src/api-endpoints/oauth.ts)
allow a partial owner user when user-information capability is disabled;
the setup verifies stable IDs without inspecting emails/names. Pages
must exist, be shared, match the exact UUID, and not be trashed. No page
body, nested content or broad search is retrieved.

Review those exact verified IDs and the local expiry in the terminal.
Type CONNECT only if they are the intended account/workspace/pages.
The setup rechecks eligibility, global account context epoch, independent
Notion admission and revision; re-GETs the identity and all selected
metadata immediately before publishing with the encrypted protected
CAS manager. Review expires after three minutes. The protected grant
is verified against the durable mirror before reporting saved.

The access bearer is stored only in the encrypted protected grant. The
refresh bearer is discarded (no automatic refresh or background exchange).
When the local grant expires, repeat explicit consent/review; any remote
provider token expiry/error also fails closed. A cancelled or failed
second review does not create a VANCE grant. Remote consent might already
exist; inspect and remove it in Notion if no longer desired. Local
connection removal only removes the protected grant/context; it does
not revoke remote consent or delete Notion content.

## Verification scope

A successful setup reports verified local authorization and page
**metadata**, not a completed content read, successful SMS, or
independently verified remote permission absence. The separate normal
reviewed Notion page read must still verify action and receipt in the
assistant's shared runtime. For actual progress on a user account, the
precise remaining external prerequisites are a configured Notion OAuth
application accepting the registered loopback address, actual owner
consent and protected credentials supplied by the owner at the host.

Fixture tests (local synthetic HTTP only):

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_notion_setup -v

Tests exercise the real loopback socket's state/host/method/expiry and
clean completion page; actual local transport of the exact Basic-auth
POST and GET verification; invalid identity/page, template result,
redirect/error, malformed payload and no blind retry; worker lock;
initial/final cancel; review expiry and context change; pre-publication
reverification; durable encrypted publication, explicit replacement
and independence from a saved GitHub peer grant. No real provider or
carrier traffic and no spend.


Copied Windows wrapper tests use a disposable repository, synthetic DPAPI
files and the actual existing venv redirector with a stub child (no launch
of the real OAuth workflow):

    .\.venv\Scripts\python.exe -m unittest test_vance_notion_setup_launcher -v

They verify exact argument forwarding, only the configured child
credential references, secret-free output, missing key/invalid reference
failure, isolated explicit key initialization through the copied existing
helper and refusal to rotate or regenerate beside existing state.
