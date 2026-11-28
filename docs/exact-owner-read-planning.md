# Exact owner read planning

Use the authenticated owner's already-persisted, fully anchored literal for a
closed, allowlisted read operation rather than spending a model call restating
it. This is not an ordinary-chat reply template or a new authority path. The
fixed scope, schema, target, connection revision and owner/admission epoch must
still match; exact review, standing permissions, freshness, cancellation,
dispatch and provider verification are unchanged. Other operations and ambiguous
requests do not inherit this route. Discord message pages additionally require
the separate content scope; Dropbox pages require an admitted folder kind.

The initial seven Tasks, Contacts, Sheets and Outlook operations are joined by
four explicit Discord and Dropbox operations, making eleven. This particularly
benefits the saved-target chooser: the user edits the prepared request and sends
it, then reviews the matching exact action rather than waiting on a language
model to return the literal identifier and count.

Subsequent Google Slides admission adds two exact operations, making thirteen
total. In the actual [Slides browser fixture](google-slides-portable-read.md),
the exact chosen page reached review in 510.171 ms with zero model calls and
no GET until separate approval. The five synthetic reads bracketed identity
and current presentation membership.

The two independent Outlook Calendar exact operations bring the total to 15.
The exact app is bound only after the full literal parse to distinguish it
from the generic Google Calendar alias; compound requests still clarify.
Actual final browser exact offset-window review reached 507.616 ms with zero
model calls and seven work-tenant fixture GETs *after* separate approval.

Two exact independent Linear project/issue metadata operations bring the total
to 17. Actual authenticated Chromium Send → exact review 610.045 ms, model
0/query POST 0 before approval, with five fixed synthetic query POSTs after
approval. Plain questions about linear mathematics remain ordinary dialogue.
See [Linear](linear-portable-read.md).

Two independent Asana project/task metadata operations bring the total to 19.
Actual Chromium Send→review 610.735 ms, model0/provider0 before review; two
synthetic OAuth introspection POSTs and five fixed GETs after approval. See
[Asana](asana-portable-read.md). No ordinary yoga request is selected as work.

Two independent OneDrive exact item/folder metadata reads bring the total
to 21. Actual Chromium review 610.181 ms, zero model/GET until approval;
nine synthetic work-tenant Graph GETs after approval, exact owned drive and
bounded folder metadata only. [OneDrive](onedrive-portable-read.md).

## Local evidence

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest test_pilot_exact_owner_reads test_pilot_dropbox_workflow test_pilot_discord_workflow test_pilot_outlook_mail_workflow
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_dropbox.py --output .vance/studio-dropbox-exact-fast-20261128
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_discord.py --output .vance/studio-discord-exact-fast-20261128
```

26 combined tests passed in 39.572s, plus a subsequently added focused narrow
Discord metadata-only scope test passed. Signed SMS and actual Studio
session tests check all eleven operations, no model reservation, and exact
review before provider access. Wrong target/kind, revoked and changed schema,
compound/quoted requests, wrong persisted text, cancellation and ordinary
model chat controls remain covered.

| Actual local Chromium fixture | Send to exact review | Host planning | Model calls | Requests after independent approval |
|---|---:|---:|---:|---|
| Dropbox folder page | 518.325ms | 68.656ms | 0 | 5 synthetic read-only RPC POSTs |
| Discord message page | 512.310ms | 75.331ms | 0 | 15 synthetic GETs |

These are single browser samples, not a native-model/phone latency benchmark.
Both completed exact review, counts-only receipt, inert Activity, privacy,
offline and peer-preserving revoke without real provider or carrier requests.
Each owned browser job verified graceful closure 20→0, root exit 0. Original
model-path evidence remains unchanged; no actual account consent or action.
