# Owner-local Email drafts

VANCE can keep an exact owner-authored email proposal for later instead of forcing approval now. These are **local plaintext drafts in the owner's Studio**, not Gmail drafts, outbox messages, queued work or provider-delivery evidence.

- During an eligible exact normal Gmail send review, select **Save draft for later**. This applies only to an unapproved, unexpired, still-undispatched literal recipient/subject/body supplied by the owner, with exact direct provenance. Imported-thread replies, inferred contacts, Calendar offers, uncertain or submitted actions, other contexts, and corrected/provider-derived proposals cannot be saved through this path. The exact original action is cancelled and the local draft inserted in one SQLite transaction. A failure rolls back both. Repeated exact save cannot create multiple copies.
- Later, open **Activity → Email drafts** in authenticated normal Studio. Review the actual literal recipient, subject and message, explicitly edit them or delete the local copy. Edits and deletion bind the current draft identity and revision digest; stale controls cannot alter a newer draft. No model, provider read/write or outbound queue is involved. Deleting a draft clears its local plaintext copy; separate historical action records are not silently erased.
- **Request exact Gmail review** creates a new normal owner turn containing only the selected draft identity and digest. The exact saved literal payload is recomputed and bound to the one new action within the same transaction. A separate approval is required. Current Gmail read/send scope, current owner/session/route, exact revision, unchanged literal payload and action deadline are rechecked before dispatch. Sending uses the existing durable Gmail executor and verified sent-mailbox MIME receipt, not a second send path.
- If a review is open, editing/deleting is fenced until it settles or is cancelled. A cancelled pre-dispatch review can be reopened; an uncertain/dispatched/verified outcome cannot be converted into another send from this draft. A lost reply does not authorize retry. The activity record remains the source of work outcome truth. Revoked Gmail disables requesting a new review while the owner-authored local draft remains local. A changed owner route, disabled/unprovisioned account or source privacy retirement clears the local plaintext copy and leaves only a tombstone. Normal owner route identity must still match at access; private, crew, carrier and Offline Company contexts cannot access this shelf.

This is bounded to the existing exact-review payload size and 50 live drafts per owner. A draft is not an email that Gmail accepted or delivered. No provider account setup or real provider call is necessary for the local save/edit/delete experience.

## Evidence

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_studio_mail_drafts.MailDraftTests -q
```

Host 8/8 passed (3.527s): exact save and durable reopen, stale revision refusal, literal changed recipient/body/subject, separate exact reviewed fixture send and verified MIME, one effect only; crash rollback after attempted retirement, cancellation/reopen, uncertain outcome duplicate refusal, revoke no send/local copy remains, deletion clears plaintext while historical receipt unchanged, owner route and privacy source purge, approved source denied. Actual browser acceptance is recorded separately after authenticated Chromium verification.

The retired original proposal's normal user and assistant source messages, and the opaque new review form, are masked in `Store.history(for_reasoning=True)`; the source tombstone keeps this masking effective after deletion of the local copy. This is not semantic erasure of historical audit. Unrelated mail correction behavior is unchanged. A draft's saved sent label also requires matching exact sent-mailbox receipt, source/action digest and unique verified journal event; a malformed receipt remains uncertain and cannot be reused to submit a second email. It does not claim delivery to the recipient.

Final **10/10** focused tests passed (3.895s). Combined Gmail/local-review/provider regression **105/105** passed (19.111s) immediately before the isolated sent-receipt tightening; the final focused suite includes the tampered-recipient receipt case. Actual authenticated Chrome completed four stages twice, earlier report `vance-local-mail-draft-browser-4c87de63429e426cb503cb44f05eb3ba/report.json`; final `vance-local-mail-draft-browser-32839e1dd99e4f4380b7b37fe59a6339/report.json` in local temp, 4.398s, 15 final pinned source/test assets unchanged, strict owned Chrome closure. Six screenshots (eligible review, saved draft, 390px mobile edit, fresh exact approval, verified sent state/no repeat, local deletion). Actual owner fixture initial unsent literal proposal atomically retired; fresh session reopened and edited exact recipient/subject/body, independently approved one synthetic Gmail send verified against exact MIME, then deleted local draft copy while keeping action receipt. No model call after save, no actual provider call or spending.

```powershell
.venv/Scripts/python.exe -m unittest test_pilot_studio_mail_drafts.MailDraftTests test_pilot_local_review.LocalReviewTests test_pilot_gmail_reply_conversation.NaturalGmailReplyTests test_pilot_studio_gmail_reply.GmailReplyWorkflowTests test_pilot_google.GoogleTests -q
$out=Join-Path $env:TEMP ('vance-local-mail-draft-browser-'+[guid]::NewGuid().ToString('N'))
.venv/Scripts/python.exe ops/test_voice_studio_mail_drafts.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output $out
```

Exact fixture reports and screenshots copied from task-owned local temp to `.vance/studio-mail-draft-20261202/` (earlier report SHA256 `d0f6d9b4fff7b61cd5bbebdfe66f9e2d32dc9561dd0fd9b45c5c4bb9d02595ac`) and `.vance/studio-mail-draft-20261202-final/` (final SHA256 `e08a0a4d0c7fb942c5b692479f4535d296264b1010f9ea579448547f15398a71`), all copied file hashes verified against originals.
