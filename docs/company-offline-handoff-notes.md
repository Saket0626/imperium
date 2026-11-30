# Notes for reconnect

VANCE already supports connected Company analog home-draft review and
reconciliation, including simulated link loss and reconnect. The deliberately
credential-free **Offline** owner runtime excludes connected home payloads
and their provider/work authority. This increment keeps that boundary but
allows a genuinely disconnected owner to prepare a durable message for later
manual contact, separate from conversation recall or any delivery queue.

## Use the offline notes

1. In authenticated Offline Studio, turn Company on in **personal** or
   **habitat**, then open **Company & memory → Notes for reconnect**. Choose
   **Inspect local notes**, then **New offline note**. No note contents are
   automatically displayed or recalled. There is no recipient field.
2. Enter your literal subject and body and choose **Save locally**. The
   confirmed journal receipt shows the exact saved text and timestamp. Up
   to 16 notes per context, subject ≤120 UTF-8 bytes and body ≤480 UTF-8 bytes
   (joint encoded payload ≤650 characters). These are intentionally short
   enough for the ordinary connected home editor. The panel uses no model
   rewriting, implicit addressing, Home draft creation or send/task API.
3. Open a saved note explicitly to inspect, edit or delete it. A change is
   an exact compare-and-set on the selected revision, not an overwrite of a
   stale note. **Review delete → Delete exact note** deletes only the selected
   stored revision. Unsaved edits must be saved or reopened before deletion;
   this avoids deleting a different displayed text. Other contexts and any
   separately created home draft, external copy or backup are distinct.
4. End Offline Studio and reopen it later, in the same owner Company context.
   The saved notes survive; the editor and selection do not. Personal and
   habitat notes stay separate. If you later rejoin ordinary Studio, notes
   remain inspectable in the same explicit context only; editing/saving is
   available only in Offline. After explicit simulated `Company online`,
   **Copy into blank home editor** rechecks current context/link and exact
   saved revision, then copies only that subject/body into the ordinary
   unsaved Home drafts editor. Refuse if any editor field is nonblank, if a
   draft is open, or if the editor is busy. Recipient remains blank. This
   neither creates a connected draft nor prepares an approval, schedules,
   dispatches or reconciles a task. The user must separately supply a real
   recipient and use the established Save/review/approval process if wanted.
   Copying is not consuming/deleting the local note and is not delivery.

The analog link marker is not a real network, carrier or mission check. No
reconnect worker consumes these notes. Reconnection, restart, account state
or a previously displayed note cannot cause a transfer or send by themselves.

## Scope and deletion

One independent bounded journal table keyed by account, exact eligible
Company context and local note ID. Literal values are never imported into
model history, memories, Company facts, connected home drafts, receipts,
tasks, schedules or provider payloads by this module. The subject-only list
is explicitly requested; a separate selected-revision read exposes the
body. The authenticated Studio-only frame has a closed operation/field set,
current account epoch, exact scope and turn generation, marked browser
session origin, current transport/expiry, no carrier/crew, idle guard,
unmuted eligible Company state, no concurrent owner context, and no
unfinished scoped erasure. Reads recheck in a journal transaction; writes
recheck under `BEGIN IMMEDIATE`. Account scope/current access cannot be
screen-supplied. Per-session request IDs are bounded and cannot replay even
after deletion; a changed/stale selection returns no payload. The browser
matches the exact pending request/scope/generation and returned record,
uses a bounded eight-second unconfirmed timeout, and never auto-retries.

Collapse, hidden page, ordinary turn, priority mute, scope/generation or
link change, observed revocation and End retire the note panel's transient
content and pending display. The durable note remains only under its saved
account and context; no auto-resume. The explicit unsaved copy placed into
the separate ordinary Home editor follows that editor's existing lifecycle.
Normal-connected `Company clear` and `privacy.erase_company` purge these
local notes in the exact selected context as part of existing scoped deletion
with secure-delete behavior. The separate credential-free Offline command
lane still refuses connected `HOME` and bulk Company clear/erase commands;
the new per-note delete is available offline. Deletion removes active local
records, not guaranteed physical disk erasure, backup cleanup, imported
outside copies or separate ordinary editor content. Disabled/revoked access
does not silently remove saved local notes; it prevents further access.

Not an operational crew communications system, flight/diving validation,
clinical feature, live delivery claim, or substituted human channel.

## Verification (2026-11-30)

- Five direct host tests PASS: exact literal CRUD and stale digest, no
  home/task/message/memory/usage changes; personal/habitat independence and
  same-context restart/normal rejoin, transfer requires confirmed analog link,
  stale/oversized/malformed/recipient-bearing requests, peer/current scope,
  dry-crew, mute and revoke, exact normal Company clear and existing privacy
  erasure both preserve the other context. The earlier four-test aggregate
  with existing Offline owner and privacy suites passed all **79 tests**;
  the additional exact scoped privacy erasure test then passed in the five-
  test focused run. Existing direct Offline HOME refusal remains unchanged.
- Actual disposable Chromium A passed all seven stages: literal offline
  save/edit and duplicate request rejection with no existing home or work
  journal changes; desktop/mobile 320px, separate context, priority/hidden/
  dry-crew/end, offline restart with no replay, actual normal reconnect
  explicit copy into blank ordinary editor, nonblank editor protected,
  exact blank recipient, no saved home draft/task, independent exact note
  deletion, current account revoke and separate crew exclusion. Browser
  closed normally, 11 active owned processes to zero, no forced termination.
- Evidence `.vance/evidence/offline-handoff-20261130-a/report.json`, desktop,
  mobile and transfer screenshots, browser ownership and source hash record.
  No provider/model call or spend occurred: $0. Screenshots use synthetic
  literal text, not real owner or recipient data.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest -q test_pilot_studio_offline_handoff.OfflineHandoffTests test_pilot_offline_owner test_pilot_privacy
.\.venv\Scripts\python.exe ops/test_voice_studio_offline_handoff.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/offline-handoff-20261130-a'
```

Use a fresh output directory for each replay. Ruff passed isolated
implementation/test checks. This evidence demonstrates a local handoff note
and explicit copy, not native handset delivery or real reconnect readiness.
