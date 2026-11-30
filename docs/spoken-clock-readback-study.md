# Exact literal clock readback — actual local voice comparison (not promoted)

The assistant should pronounce supplied AM/PM clock values naturally without
changing their written value, date, timezone, receipt, action or identity. A
trial presents only bounded, syntactically explicit English 12-hour literals
as words: `12:00 PM` → “twelve P M”, `2:30 PM` → “two thirty P M”, and
`8:05 AM` → “eight oh five A M”. Ambiguous times, identifiers, invalid
minutes, lowercase or dotted formats outside this deliberately bounded test,
and overlapping explicit pronunciation guides remain unchanged. Existing
exact original offsets and the pronunciation expansion budget are retained.
The original text and no-send/action authority are never altered.

An actual pinned local Pocket stock comparison used **eight matched pairs**:
four short synthetic time utterances, George and Alba, counterbalanced
baseline/candidate. The unchanged local runtime and exact stock bank render
24 kHz PCM; an independent Vosk decode of all 16 clips checks exact hour,
minute, AM/PM and surrounding anchor words. This is machine readback, not
listener judgment or acoustic/physical playback. Each synthetic clip and
SHA-256 is recorded; all renderer processes closed before recognition.

| Machine evidence | Original literal | Clock-word candidate |
|---|---:|---:|
| Exact clock plus surrounding anchors | 4/8 | 4/8 |
| Exact clock sequence only | 5/8 | 5/8 |
| Median first PCM | 1,242.5 ms | 1,117.5 ms |

The candidate removed a recognized “zero” from noon in both offer clips,
but both voices' 2:30 value was recognized as “to thirty,” not a positive
exact readback. George's 8:05 candidate improved, Alba's regressed; the
surrounding “pickup” anchor was also recognized as two words. This small
machine test cannot decide whether a human listener would prefer either.
The preregistered quality gate required no jointly correct baseline cases
regressed, at least two improvements and all candidate cases exact. **It
failed. No production pronunciation change.** First PCM difference alone
does not establish a latency benefit.

Actual evidence: `.vance/spoken-clock-readback-20261202/report.json`, SHA-256
`71f1aee2e7e1bf650798285f9f3508383c475b421c62515e18d46cf94b26e1af`;
16 synthetic WAV files, exact source hashes stable, no external requests,
real owner audio, model reasoning, or spending. Exact pre-move trial sources
are preserved alongside that report. Candidate now lives in `ops/` only,
not the production runtime. Four focused tests cover original coordinates,
overlap and malformed boundaries, clock words and the readback grader.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_spoken_clock
.venv\Scripts\python.exe ops/probe_spoken_clock_readback.py --output .vance/NEW-spoken-clock
```

Next credible step is a blinded actual listener assessment of exact clock
pronunciation across the existing voices and a different voice renderer or
readback strategy, rather than relaxing the correctness gate or endlessly
repeating this unsuccessful transformation.
