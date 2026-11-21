# Recipient evidence for standing mail grants

A standing Gmail grant defines which addresses VANCE may use. The authenticated
request identifies the destination for the current message. A model proposal can
use a standing grant for a direct send when the proposed address matches the
recipient position in the same saved owner turn. For example, an authenticated
request beginning `Email alex@example.test saying …` can use an applicable
grant. The owner message is checked again at dispatch.
Locally confirmed aliases are described below.

Names, prior conversation and saved memory can inform a proposal. Draft
addresses and quoted source text stay data. These cases go through exact
review when the current request lacks an explicit recipient. A conflicting
unquoted address also requires review. The review shows the exact destination,
subject and body. Conversational replies need exact review because the source
message also matters. Voice proposals and destination-bound workflow actions
continue through their existing approval and configuration checks.

The same check applies to legacy queued conversation tasks without the newer
review flag. If the original message has been removed, the action fails before
submission under the standing grant. An exact owner approval still authorizes
the reviewed payload, subject to current account and provider checks. The
address check recognizes bounded direct-address wording. Other phrasing
remains available through normal conversation and exact approval.

## Evidence

The baseline let an in-scope model-selected address enter the queue after
an unrelated recipient was requested. The baseline also issued a Gmail
fixture POST for an older task after restart and for a task whose saved owner
message had been removed. The final tests use signed SMS fixtures, SQLite and
the real Google connector with an in-memory Gmail HTTP fixture. They compare
the independently stored recipient, subject and body. Replayed approval or
request events produce one accepted fixture message.

Six new cases cover a mismatched address, memory and quoted content, alternate
destinations, a correctly directed standing send, a legacy queued send after
reopen, source loss and a model-selected reply target. A different address
inside a clearly quoted body stays literal content on the verified direct-send
case. The 98 focused service, management, Google, lead and Messages checks
passed. The full pilot passed 763 tests with two existing scheduler skips.
All 16 draft review tests passed with the package imported from the built
wheel. Ruff, targeted mypy, compilation and dependency checks passed. This
is runtime contract evidence using synthetic providers.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_draft_review test_pilot_leads test_pilot_google test_pilot_messages test_pilot_management test_pilot_service -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/standing-mail-recipient
```

## Owner-confirmed contacts

The local account owner can confirm a unique alias for a single email address,
inspect its source and confirmation time, replace it or remove it. An optional
expiry makes the confirmation time-limited. These records come from explicit
local management. Mail messages, remembered facts and model replies cannot
create or update them.

```powershell
vance contact-set fixture "Riley Park" riley@example.test --hours 168
vance contacts fixture
vance contact-remove fixture "Riley Park"
```

For a supported request like `Email Riley Park saying the slides are ready`,
the shared reasoning path loads only the matching contact. The model drafts
the message and the host checks its exact recipient against the current
address before saving the proposal. A standing grant must still independently
authorize that action. Voice sends still need exact review. Use a distinct
alias for each person when names overlap.

The proposal carries the contact revision that was observed for that turn.
The host rechecks it during review and dispatch. Editing an address,
removing and re-adding it, or reaching expiry stops work tied to its old
revision. The destination in a saved proposal never silently changes.
Disconnecting Google cancels outstanding Google work and retains the
deliberately saved local contacts. Deleting a local contact removes its
current lookup entry. Existing request and action journals retain their own
retention rules.

Fixture tests cover signed text, voice review, an explicit standing grant,
replay, address changes across restart, removal during inference, expiry
after approval, Unicode aliases, account isolation and Google disconnect.
The local CLI test exercises confirm, inspect and remove on a temporary
account. The Gmail connector in these runs sends only to an in-memory
provider fixture.

The final pilot runtime passed 770 tests with two existing scheduler skips.
The 51 packaged draft, Messages and lead checks passed, followed by a
focused replay after extending the grant-revocation assertion. Ruff,
targeted mypy, compilation, dependencies and package byte checks passed.

The installed Qwen3-4B also drafted the exact email for voice review. That
turn used 19.58 seconds of model time and made zero fixture submissions.
The first signed-text trial produced no action. A separate instrumented
text trial hit the existing 60-second inference deadline before proposal.
In the counterbalanced trial, voice hit that deadline first. After the slot
returned to idle, the same signed-text request produced the exact action
in 13.36 seconds of model time. The server reported 3,727 cached prompt
tokens. The scoped grant allowed one exact fixture Gmail submission, which
the connector verified in the fixture sent mailbox. This is one successful
warm text run. It leaves cold inference reliability, real handset delivery
and acoustic timing open.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_draft_review test_pilot_messages test_pilot_leads -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/confirmed-mail-contacts
```

The actual local-model scripts and raw outcomes are retained under
`.vance/owner-contact-model-local.py`, `.vance/owner-contact-text-diagnostic.py`
and `.vance/owner-contact-voice-then-text.py` and their paired report directories.
They use fresh loopback credentials and synthetic fixtures. All three owned
processes closed their listener.

Live handset verification remains gated by Bandwidth's outbound 403. No
real message, owner account change or spending was needed for this increment.

## Preserve the address in an exact mail request

A direct request with a full literal recipient and quoted subject or
body now preserves that address alongside the quoted fields. Text and
voice still use the model for intent and drafting. The shared literal
parser supplies the explicit values before permission and review checks.
An address inside the quoted body stays part of the message. Requests
with named contacts, multiple possible destinations or other wording
continue through their existing contact and exact review policy.

Three checks failed against the previous package. A text review and a
voice review both carried the model's substituted recipient. A fixture
for an older approved action with a different recipient made a write
after restart. With the updated parser, the text fixture showed and
sent the owner-addressed payload once after fresh approval. A standing
grant for the model's proposed address yielded zero writes. The voice
review preserved the literal recipient. The restarted action with the
different address made zero provider calls. These runs use authenticated
text fixtures, a local voice transcript and a fixture Gmail mailbox.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/explicit-mail-recipient
$wheel = Get-Item .vance/wheels/explicit-mail-recipient/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.policy as policy; assert '.whl' in policy.__file__; unittest.main(module=None)" -q test_pilot_draft_review test_pilot_policy test_pilot_google_review test_pilot_google test_pilot_messages test_pilot_service test_pilot_revisions test_pilot_bandwidth_integration test_pilot_local_voice
```

Source passed 52 focused tests and the exact package passed 244.
All 158 packaged runtime paths matched source. Owner runtime disabled,
zero real provider writes and $0 spent. The next live milestone remains
the verified handset conversation through an authorized messaging route.
