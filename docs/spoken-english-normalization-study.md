# Exact spoken time, initialism and decimal normalization — research

**Rejected as a combined runtime candidate.** Audio remains literal by
default; existing user-correctable pronunciation guides are unchanged.

The isolated prototype generates only presentation aliases at the original
Unicode codepoint spans already supported by the server-owned pronunciation
contract. It never changes displayed text, saved response, action payload,
or the original-range playback acknowledgment. The contemplated scope was
ordinary normal owner English reply only (not reviews, receipts, private/
crew/Company, unsupported locale, or carrier). No production integration
or model call was added.

The candidate is deliberately conservative:

- Exact valid 12-hour time with separated uppercase AM or PM, natural
  hour/minute words and unambiguous meridiem. No interpretation of
  ambiguous times, dates, zones, or scheduling authority.
- Closed unequivocal letter-initialism allowlist: CPU, GPU, USB, GPS,
  PDF, SMS, API, HTML. No ambiguous familiar acronyms such as RAM,
  spoken proper names, identifiers or glued tokens.
- Small positive decimal explicitly introduced as a mathematical
  “decimal” or “decimal value”, with each fractional digit preserved,
  including zero and trailing zero. No arbitrary numbers, amounts,
  unit-bearing quantities, currency, versions or identifiers.

Whole-token/glued Unicode and protected-text checks conservatively
abstain for addresses, phone/contact, money, code/quotes, identifiers,
URLs and date/version patterns. Saved user-provided guides win all
overlaps, and the existing alias count/expansion/range limits apply.
A future integrated path would bind the final tuple once with its
existing exact original response, use the same span boundaries in browser
chunking and host media, and keep echo reference/ack proof in original
coordinates. This remains a research proposal, not shipped behavior.

Five source tests passed, covering all 1,440 valid hour/minute/meridiem
combinations, selected exact clocks and decimals, allowlisted and
excluded initialisms, protected/ambiguous examples, saved-guide
precedence, partial-span refusal and expansion limits.

## Actual pinned Pocket comparison (one take per arm)

Ten held-out pairs used the same installed pinned Pocket float32 renderer
and selected Alba, with counterbalanced AB/BA order, same original text
and candidate alias transform. There were no user, model, provider,
action or browser effects. The owned native child and loopback stock
asset-bank both closed before local unconstrained Vosk recognition.
The audio was never written to disk; the private report retains synthetic
transcripts, PCM/WAV hashes, sample/transport parity and timing.

| Critical unit(s) | Literal | Candidate |
| --- | ---: | ---: |
| 12:05 AM | 1/1 | 1/1 |
| 12:05 PM | 1/1 | 1/1 |
| 08:30 PM + 01:01 AM | 2/2 | 1/2 |
| 5:00 PM + 11:45 AM | 1/2 | 2/2 |
| CPU + GPU | 0/2 | 0/2 |
| USB + GPS | 1/2 | 1/2 |
| PDF + HTML + API | 3/3 | 3/3 |
| SMS | 1/1 | 1/1 |
| Decimal 3.07 | 1/1 | 1/1 |
| Decimal 0.105 | 0/1 | 1/1 |
| **Total** | **11/16** | **12/16** |

The strict predeclared screen required all candidate critical units in
the correct order, exact AM/PM and digit semantics, zero new critical
failures, at least one real gain and no aggregate surrounding-word
regression. Surrounding-word errors decreased 19 to 13, but the critical
requirements failed. The literal leading-hour case was decoded “one
zero one am”; the normalized “one oh one A M” was decoded “one or one
am”. That ambiguity is a material negative. The candidate improved the
round hour (literal “five our pm”, candidate “five pm”) and mathematical
0.105 (literal “zero point one or five”, candidate “zero point one zero
five”). Both CPU/GPU arms were identically decoded “cp you and gp you”;
both USB arms identically “us be”. Those shared misses may reflect Vosk
tokenization rather than listener intelligibility, but establish no
incremental benefit. The unchanged predeclared grader and original
report preserve these failures without reinterpretation.

Median first-PCM timing was 140.0 vs 135.1 ms, full WAV 970.2 vs
1,039.8 ms. One take per arm is not repeatability or acoustic quality
proof. The candidate is **not promoted**. Explicit decimal-only
readback appears worth distinguishing in a future independent held-out
study; this combined negative is not permission to change the runtime.
Human hearing and pronunciation preference remain unmeasured.

## Reproduce

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_spoken_english_normalization
.venv/Scripts/python.exe -u ops/probe_spoken_english_normalization.py --out .vance/spoken-english-normalization-new-run
```

Actual report:
`.vance/spoken-english-normalization-20261128/report.json`, SHA-256
`9e2e377db4027dec382753657f26368a6f1232c9cccd93a7f98e53bc6bf5ac1e`.
All 20 native clips completed, format and sample parity passed; exact
source hashes stayed unchanged; owned renderer and stock-bank loops
verified closed. Exit 1 is the recorded strict quality rejection, not a
lifecycle failure. No spending, new asset downloads, or runtime edits.
