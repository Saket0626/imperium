# Pilot acceptance evidence

Checkpoint: 2026-11-16. The full live pilot remains incomplete. These labels distinguish **implemented**, **automated-test verified**, **provider-sandbox verified**, **live verified**, and **blocked**. No provider-sandbox or live claim is made from mocked HTTP or adapter responses.

Aarav authorizes autonomous project work; any actual spending requires separate approval and the current budget remains $0. Twilio sign-in was verified, but the observed trial cannot meet the dedicated conversational SMS requirement. Free Google console setup is complete: Gmail and Calendar enabled, External/Testing audience with one owner tester, six scope definitions saved, private Desktop client downloaded/validated/configured and billing reverified unlinked. No Vance OAuth grant or live Google workflow is verified yet. See [current resource evidence](../PROJECT_STATE.md#current-checkpoint--2026-11-16-free-resources-only).

| Handoff criterion | Current evidence | Remaining proof/input |
| --- | --- | --- |
| 1. Owner SMS, dedicated number, response and follow-up | Implemented; signed webhook/phone-link/account uniqueness and persistent-context tests pass; owner test number privately confirmed | Blocked: no compatible free dedicated route/credentials, approved HTTPS ingress or actual two-turn phone test; current trial is insufficient |
| 2. Gmail read/reply and Calendar availability/write | Implemented; provider-shaped HTTP tests verify read/write, sent content, event identity/ETag, scopes and revocation. Console/client prerequisites complete; fresh local diagnostics detect both key and client. First authorization attempt ended unconnected; a fresh local check confirms google-not-connected | Fresh owner account consent after the user-stopped browser handoff, actual identity/scopes verification and authorized live workflow results |
| 3. Work without fresh chat | Implemented; durable reminder occurrence, scheduled lead follow-up, worker restart and independent worker process tested | Deployed supervised worker and live scheduled delivery still required |
| 4. Quiet/urgent/temporary contact policy | Automated-test verified, including DST and intake-to-dispatch races | Live suppression/urgent notification on owner phone pending |
| 5. Restart, duplicates, transient failure | Automated-test verified for transactional queue, bounded retry, uncertain writes, exact proposal, Calendar ID and Gmail reconciliation | Real provider fault/restart acceptance and deployed storage persistence pending |
| 6. Signature/sender/permissions/revocation/failure | Automated-test verified with real signature algorithm and synthetic keys; no false external success on tested failures | Provider revocation and rejected real request evidence pending |
| 7. Grounded briefing | Implemented formatter and permitted Calendar/activity retrieval; tests preserve timestamps/coverage and reject invented finance | Live retrieved sources; news, markets and business source configuration absent |
| 8. Voice/calling | Shared account/history/memory, one-use PIN, signed voice routes, exact SMS approval and billing audit implemented; 36 voice tests pass | Voice-capable account/number, actual calls, expressive streaming and prospect transport remain unverified |
| 9. Runnable pilot, diagnostics and checks | Venv/lock/CLI, real loopback HTTP startup and worker pass; isolated wheel build succeeds; 152 portable pilot tests pass; actual local-model probe passes 13 assertions with synthetic transports. Seven additional Windows launcher tests pass; owner's protected local key survives a fresh diagnostics process | Mypy blocked by Windows Application Control; Mac-only baseline checks unavailable; deployed supervision and portable secret backup still pending |
| 10. Commit/push and continuity | Existing `main` explicitly confirmed; shared voice/lead implementation `f40b067c12b851d0d3475ad1d61c10b65f5764b7` pushed and verified remotely, following SMS/model and adapter milestones | This documentation checkpoint records the implementation; personal vault continuity is maintained separately |

## Remaining scope and proof

- Perform the live owner SMS, Gmail, Calendar, scheduled contact and calling scenarios on authorized resources. Gather/Say is turn-taking; natural expressive streaming, transport audio interruption and prospect handoff remain separate unverified work.
- Exercise configurable lead discovery/intake, qualification, follow-up and meeting progression with confirmed test contacts. The workflow core has 20 automated tests, plus shared executor/management checks; no live lead outreach or CRM integration is claimed.
- Configure any additional briefing sources the owner wants. Heartbeat and request/call limits exist; deployment supervision, retention/backups and provider billing checks still need the chosen runtime and resources.
- Extend the small measured local reasoning sample into broader real-user acceptance. Actual conversation/context/tool proposal now work in the recorded local probe; synthetic transport still does not prove real phone/provider behavior.

No private runtime state, provider secrets or personal vault content is committed. LinkedIn, banking, Capital One, large catalog breadth, financial transactions, real lead outreach and lunar hardware are not implemented or authorized by this pilot test work.
