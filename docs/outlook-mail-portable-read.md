# Microsoft Outlook Mail: exact folder and bounded basic-message metadata

**Status:** independent read-only provider, protected grant, exact literal plan and deterministic receipt integrated into the shared runtime. Source workflows and [separate owner-local setup](outlook-mail-owner-setup.md) verified with disposable fixtures; actual authenticated Chromium reviewed-read, saved folder chooser, privacy and revocation evidence passed. No live Microsoft account, OAuth consent, mailbox data, body/attachment read, write, message send, data import, public ingress or spending.

## Official scope and account support

- [Get mailFolder](https://learn.microsoft.com/en-us/graph/api/mailfolder-get?view=graph-rest-1.0) and [list messages in a folder](https://learn.microsoft.com/en-us/graph/api/mailfolder-list-messages?view=graph-rest-1.0) explicitly support the delegated `Mail.ReadBasic` permission for both personal Microsoft accounts and work/school accounts. [Permissions reference](https://learn.microsoft.com/en-us/graph/permissions-reference) distinguishes it from broader mail read/write, shared mailbox and application permissions. The saved scope set is exactly `User.Read` + `Mail.ReadBasic`, not `Mail.Read`, `Mail.ReadWrite`, `Mail.ReadBasic.Shared`, an app-only consent or any peer provider token. Body, body preview, attachments and extended properties are outside the admitted surface.
- [Get user](https://learn.microsoft.com/en-us/graph/api/user-get?view=graph-rest-1.0) supports delegated `User.Read` for both account types; `[GET /me?$select=id]` is the principal check. [List organizations](https://learn.microsoft.com/en-us/graph/api/organization-list?view=graph-rest-1.0) supports the narrow organization ID with `User.Read` for work/school, not personal accounts. A work/school read therefore brackets exact tenant organization ID and `/me` user ID; a consumer read brackets `/me` only and relies on independent verified host consent for the consumer tenant, not a fabricated organization response. Organization-specific role/conditional access or mailbox availability may still deny an otherwise documented endpoint; no broader scope fallback or paid access is allowed.
- [Microsoft ID token claims](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference) describes `oid` as the user object ID and `tid` as the tenant ID, including the personal Microsoft account tenant `9188040d-6c67-4c5b-b112-36a304b66dad`. The host must validate a signed ID token's issuer/audience/nonce/time/tenant/user and exact delegated Graph scope response during separate consent. Runtime uses the independently attested canonical GUID pair and Graph checks; it does not decode an opaque Graph access token to infer authority. The two account route shapes pass fixtures, not live account-specific acceptance; an unsupported principal shape must fail closed.
- [MailFolder resource](https://learn.microsoft.com/en-us/graph/api/resources/mailfolder?view=graph-rest-1.0) documents folder IDs, hidden status, counts and well-known aliases. Folder counts can include non-mail Outlook items. All listed aliases (including `inbox`, `drafts`, `sentitems`, `msgfolderroot`, `searchfolders`) are refused as **runtime pins**. [List folders example](https://learn.microsoft.com/en-us/graph/api/user-list-mailfolders?view=graph-rest-1.0) shows a derived `mailSearchFolder` with type annotation. This contract rejects hidden and derived search-folder responses, does not traverse children, and validates every message's exact actual parent folder ID.
- [Message resource](https://learn.microsoft.com/en-us/graph/api/resources/message?view=graph-rest-1.0) documents subject, `from`, `parentFolderId`, received timestamp, read flag and draft flag. [Immutable IDs](https://learn.microsoft.com/en-us/graph/outlook-immutable-id) recommends `Prefer: IdType="ImmutableId"` for message items; folder container IDs use their regular identifiers. This adapter requests the immutable preference on the message page only, stores no web or attachment URLs and never moves, translates, follows or dereferences a message ID.

## Closed runtime contract

Provider `outlook-mail`, namespace `outlook-mail-read`, registry operation prefix/app ID `outlook`. 1–20 exact case-preserved admitted folder IDs; supported Graph opaque ASCII ID alphabet permits `A-Z`, `a-z`, digits, `_`, `+`, `/`, `-` and up to two terminal `=` characters, within 512 characters and encoded as **one exact URL segment**. No names, URLs, dynamic aliases, arbitrary slash paths, encoded traversal or other endpoints. The runtime always reads the signed-in user's own `/me/mailFolders/{id}`; never `/users/{other}`, `/me/messages`, search, shared/delegate mailbox or another tenant.

| Operation | Canonical argument | Example authenticated literal |
|---|---|---|
| `outlook.folder.get` | `{"folder_id":"AAMkFolderFixture+/=="}` | `Read Outlook Mail folder metadata for folder ID AAMkFolderFixture+/==` |
| `outlook.messages.list` | `{"folder_id":"AAMkFolderFixture+/==","max_results":5}` | `Read 5 Outlook Mail messages from folder ID AAMkFolderFixture+/==` |

Default message limit 5, maximum 10, one first page only. Generic plan must identify explicit branded **Outlook Mail** (not generic mail, Gmail, To Do, or a future Outlook Calendar action). Canonical page args always include `max_results`; both operations require exact owner-reviewed read permission in the generic executor. A subject, sender, provider message, model proposal or alias cannot select or authorize external actions. No direct message retrieval operation is offered; message IDs in Activity are provenance for the bounded page, not newly admitted read targets.

### Fixed authenticated requests

- Work/school: `GET /me?$select=id`, `GET /organization?$select=id`, exact folder metadata GET, same principal/tenant checks again (5 GETs). Consumer: omit organization reads (3 GETs).
- Message metadata page: same identity checks, exact folder metadata, one bounded message page, exact folder metadata again, same identity checks (7 GETs work/school; 5 consumer). Stable exact folder identity means same ID, parent ID, display name and visible/non-search shape. Count observations may change naturally during a mailbox read; retain before/after counts and `folder_counts_changed` explicitly, **not** an atomic snapshot. A moved, renamed, hidden or mismatched folder aborts the read.
- Folder fields: `id,displayName,parentFolderId,childFolderCount,unreadItemCount,totalItemCount,isHidden`. Page `$select=id,parentFolderId,subject,from,receivedDateTime,isRead,isDraft`, `$top=reviewed count`, `$orderby=receivedDateTime desc`; `Prefer: IdType="ImmutableId"`. No `$search`, `$filter`, `$expand`, body, bodyPreview, attachments, recipients, links or continuation request. The actual returned parent folder must match every row; duplicate IDs, derived non-message rows, invalid timestamps/order, unexpected fields (including bodies or recipients) or more rows than requested fail the whole page rather than leaking or claiming partial success. Drafts/messages with missing received timestamps are refused; no guessed ordering. Order validation preserves fractional seconds up to nine digits.
- Authorization, exact grant equality/revision/namespace epoch, finite access token expiry and deadline are rechecked before/after every HTTP call and at outcome. Overall 45-second budget, 128 KiB per response, JSON only, no redirects, compression, retry or refresh. Body parsing rejects malformed/duplicate JSON; exact list scope never expands. A reported nextLink contributes only a continuation boolean, never a saved link or token and never a request—even if the link points to an unexpected host. `complete` means no further page reported for this exact read, not a full mailbox inventory. `partial_reason=additional-page-reported` when indicated. Freshness evidence stores response SHA-256, retrieval time and a sanitized Graph request-id UUID when supplied; not raw response or identity metadata.

### Literal Activity only

`Evidence.data.folder` contains exact folder ID/name/parent ID/visible flag and reported child/total/unread item counts. For a message page, `folder_after` is a second metadata observation and `messages[]` contains only `message_id`, `parent_folder_id`, `subject:{text,characters,truncated}|null`, `from:{display_name,address}|null`, `received_at`, `is_read`, `is_draft`. Subject preview caps at 512 characters (reject raw >4096). Sender header/address is a literal provider value, not identity or verified recipient; absent fields remain null. Malicious-looking markup and instructions are merely text. Do not render as HTML, open URLs, feed raw content to the model, index as personal memory, create a local contact, import mail, trigger workflow, reply or send. `sender_identity_verified`, `recipient_authorized`, `auto_import`, `bodies_retrieved`, `attachments_retrieved`, `recipient_lists_retrieved` are always false. Routine receipt only verified counts and partial coverage, not subject, address, name, IDs or dates. Existing provider-specific privacy/revocation must clear stored retrieved copies and isolate offline/private contexts.

## Independent setup and live access gate

`OutlookMailConnectionStore(directory,key,*,current_epoch,on_change,clock)` extends the existing protected grant lifecycle. Closed encrypted host fields `{subject,tenant_id,scopes,folder_ids,access_token,expires_at}` materialize `OutlookMailGrant`; no refresh token, no manual token import. Separate `outlook_mail` config, protected `VANCE_OUTLOOK_MAIL_*ENCRYPTION_KEY` and `outlook-mail` state directory are intended, distinct from Microsoft To Do, Google and all other providers. The manager is trusted host publication, not consent acquisition; storing a grant record alone is not evidence that an account can access Outlook.

Owner-local setup now uses the same closed signed Microsoft PKCE/OIDC implementation as To Do with a separate Outlook profile, client, callback, exact scopes, explicit local folder selection and recheck before protected publication. See [owner-local Outlook setup](outlook-mail-owner-setup.md) for exact CLI, Windows protected launcher, independent consent, and fixture evidence. A separately configured Microsoft app/actual account consent and actual mailbox access remain external gates; documentation-level support is not live access, and organization policy may refuse. No actual provider requests, credentials, app creation or spending were used.

## Integration hooks and fixture evidence

| Hook | Contract |
|---|---|
| Registry | `NAMESPACE`, `PROVIDER`, `CAPABILITIES`, app ID `outlook`, `FOLDER_GET`, `MESSAGES_LIST` |
| Connector | `OutlookMailConnector(account_id,subject,tenant_id,revision,account_epoch,load_grant,*,session=None,clock,monotonic)`; subject and tenant are required connector args |
| Protected grant | `OutlookMailConnectionStore`; `OutlookMailGrant.folder_ids`, `tenant_id`, exact `subject` |
| Plan | `outlook_mail_plan.exact_arguments`, `canonical_arguments`, `mask_literals`, `matches_admitted`, `receipt_matches`, `CLARIFY`, `NOT_ADMITTED`, `details_reply` |
| Receipt | `render_outlook_receipt(operation,args,evidence,profile=...)`, full shape/coverage plus current grant pin via plan |

12 focused passing test methods (9 provider/plan, 3 encrypted grant). Fixed encoded Graph routes and exact field/limit/order/immutable preference, work/school and consumer route shapes, strict parent/tenant/subject/grant fencing, malformed/hidden/search folder refusal, body/preview/attachment/recipient/derived message refusal, duplicate/order/overlimit rows, truthful partial/count drift, literal and null headers, forged receipt, network/redirect/rate-limit and no continuation, mid-read revoke, encrypted token and independent To Do peer. Ruff and mypy passed. Real disposable loopback HTTP only; no actual Microsoft provider calls or spending.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_outlook_mail_provider test_pilot_outlook_mail_connection -q
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/outlook_mail_provider.py prototype/imperium/pilot/outlook_mail_connection.py prototype/imperium/pilot/outlook_mail_plan.py prototype/tests/test_pilot_outlook_mail_provider.py prototype/tests/test_pilot_outlook_mail_connection.py
.\.venv\Scripts\mypy.exe prototype/imperium/pilot/outlook_mail_provider.py prototype/imperium/pilot/outlook_mail_connection.py prototype/imperium/pilot/outlook_mail_plan.py
```

## Actual authenticated Studio evidence (2026-11-28)

`ops/test_voice_studio_outlook_mail.py` exercised the real local browser and
shared executor with disposable Graph-shaped HTTP. The setup guide issued no
provider request. The exact protected masked folder chooser filled an editable
request only; owner edit from 5 to 2 and explicit Send followed by separate
approval then made exactly seven fixture GETs with identity/tenant checks.
Counts-only receipt accurately reported the partial result and no bodies or
attachments. Folder, subject and From metadata stayed literal in the Activity;
no raw model or routine reply, no continuation persisted. Company/offline
privacy, no offline model/provider call, reviewed local removal and preserved
Tasks peer on fresh rejoin passed. Six screenshots and report
`.vance/studio-outlook-mail-browser-20261128/report.json`, strict owned Windows
browser closure (38 descendants, zero remaining, acknowledged graceful exit,
root exit 0). Source fixture tests and owner setup are separate from actual
Microsoft account/consent/entitlement. $0; no actual provider requests.