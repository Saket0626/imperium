# Habitat and dry-crew reboot rehearsal

This is an actual disposable local-browser and owned-process fault test,
not a flight/diving, operational communications or physical-hearing test.
`ops/test_voice_studio_habitat_reboot.py` creates two separate synthetic
journals: an explicitly enabled fixture owner in credential-free Offline
Studio and a dedicated independent `crew-` local profile. No production
owner or provider configuration, provider/model/ASR invocation, network
dispatch, carrier credentials or real personal information is used.

The five owned Python BrowserVoiceLab child launches use actual loopback
authentication and the real Studio UI, the exact OS process handle, a fresh
ephemeral port and a temporary one-use private manifest. The direct base
interpreter is owned on Windows instead of killing a virtualenv redirector.
The already existing disposable Chrome supervisor verifies its child job
closure. Only these exact test processes are terminated. The synthetic
stores, private manifests and request signals live in a temporary directory;
the evidence retains sanitized observations and synthetic screenshots.

## Verified scenario

1. In the offline owner UI review and save a local checklist item, then
   explicitly save distinct personal and habitat handoff notes. Modify the
   habitat editor without saving, then abruptly terminate the actual owned
   BrowserVoiceLab process while the authenticated browser is open.
2. Browser closes its private session and clears displayed/unsent private
   material. The SQLite integrity check succeeds; the exact committed notes
   and checklist remain. Immediate fresh owner runtime/browser rejoin sees
   no automatic payload, but a saved note inspection is refused while the
   prior orphan session has not expired (see gap below).
3. Terminate the now-ended second owned child; restart a third runtime with
   its disposable journal clock advanced 240 seconds relative to wall time
   (180-second test session lifetime plus 60 seconds). This is a **simulated
   elapsed delay**, not a four-minute wall-clock wait, real power cycle or
   live network fault. Reopen the current habitat note explicitly; its
   uncommitted edit was not saved. Switch to personal and verify its separate
   note. Return to ordinary Offline context and inspect the exact checklist.
   A synthetic independently queued future external action has now become
   due on the simulated clock, but its complete journal row is identical;
   no provider, model, action state change or duplicate work occurs.
4. In a separate dedicated crew journal, enter drycrew Company, save an
   exact local home draft via the ordinary local editor, and publish the
   actual independent operator mute signal. Browser private editor clears;
   durable muted state and matching operator acknowledgement are verified.
   Abruptly terminate this owned process while connected. Publish a second
   operator signal during the outage.
5. Restart the crew child with a simulated delayed clock. Fresh browser
   starts muted, mic disabled, private content cleared. It acknowledges the
   new operator signal and remains muted. Manually submit **Resume company**
   only after the matching receipt; reopen the exact same crew draft. It
   remains `queued-local` with no review ID or action. No owner note/checklist
   crosses into the crew store, and no crew draft crosses into the owner
   one. Both journals remain intact. No acoustic/physical crew test.

## Measured recovery limitation

The old `local_voice_sessions` row survives a process exit without Python
cleanup. Current `_no_concurrent_owner_context` correctly fails closed on
an unexpired prior owner session rather than assuming that a new browser
proves it dead. In actual run D, the immediate inspection was unavailable
with **177.63 seconds** left; in the complete run G, **177.38 seconds**.
Run G's 240-second simulated elapsed restart recovered all exact local data.
The real owner launcher defaults to **30 minutes**, so this can become a
significant post-crash user-facing delay. Do not remove an unexpired session
lock or waive the guard on a new browser alone. The launcher has a separate
held role lock and owned Windows job, but the current session journal has
no positive binding to that process/lock. A future narrowly scoped owner
BrowserVoiceLab lock with positive journal identity can establish exact
previous-session retirement; legacy/missing/unproven records must still
fail closed and communicate the wait. This harness does not change recovery
authority or claim immediate recovery passed.

## Exact owner Studio role recovery — implemented follow-up

The launcher's default owner lifetime is 30 minutes. Rather than bypassing
the existing no-concurrent-session guard, authenticated owner Studio now
claims a per-account, exact-journal held OS file role before constructing
the local session. Normal and Offline Studio use the same role. A second
verified studio handshake while that role is held returns an explicit
occupied result; it does not retire or modify the first session. Legacy
non-Studio browser/carrier sessions and independent crew roles retain their
existing behavior. The lock is released only through the existing profile
cleanup after private session closure; an abrupt process exit releases it
through the OS. No saved PID, process enumeration or kill authority is used
in production.

`studio_owner_role.py` stores a positive per-session journal marker only
when the actual held lock file yields matching, nonzero handle and path
device/inode identity and the versioned persistent random lock record.
The marker binds the exact canonical journal path, owner and lock identity.
The per-account file is persistent; it is never deleted/replaced to acquire
the role. OS identity and record are rechecked while held inside the same
`BEGIN IMMEDIATE` transaction that retires eligible prior marked sessions
and inserts the new session + marker. Only the same-account, marked
normal/Offline Studio rows with that exact existing lock identity can be
retired. Set their session expiry to zero and conservatively mark only
generating/ready local turns interrupted; played records remain as-is.
The current enabled/provisioned owner and account epoch are rechecked.
No account/grant/task/approval/work/dispatch state changes. A separate
already-issued operation is not cancelled or replayed by the local fence.

