# Export selected private Offline Company records

Owner users can now take an explicit local copy of selected saved Company
facts and offline handoff notes, for example before leaving a disconnected
habitat rehearsal. This is a deliberately narrow snapshot, not a full
account backup, conversation export, new messaging route or restore tool.

## Use it

1. In current authenticated credential-free Offline owner Studio, turn
   Company on in **personal** or **habitat** context, then expand
   **Company & memory → Export selected private records**. Select
   **Inspect records for export**. No record is automatically queried or
   selected on opening the panel.
2. The list identifies eligible saved facts and saved offline handoff notes
   in this context, with saved UTC timestamps. Choose each desired record
   individually. Selecting it displays the exact literal text beneath its
   label for review. Unselected values are not displayed or downloaded.
3. Choose **Download selected JSON** explicitly. The current local journal
   rechecks the exact selected record revisions, provenance, account, current
   private context and scope/turn. A changed/deleted/unavailable record
   requires a new inspection; it never silently substitutes different data.
   On a matching response, Studio requests a browser-local download named
   `vance-private-personal.json` or `vance-private-habitat.json`. The browser
   controls its actual saved location and completion; no claim of file
   completion is made from the request alone.

The JSON contains only the format version, context label, export timestamp
and exact selected records. Each record includes its kind, literal name/value
or subject/body, saved timestamp and bounded provenance label. No account,
session, provider, recipient, reference/digest/source identifier,
conversation transcript, model history, external work, connected home drafts,
credentials, hidden/unproven facts or other contexts are included. There is
no import, automatic retrieval, send, queue or external delivery. This is
an ordinary **plaintext private file**, not encrypted backup or operational
communications. Keep it secure: browser/device download histories, user
files, configured sync and backups are separate from the VANCE journal.
Deleting a fact/note in VANCE does not delete a downloaded copy.

## Exact scope

`studio_private_export.py` independently uses the existing current authenticated
normal-role Offline owner/private handoff guard: exact account epoch,
personal/habitat scope and generation, marked browser session origin, idle
and unmuted state, no carrier/crew/concurrent owner or pending context
erasure. Prove facts through the same `offline_owner.memory_current` gate
used by Offline memory retrieval. Inspect a bounded current set: scan up
to 64 recent fact rows, include at most 20 proven valid facts and 16 existing
offline handoff notes, report possible additional facts rather than claim
full coverage. In a single read-only journal transaction, the second request
rebuilds that eligible set and matches the exact selected opaque references.
Refs bind the account, context and exact saved revision/content/time; the
result never substitutes a newer record. The browser independently matches
the pending request and scope/turn, validates the selected order and the
exact previously reviewed payload before local download. No new database
table, journal mutation, durable duplicate, model/tool/provider call or
external work authority.

Scope or generation transition, ordinary conversation, priority mute, hidden
page, parent collapse, observed account revocation or End clears the
temporary inspection, selection and pending response. A stale, malformed,
duplicated or late response cannot download. Unconfirmed requests time out
without retry. There is no automatic restore on rejoin. Connected owners,
ordinary Company-off context, drycrew and independent crew cannot use the
lane. Existing fact correction/Forget and handoff deletion remain separate;
no new destructive or clinical/operational behavior is introduced.

## Verification (2026-11-30)

- Four focused host tests passed: exact selected payload/provenance with other
  private context, normal facts, unproven facts, connected draft and copied
  source IDs excluded; full journal unchanged; stale edited/deleted refs;
  malformed, stale scope/generation, drycrew/normal/mute/revoke denial;
  bounded proven fact set and coverage.
- The related private export, offline handoff and existing Studio memory
  suite passed all **18 tests**.
- 16 exact-source isolated V8 controller guards passed: no automatic browse
  or selection, exact selected literal preview and wire recheck before any
  download, duplicate/altered/unknown field rejection, stale generation,
  hidden/collapse/revoked/End retirement and timeout. The isolated V8 harness
  supplies a byte-length `TextEncoder` fixture; actual browsers use native
  `TextEncoder`. Portable runner: `node ops/test_private_context_export.mjs`.
- Actual authenticated disposable Chromium A passed all six stages. It used
  real owner-created synthetic Company facts and a saved handoff note,
  explicitly selected one fact and one note while leaving another eligible
  fact unselected, and actually downloaded a 568-byte JSON file to a disposable
  local directory. Parsed keys, exact multilingual literal text and exclusion
  of unselected/other-context/normal/connected/unproven values were checked.
  The complete synthetic SQL dump stayed unchanged across inspection/export.
  A concurrent saved-note change refused the stale selection and produced
  no second file. Hidden/scope/priority/End, connected owner exclusion,
  actual account revoke, and separate crew gates passed. Desktop and 320px
  mobile screenshots inspected; no horizontal overflow, 44px minimum
  download control. Source pins unchanged; strict Windows Chrome closure,
  11 owned active processes to zero, no forced termination.

Evidence `.vance/evidence/private-export-20261130-a/report.json`, screenshots,
source fingerprints and browser ownership marker. Report SHA-256
`8bb1a49c11713a60d2d2dd1c225f2ede88038b2ce49378d4b58a4b707243fcd1`;
actual synthetic local file SHA-256
`b3e9acec2b7ec464eb976af1062aae7e326cfe7c92566135c21e322bd68b4791`.
The disposable downloaded file is not retained as evidence. No actual
owner data, provider/model calls, external uploads/sends or spending.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest -q test_pilot_studio_private_export.PrivateContextExportTests
.\.venv\Scripts\python.exe -m unittest -q test_pilot_studio_private_export.PrivateContextExportTests test_pilot_studio_offline_handoff.OfflineHandoffTests test_pilot_studio_memory
.\.venv\Scripts\python.exe ops/test_voice_studio_private_export.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/private-export-20261130-a'
```

Use a new output directory on each replay. This is evidence for explicit
local export and privacy, not external delivery or actual deployment.
