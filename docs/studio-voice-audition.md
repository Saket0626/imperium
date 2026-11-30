# First-run expressive voice audition

The existing Audio setup's local test tone checks the browser's output path,
not whether VANCE's selected expressive voice can be heard clearly. In the
previous screen, an expressive sample ended with “sample finished,” but neither
asked for a listener report nor explained what to do if the tone was audible
and the speech was not. A renderer, fetch or media startup could also leave the
preview indefinitely pending. The existing microphone, speaker test,
voice selection and saved preferences remain independent.

On a current authenticated Studio Audio step with an admitted local expressive
voice, **Hear VANCE** uses the existing fixed, authorized stock preview. There
is no autoplay, new audio endpoint, model call, recording, transcript,
conversation or provider. The original welcome, sound and rhythm imagery and
navigation remain unchanged. Normal and offline owner sessions use the same
permission gate; the feature cannot add stock voices or override a mute,
priority contact, speech-review, current-turn or session restriction.

After actual browser playback completes, the new compact panel asks how the
speech sounded. **Clear enough**, **Too quiet** and **No voice** explicitly
record only the listener's self-report. The test tone report is separately
retained if already settled and is not treated as a speech report. Failed or
timed-out preview shows recovery, never a successful or audible result. The
recovery suggests the selected output/browser volume, comfortable replay,
alternative available voices in the existing Voice settings, or continuing
with text. No automatic gain, OS volume, voice/profile, speech selection,
recording or setting change occurs. Continue and Skip remain available.

The audition state is session RAM only; it is fenced by the active voice, exact
Company scope, current generation and existing media eligibility. A preview is
limited to 25 seconds from request through playback; cleanup cancels the fetch,
retires the media event handlers and revokes the object URL. A race after a
retired or replaced preview cannot restore its result. Replay clears the old
report, and stage navigation, hidden page, Stop, scope/voice change, mute or
session end retire the panel. Normal workspace speech-preview behavior is
unchanged. The new outcome UI does not establish human listening, hardware
output quality or intelligibility on its own.

## Evidence (2026-11-29)

The exact production controller passed 16 isolated V8 checks, including
explicit report, quiet/silent recovery, unavailable/timeout, replay, foreign or
stale callback, changed scope/generation/voice and retired state. The portable
runner is `node ops/test_setup_voice_audition.mjs`; tested here with the exact
source in V8. The source hashes and result are in
`.vance/evidence/studio-voice-audition-20261129-b/isolated-controller.json`.

The actual muted Chromium browser proof used the real authenticated local
BrowserVoiceLab stock preview endpoint, with the synthesis boundary replaced
by the original existing George public probe WAV (`pocket-george-0.wav`,
SHA-256 `1e9f5b05592bc918b26e0829ec4d6ed258e9abf2875171c607034ddd138e2d70`).
The fixture verified the exact fixed preview request, reused the original
24-kHz signed-16-bit PCM and reconstructed the matching WAV. This is not a
fresh render of the production preview phrase; it proves browser controls,
transport and selected speech playback, not rendering quality or hearing.

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe ops/test_studio_voice_audition.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/studio-voice-audition-20261129-b'
.\.venv\Scripts\ruff.exe check ops/test_studio_voice_audition.py
```

All six stages passed: real browser PCM playback-completion events with
separate explicit synthetic tone/voice reports, quiet/mobile recovery, real
local renderer HTTP 503, forced audio playback rejection, hung-play cleanup
(actual timer parameter 25,000 ms accelerated to 220 ms in that fixture),
stage navigation, explicit Stop, stale archived media callback, hidden page,
normal workspace preview, End and authenticated offline-owner audition.
No automatic playback, no changed saved preferences, no model or provider
calls; 12 exact local preview requests, spend $0, strict owned-browser closure
(17 active child-job processes to 0, acknowledged close, exit code 0).
`voice-browser-complete-awaiting-user.png`, `voice-feedback-mobile.png`, and
the recovery screenshots accompany the report. All three 320px mobile
buttons measured ~85.7×54.5 px and all text ranges remained within the button
rectangles; visual inspection confirmed no clipping. Attempt A passed its
behavioral and cleanup stages but visual inspection found the first button's
text slightly clipped on 320px; the wrapping/padding fix and explicit text
rectangle guard passed in B. Preserve A as pre-visual-correction evidence.

Existing regressions also passed:

- `ops/test_studio_sound_check.py`: all five stages, real muted WebAudio,
  unchanged independent test-tone semantics and optional Continue/Skip,
  strict verified browser closure. Evidence
  `.vance/evidence/studio-sound-check-audition-regression-20261129/report.json`.
- `ops/test_studio_onboarding_flow.py --expect-improved`: 26 presentation
  views, every one of 12 mobile stage arrivals at 430×932, 390×844, 360×640
  and 320×568 with original artwork and Continue visible; keyboard traversal,
  safe-area, navigation and strict verified owned-browser closure. Closure
  required the existing owned Windows job termination fallback, after which
  zero active processes and root signal/exit were verified. Evidence
  `.vance/evidence/studio-onboarding-audition-regression-20261129/report.json`.

No owner listening, physical output or live provider/carrier microphone
session occurred. The owner must still listen on their chosen device.
