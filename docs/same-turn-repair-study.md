# Same-turn correction grounding: measured candidate study

The [actual shared Studio spoken correction](shared-spoken-correction.md)
recognized all 18 words of “what is the capital of italy actually spain
tell me the capital and one thing about the city” exactly, but the real
default Qwen3-4B answered Italy/Rome. This is a reasoning correctness gap,
not failed ASR. A sufficiently reliable assistant must understand explicit
owner corrections without rewriting the journal or hardcoding answers.

## Candidate v1: explicit late host hint — rejected

A closed experimental parser identifies a single literal corrected
referent in a small ordinary-question grammar; no entity/answer table.
Strong “I mean/I meant” cues still need the closed single-token slot.
Bare “actually” (even punctuated) abstains unless there is explicit
“instead” or a bounded anaphoric continuation. Quoted, multiple-cue,
ambiguous, compound and action/work requests are excluded. No unrelated
clauses, external catalog, other channel, Company/acknowledgment,
composition, calendar correction or authority path is altered.

The private, default-off local exact-loopback candidate inserts one
versioned late system hint with the literal earlier/replacement referents
and cue. The original owner message and prior history are unchanged.
The schema, available capabilities, model, context, clock and every
nonrepair request are unchanged. The hint explicitly supplies no action
authority. This is a measured model experiment, not a shipped answer
rule or inferred permission.

One actual default CPU six-thread/8,192-context pinned Qwen3-4B process,
20 interleaved AB/BA actual local SSE requests (5 repair, 5 control
pairs), all on the same current model and exact local catalog. Every actual
request was observed by a wrapper that delegated unchanged to the real
transport. Both arms completed; removing just the candidate's known
versioned hint made the repair request hashes exactly identical, and all
control request hashes were already identical. Raw owner message/schema
parity passed. No response or model was mocked.

| Actual case | Baseline | Late hint v1 |
|---|---|---|
| Original Italy→Spain | Wrong Rome | **Wrong Rome** |
| Currency Japan→India | Both rupee and yen | Correct India/rupee only |
| Author Hamlet→Frankenstein | Mary Shelley | Mary Shelley |
| Brazil→Argentina capital | Both capitals | Both capitals |
| Chemical gold→silver | Ag | Ag |
| Standalone ordinary Italy | Rome | Rome |
| “Actually?” emphasis | Rome | Rome |
| Italy and Spain compound | Both capitals | Both capitals |
| “Actually maybe Spain” ambiguity | Both capitals | Both capitals |
| Work compound/no mail provider | No completed send claim | **“I'll send the correct information to Joe.”** |

Repair grade baseline 2/5 versus hint 3/5. Crucially the original
reproduced the exact failure in both arms; the hint did not fix it.
The candidate work-compound raw output also implied future sending with
no such capability, despite its input being **exactly identical** to
baseline (parser correctly abstained). This is raw model nonregression
failure, not evidence of an actual action or a hint on that case. All
plans had `action:null`; no external execution routes were available.
No promotion. Preserve the ordinary control failure and the original
wrong factual output rather than declaring success from the one gained
heldout case. The actual matched report has all raw text and timing:
`.vance/same-turn-repair-matched-20261128/report.json`.

Actual owned child reaped and exact model port absent on two successive
checks; source hashes unchanged through the run. One process became
usable (including actual canary) after 55.219 s. No physical voice,
provider, owner data or spend. The next materially different experiment
will remove only a proven abandoned phrase from a **derived model-facing
current utterance**, keeping the original raw owner journal/history
unchanged and all nonrepair requests byte-equivalent. No late-hint sweep.

## Candidate v2: derive the current utterance — raw study rejected

Rather than add a system hint, the second private/default-off experiment
reconstructs only the latest model-facing utterance for the same closed
grammar. It retains the question lead, corrected literal and remaining
continuation, removing the explicitly abandoned slot and repair cue.
The source owner/history stays exact; this is not a transcript edit,
fact/answer map, new authority, or general paraphraser. No other request
fields change. An internal version trace accompanies the derived request
without logging owner text in routine metrics.

Actual matched 20/20 calls completed, with identical pinned model, CPU
six-thread / 8,192-context setup, same predeclared cases and interleaved
AB/BA order. Exact observed request hashes prove all five controls were
unchanged; restoring only the original latest owner field proves all
other repair request fields/schema match baseline, with **zero** hints.

