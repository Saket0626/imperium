# Actual shared Studio spoken correction: negative model gate

Earlier actual shared native evidence used spoken deterministic arithmetic,
then typed model questions/corrections; another actual Vosk/Whisper review
used a manually chosen alternate France transcript. This experiment targets
the distinct unverified chain: two consecutive spoken model turns, a
self-repair within one capture, and a correction during actual expressive
output, without substituting a fixture model or granting external authority.

## Disposable actual path

One current pinned Qwen3-4B default CPU six-thread/8,192-context supervised
local runtime with actual startup canary, actual installed Vosk and actual
default Pocket expressive sidecar. The authenticated normal local-only
Studio used a disposable synthetic enabled owner and SQLite journal, no
connected provider, carrier, real owner account or physical microphone.
Production `ChatReasoner` and `BrowserVoiceLab`, normal profile and manual
transcript review; no prompt or answer substitution. Output was muted.

Predetermined local Microsoft Zira Desktop synthetic input:

1. “What is the capital of Italy,” followed by a 650 ms quiet interval,
   then “Actually, Spain? Tell me the capital and one thing about the city.”
2. Planned subsequent interruption: “Actually, Germany instead. Same
   question.”

The first clip is 6.810 s, the later 3.900 s. Both had **zero word errors**
in the independent direct Vosk preflight (18 and 5 tokens respectively).
The actual browser used a real synthetic `MediaStreamDestination`, capture
worklet and real Vosk worker (no substitute decoder). The initial recovered
transcript was reviewed and sent exactly as recognized, without punctuation
or factual correction by the fixture.

## Actual result: failed first model correctness gate

The actual browser Vosk final transcript was:

> what is the capital of italy actually spain tell me the capital and one thing about the city

Zero errors over all 18 expected words. The journal saved this exact owner
utterance. It clearly contains the self-repair “actually spain,” but the
actual Qwen output ignored it and answered the earlier country:

> The capital of Italy is Rome. One thing about Rome: it's home to the Colosseum, an ancient amphitheater built in 80 AD where Roman gladiator battles and public spectacles once took place.

This is a **genuine within-utterance correction failure of the reasoning
path, not an ASR or fixture fault**. The independent preflight and browser
recognized the relevant words. The fixture's acceptance condition for
the first answer required Madrid and predeclared failure stops dependent
work. It retired playback before any of that wrong reply's PCM was
received or rendered. The pre-End synthetic journal snapshot was `ready`,
heard 0, no assistant message and no action ID; the Pocket stream retired
as `stale-local-speech`, zero samples. The later actual spoken correction,
recognition-confirmed interruption, Berlin answer, and fully drained
reply remain **untested in this run**. Do not count those as successful.
There was one actual reasoner request and one completed reasoning-token
record, zero tasks or schedules and no provider calls.

| Actual stage | Timing |
|---|---:|
| Model transport ready | 7,468 ms |
| Startup canary | 63,375 ms |
| Canary prompt evaluation / generation | 61,452 / 1,872 ms |
| Pocket Ready warmup first PCM / total | 109 / 375 ms |
| Initial synthetic utterance end → mic-finish send | 6.3 ms |
| Actual mic-finish send → final ASR message | 57.3 ms |
| Vosk capture feed total over 70 calls / flush | 935.8 / 26.1 ms |
| Explicit unedited text-send → model reply | 17,490.2 ms |
| Actual model time | 17,391 ms |
| Correct speech, first intelligible audio or interruption | Not reached |

The canary is a fresh-process startup readiness sample, not an interactive
turn. The review step intentionally uses a text-send after real ASR; the
browser timing sample labels that submit as text, while the separate capture
events establish the actual spoken input. No physical/acoustic timing or
human assessment. These measurements are much slower than the conversational
lab target; they reinforce distinct correctness and latency gates.

## Cleanup and reproducibility

Both owned native wrapper/speech children reaped, model/speech and relay
ports each absent on two consecutive checks. Actual recognition worker
closed. Strict graceful Browser.close acknowledged, 43 total processes
to zero active, root wait/exit 0, no forced termination. No native retry
on a real model failure. Chrome speculative bare connection warnings had
no evidence of an admitted unauthenticated session; the authenticated
capture and model turn completed.

Private evidence: `.vance/shared-spoken-correction-20261128/report.json`,
synthetic WAVs, review screenshot, ownership marker. The fixture has two
focused pure acceptance-grader tests covering exact interrupted prefix,
corrected drain, ASR/actual-model parity and refusal of false ACK,
provider/task, fallback and wrong sample-count evidence. After seeing the
actual usage schema, the unexercised second-turn acceptance grader was
corrected to count `reasoning-tokens` with completed outcome, rather than
completed `reasoning` request records. This is a fixture-only correction;
it does not alter the observed negative model gate or imply a rerun.

```powershell
.\.venv\Scripts\python.exe ops/test_probe_shared_spoken_correction.py
# Only in an explicitly isolated native experimental slot:
.\.venv\Scripts\python.exe ops/probe_shared_spoken_correction.py --out .vance/NEW-shared-spoken-correction
```

The next correction quality work must preserve the original exact owner
utterance and history while clarifying only a high-confidence explicit
same-turn repair in the model's input. No answer table, silent transcript
rewrite or authority inference. Acceptance requires matched actual Qwen
tests on held-out repairs and ordinary/ambiguous/compound controls before
repeating the expensive shared native voice chain. No spend.
