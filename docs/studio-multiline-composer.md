# Multiline Studio conversation

The normal authenticated text composer supports paragraphs and editable drafts.
On desktop, Enter sends and Shift+Enter inserts a line break. On touch devices,
Return inserts a line break and Send submits. The field grows up to 144 CSS
pixels, then scrolls; conversation entries preserve line breaks. IME composition,
repeated Enter, and disabled or unavailable transport cannot silently send or
discard an unsent draft. Leaving the session still clears local presentation.

This changes presentation and explicit submission only: existing transcript review,
model and authorization boundaries remain intact. No externally sent work is
implied by entering or submitting text.

## Acceptance evidence

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
node ops/test_studio_multiline_composer.mjs
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_multiline_composer.py --output .vance/studio-multiline-composer-20261128
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_first_turn.py --output .vance/studio-first-turn-multiline-regression-20261128
```

Eight deterministic production JavaScript/HTML/CSS checks pass. Actual
authenticated Chromium verified native desktop Shift+Enter and Enter, blocked
submit draft preservation, IME fence, exact model history, displayed newlines,
mobile coarse-pointer Return with explicit Send, and session exit. A 12-line
draft on 390×844 grew to 144px; scroll height 274px versus client 142px, Send
remained within the viewport. Two scripted model calls, zero provider requests
or action tasks; four screenshots. The owned child job closed gracefully
11→0 with root exit 0. Separate actual first-turn regression passed its three
normal, Company/mute, and offline stages. No native model quality, microphone,
human listening, or carrier delivery is claimed.
