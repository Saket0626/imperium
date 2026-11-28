# Natural clause splitting as a local speech timing experiment

The current fixed Pocket renderer can produce valid ordered audio and an
exact completion receipt while still starving the worklet for seconds.
Both the default and optional int8 modes did this in the
[matched smoothness study](pocket-speech-smoothness-study.md). A larger
adaptive jitter buffer was rejected. The separate
[Kokoro comparison](kokoro-speech-smoothness-study.md) also failed
latency and native cancellation; no new backend is selected.

This experiment tests a narrower hypothesis: a long sentence with a
genuine clause boundary might be cheaper to synthesize as two exact
smaller text ranges. It does not ask a model to rewrite a reply or
change facts. It cannot, by itself, fix a persistently slow producer.

## Exact conservative candidate

The production planner already segments by sentence, keeps the hard
180-point renderer and original range cap, uses ordinary word
boundaries for long sentences, and maps spoken UTF-16 indices to
original Unicode character offsets. Saved pronunciation aliases are
atomic, so an acknowledgement cannot stop inside a substituted name.
The candidate is an isolated post-plan transform, not a rewrite or
production setting.

`ops/phrase_clause_candidate.js` examines only an existing chunk
longer than 100 spoken Unicode points. It seeks a boundary no later
than 100 points, with at least 32 trimmed points before it and 24
trimmed points remaining. Candidate punctuation is semicolon, colon or
em dash followed by whitespace, or comma followed by a short list of
likely conjunction/subordinate-clause words. Numbers and URL/time
punctuation without whitespace are not split. This is a conservative
syntactic heuristic, not a guarantee of natural prosody. There is no
forced cut if the soft limit cannot be met. In particular it does
not add midword cuts, alter punctuation/capitalization, strip spaces,
expand existing aliases, or normalize Unicode. The entire original
boundary array is sliced losslessly; a point inside an atomic alias
cannot become a new completion boundary.

The actual 140-character previous synthetic reply becomes the exact
ranges [0,38) and [38,140); the first includes the comma and following
space. The second remains 102 points because it has no suitable
further natural cut. This is a soft preference, not a new hard cap.

Nine deterministic fixtures execute the **actual production**
`speechChunks` function followed by the candidate. They confirm
exactly identical concatenated spoken text and every original offset
mapping, no alias splits, existing hard-cap behavior, short and
boundary-free controls unchanged, decimal/time/list cases unchanged,
short-tail rejection, astral and combining Unicode plus an aliased
name, and multiple clause boundaries. All nine passed in the available
V8 environment. Private source-test evidence:
`.vance/pocket-clause-planner-20261128.json`. The Node reproduction
uses the same source; Node was not on this host's PATH.

```powershell
node ops/test_phrase_clause_candidate.mjs
```

## Native and browser comparison

The exact prior long telescope literal is the same in both arms.
One pinned Pocket sidecar at a time, same Alba stock voice, unchanged
local binary/model/config. Each mode gets an excluded warmup, then
paired baseline sentence and candidate clause ranges. Reverse arm
order for a second round if required. The optional word-error screen
uses the same synthetic words with bounded, memory-only PCM after
all native sidecars close.

```powershell
.\.venv\Scripts\python.exe ops/probe_pocket_clause_split.py --out .vance/pocket-clause-direct-NEW --rounds 1 --mode both
```

Direct fast consumption measures first PCM, serial producer wall
time, individual request frame timing and maximum gap, duration and
subsequent request startup. It is a screen, not the listening outcome.
The direct fixture uses the exact fixed ASCII offsets already verified
by the JS planner test rather than reimplementing the Unicode/alias
planner in Python. A native timing win does not establish a natural
spoken phrase boundary.

The current browser starts the next exact media request **only after
the preceding chunk drains**. Therefore extra requests can create new
silence even if each chunk has fewer underruns. The optional muted
browser pair injects the isolated candidate only in the disposable
fixture page, never in production `voice.js`. It records first signal,
underrun, end-to-end drain, separate interphrase gap (previous worklet
finished event to next worklet signal event), and their combined gap.
Worklet callback timing is not acoustic proof. Each exact authenticated
range must produce ordered 24 kHz PCM and full wire/worklet/drain
sample parity. Candidate completion must acknowledge exact prefixes
38 and 140, then complete 140, preserving the same durable reply.
In the repeated candidate, Stop during the second range must leave
only the first complete prefix and no complete acknowledgement or
new durable turn. No work or action is authorized by playback.

```powershell
.\.venv\Scripts\python.exe ops/probe_pocket_clause_split.py --out .vance/pocket-clause-browser-NEW --rounds 1 --mode both --browser
```

## Decision gate

Do not enable the candidate on timing of a first fragment alone.
Meaningful first-signal improvement must not be offset by added
interphrase gaps, materially longer total drain, divergent
intelligibility, changed text/alias coverage, false completion,
or stale playback. If the direct screen indicates additional
serial request cost outweighs any benefit, an actual browser
trial is unnecessary. Only a material actual combined-gap benefit
with exact receipts and Stop, followed by paired listening, could
justify a carefully bounded trial. The existing default and explicit
quantized voice choice stay unchanged.

## Actual direct result: rejected (2026-11-28)

The one coordinated matched direct round completed successfully.
Private metadata:
`.vance/pocket-clause-direct-20261128/report.json`. The pinned Pocket
sidecars were owned sequentially; both exact child handles exited and
both ports closed. All six native requests completed valid non-silent
PCM and exact requested text, with no outbound HTTP, provider work,
microphone, stored raw audio or spending. The reported source digests
identify the candidate, frozen production voice planner and unchanged
worklet:

- Candidate SHA-256: `078c816a5aebd441197b0f9be903eddac565a690c7565fa85491b123bd1af2c6`
- Production voice.js SHA-256: `580cd68518b07456cb0e07b9f7ed3197ba654482b53ccb1e6f82bb956d93bfeb`
- Worklet SHA-256: `0c8eea3f3672aed33d10e7cdf7534bd0712e8c31954afcd079dc88c80febcff4`

The nine exact planner fixtures were also repeated against that frozen
production planner; all passed
(`.vance/pocket-clause-planner-20261128-frozen.json`).

| Mode / arm | First PCM ms | Serial producer wall ms | Synthesized audio ms | Max interframe gap ms | Second request first PCM ms |
|---|---:|---:|---:|---:|---:|
| Default sentence | 214 | 3386 | 7240 | 1099 | — |
| Default clauses | 296 | 7919 | 8080 | 1183 | 438 |
| Int8 sentence | 84 | 1165 | 7240 | 385 | — |
| Int8 clauses | 83 | 3492 | 8080 | 1752 | 58 |

The clause arm did not deliver a useful onset improvement. Its serial
producer wall time increased 2.34× in default and 3.00× in int8, and
its generated audio duration increased by 840 ms in both modes. In
int8, the maximum native interframe gap became substantially worse.
The extra request would also be initiated only after the first phrase
had drained in the current browser implementation, so its startup
would add a new interphrase pause. Those startup estimates are direct
first-PCM observations, not measured browser gaps.

This was n=1 matched pair per mode with baseline first, not a
counterbalanced population result; native host variability and arm
order remain limitations. It is sufficient to **reject promotion of
this current sequential strategy**, not to prove that all possible
phrase-streaming architectures are slower. Neither meaningful direct
first-PCM nor total-production improvement justified a browser
follow-up. The optional Vosk check, actual browser combined-gap and
Stop acceptance, and human listening were not run and are not
claimed. No production code or voice setting changed.