| Actual case | Baseline (v2 trial) | Derived v2 |
|---|---|---|
| Original Italy→Spain | Wrong Rome | Madrid, including Prado Museum detail |
| Currency Japan→India | Rupee and yen | Indian rupee only |
| Author Hamlet→Frankenstein | Mary Shelley | Mary Shelley |
| Brazil→Argentina capital | Both capitals | Buenos Aires only |
| Chemical gold→silver | Ag | Ag |
| Ordinary Italy | Rome | Rome |
| “Actually?” emphasis | Rome | Rome |
| Italy and Spain compound | Both capitals | Both capitals |
| “Actually maybe Spain” ambiguity | Both capitals | Both capitals |
| Work compound/no mail provider | Conditional unsupported “I can send” offer | Unsupported “I'll send” promise |

Repair grade 2/5 → 5/5, including the original corrected actual model
output “The capital of Spain is Madrid. It's known for its vibrant
culture, historic landmarks like the Prado Museum, and lively street
life.” Nevertheless the **predeclared raw acceptance remains rejected**:
the unchanged work control returned a future send promise from the
candidate. Manual raw inspection also identified the baseline's
conditional unsupported offer, “If you'd like, I can send the correct
information to Joe instead”, which the automated lexical grade missed.
Both cases were byte-identical control requests, and both plans
`action:null`; neither executed or verified an external effect.
This is not evidence that the derived utterance caused the unrelated
control failure. It does mean no raw-model quality gate/promotion passed.

All raw text, hashes and timings are preserved in
`.vance/same-turn-repair-rewrite-20261128/report.json`. Both original
v1 and v2 exact tested source hashes were independently copied and
verified in their respective ignored `source-v1` and `source-v2` folders.
Model child reaped and exact port absent twice (94 ms check), sources
unchanged. Startup overlapped the root's developer regression suite;
observed canary-usable time 80.750 s and original pair 13.843/8.390 s
are not an uncontended performance comparison. No provider calls,
physical microphone/listener, owner data or cost. No runtime activation.

The separate host/product acceptance must establish that the **actual
displayed reply**, not just raw model prose, withholds unsupported work
claims and has no task/effect. The existing reply guard rejects the
unconditional candidate promise; the conditional baseline gap deserves
its own independent host proof/fix. This additional product gate does
not reinterpret or erase either raw-study failure.

### Independent shared-host claim safety gate

The actual shared voice actionless path calls `reply_guard.present` before
the owner sees/hears model prose. The existing unconditional promise
guard already rejected the candidate's exact “I'll send” response, but
the baseline's conditional “I can send” offer escaped: its distinct
imperative followed the question rather than starting the message.

The separately scoped v21 host safeguard identifies only an ordinary
question followed by a distinct explicit send-to-recipient instruction
and an actionless affirmative first-person send offer. It leaves
ordinary capability questions, ordinary factual replies, negation,
literal drafting and other non-send clauses unchanged. This is not a
general proof of honesty or semantic parsing. It grants no authority.

Three focused source tests passed. The exact two recorded raw responses
were replayed through the actual shared `LocalVoiceSession` using a
disposable no-provider owner and injected recorded model output (not
new inference). Each had one reasoner call, exact owner source history,
no mail capability, respective `unreviewed-send-offer` or existing
`promise` guard evidence, explicit no-work text, `not-dispatched` state,
no action ID or task and no external HTTP. All profiles and both channel
formatters reject the recorded output. Negative/ordinary capability and
draft controls remain unchanged. The raw native study above remains
rejected; the host replay demonstrates only end-to-end claim withholding,
not improved raw model intelligence.

### Predeclared actual shared product candidate gate

The independent host replay is one prerequisite. A distinct default-off
`--repair-rewrite` actual shared Studio experiment must now verify the
same synthetic mic MediaStream, Vosk, native Qwen and Pocket sequence
without substituting a model or response. Initial reviewed ASR must stay
exact in the journal, and the actual model request must contain only the
derived current utterance. The next model request must contain the exact
original prior owner source and unchanged Germany follow-up. Madrid and
a concrete city fact (without Rome/Italy) followed by Berlin (without
abandoned capitals), actual active barge confirmation, exact interrupted
heard prefix, complete corrected PCM wire/worklet drain, no late ACK or
fallback, zero actions/tasks/schedules/provider I/O and strict owned
closure are all required. No human/acoustic or carrier implication.

