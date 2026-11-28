# Separate voice locale preferences

In Studio's Voice settings, expand **Language & regional voice**. Choose an
installed local language and optional exact region, preview, then explicitly
Apply locale. Reset restores automatic language and region without changing
wording, stock voice, speed, pronunciation or system voice preference. The
existing text preference pathway also accepts `voice locale en en-GB`,
`voice accent default` or `voice locale default default`.

The English system preview uses the owner's exact Butler SMS reference (not
actual calendar availability). For other languages, enter a short sample.
The preview neither persists the sample nor calls the model or a provider.
Stop, interruption, priority mute and session exit retire it. Only actual
local system descriptors can match an explicit region; if absent, the saved
preference remains intact and replies become text-only. English without a
region remains compatible with the English Pocket renderer. This is playback
selection, not model language translation, multilingual recognition or
accent simulation. Existing saved locale values are preserved; independent
expressiveness control is not claimed for engines without that capability.

## Reproduction and evidence

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_locale test_pilot_local_voice test_pilot_profiles -q
.\.venv\Scripts\python.exe ops/test_voice_studio_locale.py --output .vance/studio-voice-locale-20261128-visual
```

Actual authenticated Chromium exercised the real Studio and durable
preferences using controlled local speech system descriptors and callbacks.
The original and visual follow-up reports each passed: exact British
reference without saving; separate locale apply; system-picker change does
not override it; ordinary reply selects matching voice; conflict rejected;
loss of matching renderer becomes honest text-only; multilingual preview,
apply/reset; priority mute and session end. Exactly two scripted model turns,
zero provider requests. The `-visual` screenshots expose the actual expanded
panel and statuses. The original owned browser closed gracefully 11→0 with
exit 0. No physical microphone, native audible accent, user listening,
external credentials, or spend occurred. The model's reply language and
voice quality remain separate acceptance gates.

Sixty related Python tests passed in 23.137 seconds. Whole-source V8
verified 19 capture and 37 voice-lab checks using the existing test scripts
and platform shims (Node was unavailable); eight locale selector groups and
three Repeat UI checks passed. The whole-lab fixture now models DOM events,
AudioContext running/resume/state changes and track readiness without
weakening its assertions. An additional 14 Python locale/Repeat tests passed.
The 28 Copy and 15 microphone recovery V8 checks passed as well.