Replaced, missing or malformed role records and legacy/unmarked, carrier,
foreign or different-marker sessions cannot be retired on this proof.
If an unmarked or otherwise unrecovered local session is still unexpired,
the authenticated Studio account card presents a bounded last-refresh wait
estimate and refresh guidance, without IDs or content. The previous row
remains subject to the ordinary expiry/closure guard. Outstanding work may
still have its independent concurrency/approval fences. This is not a
filesystem-tamper defense against someone with full write access to the
same trusted local OS account and journal.

Five isolated role tests passed: actual OS held-file competitor refusal
and identity reacquisition, exact marker/turn retirement with played data
preserved, legacy/carrier/foreign/wrong marker and task/epoch unaffected,
replaced/malformed file and owner/lock recheck, and rollback when the role
identity changes before transaction commitment. Related role, Studio state
and offline handoff tests passed **13 total**. On this Windows host the
held-handle and path identity were positive and identical, the live
competitor failed, and reacquiring the same file returned the same identity.

Actual enhanced reboot **A** with `--expect-immediate` passed all ten
stages. A second owned normal owner child attempted the authenticated
Studio connection while the Offline owner remained active; its exact
WebSocket close was 1013/Owner Studio occupied, with the first row and
unsaved editor unchanged. The old Offline process was then abruptly
terminated. The new Offline child immediately reopened the exact habitat
note (`listed`), even though the orphan would nominally have had 176.22 s
remaining; the exact marked prior row now had expiry zero, and the wait
notice was absent. There was no automatic note replay. A synthetic legacy
unmarked owner session was then intentionally left unexpired: a fresh
normal Studio displayed the wait notice, refused the note read, and left
that row unchanged. Crew priority/reboot and independent local-draft
recovery repeated successfully, as did the delayed owner checklist and
context recovery. Both journals passed integrity; due synthetic external
task remained byte-identical, no provider/model calls or spending occurred.
Seven exact owned child handles exited. Chromium closed normally (11 active
processes → 0, no forced termination); all source pins unchanged.

Enhanced evidence `.vance/evidence/habitat-owner-role-20261130-a/report.json`
includes exact production fingerprints and closure marker. Legacy wait,
owner and crew screenshots were visually inspected. Report SHA-256
`eecb34ab4127f0690b183a8218b2259ec286d221ed4d87645eb5760a31116abb`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest -q test_pilot_studio_owner_role.OwnerStudioRoleTests test_pilot_studio_state test_pilot_studio_offline_handoff.OfflineHandoffTests
.\.venv\Scripts\python.exe ops/test_voice_studio_habitat_reboot.py --expect-immediate --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/habitat-owner-role-20261130-a'
```

The earlier G evidence below remains the real baseline failure measurement;
the enhanced A evidence establishes immediate recovery only for the new
positive same-lock marker. No live carrier, physical crew or operational
flight/diving verification is implied.

## Evidence (2026-11-30)

Run G completed all seven stages with unchanged pinned production source
hashes. Five owned runtime handles exited, including two deliberately
abrupt faults and three process terminations only after ending their browser
sessions (all exact observed exit code 1 on Windows). Actual Chrome closed
normally, 11 active owned processes to zero, no forced browser termination.
Both SQLite integrity checks passed. Zero provider/model calls or spend.
No real owner activity or external message was performed. Owner DOM
retirement in run D was observed at 16 ms; run G recorded 0.0 at the host
measurement's resolution, not a claim of physical zero-latency output.

Evidence directory `.vance/evidence/habitat-reboot-20261130-g`: report,
source pins, browser ownership record, before/after owner and crew synthetic
screenshots. Attempts A–F remain preserved: A refused a mismatched Windows
venv redirector PID; B/C corrected conditional/asynchronous checklist DOM
selection; D proved owner recovery but used the wrong return value from
the operator signal publisher; E proved pre-exit crew mute but waited for
the unmuted header on a correctly muted reboot; F exposed a fixture race with
the prior Company turn receipt. G waits for the actual state receipt and
uses the observed muted header and signal file token. All earlier owned
browser closure markers report zero remaining active processes; exact test
child query confirmed no residual harness processes. No production changes
were made to obtain G.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_habitat_reboot.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/habitat-reboot-20261130-g'
.\.venv\Scripts\ruff.exe check ops/test_voice_studio_habitat_reboot.py
```

Use a new output directory for each repetition. This demonstrates exact
local restoration, independent authorizations and priority after a
controlled abrupt process loss; it does not establish real power-loss
storage characteristics, network-carrier operation or deployment readiness.
