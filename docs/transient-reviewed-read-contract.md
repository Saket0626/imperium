# Transient-only reviewed read contract

Some provider integrations are subject to restrictions on retaining returned metadata. A normal durable verified receipt, its rendered conversational reply and the Activity view are inappropriate for those data. A host may explicitly register a provider as transient-only **after confirming the applicable contract and admission**; this component does not register or enable any provider and is not a compliance assertion about existing integrations.

The contract divides the reviewed read into three independent objects:

1. **Exact approved operation.** The existing local-browser review, durable approval source/digest, account task epoch and admission/connection revision still authorize and bind the actual task. No alternate approval or carrier/worker fallback is introduced. The task's existing user-supplied operation arguments are distinct from returned provider metadata; any restrictions on storing selected identifiers, setup pins or owner-entered command text must also be independently evaluated before enabling the actual integration.
2. **Generic durable audit.** The full provider `Evidence` is validated in memory against the existing operation, approved inputs, account/grant identity and receipt schema. The provider must then produce exactly `{provider, operation, verified: true, retrieved_at, provider_metadata_persisted: false}`. `retrieved_at` is a valid UTC audit timestamp. No `external_id`, `data`, returned row counts/IDs, literal response content, source-response hashes, or other provider-derived metadata enter the durable result. It is not a reusable `Evidence` record. The normal `Store.finish` full external receipt path currently requires structured `data`; the transient policy needs its own closed branch with original current host grant/task checks. It must save **no** assistant history text (`reply=None`), SMS outbox body or read-receipt hash. Durable status only attests that a read was verified and that its result is not retained, never claims the result can be recovered/re-rendered.
3. **One-use immediate display.** A closed adapter separately projects a detached, validated JSON object marked `metadata_retention: transient-only`, selecting only permitted user-visible fields and excluding identities/source proofs/hashes. The VANCE host uses the `transient_read.TransientReadSlot`, not its durable result, for presentation. The slot is owned by one authenticated approval worker; do not register it globally or persist it in a queue, journal, model history, export or playback.

## Server interface

- `capture(session, action_id, namespace, provider)`: after successful existing local review approval, capture only the exact active normal owner local-browser turn. Reuse `local_review._row(..., require_turn=True)` and `dispatch_approved`, active session/account epoch, Company scope/priority, generation and event, action/digest, namespace and grant/admission revision. The registered provider identity must match the exact operation. Crew, disconnected owner, private Company, carrier, busy/listening, stale/revoked/expired/wrong session are refused. This slot does not grant authority; the host must check that the particular provider is explicitly registered transient-only before using it.
- `slot.dispatch_allowed(claimed_task)`: require the same exact current approved and running task before entering the provider and during permission checks. A missing transient slot on a transient-only operation is a refusal, not fallback to an ordinary worker.
- Execute the existing adapter read with all strict authentication and evidence checks; derive audit and display objects separately. The host must commit the exact generic audit first under the same durable authorization/connection-current transaction. Only then `slot.publish(projection, audit)` can succeed. A failed or uncommitted audit cannot publish. The slot accepts only a detached bounded JSON projection with explicit retention marker, not an `Evidence` object or full receipt-shaped dictionary; the adapter still owns field-specific schema and retention constraints. Maximum 64 KiB, depth 12, 4,096 structural nodes and bounded individual strings/lists/maps.
- `slot.consume()` retires the one payload before rechecking the same active exact session/task/grant and same committed audit, then returns an immediate send-only `{type:'studio-transient-read', scope, generation, action_id, digest, operation, ttl_ms, projection}` frame, or `None`. The action ID/digest are host review identifiers, not response hashes or resource IDs. The host must additionally check connection open, exact current session and `slot.presentation_current()` under its existing session/send gates immediately before sending. Never replay or fetch it from `local-review-status`, Activity or a later turn. A mismatch, explicit close or expiry drops the frame; verified commit does not imply successful presentation.
- `slot.close()` is mandatory after unsuccessful presentation and lifecycle cancellation/disconnect/turn/priority/scope cleanup. A successful immediate send retains only the generic audit and exact review binding until the fixed deadline; no literal remains on the server. The authenticated handler can recheck that binding locally at 0.5-second intervals while the displayed view is live, issue an exact retirement notice on change, or close the connection under the existing grant-revision/session policy. This monitor performs no provider read. The daemon timer independently clears the slot at its fixed deadline no later than 60 seconds from capture (monotonic clock, includes provider wait); late publication is rejected. Explicit close after consume invalidates final send authorization.

The connected local UI uses a separate dedicated literal result panel, validates the active exact review/scope/generation/action digest and schema independently, enforces the remaining TTL, and removes result content on turn, Stop, hide, private/mute, explicit refresh/end/disconnect. It does not put the frame through normal assistant messages, status receipts, audio, Activity result details, exports, clipboard/copy controls or browser persistence. The temporary panel itself has no content action controls and refuses copy/cut/drag events. Keep diagnostic logs/body tracing off for this frame. Dropped/expired delivery means **the result is no longer available**; a fresh exact reviewed read is needed. This is application-level retention control, not a claim that screenshots, operating-system memory, developer tools or other user-controlled capture are impossible.

## Isolated source verification

`prototype/tests/test_pilot_transient_read.py` uses a disposable real authenticated owner local-review/claim fixture with an existing Google Tasks grant to exercise the generic binding mechanism. No production Tasks policy is changed and no provider HTTP request is made. A fixture-only direct SQLite generic audit commit isolates the slot from Store publication; the Classroom integration is exercised separately. Six cases cover approval/claim, wrong provider/id/digest/session, exact detached payload, one-use and duplicate frames, no assistant or SMS rows, no literal result in the database dump, commit-before-publish, Evidence and oversize/malformed rejection, revoke after verified commit, standalone timer drop, offline/private/turn/session end, final audit change and close-race after take. UTC audit timestamps accept the exact `Z` or `+00:00` form, not other offsets. Run:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_transient_read -v
```

The first registered implementation is [Google Classroom](google-classroom-portable-read.md).
The real Store/executor and authenticated local-review worker tests exercise a
checked synthetic response, retirement after commit, missing presentation
capture, explicit no-carrier path and generic-only durable receipts. The combined
179-test source regression passed in 126.825 seconds on the owner Windows
machine, including the original evidence corpus and isolated launcher checks.
The fourth authenticated browser-protocol socket case passed separately in
6 seconds (temporary read → retirement → private Company entry → normal
exit, no replay). Dedicated transient UI and five adjacent deterministic V8
gates passed. The final actual owned-Chromium synthetic Classroom run
`.vance/classroom-transient-browser-20261128-diagnostic/report.json` passed all
six stages: 19 checked fixture GETs only after exact review, generic-only
Activity/status, separate inert transient desktop/390px mobile display, Close
and late frame refusal, private entry/exit, active view retirement on local
grant revocation, and rejoin with peer authorization intact. Zero model calls
or spend, no returned provider literal in SQL or browser storage, and exact
owned Windows job closure (active 11→0). Two earlier actual attempts
`...-20261128` and `...-20261128-retry` passed the temporary read and privacy
retirement but ended the session after private entry before the next turn;
the intermittent availability cause was not deterministically isolated. Both
owned browser jobs closed, records remain unchanged, and the final direct
socket plus instrumented browser tests passed without production weakening.
See the provider record for browser-specific evidence and remaining gates.
Independent applicable access, registration, consent and policy review are
still required before transmitting real user data. No live provider, owner
credentials, model call or spending is authorized by this contract.
