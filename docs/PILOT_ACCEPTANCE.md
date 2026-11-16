# Pilot acceptance evidence

Checkpoint: 2026-11-15. The full live pilot remains incomplete. These labels distinguish **implemented**, **automated-test verified**, **provider-sandbox verified**, **live verified**, and **blocked**. No provider-sandbox or live claim is made from mocked HTTP or adapter responses.

| Handoff criterion | Current evidence | Remaining proof/input |
| --- | --- | --- |
| 1. Owner SMS, dedicated number, response and follow-up | Implemented; signed webhook/phone-link/account uniqueness and persistent-context tests pass; owner test number privately confirmed | Blocked: provisioned Twilio number/credentials, approved HTTPS host, actual two-turn phone test |
| 2. Gmail read/reply and Calendar availability/write | Implemented; provider-shaped HTTP tests verify read/write, sent content, event identity/ETag, scopes and revocation | Blocked: OAuth client and authorized test account/recipients/calendar; actual provider results |
| 3. Work without fresh chat | Implemented; durable reminder occurrence, worker restart and independent worker process tested | Deployed supervised worker and live scheduled delivery still required |
| 4. Quiet/urgent/temporary contact policy | Automated-test verified, including DST and intake-to-dispatch races | Live suppression/urgent notification on owner phone pending |
| 5. Restart, duplicates, transient failure | Automated-test verified for transactional queue, bounded retry, uncertain writes, exact proposal, Calendar ID and Gmail reconciliation | Real provider fault/restart acceptance and deployed storage persistence pending |
| 6. Signature/sender/permissions/revocation/failure | Automated-test verified with real signature algorithm and synthetic keys; no false external success on tested failures | Provider revocation and rejected real request evidence pending |
| 7. Grounded briefing | Implemented formatter and permitted Calendar/activity retrieval; tests preserve timestamps/coverage and reject invented finance | Live retrieved sources; news, markets and business source configuration absent |
| 8. Voice/calling | Real Twilio adapter boundary and 21 automated tests; Hume availability rechecked | Shared-service wiring, owner PIN flow, voice-capable account/test numbers, live calls and expressive streaming remain open |
| 9. Runnable pilot, diagnostics and checks | Venv/lock/CLI, real loopback HTTP startup and worker pass; wheel builds; 111 pilot tests pass; actual local-model service probe passes 13 assertions with synthetic transports | Mypy blocked by Windows Application Control; Mac-only baseline checks unavailable; deployed supervision still pending |
| 10. Commit/push and continuity | Existing `main` explicitly confirmed; setup commit `72ecc6e703fa0d9e89331b5cd6f6d59a12ab39e5` verified remotely; backend checkpoint staged after review | Verify each subsequent push; keep repository and personal vault current |

## Scope still to implement after this checkpoint

- Wire voice into the shared account service, one-time owner PIN and permission/task execution, then verify calls where authorized. Gather/Say is turn-taking; natural expressive streaming, transport audio interruption and prospect handoff remain separate unverified work.
- Complete configurable lead intake/discovery, qualification/follow-up and meeting progression. Existing legacy injected lead-call workers are not a live CRM or prospect workflow.
- Broaden source-grounded briefings and account management, add operational heartbeat/limits and source/retention controls as provider/runtime access is established.
- Extend the small measured local reasoning sample into broader real-user acceptance. Actual conversation/context/tool proposal now work in the recorded local probe; synthetic transport still does not prove real phone/provider behavior.

No private runtime state, provider secrets or personal vault content is committed. LinkedIn, banking, Capital One, large catalog breadth, financial transactions, real lead outreach and lunar hardware are not implemented or authorized by this pilot test work.
