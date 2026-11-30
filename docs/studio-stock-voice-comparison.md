# Studio same-phrase voice comparison

The existing standalone blinded listening page compares pinned recordings,
while Studio's stock voice picker previously auditioned one selection at a
time. **Compare two voices** is now an optional inline Studio control under
the existing expressive voice picker. It uses the same authorized local
fixed preview as the normal single-voice preview, without new synthesis
routes, providers, personal audio, or cloned voices.

1. Expand **Voice → Expressive voice → Compare two voices**. A is the actual
   current admitted voice. If a saved voice is unavailable on this machine,
   A explicitly identifies the current fallback rather than claiming the
   saved voice was heard. Choose B from the other voices admitted by the
   current host; there is no guessed label, unsupported stock ID or URL.
2. Play A and B separately. Each click requests the same fixed English
   reference through the existing authenticated `/stock-preview` endpoint.
   The comparison defaults to original sample levels, with no normal playback
   gain adjustment or rate choice applied to either sample. An optional
   **Match digital levels** control is described below. No autoplay,
   overlap or automatic setting change. **Stop comparison** stops owned media
   during playback. Browser completion is shown separately from hearing.
3. After both browser samples complete, optionally choose **Prefer A**,
   **Prefer B**, **No preference**, or **Couldn't hear**. These are explicit
   listener self-reports, not acoustic evidence or automated quality scores.
   Changing B invalidates its old result/report; the same current A's
   completed reference can be reused. Replaying a sample invalidates its
   earlier outcome until it finishes again.
4. **Select B in voice picker** is a separate optional action that updates
   only the existing menu and focuses its save control. It does not send the
   selection to the host. The existing explicit **Use this voice** is still
   the only save operation exposed here; normal voice choice/wording/speed
   and profile semantics remain unchanged.

The comparison requires the current authenticated enabled owner normal or
Offline Studio, actual stock preview admission, identical captured Company
scope and turn generation, open visible Voice panel, idle conversation,
unmuted session, no unresolved action review, no mic/transcript/work audio
and no other preview. Private Company and crew/dry-crew profiles cannot use
this lane. It reuses the existing single owned preview object and 25-second
bounded setup-preview deadline. Renderer or browser playback rejection/timeouts
show unavailable, not hearing or completion. Explicit Stop, ordinary turn,
scope/voice changes, collapse, priority mute, hidden page and session end
retire the sample ticket, pause/abort owned media and remove stale results;
late callbacks cannot reestablish prior completion. Preferences and reports
remain page RAM only. No new audio storage, journal/assistant history, saved
memory or provider work. The ordinary single-preview and separately selected
Marius balance path remain unchanged.

## Verification (2026-11-29)

