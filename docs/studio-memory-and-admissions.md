# Independent read admission and private Studio controls

## Normal saved facts can now be managed offline (follow-up)

The current normal owner Studio also exposes Add a fact, Edit, and Forget
inside the saved-fact inspector. No carrier, provider credential or model is
needed. Each edit is an exact compare-and-set on the selected account, current
context generation and saved record digest, including the original value and
provenance. A new fact cannot overwrite a name already in use. A concurrent
or stale value, request ID or context cannot mutate the replacement.

The authenticated local control saves the literal name and value in the
existing memory table, with a local owner-command provenance and new saved
timestamp. It advances conversation generation, not provider admission or
account epoch, so previously started conversational responses and stale local
reviews are fenced. Older queued authenticated Remember/Forget commands are
rechecked in the same write transaction. History remains stored on Save.
Already dispatched external work is not cancelled by this control.

Forget has the existing account-wide local conversation-copy cleanup effect,
including prior Company history, not a claim of erasing every external/audit
copy. The UI names the selected fact and explicitly explains this scope before
requiring a second click; cancellation does nothing. Other saved facts remain,
the private session ends, and a fresh session must read the result. Neither
operation can select an imported provider fact, a private Company context,
another account, a muted session or an active/expired generation. Company
continues using its separate context commands. No automatic retry after an
unconfirmed mutation. The owner can inspect the current record after rejoin.

Actual Chrome via `ops/test_voice_studio_memory_edit.py` used a disposable normal
owner: previous real Studio preference turn, exact edit Maple→Birch, add a
second fact, rejected stale overwrite after a separate authoritative update,
cancelled Forget without change, then explicitly confirmed Forget and rejoined
with only the other fact. Journal: two save events, one forget, no external
action tasks, no remaining conversation text. Provider/model/carrier calls
zero; $0. The initial read timing race was fixed by gating the panel on actual
media-idle state rather than the compose button alone. Desktop keeps the
conversation/stop/composer sticky beside the long settings rail when review
and draft panels are closed; at 390px the form fits with no horizontal
overflow. Actual desktop/mobile screenshots inspected. Evidence
`.vance/studio-memory-edit-browser-final/report.json`, nine focused memory
tests include old signed text, CAS, private/mute, expiry and provider-copy
boundaries. No actual owner facts were modified.

## Two provider grants, one assistant

The former global owner epoch was also the credential admission. With two
separate read providers that meant connecting one retired the other. The
new `external_read_namespaces` and `external_read_admissions` journal keeps
per-provider monotonic admission, separate from global task/context epoch.
An admitted grant requires matching encrypted manager metadata and shared
mirror revision/namespace/admission. Operation review binds both the admission
and account task epoch. Structured receipts include provider-specific admission
and host task epoch, not an inferred grant from returned content.

Provider revoke moves only that admission; old local sessions and pending
peer tasks are conservatively fenced by global context change, but the peer
credential is still admitted. Fresh exact approval permits fresh read. Account
identity/route/enable/provision changes increment admissions and fence existing
sessions; owner STOP purges invalid read data and grants. A legacy store seeds
strictly above old global/mirror epochs and retires any connected legacy entry
instead of silently rebinding a protected credential. Legacy pending callbacks,
stale backups and wrong account revisions cannot establish a connection.
Deleting the protected secret is still the credential-manager revoke operation;
a host admission revocation does not claim physical encrypted-secret deletion.

`ops/test_voice_studio_provider_admissions.py` runs the actual authenticated
BrowserVoiceLab in Chromium using existing disposable HTTP fixtures. Both
Canvas and Workspace show saved authorization simultaneously. No GET before
exact local review. Approve Canvas courses (one GET), then Drive metadata
(identity/read/identity, three GETs). Revoke Workspace: its result purged,
prior browser session ends. Rejoin: Canvas authorization remains; Workspace
not connected. Exactly one fresh Canvas GET after new review; no replay,
Google/Gmail or carrier requests. Journal has three actions, one erased
result. Evidence `.vance/studio-provider-admissions-browser-1/report.json`.
The analogous test suite exercises symmetric revoke, Gmail disconnect,
pending stage race, stale/wrong mirrors, old admission replay, forged receipt
epochs, route/disable/re-enable, STOP and migration. No live provider token.

## Inspect saved facts without asking the model

Open **Company & memory → Inspect saved facts** in the authenticated local
Studio. A separate display-only request returns at most twenty saved records
for the current account/context, their saved timestamps and local provenance
class (confirmed owner command or local record). Provider-derived source
prefixes and erased source items never project. No original message body,
source ID, provider result, model prompt, external action or automatic reveal.
Refresh/paging read snapshots; closing, scope change, muted session or exit
clears private content. A stale request ID/scope cannot render a later page.
Recall-off controls retrieval, not explicit inspection; inspect does not
enable recall. Normal saved fact correction/deletion remains the existing
authenticated text command. In Company, `Remember name: new fact` and
`Forget name` already work locally; Forget also clears the Company conversation.
Backups, external copies and unresolved external effects remain distinct.

Real Chromium fixture (`ops/test_voice_studio_memory.py`) verified normal
and private facts never mix when external authenticated intake changes scope
while inspector is open; exact correction and forget; no provider/model calls;
normal return and DOM clear on end. Browser renders `<img ...>` literally,
not as markup. Desktop and 390px mobile screenshots inspected; mobile no
horizontal overflow. The initial click race was fixed by disabling the
inspector while context/turn state is unsettled; reruns passed. Actual normal
owner editing with carrier unavailable remains a next slice, not a claimed
new write authority.

## Voice settings in the same workspace

Speaking speed is a saved independent preference (0.5–2.0×). Apply speed
and Normal speed call the existing exact authenticated preference handler.
Pronunciation save/preview/reset uses literal name and alphabetic guide;
the controls never change spelling/recipients or grant tool authority.
Installed voice and Pocket support differ: a pronunciation override uses
the compatible installed voice path. Existing engine decides what is heard.
Actual Chrome and SQLite proved 0.85×, Butler profile without changing
speed, normal 1×, pronunciation José/ho-ZAY save, preview and reset. No
model calls or audio participant; text preview/setting persistence is not
an intelligibility rating. Evidence
`.vance/studio-memory-voice-controls-browser-final/report.json`.

## Reproduce

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_provider_admissions.py --output .vance/NEW-admission-browser
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_memory.py --output .vance/NEW-facts-browser
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_workspace_workflow test_pilot_workspace_studio test_pilot_canvas_workflow test_pilot_studio_memory
```

All evidence is local/disposable, $0. No live Google reconnect, handset,
native RCS/iMessage, Hume, participant voice or deployment acceptance.
