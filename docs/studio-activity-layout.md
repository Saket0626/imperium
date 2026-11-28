# Conversation continuity while inspecting Activity — source checkpoint

**Scope:** desktop presentation and disposable Chromium fixture ownership. No review, approval, action payload, provider route, model, or memory semantics changed. The existing single-column mobile flow is retained.

## Layout finding and candidate

The actual Sheets fixture screenshot `.vance/studio-google-sheets-fixture-20261127-3/sheets-inert-formula-and-cell.png` demonstrated the failure: while reading a long saved result in the right Activity rail, the left two-thirds of Studio were blank. The desktop sticky rule in `studio.css` excluded any visible action region; the terminal verified receipt remains rendered in that region even after the action completes.

The CSS-only candidate retains the sticky conversation on desktop widths at least 900 and heights at least 900 **only when** the visible action card contains a recorded receipt and does not contain an active exact approve control. Its thread is modestly reduced; the receipt is a bounded, scrollable pane rather than pushing the live conversation below the viewport. Active exact review (including long payloads), open home drafts and an alternate transcript retain normal document flow. Short desktop and mobile retain the previous ordinary document scroll without nested receipt scrolling or sticky overlay.

The unchanged production Studio renderer is exercised in `ops/test_voice_studio_activity_layout.py` using synthetic authenticated UI frames, a 40-cell saved result, real action/Activity presentation, and a baseline stylesheet differing only by removal of the candidate rules. No provider, real approval, model, audio, or owner data is involved.

### Observed browser evidence (partial)

- At 1440×1100, actual Chromium baseline confirms the active conversation card is entirely above the viewport when the user scrolls deep into the saved Activity result. The candidate shows both the conversation thread and long Activity simultaneously, with composer, stop-speaking and priority mute visible. Before/after PNGs in `.vance/studio-activity-layout-20261127/` and `.vance/studio-activity-layout-20261127-2/`.
- Opening the long terminal structured result and tabbing to Check status scrolls the bounded receipt pane and keeps composer/stop visible. An active long Gmail-shaped review (synthetic payload, no request sent) stays in normal unbounded document flow and its actual Approve exact action button is keyboard reachable. No review requests were emitted.
- The second run also verified open draft and alternate transcript exclusion and 1024×900 sticky behavior. It stopped at the short desktop/mobile assertion because repeatedly calling `focus()` on an already-focused composer does not force it back into the viewport after scrolling Activity. The fixture now explicitly scrolls to and focuses the composer, matching ordinary document flow for narrow/short viewports. No mobile pass is claimed yet. The first run's earlier repeated top-level fixture JavaScript declaration was corrected.

