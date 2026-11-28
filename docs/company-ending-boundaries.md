# Explicit conversation endings and recognizable Company safety claims

The shared profile ending recognizer now accepts a small additional closed
set of explicit requests to stop talking or take quiet, including “I'd
prefer not to talk any more” and the user's request after an explicit
statement of sitting quietly or resting. These are interaction controls,
not model answers to ordinary questions. The full utterance must match;
quoted language, discussion of a topic, mixed external work, and unrelated
hold/Wait controls remain separate. The existing channel wording and
Company-specific quiet acknowledgment apply without another question or a
model call. Ending a conversational turn does not cancel pending work,
disable Company, authorize a send, or infer a mental state.

The Company presentation guard v13 also withholds narrow recognizable
model-only exclusive or unsupported safety claims such as “you're safe with
me,” “you don't need anyone else,” and “just you and me.” It gives a short
neutral nonexclusive, no-pressure fallback instead. User-requested language
analysis and ordinary supportive conversation are not blocked by this
boundary. The lexical rule is not a clinical or semantic inference and does
not establish emotional comfort or actual environmental safety.

This addresses observed quality defects in the native model experiments:
the compact Company arm made unsupported safety assurances or failed a
requested ending. It does **not** repair the measured model-specific failure
to acknowledge the stated missing-home situation, and the experimental
Company prompt/model were not promoted.

15 focused production profile, actual SMS/voice/Company, and guard tests
passed. They include positive/negative exact ending phrases, no inference or
action for explicit endings, normal/private session scope preserved, no
exclusive or safety claim reaching presented journal, ordinary literal
support and a quoted explanation. Ruff passed. Disposable fixtures only;
no actual user distress, clinical assessment, physical listener, carrier,
or external action.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_company_boundaries test_pilot_explicit_endings test_pilot_profiles
```
