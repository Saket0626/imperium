# Local reference shelf — owner-provided offline knowledge

Normal and Offline Studio offer **Privacy → Open reference shelf**. This is an independent local reference library, not a saved preference, automatic conversation recall, provider index or verified external source. Save exact notes you provide yourself (title, source label and text). The label is your own provenance declaration, not a provider verification. Open a note to see its saved UTC time, revision and literal content. Search title, source label or body by literal case-insensitive substring; only body matches return bounded literal body excerpts. An empty browse returns note titles/current version metadata only.

To add, replace or delete, review the exact payload/current version, then separately confirm. The review expires after 90 seconds and is one-use; stale versions, busy contexts, other live owner contexts, revoked/changed scope, muted or Company/private sessions decline. Replacing makes a new monotonic revision with exact content digest; it is not forensic version history. Deleting removes only that note from the active shelf, not backups, independent facts, other notes or provider data. Shelf browsing and CRUD do not send a message, start work, change an approval, alter the unsent composer or give the model any note content. A distinct [explicit local passage selection](studio-reference-extract.md) may use only the selected note and question when chosen.

The initial bounded shelf supports 32 notes, 256 KiB combined UTF-8 payload, titles up to 120 bytes, source labels 160 bytes and note text 12,000 bytes. Transport remains capped: the actual encoded preview JSON must fit 16,000 bytes, so unusually escape-heavy notes may need shortening; the editor retains an unsent oversized draft. No file picker, directory crawler, hidden import, or automatic model retrieval is introduced. The shelf stays available offline in the same owner account, separately from normal conversation focus and Company contexts. This is ordinary reference information, not flight, dive, medical or operational authority.

## Verified evidence

Exact `57667d4b` archive:359 matching runtime paths,39 tests53.235s;
wheel SHA256 `f2cdde909da5d1b24a8e55da0e47d2f550603994a3d20b42fd44226a0f56286f`.

Five disposable host tests with actual Store schema migration cover exact literal Unicode CRUD/search, same-version and one-use CAS, expiry/replay/conflict/admission, peer and offline rejoin isolation, independent memory/work/no model context, and capacity/byte bounds. Seven deterministic V8 panel groups cover literal DOM, review shapes, stale/hidden/timeout cancellation and exact result, transport bound and retained draft. 36 related source tests passed in 47.961s.

Actual authenticated Chromium `.vance/studio-reference-shelf-20261130-2/report.json` passed all five stages: exact reviewed create, cancel/replay refuses dispatch, unsent composer/facts/work unchanged; literal Unicode search and exact version replacement, HTML inert and 390px responsive long title/source; Company scope retires old deletion and new ordinary fixture model context excludes both note bodies; Offline rejoin and explicit exact synthetic local deletion preserve separate peer note, facts and work; strict task-owned browser closure and unchanged nine source hashes. First run reached the normal model context check but the test attempted to JSON-serialize its cancellation signal; corrected the test serialization only. No real owner notes created/deleted, external provider, carrier, new credential or spend. The ordinary model call in the fixture was synthetic, not a native reasoning quality test.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_studio_reference_shelf
.venv/Scripts/python.exe ops/test_voice_studio_reference_shelf.py --output .vance/reference-shelf-NEW
node ops/test_studio_reference_shelf_ui.mjs
```

Explicit selected-source passage assistance is now supported through the separate local-only [quote contract](studio-reference-extract.md). No automatic injection of notes into normal conversation.
