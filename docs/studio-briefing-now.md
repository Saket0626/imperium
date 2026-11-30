# Prepare a fresh briefing here, without sending it

Previously the normal Studio could inspect only a saved scheduled briefing
and manage daily schedules. This path prepares a fresh one-off briefing on
explicit owner request, without modifying any recurring schedule or sending a
message.

## Owner interaction

In normal connected Studio, Activity → Daily briefing → **Prepare briefing
now**, or type/say **“Prepare a briefing now.”** VANCE proposes an exact local
review of the existing saved briefing categories, exact source window (24
hours from the authenticated request, UTC and saved timezone), currently
admitted Primary Calendar read, current local lead/completed-work source,
and explicitly enabled public source names. The review explicitly states that
the destination is local Studio. It never claims a permission or connection
that is absent. An existing unsent composer draft is not discarded by the
Activity button.

**Approve exact action** prepares the snapshot through the existing briefing
generator. **Cancel action** before approval performs no retrieval. The
selected current source may return partial or unavailable evidence: an
unavailable Calendar grant or incomplete bounded provider page does not
become an invented blank calendar. Each source has its own coverage and
retrieval timestamp; the local completed-work section is a journal result.
The saved result means the local snapshot was verified, not all source
categories succeeded or an external recipient received anything.

Activity → **Latest saved briefing → Inspect saved briefing** rechecks the
latest verified local/scheduled snapshot, displays the exact saved narrative
and category coverage, and does not perform a second retrieval. The
existing scheduled briefing creation/stop/edit, delivery and text-channel
saved briefing paths are unchanged. The one-off local snapshot is not
automatically forwarded to another channel.

## Execution and authority

- A distinct protected local-only operation `briefing.prepare` is available
  through exact normal owner Studio review, not the general model tool
  catalog, SMS, carrier, Company/private, crew or offline context. The narrow
  deterministic action interpretation accepts the explicit fresh-briefing
  wording; ordinary chat and scheduled/last-briefing questions remain
  separate.
- The frozen review includes current owner route/epoch/scope, authenticated
  source turn, exact saved timezone/categories/public opt-ins, exact
  Calendar query and current scoped grant digest if admitted, and the
  current Google connection principal/scope/token revision digest. Google
  lead-source aggregates require the current Gmail read scope; when
  unavailable the plan cannot silently expand that authority. A missing
  Calendar source is a truthful unavailable section, not an implicit grant.
  The browser and normal executor recheck scope, current policy, grant and
  route at proposal, approval and every provider boundary. A token
  replacement/refresh can conservatively retire the exact review.
- Current bounded public source IDs use the existing reviewed opt-in and
  fixed registry only; no provider is globally or automatically enabled.
  The real fixture proof used selected Calendar and completed-work categories,
  no public source opt-ins. Other allowed source retrieval and deterministic
  rendering reuse the existing briefing implementation.
- The transaction creates a durable exact local proposal; no provider I/O,
  SMS or schedule at proposal. Separate normal Studio approval is required.
  Existing live pending briefing actions prevent duplicate local proposals.
  An expired, unapproved proposed row no longer blocks a **fresh** explicit
  request, but remains in the journal and cannot approve or dispatch;
  waiting/running actions still block concurrent preparation. The control
  re-enables when the old briefing review expires.
  Before any source retrieval the exact approved worker marks the operation
  issuing; an interrupted lease becomes uncertain rather than issuing a
  duplicate request. No externally mutating operation is supported.
- The existing briefing source/renderer runs with the exact reviewed
  window/authority. A source revoked while fetching or a changed policy
  does not publish a stale snapshot. The existing locally verified work
  journal remains bounded; one-off briefing preparation does not count
  itself as a completed-work item. The verified action and local snapshot
  digest/audit commit atomically with the existing no-outbox local review
  path.
- The saved result requires the immutable original action digest/review
  source, corresponding channel/approval/verified and local snapshot
  audits, exact current policy/route/connection, the existing shared source
  freshness/coverage boundary and deterministic saved narrative. No older
  fallback after newest verified result corruption. Exact local status
  withholds unavailable receipts rather than printing raw source records.
  Private/retired scope and disconnect fail closed. Disconnect clears the
  retained one-off snapshot through the existing privacy cache cleanup.
  Ordinary cross-channel task status does not reveal this local-only
  snapshot; no provider read is initiated by inspection.

## Verification

`PYTHONPATH=prototype;prototype/tests;ops`

`python -m unittest test_pilot_studio_briefing_now.BriefingNowTests -v`

Eleven focused tests pass: explicit proposal and separate approved actual
fixture GET; missing grant partial; incomplete bounded provider page;
changed category/approval expiry; duplicate and cancel; expired unapproved old row allows a fresh exact
request without old approval; revoke before
dispatch and during retrieval; interrupted issuing worker no replay;
corrupt receipt and disconnected cache scrub; private mode. The broader
113 combined briefing/status/stop/time/public-source/local-review/revision
tests passed before the final Google-lead scope-label tightening; targeted
final tests passed after it and after the expiry-only guard. All targeted Ruff checks pass.

Actual authenticated disposable Chromium:
`python ops/test_voice_studio_briefing_now.py --output <new-temp-directory>`.

Final expiry-hardened report and selected literal screenshots:
`.vance/studio-briefing-now-20261202-b/report.json`, SHA-256
`787e6cf24f6aab7435081167217e14927a68689dfee4679b502db6461f440f4b`.

- Five stages passed: explicit Activity button → exact review/cancel, zero
  source reads; typed request → exact review expiry, old approval disabled
  and direct stale confirmation refused, fresh local control re-enabled;
  new exact separate approval → one fixture Calendar GET; current saved
  briefing exact inspection without another retrieval; strict owned
  browser/process closure. 390px mobile view
  checked with no horizontal overflow.
- `briefing-now-review-desktop.png`
- `briefing-now-review-mobile.png`
- `briefing-now-result-mobile.png`
- `briefing-now-saved-mobile.png`

The screenshots are literal pixel crops of actual measured UI card bounds.
For the long mobile cards the viewport was temporarily taller at the same
390px CSS width to capture the whole card without sticky navigation overlay.
They contain only disposable synthetic data. No runtime changes followed
the report's exact 14 source pins. The original clean pre-expiry proof remains separately preserved at
`.vance/studio-briefing-now-20261202/report.json` SHA-256
`6187fc270f24135df6b95a37aa3a606d235de1e5e1b28d78281d745518311e98`.
The expiry-specific fixture initially exceeded its synthetic private session
lifetime and subsequently observed the new control re-enable before the
existing review timer's disabled-button tick; the final test uses a sufficiently
long disposable session and waits for both exact states. Strict owned closure
was verified on each actual run; the final exact source pins are unchanged.

No real provider calls, messages, schedules, provider writes, model calls
for this exact action, owner journal data or spend. The single synthetic
Calendar GET is fixture read evidence, not live provider access.
