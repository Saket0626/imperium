# Google Chat independent owner-local setup (fixture only)

This setup remains deliberately hard-disabled for live use. Neither Python nor the PowerShell entry can load a real credential, start a real local consent browser, access a real account or contact a real provider. The new exact named-space read contract is described in [google-chat-portable-read.md](google-chat-portable-read.md).

A future live setup requires documented eligibility of an existing Workspace managed account with enabled Chat, confirmed provider data-use policy, separate registered desktop OAuth client, actual owner consent, explicit scope disclosure, current authenticated owner transient host and independent protected key. See [Google Chat configuration](https://developers.google.com/workspace/chat/configure-chat-api), [Google native installed application OAuth](https://developers.google.com/identity/protocols/oauth2/native-app), [Google Workspace data policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy), and [API quotas](https://developers.google.com/workspace/guides/quota-usage-tiers). No billing account, paid upgrade or additional quota is authorized by this setup.

Fixture profile: exact closed Google Desktop PKCE profile `chat`, ephemeral `127.0.0.1` callback `/chat/oauth/callback` and completion `/chat/oauth/complete`, exact independent scope set `openid`, `https://www.googleapis.com/auth/userinfo.email`, and `https://www.googleapis.com/auth/chat.spaces.readonly`. No refresh or arbitrary scope/endpoint. Provider scope permits broader space list/pin reads than this single named-space metadata operation; the VANCE contract cannot call them. Existing Sheets, Contacts, Tasks, Slides and other protected profiles must not reuse its app, desktop file or key. Actual secret refs are not read or created here.

Fixture-only config key `google_chat`, required `enabled=true`, `account_context=workspace-managed`, `metadata_retention=transient-only`, sole operation `chat.space.get`, separate client ID/file and encryption key reference. Test profile accepts only exact synthetic desktop client, synthetic test email, synthetic finite access tokens, and disposable synthetic journal root named for this test. No general user-supplied credential import. Local owner selects up to twenty exact literal named-space IDs before any consent. Initial review explicitly discloses scope; identity review verifies exact expected subject/email and valid positive managed account `hd` evidence consistent throughout setup, never stored; final private metadata review includes exact selected space and name/type/creation. Re-read selected metadata and identity before one guarded publication. No inventory, message access, membership assumption, recipient binding or metadata persistence. Owner/epoch/revision, review expiry, revoked host or managed access, changed metadata or identity, mismatched scopes, non-named space and personal account fail closed. Grant stores selected owner IDs, exact subject, scopes, finite token and expiry only.

No real setup command is advertised. `ops/vance-google-chat-setup.ps1` and `python -m imperium.pilot.google_chat_setup` return explicit unavailable status before any config or secret access. Their existence is not a promise of live eligibility.

## Evidence

- 12 Google Chat setup tests: actual disposable localhost state/PKCE callback, simulated exact token endpoint, cross-profile one-use isolation, managed identity, metadata review/recheck, stale/current owner and policy gates, no real Store/token path, hard-gated entry.
- Two actual copied Windows peer-launcher test methods across Sheets/Contacts/Tasks/Slides: refuse shared client path, app ID, key reference or effective loaded key before launch/rotation. Disposable synthetic DPAPI only, never any real secret or provider call.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe -m unittest test_pilot_google_chat_setup test_vance_google_chat_setup_launcher
```

Shared runtime and owner local key launcher integrated; four exact Windows fixture key tests and three cross-layer registry checks passed. The Studio guide deliberately advertises no runnable live setup command. Actual browser fixture passed the exact read and revocation lifecycle without real account access.