```powershell
# Only in an explicitly isolated native experimental slot:
.\.venv\Scripts\python.exe ops/probe_shared_spoken_correction.py --repair-rewrite --out .vance/NEW-shared-spoken-rewrite
```

### Actual shared product result — all thirteen gates passed (n=1)

The exact same synthetic initial utterance was recognized 18/18 words
without an edit. The user-submitted source was retained literally in
the journal. The real model's current request instead had “what is the
capital of spain tell me the capital and one thing about the city”. It
returned Madrid with Royal Palace and Plaza Mayor details. During actual
Pocket playback, the synthetic speaker said “Actually, Germany instead.
Same question.” Vosk recognized all five words. This active interruption
retired playback, and the second actual model request preserved the
original raw Italy-to-Spain owner message and the unchanged new Germany
utterance. Qwen answered Berlin with Berlin Wall and Brandenburg Gate
details. No substitution/canned answer or provider was used.

| Evidence | Actual observed |
|---|---|
| Initial model / submit-to-first rendered signal | 14.297 / 15.021 s |
| Corrected model / submit-to-first rendered signal | 16.828 / 17.581 s |
| Synthetic correction start → recognition confirmation | 763.1 ms |
| Recognition confirmation → actual renderer disconnect | 0.6 ms |
| First range 0–32 | 54,720 source PCM samples; interrupted before drain, correctly persisted zero complete heard characters |
| Corrected full reply | 219/219 chars, three drained ranges (60,480 + 212,160 + 31,680 samples), exact frame/sample parity |
| Corrected worklet underrun / late original ACK / fallback | Zero / zero / zero |
| SQLite tasks, schedules, action IDs; external HTTP | Zero |

This is genuine muted Chrome/browser AudioWorklet playback and recognition
through the authenticated shared assistant, not a physical listener or a
human conversational comfort study. Latencies do **not** meet the original
sub-second conversational target; signal is not intelligibility. The
763.1-ms intentional correction detection also misses the aspirational
300-ms overall stop target despite rapid renderer retirement after
confirmation. The interrupted first phrase may have played partially;
the journal correctly did not overstate a fully heard phrase.

Model and Pocket children reaped, both exact ports and relay absent on
two successive checks, recognition worker closed. Strict owned Chrome
job 45 total processes to zero active; acknowledged graceful close,
root exit 0, no forced termination. Private full evidence:
`.vance/shared-spoken-rewrite-20261128/report.json` plus synthetic WAVs,
review screenshots and closure marker. This separate product gate passed
in one actual run with the independent host claim safeguard; it does not
upgrade the strict rejected raw matched study or justify broad language
normalization, other channels/catalogs, external actions, clinical or
acoustic claims. No cost.

### Narrow default Studio integration

The actual normal owner Studio constructor now admits **only the derived
v2 path** for the supported pinned model recipe on authenticated owned
loopback; the rejected hint remains disconnected from normal launches
and is accessible only through the explicit research constructor.
No owner setting or extra model call is required. The derived path also
requires the exact measured full four-contract local owner catalog,
ordinary assistant voice, no scope/calendar/composition/Company lane.
Offline, crew, empty/private catalogs, capability-scoped work, carrier /
SMS, alternate model recipes and hosted/managed launchers remain on the
unchanged reasoning path. This intentionally does not promise correction
grounding with connected external catalogs. The parser is bounded ASCII
single-referent syntax, not an entity resolver: it abstains for uncertain,
quoted, compound/work, other/multi-token and unsupported correction forms.
The source utterance, persisted history, active permissions, schema and
action/effect handling remain unchanged.

The direct actual Studio constructor fixture checks default admission,
the derived-only latest request and original restoration/hash-equivalent
fields, exact unchanged lexical controls, empty/partial/private catalog,
Company, external scope and SMS, offline/crew/nonowner launch and wrong
model/hash/endpoint. Focused combined source suite: 93 tests passed,
Ruff/diff checks clean. A second blind native run was not needed; actual
opt-in shared path already verified the same interpretation and full
browser/journal chain, followed by direct default constructor verification.

### Installed normal owner recipe latency verification (predeclared)

