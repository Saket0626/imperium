# Notion portable read adapter

Status: integrated narrow adapter and protected-grant fixtures; not live-connected.
This is one narrow capability, not a general Notion integration or a claim
that real account access is established.

## Current provider contract

Official API references consulted:

- [Versioning](https://developers.notion.com/reference/versioning): pin
  2026-03-11, use stable record UUIDs rather than changing link formats,
  treat cursors as opaque and allow additive unknown response fields.
- [Current token identity](https://developers.notion.com/reference/get-self)
  and [bot object](https://developers.notion.com/reference/user):
  the authenticated token can identify its bot and the bot's workspace UUID.
- [OAuth token creation](https://developers.notion.com/reference/create-a-token):
  token response provides bot and workspace IDs. This adapter does not acquire
  or refresh credentials.
- [Read a page](https://developers.notion.com/reference/retrieve-a-page),
  [page object](https://developers.notion.com/reference/page),
  [list block children](https://developers.notion.com/reference/get-block-children),
  [block object](https://developers.notion.com/reference/block) and
  [rich text](https://developers.notion.com/reference/rich-text):
  direct children are paginated, nested content needs separate requests,
  and the pinned API uses in_trash rather than archived.
- [Connection capabilities](https://developers.notion.com/reference/capabilities)
  and [request limits](https://developers.notion.com/reference/request-limits):
  content reads depend on provider capability and sharing; rate limiting
  must not silently become success.

## Grant and operation

Host-only protected grant namespace: notion-read. The [guided owner OAuth
setup](notion-owner-setup.md) now has fixture verification. Connect setup must first
verify owner consent, exact bot UUID, workspace UUID, read-only provider
capability, page sharing and exact page IDs selected by the owner. Then
publish the closed grant payload:

- subject: immutable bot UUID, not display name.
- workspace_id: exact UUID.
- scopes: exactly content:read, a VANCE-attested capability label rather
  than a claimed OAuth scope.
- page_ids: 1–20 distinct stable UUIDs, canonicalized.
- access_token: protected bearer credential (never displayed).
- expires_at: finite, future VANCE admission expiry.

The independent grant lifecycle shares the protected CAS machinery, but not
other providers' namespaces or admission epochs. The receipt and live
checks use the exact revision/epoch and bot/workspace pins. Local grant
removal does not itself remotely revoke a token or alter Notion sharing.
No token acquisition, refresh, introspection or remote revoke is provided;
successful read responses cannot prove that an actual token lacks write
capability. The provider portal's read-only capability confirmation and real
owner consent remain live setup gates; the host workflow is implemented.

Only operation: notion.page.read, with one page_id in its closed schema.
Example owner literal: Read Notion page ID <exact UUID>. Compact UUIDs
normalize to canonical hyphenated lowercase. No title guessing, URLs,
arbitrary IDs from provider content, search, database querying, blocks
specified as independent targets, file access or writes.

At dispatch the adapter checks the current grant and authorization,
then GET /v1/users/me, GET /v1/pages/{exact-id}, bounded direct children
GET /v1/blocks/{exact-id}/children, GET page again, GET identity again.
No URL returned by Notion is followed. Requests have fixed origin,
TLS verification, no redirects, no ambient auth/proxy, bounded transport
and deadline. Every request checks authorization/grant before and after.
Provider failures, expiry, changed identity/page, duplicate block IDs,
wrong parent, malformed pagination, or remaining results after the limit
cause a failed read with no verified partial receipt. No automatic retry.

Reads are capped at three direct child pages of ten blocks each and 512 KiB
per HTTP response. Supported types are paragraph, headings 1–4, bulleted
and numbered list items, quote, callout, toggle, and to-do. Project plain
text runs only, capped at 2,000 characters per supported block. Other
block types, nested children, equation/mention runs, link metadata, properties,
file URLs/assets and unsupported fields are not fetched/projected. Coverage
counts expressly identify omitted/nontext/truncated content. Pagination
completion applies only to direct blocks, not whole-page content.
The before/after timestamp check is useful but is not an atomic snapshot
guarantee; receipts explicitly retain snapshot_atomic=false.

Evidence contains canonical page, workspace and bot IDs, admission/revision,
page and block timestamps, response hashes/retrieval times, optional
strict UUID request correlation, block projection and calculated coverage.
Provider content is untrusted/inert; routine deterministic replies disclose
only counts and coverage. Structured activity must render it as literal
text, never model history, HTML, or instructions.

## Reproducible isolated evidence

PYTHONPATH=prototype;prototype/tests;ops on Windows, then run the installed
virtual environment Python:

    python -m unittest test_pilot_notion_provider test_pilot_notion_connection -v

The disposable loopback tests use synthetic page/identity/token fixtures,
not a real Notion account: exact GET paths/headers, canonical ID, complete
multipage traversal, inert provider text, empty/truncated scope, wrong
workspace/bot/page/parent, expiry and revocation, malformed/duplicate/
out-of-bound cursors, rate limit on a later page, redirect/JSON/size rejection,
encrypted grant and pending-publication recovery, independent peer grant,
and owner literal ambiguity. No credentials or external provider effects.


## Connected workflow evidence (fixture only)

The independent namespace is registered with the shared owner action,
permission/review, evidence, revocation and privacy boundaries. The optional
configuration key is notion, enabled only by an explicit enabled:true
profile with operations:["notion.page.read"] and an independent protected
encryption_key_env such as VANCE_NOTION_ENCRYPTION_KEY. No actual key, token,
live account or consent is configured here. Configured but disconnected
operations are not exposed as ordinary model capabilities.

Signed SMS-fixture intake verifies owner and exact arguments, presents
approval before any GET, checks all provider evidence, and never replays an
approved task. Browser review and activity use the same executor, and
literal provider text is rendered in the activity panel without activated
markup or model history. Local cancellation/removal of the grant requires
a separate exact review; removal retires Notion receipt copies and the old
session, preserves independent Canvas, Workspace and GitHub grants, and
does not contact Notion. Explicit offline owner mode neither unlocks the
grant nor exposes its status/old receipts and reconnecting online reuses
the original current admission.

Source-workflow command:

    python -m unittest test_pilot_notion_workflow -v

Actual disposable Chromium fixture command (Windows PowerShell):

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe ops/test_voice_studio_notion.py --output .vance/studio-notion-browser-<unique-run>

Recorded source browser replay: .vance/studio-notion-browser-20261127-000733
(report.json plus screenshots). Four independently saved fixture grants,
wrong page zero model/provider calls, reviewed exact Notion read with five
GETs, inert structured text/no model history, offline session isolation,
cancel then confirm local removal, fresh Canvas peer read following Notion
revocation. No live provider/carrier calls or spending.