The full candidate browser gate remains pending: final real Chromium run covering 1440×1100, 1024×900, 1024×768, 390×844, 320×640, horizontal overflow, normal document scroll, keyboard focus, draft/transcript exclusion and reduced motion. Severe host load caused fixture/browser startup and teardown delays. Do not treat partial screenshots as full responsive acceptance. Once resources are available, run with a new output directory:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe ops/test_voice_studio_activity_layout.py --output .vance/studio-activity-layout-final
```

## Disposable browser ownership

While investigating the layout, the shared fixture helper's original root-only `Popen.terminate()` left child Chrome processes. The exact owned profiles for the two layout runs (`vance-workflow-chrome-mb0xk359` and `vance-workflow-chrome-79b72wp0`) were matched to their output creation times/root process creation times, cleaned by exact profile match, and recorded process IDs subsequently absent. No normal user Chrome or other test profile was targeted.

`ops/studio_fixture_process.py` now creates a distinct unnamed **child-only** Windows job with kill-on-close. The fixture child is created suspended and attached before resuming, so descendants cannot start before the ownership boundary exists. The helper terminates only that job, verifies job active process count zero and root process handle signaled under one bounded deadline, and closes the still-armed handle even on failure. It does not scan process names or kill unrelated browsers. The POSIX fixture path uses a distinct process group. Assignment failure aborts the exact suspended child rather than running unowned.

`ops/test_voice_studio_workflow.py::browser` accepts an optional unique profile prefix and persists a sanitized `browser-ownership-<profile>.json` in its ignored output with root PID, state, job accounting and verified closure result. No browser endpoint, owner credentials or user data are in the marker. A cold browser gets a 30-second startup bound; no additional browser is launched on failure.

Two native Windows synthetic tests passed both before and after the final bounded-wait adjustment (final run: 2 tests, 3.082s): invalid executable refuses startup; an attached child creates a descendant, job closure verifies active count zero/root closed, and an unrelated synthetic process remains alive. Run the small regression independently:

```powershell
.vance/activity-env/Scripts/python.exe -m unittest -v test_studio_fixture_process
```

The first actual browser invocation using the owned-job helper (separate reminder-snooze fixture) failed to produce DevToolsActivePort under severe host load, then reached zero active job processes but its fixed three-second root-handle wait did not signal. The original ignored evidence is `.vance/studio-reminder-snooze-owned-chromium-20261127/browser-ownership-vance-snooze-chrome-r03691ia.json`; it remains `cleanup-unverified`, not overwritten. Later exact PID 6132 and exact profile Chrome query returned no results, recorded separately in `browser-closure-postcheck.json`. No additional kill was needed. The helper now retains diagnostic job counts/root-wait status even on failure and jointly checks both closure criteria within 25 seconds. Successful actual Chromium startup plus a `verified_closed: true`, `after.active: 0` marker is not yet proven for the revised helper. Hold heavy tests until host resources improve, then run one actual fixture at a time and verify its marker before starting another.

### Follow-up shutdown experiment (2026-11-28 local time)

- Snooze run 4 completed the first real UI snooze and screenshot, but the ownership marker recorded 11 processes, zero active after termination, and `root_wait: 258` (timeout). Exact root PID 19880 and profile `vance-snooze-chrome-_wb_7hw3` subsequently returned no matching processes; original marker and screenshot remain intact, with a separate `browser-closure-postcheck.json` in `.vance/studio-reminder-snooze-20261127-4`.
- The revised helper requests the documented [`Browser.close`](https://chromedevtools.github.io/devtools-protocol/tot/Browser/#method-close) command only through the private fixture profile's validated local browser endpoint. It waits up to 12 seconds for normal job/root closure before forced termination, then retains the 25-second joint closure bound. The exact job remains armed, and failed cleanup adds a note to an existing body exception rather than replacing it. New diagnostics include body status, graceful acknowledgment, forced job termination, and root exit code. Microsoft's [job termination documentation](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-terminatejobobject) and [process termination documentation](https://learn.microsoft.com/en-us/windows/win32/procthread/terminating-a-process) distinguish group termination, process cleanup and process signaling; the evidence does not establish why Chromium's root handle remained unsignaled. Do not weaken acceptance to a job count alone.
- All six native synthetic/cleanup-boundary tests passed (1.122s). They prove natural exit without forced termination, descendant accounting and closure, preservation of an unrelated synthetic process, startup refusal, rejecting a nonlocal endpoint, and preserving the primary body failure if cleanup also fails.
- Actual graceful snooze run `.vance/studio-reminder-snooze-20261128-graceful` failed earlier in its body, waiting for the first exact review. `Browser.close` acknowledged; forced fallback was still required. Marker: 11 processes, zero active, root exit code 0, root wait 258, `cleanup-unverified`, and `body_state: failed`. The traceback retained the original review-readiness timeout and separately noted cleanup failure. Exact PID 2416 and an initially observed exact-profile child PID 5112 eventually disappeared from both `Get-Process` and the filtered exact-profile Chrome query, documented in its separate `browser-closure-postcheck.json`. No additional kill, retry, or layout launch followed. This is not a full browser acceptance result.

**Remaining browser gate:** when host timing is suitable, validate one whole snooze/rejoin and then the complete responsive layout fixture, with strict owned-job/root closure for each browser. All previous partial evidence remains preserved. No actual owner, provider, carrier, recording or spend was involved.