20 exact-source V8 controller guards passed (admitted identity and fallback,
no autoplay, explicit order, both completions before report, duplicate/stale
callback, alternative changes, optional preference and picker-only selection,
rejection/timeout, Stop, scope, hidden/collapse/pagehide). Portable runner:
`node ops/test_stock_voice_comparison.mjs`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe ops/test_voice_studio_stock_comparison.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/stock-comparison-20261129-b'
.\.venv\Scripts\python.exe ops/test_studio_voice_audition.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/studio-audition-stock-ab-regression-20261129'
.\.venv\Scripts\ruff.exe check ops/test_voice_studio_stock_comparison.py
```

Actual muted Chromium test B passed all eight stages. The production
authenticated preview endpoint received 16 exact fixed-phrase requests; the
local renderer fixture supplied three distinct original pinned public stock
WAVs (George, Alba and Marius, index 0 of the earlier same-phrase probe).
The returned browser WAV hashes matched their original hashes exactly, with
real browser playing/ended events on successful samples. No new synthesis was
performed; the fixture checks the fixed production request and reuses the
earlier same-index recording bytes rather than synthesizing the current
production reference anew. No microphone or physical hearing was exercised.

Both sample completions preceded the synthetic listener report. Picker-only
selection made zero save frames and left saved settings unchanged; the one
existing explicit Apply then saved Alba and preserved wording/speed. Real
renderer HTTP 503, forced browser playback rejection, hung playback (25,000 ms
production timer parameter accelerated to 220 ms in the fixture), Stop/late
callback, normal conversation turn, comparison/parent collapse, hidden tab,
priority mute and End all retired owned media. With the separately enabled
normal Marius balance, comparison invoked zero gain adjustments; the usual
single Marius preview still invoked its existing gain helper once. Offline's
unavailable saved Anna correctly used admitted George without replacing the
saved choice; actual private Company and independent crew were excluded.

Desktop and 320×568 mobile screenshots inspected, no horizontal overflow,
all visible comparison buttons ≥44px (213px nested panel width on mobile).
Strict browser closure verified 12 active job processes to 0, root exit 0.
Provider/model/spend all zero. Evidence `.vance/evidence/stock-comparison-20261129-b/report.json`
and screenshots/ownership marker. Attempt A's core behavior passed, but its
direct Pilot fixture lacked the existing owner-local review capability needed
by the separate Marius gain test; it remains preserved. B uses the actual
owner-local builder and improved desktop A/B alignment/hidden inactive Stop.

Existing first-run voice audition regression passed all six actual muted
Chromium stages after the shared preview refactor, with 12 pinned exact
preview requests, separate tone/voice report, failure and timeout recovery,
normal/Offline scope, mobile label bounds and strict owned-browser closure.
Evidence `.vance/evidence/studio-audition-stock-ab-regression-20261129/report.json`.

## Optional digital level matching (2026-11-30)

Original levels remain the default. To compare delivery without as much
digital level disparity, explicitly turn on **Match digital levels** within
the open A/B panel. This does not change the saved voice, wording, normal
speech gain, device or system volume, or audio elsewhere in the application.
It resets both comparison results; replay A and B individually. It resets
to original levels on Stop, scope change, collapse, hidden page or End.

This is a bounded digital comparison, **not equal perceived loudness**,
LUFS, a hearing check or a quality ranking. The existing complete-wave
parser/rounding safety is reused, with an independent adjustment restricted
to the fixed A/B samples: canonical mono signed-16-bit 24 kHz WAV, at most
20 seconds. Measure median RMS across full 20 ms windows at or above 10%
of the maximum window RMS, rejecting fewer than eight active windows,
non-finite/very quiet data, or implausibly small peaks. Apply one constant
linear gain toward 1,200 RMS units (allowing attenuation; amplification at
most 2×). Return a transformed buffer only if its measured RMS is within
3% of target and every output sample stays within ±29,490. The original
bytes, timing, channels, sample rate and header are unmodified; no compression,
limiting, EQ, system gain, microphone, storage or streaming manipulation.

If the source cannot be matched safely, including analysis failure, the
original sample plays and is explicitly labelled as a fallback. An unmatched
pair cannot enable a preference report or picker transfer in matched mode;
retry or switch matching off and replay both. No recommendation or automatic
choice is derived from the measurement.

**Verification:** 25 exact-source V8 controller guards and 20 independent
numerical guards passed. Numerical tests cover source/header immutability,
exact linear output and preserved silence, amplification/attenuation,
signed extremes, and fallback on quiet, high-crest, silent, short, long,
wrong sample-rate, stereo and malformed buffers. A muted Chromium fixture
passed all nine stages, including all previous A/B stages and actual
browser object-URL sample hashes and media events for matching/fallback:

| Stock reference | Original median gated RMS | Matched RMS | Matched peak |
| --- | ---: | ---: | ---: |
| George | 4320.040 | 1200.016 | 4480 |
| Alba | 5632.803 | 1199.993 | 5273 |

Both transformed samples preserved exact byte lengths and the retrieved
original hashes; disabling matching replayed the original hashes. An
injected matcher failure actually played the original Alba hash, labelled
the fallback, and blocked preference reporting until a comparable replay.
Switching mode invalidated the previous pair; unaltered ordinary Marius
balance still ran once while A/B ran zero normal-balance calls. Stop,
late callbacks, hidden-page recovery, private and crew exclusions, and
independent explicit voice Apply passed. Desktop/mobile screenshots
inspected, all comparison buttons at least 44 px and no horizontal
overflow at 320 px. The 21 exact fixed preview requests used pinned
public-reference fixture WAVs; no new synthesis, physical hearing, model
call, provider call or spend. Browser closed normally with all owned job
processes gone and no forced termination.

Evidence `.vance/evidence/stock-level-match-20261130-a/report.json`,
screenshots and adjacent browser ownership/source records. Reproduce with
the preceding Chromium command using a fresh output directory and with
`node ops/test_stock_voice_comparison.mjs` and
`node ops/test_comparison_level.mjs` (exact-source guards were executed in
V8 on this host). Ruff and diff whitespace checks passed.
