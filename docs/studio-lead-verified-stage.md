# Record an existing verified lead follow-up outcome

The Studio lead queue previously showed a linked verified task separately from
its saved `followup_proposed` stage, with the existing CLI-only synchronization
path. For a single exact normal owner-reviewed first follow-up, VANCE can now
record the already-proven outcome directly in that local lead journal.

## Owner interaction

1. Activity → Lead workflows → Inspect. The usual bounded masked journal
   remains unchanged. A qualified lead with a saved follow-up-proposed stage
   and current linked task marked verified can expose **Review verified
   follow-up**.
2. The host verifies the exact *saved* operation independently, not merely
   the local task's state label. Only a valid current owner-reviewed Gmail
   first-follow-up link is eligible. The local review shows the masked lead
   and task, original sent-mailbox verification time, literal owner-entered
   recipient and subject, and the local stage change. It does not show the
   body or infer receipt by the other person.
3. **Keep current stage** cancels. **Record verified follow-up** performs
   only an atomic local stage update and adds independent exact audit.
   The refreshed queue shows Follow-up verified in saved stage. No message
   is sent, retried, queried remotely, or claimed delivered. A record whose
   Gmail write or local recording remains uncertain is not eligible.

## Evidence and authority

- Normal active authenticated owner Studio, exact scope/generation/current
  account and unique masked row within the same bounded current lead page.
  Never imported lead, private/Company, crew, offline or carrier. No
  automatic read or new work on readiness.
- Existing exact linked first-followup source evidence is independently
  revalidated: original owner intake/audit, current exact workflow revision
  and rules/qualification, saved recipient allowlist, exact lead action,
  immutable original action digest and source/local review marker, exact
  unique channel-proposal, local-review-approved and verified audit,
  historical ordering and receipt retrieval within the original approval.
  Current route and exact current connected Google subject/scope/token
  revision remain required. A later credential replacement or refresh may
  conservatively make this historical review unavailable; no provider
  access is attempted to repair it.
- The exact currently connected encrypted Google operation store's existing
  read-only `read_verified_write` recomputes the original operation and
  payload/subject digest. Its independent stored verified result must equal
  the task's saved provider result. Exact recipient, subject, sent-mailbox
  status, message identity and unknown recipient delivery are checked.
  A missing/corrupt/erased operation receipt or task/audit is not evidence.
- The original send approval may have expired; the local stage record is
  not a new send/approval. No new provider read, token refresh, model or
  external request. Preview is a short-lived RAM slot for the current exact
  owner action and snapshot, with separate one-use confirmation.
- Confirmation uses `BEGIN IMMEDIATE`, fresh exact snapshot and provider
  receipt check, CAS of the same lead's current stage/revision data,
  transactional append of one local audit and exact readback before/after
  commit. The prior broker task, provider receipt, lead link and original
  owner data are unchanged. Route, access, protected receipt and scope are
  rechecked. Competing confirmation, stale view, changed record, lost
  authorization, missing audit, expiry or private transition fail closed.
  If a commit outcome cannot be confirmed, inspect again rather than retry
  automatically.
- Historical source validation uses a dedicated read-only relaxation of
  *only* the old proposal's review expiry. Existing live send approval and
  dispatch callers keep their strict default expiry. The existing CLI lead
  synchronization contract is unchanged. This stage is evidence of a
  recorded sent-mailbox write only, not proof of recipient delivery,
  attendance, agreement, conversion or revenue.

## Verification

With `PYTHONPATH=prototype;prototype/tests;ops`:

`python -m unittest test_pilot_studio_lead_outcome.LeadOutcomeTests -v`

Ten focused tests pass: original actual reviewed fixture Gmail receipt and
record after original approval expiry/new normal session; wrong target,
cancellation, stale and expired previews; modified task receipt mismatch,
encrypted operation receipt separately erased while connected, revoked
access, uncertain task, missing verified audit, workflow/route change,
atomic rollback and two competing confirmations; private context.

71 combined lead send/queue/intake/lifecycle/follow-up/core regression tests
passed (18.88s), including all ten. Targeted Python Ruff checks passed.

Actual authenticated Chromium:
`python ops/test_voice_studio_lead_outcome.py --output <new-output-directory>`.
Source-pinned disposable browser result
`vance-lead-outcome-chrome-1796035220804/report.json`: four stages passed.
The prior actual separately approved fixture send produced one verified
Gmail MIME/readback before entry. Explicit receipt preview/cancel and stale
frame rejection, current workflow change retires the view, exact local
confirmation and refreshed stage on 390px mobile, then strict owned
browser/process closure. The fixture send count stayed exactly **1 → 1**,
original task/link/receipt identical, one new local stage audit. Desktop
and mobile screenshots, no horizontal overflow, all ten runtime hashes.
No actual provider, model call during stage review, owner journal,
recipient contact or spend. This is fixture evidence, not live delivery.

Exact actual synthetic browser report/screenshots copied from task-owned temp and byte-hash verified to `.vance/studio-lead-outcome-20261202/`; report SHA256 `64c22d07d6098a630ebafe2a786c965475506168e6e7ce173ce044bd1584eb2b`.
