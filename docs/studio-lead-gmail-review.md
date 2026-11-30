# Exact lead follow-up Gmail review

The owner-entered lead workflow previously stopped at local manual copy. The
existing copy route remains independent of Gmail. A second explicit control
now uses the existing exact local Gmail review/executor without calling the
old CLI lead proposal method (which may queue work/outbox automatically).

## Owner flow

1. In normal connected Studio, open **Activity → Lead workflows → Inspect**.
   Select **Prepare follow-up draft** on a current qualified, never-linked
   owner-entered lead. VANCE verifies its exact saved, allowlisted recipient.
2. Write the subject and body yourself. **Review draft** checks the exact
   literal fields. At this point neither a durable broker action nor a
   provider request exists. **Copy draft** retains the existing independent
   manual workflow; Cancel leaves the lead and tasks unchanged.
3. Choose **Prepare Gmail review**. This requires the current Gmail read/send
   connection and creates one exact *proposed* linked broker action, not a
   send. The local action review displays the exact recipient, subject,
   message, action ID, payload digest and expiry. Any existing scoped grant
   does not substitute for separate owner approval.
4. **Approve exact action** is the only dispatch authority; **Cancel action**
   retires the pending operation. The existing Gmail executor reserves the
   operation before any provider write and verifies the resulting message
   independently. An unconfirmed provider outcome is not a verified send.
   Refresh the lead journal to see the exact latest linked task state. The
   saved lead-stage field is a separate local classification, not a delivery
   claim; existing explicit lead sync remains unchanged.

This is a new outbound message, not a reply to an inferred inquiry. There
are no other recipients, attachments, automatic schedule, automatic sends,
recipient lookup, or guessed prose. Exact messages that do not fit the
existing bounded review payload may still be manually copied. Previously
linked leads, including cancelled/failed/uncertain ones, cannot use this
one-time first-follow-up route again; no duplicate or automatic retry.

## Authority and provenance

- The authenticated idle normal Studio UI consumes its exact short-lived
  lead draft review. The host issues an unpredictable one-use in-memory
  intent bound to current session/scope/generation/account; the existing
  authenticated turn path journals an opaque marker, never the draft content
  as a command. The marker is masked in the displayed transcript/reasoning.
  Explicit ordinary chat, SMS, crew, private, offline and stale sources
  cannot construct the exact proposal. The automated model receives no
  authority to draft, approve, change recipient, or execute this path.
- The existing channel-proposal transaction atomically creates one
  `gmail.send` proposal, a linked `lead_actions` row, the current stage and
  exact audit. It uses local review markers, not the legacy CLI's generated
  SMS review or implicit permission-based queue. A separate exact local
  approval is necessary; a regular grant/approval does not replace it.
- Source metadata binds the reviewed lead record/config revision and content
  digests, saved qualification plus current rule evaluation, literal payload
  digest, unique exact original intake and linked action/audit (orphan/duplicate
  journal rows fail closed), exact route, current Google subject/email/scopes/token revision
  digest, and expiry. The existing lead allowlist/qualification and
  authorization boundaries are not expanded. Source, record, config,
  destination, current account/route and access are rechecked at proposal,
  approval, and dispatch. Credential replacement/refresh or reconnect
  during review conservatively invalidates this particular review.
- The opaque source request is reserved from normal model planning. Exact
  subject/body/recipient are retained only as the explicitly created broker
  action and lead-action audit model, not as a separate provider draft or
  new free-form semantic memory. Existing local action receipt and erasure
  rules still apply. Corrections to this linked action never become a
  generic model-selected replacement. Inspect exact outcome on uncertain
  receipt; do not assume failure/retry.

## Acceptance evidence

`PYTHONPATH=prototype;prototype/tests;ops`

`python -m unittest test_pilot_studio_lead_send.LeadSendTests -v` covers the exact one
send plus verified fixture Gmail readback/MIME; independent explicit approval
despite scoped grant; revoked access; workflow drift after approval; changed
source; forged recipient and opaque replay; changed route; accepted provider
write followed by lost response without another send; and no literal payload
or source token in reasoning history; and missing original/linked audit.
Nine targeted tests and 61 final affected lead-workflow regression tests passed;
the broader 138 lead/local-review/revision/mail-draft check passed before the
last isolated audit-only hardening.

Actual authenticated disposable Chromium:
`python ops/test_voice_studio_lead_send.py --output <new-output-directory>`.
Final audit-hardened proof `vance-lead-send-final-audit-chrome-1796032152577/report.json`, pinned exact
runtime source hashes. Four stages passed: local draft cancel/no linked
action, separate exact linked proposal/mobile review without provider
access, one fixture Gmail MIME and independent verified readback, no duplicate
and strict owned browser closure. Desktop and 390px mobile screenshots
(including exact local review) were captured; no horizontal overflow.
The first two attempts exposed a fixture page-read timing typo and a
non-reentrant host lock (both failed runs preserved with strict owned
closure); moving the existing turn launcher outside the already-held lock
resolved the second. The subsequent source-pinned run passed
(`vance-lead-send-chrome-1796031887595/report.json`); the final audit-hardened
source-pinned rerun also passed. The existing manual-copy actual Chrome
regression passed all five stages afterward
(`vance-lead-copy-regression-chrome-1796032156072/report.json`): zero Gmail,
model, work, actual OS clipboard or spend; denied-copy fallback, duplicate
release refusal, stale/private and competing-link retirement, strict closure.

Zero real provider calls, owner outreach, model calls for this flow, carrier
sends or spend. Fixture outcome is not evidence of live actual recipient
delivery or new Gmail admission. No new authorization policy or actual lead
configuration was created.

Final exact synthetic browser screenshot/report set copied and hash verified from task-owned temp to `.vance/studio-lead-send-20261202-final/`; report SHA256 `f0d20f94f60955d70fe2d1fb5cae91b57944099f47dd45f31b4f5f4d15f3b91a`. Existing separate manual-copy actual proof report SHA256 `51f1c2260d3853ee9e17035b3eb8fa0c0ca05e3f6cbfb0b002f0d6fda406b48b`.
