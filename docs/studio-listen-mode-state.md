# Persistent Studio listening-only indication

The ordinary session status can legitimately become `Ready.` after the acknowledgment audio drains. Previously that also removed the only visible indication that the assistant had paused conversation. An owner could consequently enter another thought without realizing that VANCE would discard it. The existing listen-only behavior and its closed canonical resume command remain unchanged; this checkpoint makes that state explicit and gives the owner a visible way to leave it.

- The authenticated local Studio host projects `vance-studio-listening-v1` containing only `active`, `scope` and `generation`. The state applies to positively marked normal and offline owner rooms, including a normal room with no review provider configured. It is not projected for unmarked/legacy or carrier sessions or crew profiles.
- The browser observes that state independently of the transient session status. While active, the composer-area panel states that ordinary remarks will not be saved or answered, and that existing work is unchanged. The existing canonical `You can answer now.` is submitted on an explicit Resume replies click; no separate action endpoint or mutation of the owner's unsent composer draft is introduced.
- Exact scope/generation and authenticated session fences, visibility/priority/mute, and current idle-input/playback controls govern the button. An ordinary Stop does not resume or cancel existing work; the new exact generation reprojects the listening state. End and context change retire the old panel. No provider action is implied by the indicator.

## Verification

Run from the repository root, with the existing disposable test environment:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_studio_listen_state -v
.\.venv\Scripts\python.exe ops/test_voice_studio_listen_state.py --output .vance/studio-listen-state-20261130-3
# where Node is installed, the standalone real-source panel contract:
node ops/test_studio_listen_panel.mjs
```

Four host tests passed (0.747 s), including the real provider-free offline owner constructor, closed frame shape, marked-vs-unmarked/carrier boundaries, scope change, Stop/Resume and unchanged approved waiting work. The standalone exact JavaScript panel contract also passed in V8, including monotonic stale-state rejection, hidden and busy states, resume deduplication, draft preservation and fresh-ready reset. Node was not installed on PATH; the V8 test was run against actual helper source instead.

The final actual muted Chromium fixture `.vance/studio-listen-state-20261130-3/report.json` passed **9/9 gates each in normal and offline owner rooms** (18 total); all recorded source hashes were unchanged. For each room, the existing synthetic Pocket PCM fixture traversed the real protected stream/worklet and fully acknowledged the exact listen-control reply, while the panel remained visible even with session status `Ready.`. Actual desktop and 390 px screenshots showed the panel in the composer without horizontal overflow. Ignored synthetic private and mixed action-like remarks left the ordinary journal unchanged and made no model calls. Stop preserved listening; Resume submitted the canonical text and retained an unsent draft; an ordinary post-Resume turn invoked the disposable model once. A separate explicit Company scope change and session End hid the marker. The normal fixture's independently approved synthetic waiting action remained exactly unchanged; no provider HTTP, unintended actions or revisions occurred in either room. Both owned Chrome jobs closed (18→0 and 13→0, root wait 0) and both exact relay workers and ports closed. Images: `normal/01-listening-visible.png`, `normal/02-listening-mobile.png` and corresponding `offline/` images below the report directory.

Prior attempts are preserved, not counted as passes. `.vance/studio-listen-state-20261130/report.json` failed before authentication because the test requested `el()` before script load (fixture-only correction). `.vance/studio-listen-state-20261130-2/report.json` reached the valid active host state and exact 69-character played acknowledgment but found the panel hidden in a normal owner without local review entitlement. The final product fix uses the positive authenticated listening-state frame rather than that unrelated capability; both prior owned browser jobs closed and recorded source hashes were stable.

These are actual local browser/host/media/journal tests with synthetic disposable model output and a 0.5-second PCM tone generator, not native model/voice recognition, a physical microphone, a human listener, live provider work, carrier delivery or new speech-quality/latency measurements. The state is session presentation, not a durable personal preference, a privacy deletion feature, or evidence that someone heard speech.
