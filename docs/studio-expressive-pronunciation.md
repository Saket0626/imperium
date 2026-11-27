# Correct a name without changing VANCE's expressive voice

Previously, any saved pronunciation guide sent an otherwise compatible English
reply to the installed system voice, even if the guide's name did not appear.
Studio can now keep its selected local expressive stock voice when reading an
eligible conversation or explicit pronunciation preview. Existing language,
accent, speed and voice choices are unchanged. An unsupported language or
accent still uses the established system-voice path; before-audio renderer
failure may use that path with the same bound guide.

Use **Voice → Pronunciation** or `voice pronunciation set Zoë as ZOH ee`,
`voice pronunciation preview Zoë`, and `voice pronunciation reset Zoë`.
The original text in the conversation, exact tool/review/result payloads and
stored receipt are never changed. This is a plain alphabetic spoken guide, not
a phoneme-level control or a guarantee of pronunciation in every language.

## Exact presentation contract

The negotiated `vance-local-pronunciations-v1` presentation capability binds
the exact current reply, original Unicode-codepoint spans and literal guides
once, using saved preferences. A later preference edit takes effect on the
next reply, not in-flight audio. Canonical spellings (including decomposed
accents), casefold expansions and multiword names retain original offsets.
Matching avoids glued identifiers, addresses, URLs, compound suffixes and
possessives. A longer contained literal match wins; conflicting same-span or
crossing names use the original text rather than guess and show a correction
notice in the pronunciation settings. Unmatched preferences do not select
another voice. Legacy clients retain their existing literal-media behavior.

Both buffered WAV and incremental PCM receive only a generation and original
range from the browser. The host transforms that range itself, rejects
partially included active names or a rendered range longer than 180 Unicode
characters, and admits at most 24 matches and 800 expansion characters per
reply. Browser chunks are bounded in both rendered and original coordinates.
No arbitrary text, phonetic markup or external synthesis address is accepted.
The echo comparison uses the bound spoken reference. Only completed
expressive ranges are acknowledged; installed word boundaries inside a guide
cannot acknowledge part of the original name. The journal refuses acknowledgments
that split an active alias. Interruptions, stale context and late media retain
the existing fences. The original receipt text and separate action authority are
unchanged; critical review/status text with pronunciation disabled is literal.

## Actual local evidence (synthetic names only)

Actual pinned Pocket TTS and muted Chromium, disposable owner SQLite and fixture
reasoner. The same George stock voice generated these five complete turns:

| Path | Exact renderer text | First PCM | 24 kHz audio samples |
|---|---|---:|---:|
| Baseline stream | Zoë met José Luis near the observatory. | 111.5 ms | 77,760 |
| Corrected stream | ZOH ee met ho ZAY loo EES near the observatory. | 135.3 ms | 95,040 |
| Preview stream | Pronunciation preview: ZOH ee. | 151.5 ms | 81,600 |
| Unmatched stream | The observatory has a blue telescope. | 115.2 ms | 64,320 |
| Corrected 0.9× buffered | ZOH ee met ho ZAY loo EES near the observatory. | 105.1 ms | 106,560 |

The matched turns retained the same original 39-character written and saved
reply even though the guides lengthened spoken text. The actual browser
acknowledged full original ranges only. A mid-range Stop saved zero unheard
reply characters. All five clips contain nonzero PCM signal; the matched
synthetic originals and guided clips are preserved for later listening in
`.vance/studio-pronun-pocket-20261127-1/` with `report.json`. First PCM is not
first intelligible audio. No human pronunciation rating, mixed-language
synthesis capability, handset conversation or Hume benefit is established.
No provider calls, real speaker audio, external action or spending.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_pronunciation_aliases test_pilot_pronunciation_media test_pilot_local_speech test_pilot_local_speech_stream test_pilot_text_display test_pilot_pocket_stock_voices
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_pronunciations.py --output .vance/NEW-pronunciation-native
node ops/test_voice_lab.mjs
```
