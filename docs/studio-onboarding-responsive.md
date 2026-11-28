# Responsive onboarding with original approved artwork

The original three editorial concept images and established typography,
paper/ink/orange identity, transitions, and desktop composition remain intact.
The welcome image depicts the transparent CAD display and hand module; Audio
shows the speaker/microphone; Rhythm uses the metronome image. The change is
about usable mobile interaction rather than replacing approved artwork.

The prior setup could hide Continue below the first viewport, and focusing a
new stage scrolled from the previous page instead of displaying the new art.
The mobile setup footer is now sticky within the scrolling page with safe-area
padding, keyboard scroll margins and normal-sized targets. New stages explicitly
reset scroll before non-scrolling heading focus. Short phones use compact
spacing while keeping the illustration, readable type and actual Test
microphone / Rhythm option accessible. Desktop layout is not changed.

## Direct browser evidence

Actual Chromium at 1440×900, 1240×760, 430×932, 390×844, 360×640 and
320×568 using the fixture controller and the real project HTML/CSS/JS:

| Mobile first-arrival gate (12 stages) | Before | After |
| --- | ---: | ---: |
| Continue visible | 5/12 | 12/12 |
| Entire active art visible | 8/12 | 12/12 |
| Test microphone initially visible at shortest size | No | Yes |

26 actual stage views (including Back and reduced motion). At 320×568,
microphone control bottom 491.8px and footer top 500px; six keyboard targets
were visible including Exit, and space activates the focused control.
Simulated 24px bottom safe inset yielded 33px footer padding. Stage arrivals
reset to scrollY=0; workspace entry retains focus and top. First rhythm
choice visible; no horizontal overflow. Desktop and mobile screenshots visually
inspected by both worker and coordinator. All three approved JPEG SHA-256s
were unchanged. The first compact iteration clipped the mic button by 2.8px;
the final refinement was accepted only after actual responsive rerun.

Reports: `.vance/studio-onboarding-responsive-baseline-20261127-2/report.json`,
`.vance/studio-onboarding-responsive-candidate-20261127-3/report.json`.
Existing full static Studio UI fixture regression additionally passed
(`.vance/studio-ui-onboarding-regression-20261127`), including device cleanup,
preference commands, exact review/context retirement and revisiting setup.
Fixture Chrome controller, not physical microphone/keyboard/human UX study;
no native model, provider traffic, actual listening or spend.

November 28 current recheck after the optional waiting audio, Company game
and local lead follow-up UI: the fixture static file map now serves both new
production companion/draft panel scripts; the browser requires their exports
loaded on all navigations. No production HTML, imagery, typography or layout
change in this recheck. Actual strict owned Chromium passed all 26 stage views
again, all 12 mobile initial arrivals with Continue and entire active artwork
visible, scrollY=0 at each. Desktop 1440×900 welcome CAD/hand and rhythm
metronome, and 320×568 Audio speaker/mic visually inspected. Six keyboard
targets remained visible at the smallest size (44px device controls); safe
inset/reduced motion/Back/entry/revisit passed. Exact owned browser job total20
active11→0, acknowledged close, root0. Private report
`.vance/studio-onboarding-current-20261128/report.json`; no physical device,
native model, live provider or spend.

```powershell
& .vance/activity-env/Scripts/python.exe ops/test_studio_onboarding_flow.py --output .vance/NEW-onboarding-check --expect-improved
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_ui.py --out .vance/NEW-studio-ui
```
