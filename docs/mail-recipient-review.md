# Recipient evidence for standing mail grants

A standing Gmail grant defines which addresses VANCE may use. The authenticated
request identifies the destination for the current message. A model proposal can
use a standing grant for a direct send when the proposed address matches the
recipient position in the same saved owner turn. For example, an authenticated
request beginning `Email alex@example.test saying …` can use an applicable
grant. The owner message is checked again at dispatch.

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

The next recipient step is using verifiable, current contact records so a
name can resolve safely without repeating a full address. Live handset
verification remains gated by Bandwidth's outbound 403. No real message,
account change or spending was needed for this increment.
