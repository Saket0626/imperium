# VANCE project state

## Goal and order

Build one continuously available assistant for Aarav across personal life, business and school. First deliver real SMS → authenticated owner/account → persistent context/reasoning → authorized Gmail/Calendar action → provider evidence → useful SMS. Then durable background work, contact policy, briefings and shared-state voice. Preserve the longer-term local/lunar interface ambition without claiming flight readiness or offline cloud access.

1. Establish checkout, branch, dependencies and baseline.
2. Implement portable SMS service, identity, context and durable execution.
3. Connect Gmail and Calendar with execution-time permissions and verification.
4. Add schedules, reminders, contact policy and grounded briefings.
5. Progress voice boundaries and operations; run acceptance.
6. Commit/push each verified logical change and maintain vault continuity.

## Current checkpoint — 2026-11-15

- Cloned existing private team repository into `C:/Users/Aarav/V.A.N.C.E/imperium`; initial clean head `a660393f3e1d1709ef9c8f1405efae73975eff96` (newer than handoff).
- Aarav explicitly confirmed existing `main`. Fetch/push target is `Saket0626/imperium`; upstream `origin/main`. Terminal clone/fetch authentication works. Git author recovered from the connected authenticated GitHub profile, Aarav Potdar.
- Read current repository guides, checklist and required implementation files; read Vance/shared/NASA vault context and lunar handoff. No prior project-state file or repository AGENTS existed.
- Existing local model transport: 6 focused tests pass on Python 3.11.9. Broader voice/lead/model baseline: 61 tests, 9 pass, 52 errors (missing tzdata and Unix-only filesystem APIs). SMS/Gmail/Calendar collection requires unavailable `fcntl`. macOS UI/build checks are not runnable here. These are baseline failures, not new-pilot results.
- Reuse existing `TwilioTextAdapter` for exact signed route and delivery checks. Desktop runtime, approval UI and local Mac asset launcher are not suitable always-on Windows service dependencies. Add a small Python/SQLite pilot package alongside them.
- No provider credentials, model assets or hosted endpoint found in scoped checkout/environment inspection. Aarav does not know which provider resources already exist. Independent implementation continues; no live sends, purchases, public tunnels, or deployment authorized/performed.
- Live SMS, Gmail, Calendar, calling and deployed restart acceptance remain **blocked/unverified**, not complete.

## Next executable action

Implement and test the portable account store, durable task/outbox engine and signed webhook integration; prepare account setup and diagnostics so only unavoidable interactive sign-in/provisioning remains.