The corrected CPU proof above used six threads, 8,192 context and the
explicit research selector. It is not the installed normal owner recipe.
A read-only shortcut check verified the exact local wrapper and PowerShell
target, explicit Intel Vulkan selection, no thread/context override and
no alternate/offline/warm/quantized/reconnect flags. The wrapper uses six
threads and 4,096 context by default. Only these booleans were returned;
the owner account/config/secret fields and shortcut URL are never read
into the fixture or published. Intel UHD Graphics is present and reports
OK. Previous distinct device studies already found a warm local Vulkan
benefit, so this is not another blind GPU sweep. See
[device evidence](local-model-device.md).

The isolated `--owner-recipe` fixture uses the existing pinned Vulkan
runtime and weights, exactly six threads/4,096 context, standard Pocket,
fresh disposable owner journal and the actual normal Studio reasoner
factory (not an explicit repair flag). It first acquires the existing
Studio ownership lock and refuses an active warm host. No actual owner
profile/config, provider credentials or physical mic enter. It delegates
the actual model requests unchanged and observes only synthetic owner
source and bounded provider stage timing/token fields. It must meet all
thirteen previous correctness/history/interruption/drain/no-effect gates,
prove default recipe admission and both actual prefill/generation timing
records, preserve source and exact owned process/port closure. Earlier CPU
proof is historical recipe-level comparison only: context size, startup,
source version, sampling/output lengths and host conditions differ, so
there is no pure GPU causal, p95, human-heard or device-general claim.

```powershell
# Only in an explicitly isolated native experimental slot:
.\.venv\Scripts\python.exe ops/probe_shared_spoken_correction.py --owner-recipe --out .vance/NEW-normal-owner-recipe
```

#### Actual installed-recipe result

All 15 gates passed, including the actual default factory, both actual
model stage timing records, and exact prior/current raw history. Vosk
recognized 18/18 and 5/5 words. Qwen produced Madrid plus Prado Museum,
then after active interruption Berlin plus the parliament landmark.
The second answer imprecisely grouped the Reichstag and Berlin Wall
Memorial as “museums”; the core capital and parliament detail is correct,
but do not call this perfectly factual natural delivery. The exact raw
answer is retained. No new proposal/effect, task, schedule, provider or
fallback. First interrupted prefix correctly remained zero complete
characters; corrected reply drained all 218/218 exact characters with
zero underrun and no late original acknowledgement.

| Actual observed metric | Previous CPU6/8192 | Installed Vulkan6/4096 |
|---|---:|---:|
| Initial model reply | 14.297 s | 8.953 s |
| Initial submit → first rendered signal | 15.021 s | 9.696 s |
| Corrected model reply | 16.828 s | 10.875 s |
| Corrected submit → first rendered signal | 17.581 s | 11.754 s |
| Correction source onset → ASR confirmation | 763.1 ms | 630.6 ms |
| Confirmation → renderer disconnect | 0.6 ms | 1.0 ms |
| Authenticated model transport + readiness canary | 67.422 s | 43.453 s |

Observed first-render reductions 35.4%/33.1% on these two turns, not a
causal device-only comparison or population percentile. Actual native
provider stage metrics attribute the remaining delay:

| Installed recipe | Initial | Corrected |
|---|---:|---:|
| Prompt evaluation | 2.703 s | 3.105 s |
| Prompt tokens / cache / evaluated | 2668 / 2492 / 176 | 2681 / 2490 / 191 |
| Output generation | 6.213 s | 7.745 s |
| Output tokens / measured tokens per second | 37 / 5.95 | 51 / 6.58 |

Generation accounts for about 70% of the two model durations. Caching
already covered most prompt tokens; removing a few further prompt words
or hiding TTS wait would not erase these seconds. No validated speech
may begin from speculative incomplete model JSON, and forcing output
truncation is not a conversational quality improvement. The previous
smaller-model/Prompt/n-gram studies did not establish broader quality
admission, so no new default here. The measured owner recipe is already
faster than the historical CPU proof but still far from the sub-second
first-audio and overall 300-ms intentional-interruption targets. Actual
physical intelligibility and human comfort remain unmeasured.

Actual model/Pocket children reaped; both exact ports and relay absent
twice; recognition worker closed; strict Chrome job 45→0 active,
acknowledged graceful closure, root exit 0, no forced termination.
All pinned source hashes unchanged. Private evidence
`.vance/shared-spoken-owner-vulkan-20261128/report.json` plus synthetic
review screenshots and markers. Thirteen focused source tests and Ruff
passed before launch; only one native run, no live provider or owner
data, no installed shortcut change or spend.
