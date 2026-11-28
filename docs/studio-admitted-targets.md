# Prepare a read from an admitted target

Exact IDs in the independent read grants are intentionally not general
searchable names or aliases. The owner should not have to memorize the
opaque resource ID just to prepare an ordinary reviewed request. This
local-only chooser projects the already admitted resource selectors into
editable composer suggestions.

| Connection | Prepared request choices |
| --- | --- |
| Google Tasks | Exact list metadata or one bounded 10-task page |
| Google Contacts | Exact contact-record read; never select a message recipient |
| Google Sheets | Exact spreadsheet metadata; a range needs the separately supplied sheet title and A1 range |

The current saved grant—not a model proposal, retrieved title, arbitrary
resource query, or inferred alias—supplies the literal selector. Each choice
is re-parsed by its existing exact plan and matched against the grant. The
host filters to currently configured read operations and exact saved scopes.
No provider request is involved in listing the suggestions; it is not a
live connection check. The transient response contains only a masked
ordinal target label and prepared literal request text, no subject, email,
protected token, Contacts source pin, provider title, notes, or raw results.
At most 20 admitted targets are shown for the selected independent family.

`studio-read-targets` uses the existing authenticated local Studio socket.
The request and response bind a unique request ID, exact scope, namespace
and live turn generation. The host requires an active owner normal session,
current protected and shared admission proofs, idle capture/turn state and
unchanged revision, admission and session before returning. Offline, private
Company, carrier, crew, mute, stale scope, changed grant and unavailable
operations fail closed. No workflow is queued, memory changed, model called,
grant altered or external effect produced by this projection. The browser
must retire it on a scope/generation or availability change, and never submit
or overwrite an existing draft.

Sending a prepared request is an independent owner action through the
existing model/exact-plan workflow. It still needs the ordinary reviewed
read approval and dispatch-time grant revalidation. Revocation/expiry or
manual editing can make that request unavailable; the chooser carries no
execution permission.

## Acceptance

Source tests use disposable real protected grant stores and the actual
session/journal: exact commands for three existing grants, configured
operation filtering, no provider calls or sends, stale generation/private/offline
and closed-session refusal, and grant revocation during projection with peer
availability only after a fresh owner session.

The connection directory now provides **Choose saved target** on the three
connected families only. It opens a compact masked list on explicit click,
with no full identifier in menu text, labels or attributes. Selecting an
operation fills an empty editable composer, focuses it and closes the panel;
no text is overwritten or automatically sent. The user can edit or discard
the command. The browser independently checks the complete page shape,
closed operation syntax, identifier consistency, masking, duplicates and
bounded count, and binds the pending nonce, namespace, current scope and
live generation to the real authenticated idle controller. It closes on a
turn, interrupt, microphone/busy state, private/offline scope, mute, end,
backgrounding, setup revisit, directory search/filter/close, explicit
refresh or changed/invalid connection projection. Existing setup guides,
local removal, onboarding and first-turn starters remain separate.

`ops/test_studio_read_targets_ui.mjs` passed all nine deterministic
production-JS DOM/controller-wire gates (exact connected families and
commands, masked IDs, copy-only/empty composer, nonce/scope/generation,
stale/revoked/private/offline/mute, actual wire and lifecycle checks).
The existing first-turn fixture's 11 gates also passed and both full JS
files syntax-compiled in V8. These are source/DOM tests, not actual browser.

The initial actual Chromium fixture passed all three protected target
selections, masked presentation, nonempty-composer and stale-nonce checks,
and zero model/task/HTTP before Send, then timed out waiting for Tasks
review. A separate direct synthetic host check reproduced
`reasoning-transport-unavailable` with zero model calls/actions: the new
fixture had omitted the existing `_stream_local` scripted transport seam.
The first report and screenshot remain at
`.vance/studio-read-targets-20261128/`, with verified owned-browser closure.
No production UI/backend change was needed for the transport-only fixture
correction.

The corrected disposable Chromium retry passed all six stages:

1. Actual authenticated normal Studio showed exact masked saved targets
   across all three protected synthetic grants. Opening emitted one local
   projection frame; selection only filled/focused the composer. Nonempty
   input and stale wrong-nonce frames were fenced. Zero model calls, action
   tasks or provider-shaped HTTP occurred before explicit Send.
2. Ordinary Send made one scripted model call and yielded the exact
   unapproved Tasks 10-page action. No HTTP occurred before ordinary review
   approval. The approved exact list read then made five official-shaped
   GETs on the local synthetic fixture, including `maxResults=10`, and
   saved the actual verified partial result with its coverage.
3. Actual Company transition and interruption closed the chooser and
   rejected previously retained stale controls.
4. Fresh credential-free offline session showed no chooser or projection
   request and did not call the model.
5. Local Tasks revocation closed the old projection and preserved peer
   protected admissions.
6. Fresh post-revoke session exposed Contacts/Sheets only; priority mute
   immediately cleared the chooser, and stale clicks/session exit remained
   fenced.

Retry report and two screenshots:
`.vance/studio-read-targets-20261128-retry/`. The unique owned Windows
browser job verified zero active descendants and root exit 0. The fixture
uses a scripted local model and actual protected grant/Studio/browser/
journal paths with a local synthetic provider, not real Google delivery,
physical audio or actual owner data. Real provider/carrier requests and
spending remained zero.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
# On a Node-enabled host:
node ops/test_studio_read_targets_ui.mjs
# Actual disposable Chromium fixture; use a new private output path:
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_read_targets.py --output .vance/studio-read-targets-20261128-retry
```

## Outlook Mail extension

The same explicit chooser now covers independently admitted Outlook folder IDs
(including exact opaque Graph punctuation) for folder metadata or a 5-message
basic metadata page. Alias, malformed and unquoted target commands are rejected
in the browser; host literal plan independently checks exact authorization.
Actual Outlook Chromium copied the masked folder request, owner edited the
limit to 2 and explicitly sent/reviewed it; seven fixture Graph GETs followed
only approval. See [Outlook evidence](outlook-mail-portable-read.md).