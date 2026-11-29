# Microsoft Teams owner-local setup (fixture-verified)

This is an independent limited read contract, not a verified live connection. Use only an already eligible work/school Teams account and separately registered public desktop application, tenant and administrator/user consent as applicable. No purchase, new app registration, account sign-in or real API access was performed during implementation. Consumer/personal accounts are refused before OAuth. See [Microsoft Teams exact channel metadata](microsoft-teams-portable-read.md) for the documented scope and limits.

Official Microsoft [desktop app registration](https://learn.microsoft.com/entra/identity-platform/scenario-desktop-app-registration), [authorization code flow with PKCE](https://learn.microsoft.com/entra/identity-platform/v2-oauth2-auth-code-flow) and [redirect URI loopback rules](https://learn.microsoft.com/entra/identity-platform/reply-url) underlie the existing public-client setup framework. Register the distinct callback `http://localhost/vance-microsoft-teams` for the existing eligible application. Actual local port is ephemeral. Tenant-specific authorization, signed OIDC identity, exact app/issuer/subject/tenant, state, nonce, one-use code and PKCE S256 bind consent to the private owner-local session. No client secret, refresh-token request, automatic sign-in or token paste. Required delegated scopes: **User.Read + Channel.ReadBasic.All**; the provider scope allows broader basic channel metadata than the exact local pair operation. No Teams message, member, link, email, description or write scopes.

The integrated local runtime profile must contain:

```json
{
  "microsoft_teams": {
    "enabled": true,
    "client_id": "<existing independent public client GUID>",
    "tenant_id": "<eligible work/school tenant GUID>",
    "expected_subject": "<owner Microsoft object GUID>",
    "encryption_key_env": "VANCE_MICROSOFT_TEAMS_OWNER_ENCRYPTION_KEY",
    "metadata_retention": "transient-only",
    "operations": ["microsoft-teams.channel.get"]
  }
}
```

This is only the new profile fragment of an existing local owner configuration; never include credentials in config. The profile client and key must be distinct from other Microsoft apps/providers. The independent key is normally an existing protected Windows DPAPI secret (or explicit existing process key). Optional `-InitializeEncryptionKey` uses the established helper only for an explicitly requested empty provider state; it will never overwrite existing state/key. Keep the secret outside the checkout and state directory. No secret material appears on the command line.

Only once an eligible app, tenant, owner account and host builder are present, in a private local PowerShell terminal with the VANCE worker stopped:

```powershell
.\ops\vance-microsoft-teams-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <existing-client-guid> -TenantId <work-school-tenant-guid> -ExactChannelPairs
```

The terminal privately prompts for alternating exact team GUID and case-sensitive standard channel IDs, separated by spaces (one or more pairs; at most twenty). No channel or membership inventory, device inference, or URL parsing. Blank cancels. Type READ ONLY to begin consent only after reviewing its actual scope. After signed account verification, exact subject and organization checks bracket only the selected channel metadata GETs. Each result must positively prove exact channel ID, expected tenant and standard channel kind. Review exact IDs, returned basic metadata, scope, identity, revision and expiry; type the displayed one-use ADMIT digest prefix to finalize. A second bracketed read revalidates the unchanged metadata and identity, after which protected grant publication CAS requires the same owner/account/provider admission and revision. Altered metadata, expired consent or review, owner change, insufficient tenant proof, worker conflict or revoked authorization fails closed. Replacement requires the explicit `-ReplaceExisting` switch. Read metadata is not retained by setup; encrypted grant stores owner-selected team/channel pins and finite token only. Successful setup verifies local admission, not general runtime access or user membership. No independent grant or current app was provisioned in this implementation.

Fixture checks:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe -m unittest test_pilot_microsoft_teams_setup test_vance_microsoft_teams_setup_launcher
```

Fixtures use signed synthetic OIDC and disposable actual loopback HTTP, cryptographically protected disposable DPAPI key copies and inert child process. No real credentials, provider requests or spend.

The independently integrated Studio launcher passed all36 Windows disposable key checks, including Teams DPAPI, invalid retention and peer references, and zero provider keys in Offline. Actual Studio browser fixture verified exact chooser/read/revoke/rejoin and peer isolation. See the read contract for exact evidence.
