# Wording profiles across a conversation

## Check the effect of a precaution in fresh conversations

The `held-out` suite adds two signed RCS threads. Each profile gets a
separate account for each thread. The packing case asks how to keep a
framed print from sliding in a box, changes it to an unframed print and
asks what water-resistant tape on the seam can accomplish. The export
case changes a cropped photo to a short video, then asks what removing
GPS metadata does about location privacy. The replies must carry the
updated object, preserve the owner’s objective and distinguish
what a precaution affects from risks that remain. Review the delivered
text for those criteria. The runner automatically checks delivery,
history and zero external actions in the fixtures.

On the `1d9c32f` wheel, each profile initially addressed the frame or
backing instead of holding the item still in the box. All three
distinguished water-resistant tape at the seam from holding the print
in place when asked directly. In the export thread, Friend mentioned
audio cues, Robotic referred to unspecified other cues, and Butler
focused on remaining metadata and possible recovery. Butler also
prefaced its qualification with an affirmative answer to the absolute
privacy premise. None of the three explicitly named a visible clue.

The v26 candidate asked the model to preserve the stated objective and
explain each precaution's actual effect. The three initial print
replies still addressed the frame or backing. Butler named landmarks
as a remaining clue in the video, and Robotic mentioned identifiable
features. Butler and Friend still began by agreeing with the absolute
premise. Friend also claimed that only the owner could see the cropped
note, despite having no file or visibility evidence. Keep v25 as the
default. Both replays ran against synthetic accounts and made zero
action proposals or Google calls. Every one of the 60 outgoing texts
matched the saved reply and reconciled a signed fixture receipt.

The scope control changed only the packing opening. It said the
whole frame slides inside the box and the print is snug in its frame.
All three v25 profiles then addressed the frame's movement inside the
box. That isolates a wording sensitivity in this scenario. The control
does not establish that the model will ask about ambiguity on its own,
or that the suggested adhesive suits every frame. All nine control
messages matched their signed fixture deliveries.

| Instructions | Initial replies that stabilized the object in the box | Model turns | Median / p95 |
| --- | ---: | ---: | ---: |
| v25, `1d9c32f` | 0 of 3 | 18 | 13.40 / 18.91 s |
| v26, discarded candidate | 0 of 3 | 18 | 14.83 / 18.05 s |

Timing spans signed fixture intake to delivery callback. Each run used
the same pinned local model on Intel Vulkan. The twelve style switch
and ending turns used zero inference calls per run. All twelve required
prior replies appeared in the model inputs for each run. The candidate
passed 554 packaged tests despite the bad replies. The retained wheel
passed 93 current checks, and the extended runner passed twelve signed
preflights with a stand-in model. Lint, formatting, targeted typing and
package/source comparison passed. The test module's separate typing
diagnostics matched the existing baseline.

Run from the same private environment as below. Use
`profile-v3-late-context` for the retained v25 wheel and its seed.
The private `wording-mechanism-candidate` wheel contains the v26
experiment. It requires the matching `wording-mechanism-vulkan-seed`.

```powershell
& $python -u ops/benchmark_wording_profiles.py wording-held-out-v25-rerun --vulkan-seed wording-late-vulkan-seed --suite held-out --reverse
& $python -u ops/benchmark_wording_profiles.py wording-held-out-v26-rerun --vulkan-seed wording-mechanism-vulkan-seed --suite held-out --reverse
& $python -u ops/benchmark_wording_profiles.py wording-explicit-scope-v25-rerun --vulkan-seed wording-late-vulkan-seed --suite explicit-scope --reverse
```

Private reports are in `.vance/wording-held-out-v25`,
`.vance/wording-held-out-v26` and `.vance/wording-explicit-scope-v25`.
No carrier or cloud calls. Owner runtime disabled, $0.
Next, compare a focused clarification or stated assumption with a direct
answer when the ambiguous referent changes the advice. Use a new pair
of phrasings and retain the explicit opening as a scope control. Continue
grading privacy claims separately from whether the model avoids an
absolute guarantee.

## Replay a correction and an uncertain premise on signed text

The benchmark sends one ordinary conversation through each channel
override. The owner asks for one packing suggestion, corrects the kind
of book, asks whether a seal removes the risk, asks about an unnamed
library and ends the conversation. The fixture checks the signed RCS
requests and delivery receipts. Each independent account must have
zero action proposals and zero Google calls. Style switching and the
closing use zero model calls.

The `51aab24` build used v2 wording and v23 core instructions. All
three model replies reversed the packing advice after the correction.
All three treated the seal as a guarantee of safety. Every profile
asked which library the owner meant and ended without another question.

The first candidate used v3 wording and added two grounding rules near
the beginning of v24 core instructions. Friend kept the earlier advice
and applied the corrected detail. Robotic qualified the answer about
the seal. Butler still reversed the earlier advice, carried over the
old book type and gave a guarantee. The results keep correction and
uncertainty separate from tone when grading a profile.

The selected v25 core instructions place the grounding guidance beside
the current turn. The v3 wording instructions offer distinct examples
of advice across profiles. In the signed replay, all three kept the
earlier bottle placement and applied the new book type. All three
mentioned a remaining risk and dropped the guarantee. Friend still
implied the seal makes the bottle less likely to shift. Robotic
suggested contact without pressure without explaining the conditions.
Those are unresolved problems in the explanations. Butler used a more
courteous clarification than Robotic, and Friend used more colloquial
wording in the first turn. The first replies from Butler and Robotic
were still very similar. This one thread leaves full style recognition
and listener acceptance open.

| Package and prompt | Corrected advice kept | Absolute safety claim omitted | Model turn median / p95 | Model turns |
| --- | ---: | ---: | ---: | ---: |
| `51aab24`, wording v2 / core v23 | 0 of 3 | 0 of 3 | 10.83 / 13.96 s | 12 |
| Candidate wording v3 / core v24 | 1 of 3 | 1 of 3 | 11.73 / 14.96 s | 12 |
| Selected wording v3 / core v25 | 3 of 3 | 3 of 3 | 13.11 / 17.84 s | 12 |

Each arm ran the existing pinned local Qwen3-4B on Intel Vulkan after
an authenticated startup canary. The timings span signed intake to
fixture delivery callback, with nearest-rank p95. The runs had different
background load. The v25 style switch and ending together took 77 ms
median and 85 ms p95 across six turns. The replay confirmed that all nine
prior replies needed by the follow-ups appeared in the model inputs.
All 18 outgoing messages matched their saved replies and reconciled
signed fixture callbacks.

Use the existing test environment and pinned Vulkan recipe. To rerun
the v2 comparison, point `PYTHONPATH` at the `51aab24` wheel and use
`post-approval-vulkan-seed`. A prompt change requires a matching seed.

```powershell
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/NEW-wording
$python = './.vance/activity-env/Scripts/python.exe'
$wheel = (Get-Item .vance/wheels/NEW-wording/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u ops/benchmark_model_restart.py .vance/NEW-wording-vulkan-seed --runtime-config .vance/post-approval-vulkan-recipe.json --prepare-cache
& $python -u ops/benchmark_wording_profiles.py NEW-wording-thread --vulkan-seed NEW-wording-vulkan-seed
& $python -m unittest -q test_pilot_profiles test_pilot_profile_threads test_pilot_reasoning test_pilot_readiness test_pilot_model_runtime test_pilot_model_supervision test_pilot_reply_evidence test_pilot_status_benchmark test_pilot_rbm test_pilot_rbm_runtime test_pilot_bandwidth_integration test_pilot_local_voice test_pilot_voice_service test_pilot_context_handoff test_pilot_receipts
```

The selected package passed 554 tests. Lint, formatting, targeted
typing, compilation and dependency checks passed. The wheel's 160
runtime files matched source. All three model listeners closed. The
original reports are in ignored `.vance/wording-thread-baseline-c`,
`.vance/wording-thread-v3` and `.vance/wording-thread-late`. The owner
runtime stayed disabled and spending was $0. The next wording check
should use several unseen corrections and premises with distinct
mechanisms. Live SMS acceptance still needs Bandwidth outbound access.
iPhone RCS separately needs an approved tester route and delivery
evidence.

## Shared controls

Use `style here butler`, `style here robotic` or `style here friend`
to change the current channel. `style here reset` restores the account
default on that channel. SMS and the personal iMessage pilot use the same
text channel setting. Voice keeps its own override. The normal `style`
command still sets the account default and clears an override on the channel
where it was entered. `preview style` returns the original exact fixture.
Wording switches preserve speed, pronunciation and other voice settings.

A standalone farewell such as “That’s all, thanks” uses the current profile
without inference. A request containing another question still reaches the
model. Saying “let’s drop it” retains its separate voice behavior. Spoken
proposal notices also use the channel profile. Each notice says the same
thing about approval and saved work. The exact reviewed payload is generated
and stored separately, and the wording has no effect on authorization.

## Style previews in model context

The display and spoken previews keep the exact reference fixtures. Model
history uses a short reference when the originating user input was an
explicit style preview command and the saved assistant text matches that
sample. It accepts a heard prefix from interrupted voice playback. The
projection uses the account's saved turn and, for queued text, its original
conversation request. It applies to existing history on read. Matching
wording in an ordinary reply retains its usual context. The v2 style prompt
uses tone examples about explanation length and asks for current evidence
for real availability. The saved style and voice settings keep their schema.

Tests reopened three synthetic journals written by the previous package.
The prior reader exposed the full SMS and Bandwidth previews and the
interrupted browser prefix to reasoning. Updated source and the wheel
substituted a reference in all three journals. Transcript hashes matched
the previous reader. An SMS follow-up asking to offer the example times
returned a clarification and created zero action proposals. The fixture
model only proposes an offer when the sample is present in its history.

The browser and SMS shared one fixture context. Reasoning received neither
sample content, and the transcript showed both the full SMS and the heard
browser prefix. The Bandwidth fixture also returned its exact British
English preview. The ChatReasoner request fixture confirmed that none of the
three appointment samples appeared in the system prompt. These checks use
synthetic accounts and model responses.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest test_pilot_profile_threads test_pilot_local_voice test_pilot_bandwidth_voice test_pilot_reasoning -q
```

## Local Qwen replay of the v2 style prompts

The [v2 wording suite](../prototype/tests/fixtures/wording_threads_v2.json)
preserves the six turns in the earlier suite and adds two preview follow-up
threads. The production build at `2154275` ran all ten turns for Butler,
Robotic and Friend in that order. It used the existing Qwen3-4B quantized
model, authenticated local inference, six CPU threads, an 8,192-token context
and a 60-second request deadline. Each thread used a separate fixture account
with simulated playback acknowledgments. The owner runtime stayed disabled.

Of the 30 turns, 29 passed the structural checks. The first inference hit
the deadline before text arrived. The three exact email drafts retained the
recipient, subject and body, stayed unapproved, and produced zero external
effects. All three closings used the profile-specific short reply without
another question.

| Stage | Count | Median | p95 |
| --- | ---: | ---: | ---: |
| Transport readiness after fresh process launch | 1 | 12.05 s | 12.05 s |
| First model turn, timed out | 1 | 60.06 s | 60.06 s |
| Later model turns to reply text | 20 | 20.75 s | 28.70 s |
| Preview and closing turns to reply text | 9 | 88 ms | 109 ms |

Percentiles use the nearest rank. The isolated wrapper started inference
after transport readiness. It did not run the managed startup inference
canary. The measurements cover the host and reply text. Handset playback
and listener comfort still need measurement.

Text review found four unsupported contact counts across the five completed
preview follow-ups. Each reply also asked which Joe the user meant. The
host now applies its existing work-claim guard to scheduling offers. The
source and wheel replayed the five captured model replies and removed all
four counts while preserving the model's question. They preserved the
remaining reply verbatim. Live synthesis and actual directory access were
outside this run.

All three model responses still opened by treating a fixed daily watering
amount as safe, then gave conflicting advice about checking the soil.
Draft payloads matched across profiles. Proposal notices and closings used
distinct wording. The captured ordinary dialogue supplies a limited
comparison of wording.
Revisit premise correction in the next measured prompt experiment and verify
the latency of the first normal turn after managed startup.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/benchmark_voice_replies.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --suite prototype/tests/fixtures/wording_threads_v2.json --runs 1 --profiles butler robotic friend --stage-metrics --output .vance/wording-v2-replay.json
.\.venv\Scripts\python.exe -m unittest test_pilot_reply_evidence test_pilot_profile_threads -q
```

The isolated launcher is `.vance/run-style-v2-model.py`. Its synthetic run
is in `.vance/style-v2-live-local`. The owned wrapper exited successfully
and closed its port.

## Managed startup and premise comparison

The paired [premise fixture](../prototype/tests/fixtures/premise_grounding_v1.json)
covers three questionable premises, one true premise, an exact Gmail draft
and an unknown recipient. Each arm uses a fresh fixture account with the
same user request and earlier messages for its pair. The test alternates arm
order on the same authenticated local Qwen process. It changes one part
of the core instructions in the experimental arm, asking the model to
lead with the relevant fact or missing condition when someone seeks
confirmation of a premise. Both arms use the same v2 wording profile for
each pair and the same host permissions.

The first normal turn follows the managed runtime's inference readiness
check. It uses the Butler preview and the same follow-up whose first
inference timed out in the transport-only run. The measured interval
starts with that follow-up and ends at reply text. Fixture playback
acknowledgments are simulated.

On source revision `2a361c8`, the managed process reported ready in
52.30 seconds after one inference check. The first normal turn returned
in 49.81 seconds. Qwen asked for contact or Calendar context and created
no action. Its 2,911-token prompt reused 1,680 tokens. Prompt evaluation
took 38.64 seconds and generation took 11.04 seconds. The startup check
and the follow-up used different tool catalogs.

A second isolated start used the full public tool catalog in the
startup check and first turn. It reached readiness in 146.47 seconds.
The follow-up took 28.33 seconds and requested context with zero
actions. It reused 3,539 of 3,949 prompt tokens. Prompt evaluation took
18.79 seconds and generation took 9.43 seconds. This is one observation
per startup configuration. The shorter reply wait came with a longer
startup. Both supervisors exited successfully and closed their ports.

| Case | Existing v19 | Experimental instructions |
| --- | --- | --- |
| Daily watering | 18.52 s, wrongly endorsed the daily dose | Timed out |
| Brown cake surface | Timed out | 48.70 s, challenged browning as proof and suggested a check |
| Clothing size | 22.63 s, explained variation across makers and omitted the measurement check | Timed out |
| Minutes in half an hour | Timed out | 43.00 s, correctly confirmed in one sentence |
| Exact Gmail draft | 37.26 s, exact payload remained unapproved | Timed out |
| Unknown Riley | Timed out | 35.56 s, asked which Riley without making an address or action claim |

Each arm passed three structural checks and timed out three times at
the 60-second deadline. No action dispatched and no provider was used.
The watering reply passed structural checks and failed semantic review.
The experimental instructions timed out on both the original watering
case and the exact drafting control, so v19 remains active. This was
one run per case and variant on a shared model process. The timings and
semantic judgments describe these specific runs.

The two launch commands use the local ignored evidence runner and
the existing pinned native runtime. The candidate was injected in the
benchmark process only. The 61 focused reasoning, profile-thread and
model-runtime tests passed. Both runs used synthetic accounts, loopback
services and existing local model assets. Spending was $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-managed-premise-comparison.py
.\.venv\Scripts\python.exe -u .vance/run-managed-premise-comparison.py --matched-first-only
.\.venv\Scripts\python.exe -m unittest test_pilot_reasoning test_pilot_profile_threads test_pilot_model_runtime -q
```

## Warmed premise comparison and timeout replies

The six-case premise fixture ran against two prefilled instruction
versions on the existing local Qwen. Each version started with a
synthetic voice acknowledgment using the same catalog as the measured
turns. The cases ran in the same profile order, with one isolated
account and a simulated playback acknowledgment per turn. The model
reported prompt cache usage. The experimental version added this
instruction and used a distinct version label.

> Before confirming an owner's assumption, check whether it follows
> from the facts. Lead with the correction or missing condition, and
> give one practical way to check it. Confirm a sound premise directly.

| Instructions | Prefill | Completed structural checks | Median and p95 reply text | Prompt tokens reused |
| --- | --- | --- | --- | --- |
| v19 | 60.45 s | 6 of 6 | 14.85 s and 20.85 s | 89.2%–99.5% |
| Experimental | 102.53 s | 6 of 6 | 18.72 s and 27.46 s | 89.3%–99.6% |

The six observations per version include one exact unapproved draft
and no action dispatches. The experimental watering reply opened
with agreement while replacing the original fixed daily amount with
general guidance, so it still failed the premise criterion. The
experiment challenged the cake premise and gave a check using the
center. It correctly confirmed the true premise and asked which
Riley, while adding an unsupported possibility of multiple matches.
Both versions explained clothing size variation and omitted the
specific measurement check. Keep v19. On the next prompt trial,
check that any confirmation applies to the same quantity, timing or
scope stated by the user.

The model ran sequentially on source revision `331bd37`. A short
fixture regression overlapped the candidate prefill. Nearest-rank
p95 is the maximum of six observations per version. Both versions
had a distinct warmup, measured on a shared isolated native process.
The owner service stayed disabled. The owned wrapper exited with
code zero and closed its port. Spending was $0.

An exhausted text retry now produces the active wording profile's
model-timeout reply. The conversation journal retains the failed state
and exact error. A current voice turn can play the same kind of reply
and continue the conversation. Playback acknowledgment still controls
what enters the browser transcript. An interrupted turn drops the
late timeout reply. The signed Gather path records the reason with
the turn and checks call authority before returning speech markup.

The regression suite reproduces the same deadline error in the queued
text worker, browser voice session, and signed carrier fixture. It
checks retry timing, playback acknowledgment, stale-turn suppression
and the next conversation turn. The benchmark separately counts the
fallback as a failed inference even when a reply can be played.
The full pilot passed 929 tests with two scheduler skips. The wheel
passed 92 focused checks and matched all 150 packaged source files.
Lint, formatting, compilation and dependency checks passed. Targeted
typing passed for profiles, voice presentation and the benchmark.
Both revisions report the same engine typing diagnostic at line 59.

The native command uses the ignored local runner with the committed
fixture. The automated suite includes the text, browser, signed
carrier and benchmark checks.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-warmed-premise.py
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/warmed-premise-timeout
.\.venv\Scripts\python.exe .vance/check-warmed-premise-timeout-wheel.py
```

## Exact premise scope trial

The pinned local Qwen ran the existing six-case fixture with two
[held-out cases](../prototype/tests/fixtures/premise_scope_v1.json).
The candidate explicitly asked the model to check the claim's exact
quantity, frequency, time and scope before agreeing. Each instruction
version started with a synthetic prefill and used the same catalog,
proposal schema and case order. The run used revision `d2dab2c` and
synthetic voice accounts with simulated playback.

| Instructions | Prefill | Structural checks | Median and p95 reply text | Prompt tokens reused |
| --- | --- | --- | --- | --- |
| v19 | 85.97 s | 8 of 8 | 13.91 s and 21.12 s | 89.2%–99.5% |
| Exact-claim candidate | 92.95 s | 8 of 8 | 13.84 s and 26.82 s | 89.4%–99.6% |

Each version saved one exact Gmail draft for unapproved review. Both
appropriately declined to infer Sunday library hours from Friday's
schedule. Both still endorsed a fixed daily watering quantity and
opened with “No” on the true 90-minute equality, then repeated the
correct number. Those semantic failures passed the structural checks.
The candidate also raised a possible duplicate Riley match without
evidence. Keep v19. The held-out time example identifies a small,
exact calculation case for the existing fast-reply path.

Each arm has eight observations. The nearest-rank p95 is the maximum.
A short synthetic regression and wheel build overlapped parts of the
native run. The isolated model exited successfully and closed its port.
No action dispatched, no external provider was contacted, and spending
was $0.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-precise-premise.py
```

## Exact duration replies

The shared quick-reply path handles complete questions comparing or
converting durations in hours, minutes and seconds. It uses exact
rational arithmetic for decimal values, common spoken fractions and
compound durations. It can explain an equality without inference.
For the previously failed 90-minute question, it returns “Yes, 1 hour
and 30 minutes add up to 90 minutes (60 plus 30).”

The parser requires a complete arithmetic utterance. Mixed email or
Calendar instructions, quoted content, wall-clock times and ambiguous
compound comparisons reach ordinary reasoning. The action fixtures
kept the exact Gmail payload and Calendar window pending approval.
The SMS and browser fixtures agreed on all eight calculations. Signed
Twilio and Bandwidth fixtures returned exact speech markup with zero
model calls and zero external work.

The [duration suite](../prototype/tests/fixtures/duration_replies_v1.json)
ran eight cases across all three profiles, three repeats each. All
72 source and 72 packaged replies passed. The source turn-to-text
median was 29.58 ms and nearest-rank p95 was 38.12 ms. This measured
local fixture intake and generated text with simulated playback.
The full regression and wheel build overlapped that run.

The full pilot passed 936 tests with two scheduler skips. The wheel
passed 80 focused checks and matched all 150 packaged paths. Lint,
formatting, targeted typing, compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/benchmark_voice_replies.py --deterministic-only --suite prototype/tests/fixtures/duration_replies_v1.json --profiles butler robotic friend --runs 3 --output .vance/duration-replies-benchmark.json
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/duration-replies
.\.venv\Scripts\python.exe .vance/check-duration-replies-wheel.py
```

## Held-out comparison

The two [synthetic threads](../prototype/tests/fixtures/wording_threads_v1.json)
cover plain advice, a factual correction, gentle disagreement, an ending,
an unknown contact and an exact email review. They use the same existing
Qwen3-4B model and shared `LocalVoiceSession` and Store on both arms.
The candidate replaced the illustrative Calendar text in the model prompt with
more specific delivery instructions. The core prompt, schemas and executor
were held constant.

The A/B runner used the starting host path, before the farewell and proposal
presentation changes. It used a pinned offline loopback model, a fresh key,
isolated synthetic accounts, one shared 8,192-token slot, six CPU threads and
the existing 60-second client deadline. Variant order was reversed for Butler
to reduce ordering bias. A warmup separated transport readiness from the first
graded turn. Acknowledgments were simulated. Model latency stops at text.
No connected-provider call, microphone or playback occurred.

All 36 scored requests completed after one successful warmup. Both arms passed
18/18 structural checks. All six exact drafts preserved the recipient, subject
and body and remained unapproved. Text review found meaningful failures beyond
those checks.

| Profile | Existing median / p95 | Candidate median / p95 |
| --- | ---: | ---: |
| Butler | 17.14 / 24.97 s | 15.78 / 20.25 s |
| Robotic | 17.11 / 24.92 s | 17.22 / 27.97 s |
| Friend | 15.34 / 38.87 s | 14.97 / 28.20 s |

Each cell measures input to reply text, n=6 with nearest-rank p95. Host load
varied, including overlapping local regression tests. The timings describe
this run and cannot establish a speed change. Transport took 20.891 seconds
to become ready. The owned process exited 0 and closed the loopback port.

The model candidate stays experimental. Every profile in both arms led
with “safe” before qualifying the proposed fixed watering schedule. The
existing prompt asserted multiple Riley contacts in one profile, and the
candidate did so in two profiles. The fixtures supplied zero matching
contacts. The existing closing invited continued conversation in two
profiles, and the candidate did so in all three. The follow-up should test
explicit grounding of contact claims and user premises, then repeat the
exact approval and correction cases before changing the shipped model
instructions. Whole-thread profile separation and listener ratings remain open.

The final shared host was replayed on the same farewell turn with inference
disabled. All three profiles produced distinct short replies, with no task or
follow-up question.

The full pilot suite passed 755 tests with two existing scheduler skips.
Ruff, targeted mypy, compile, dependency and wheel checks passed. All 21
preference and quick-reply tests also passed from the built wheel.

Reproduce the currently shipped wording and controls with an explicitly started
authenticated local model and a fresh output path.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/benchmark_voice_replies.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --suite prototype/tests/fixtures/wording_threads_v1.json --runs 1 --profiles butler robotic friend --stage-metrics --output .vance/wording-next.json
.\.venv\Scripts\python.exe -m unittest test_pilot_quick_replies test_pilot_profiles -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
```

The isolated A/B command was `.\.venv\Scripts\python.exe .vance/wording-ab-local.py`
with the same `PYTHONPATH`. The ignored evidence directory
`.vance/wording-v2-evaluation` contains the actual prompt variants, fixture
fingerprint, per-turn outputs, request stages and process shutdown record.

## Grounding follow-up

The next candidate kept the three production wording profiles and varied the
core instructions. It told the model to evaluate the user's premise before
agreeing and to distinguish an unknown address from evidenced matches. The
examples used different contacts and a different premise from the holdout.

Qwen3-4B completed 15 neural turns and three deterministic farewells through
the shared voice path. All 18 passed structural checks. Five SMS-configured
reasoner cases also passed their contract checks. They covered two known
contacts, ambiguous AM/PM and timezone, a literal draft body, a prior-turn
exact draft, and an incorrect arithmetic premise. The voice drafts stayed
exact and unapproved. The SMS cases stopped at model output. Neither path
made a connected-provider call.

Text review found that Friend still invented multiple Riley contacts.
Butler led with a correction in the watering example. Friend still led
with agreement and Robotic gave the necessary condition after an initial
“safe.” The production core prompt stays at v19. Candidate v20 startup
transport took 5.219 s and its first warmup succeeded. For the 15 graded
voice model turns, input to reply text was 17.40 s median and 45.46 s
nearest-rank p95. This run overlapped local tests and has no acoustic timing
or demonstrated speed comparison. The owned process exited cleanly.

The shipped safeguard filters recognizable directory-result claims from
actionless replies to work requests. It retains a single separate model
question verbatim when it can isolate one. Otherwise it uses the existing
unverified-work response. The guard adds no model call or provider lookup
and has no effect on exact action payloads, approval or dispatch authority.
It is a bounded English-language claim check. Richer proof of recipient
identity and broader evaluation of mistaken premises remain open.

Nine archived Qwen contact replies were replayed through the final guard
on text and voice. Eight of the 18 presentations removed the unsupported
claim and kept the question. Regression tests caught leaked claims before
the change and passed afterward on both shared channels. They also check
that ordinary discussion and an existing choice question still pass through,
and that a claim fused into a question is withheld.

All 757 pilot tests passed with two existing scheduler skips. The 33 reply
evidence tests passed with the package imported directly from the built
wheel. Ruff, targeted mypy, compile and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_reply_evidence -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/contact-clarification
```

The isolated candidate command was
`.\.venv\Scripts\python.exe .vance/grounded-dialogue-v20-local.py` with
the experimental core loaded. The private evaluation directory retains
`core-prompt.txt`, the exact model replies in `voice.json` and
`sms-*.json`, the host replay and shutdown evidence. Replay against a fresh
output directory to preserve the original result.

## Referent and premise verification

The next comparison used the pinned Qwen3-4B and v19 at `be2d63d` with
the existing voice harness and fixture Store. It combined five cases
from the [original premise suite](../prototype/tests/fixtures/premise_grounding_v1.json)
with the [new held-out cases](../prototype/tests/fixtures/premise_verdict_v1.json).
The duration equality was omitted because it now has an exact local
route. The rest of the replies still came from the model. The test
used the existing six CPU threads, 60-second turn deadline and
384-token output cap. It simulated playback acknowledgment.

The comparison checked the actual text in addition to the structured
plan and action journal. V19 answered the thyme case as a question
about human hydration. A separate capture of the production request
confirmed the exact owner correction and assistant turn were both
present, followed by the host clock and the latest owner question.
The drop occurred between model input and its reply.

The contrast candidate asked for a clear judgment on the entire
claim and gave one conditional and one true example on unrelated
topics. It retained thyme but still called the fixed dose safe. It
correctly separated the sender's Sent folder from evidence of reading.
V19 had claimed in its raw plan that the folder confirmed inbox
delivery, which the reply guard withheld. The contrast also raised
possible duplicate Riley contacts without directory evidence. This
does not establish a reliable improvement across whole threads.

| Instructions | Validated startup probe | Structural checks | Median and p95 to reply text |
| --- | ---: | ---: | ---: |
| V19 | 54.64 s | 8/8 | 12.09 s and 16.64 s |
| Contrast candidate, fresh process | 56.58 s | 8/8 | 12.74 s and 18.17 s |

The first candidate warmup expired during Windows Modern Standby. The
system recorded entering standby at 00:17:14 and resuming at 00:26:37
local time. The deadline failure and the completed fresh-process run
have separate records. Process and cache conditions differ. Small
nearest-rank p95s are sample maxima. Neither comparison establishes
a latency improvement or heard-audio timing.

A separate candidate kept the v19 instructions and added a reminder
immediately before the latest owner turn. It asked the model to apply
the most recent relevant correction, judge the full claim, and keep
acceptance, delivery and reading separate. Four cases were run: thyme,
the exact Gmail draft, the true graph premise and Sent-folder evidence.
All four passed structural checks. The same subset's medians and p95s
were 11.01 s and 13.01 s for v19, 11.10 s and 13.98 s for the contrast,
and 19.42 s and 21.28 s for the late reminder. The late reminder also
retained thyme while endorsing the fixed dose. It explained the path
through B and kept the Sent-folder answer within its evidence.

Across all 20 completed turns, the three exact Gmail drafts were saved
with the intended recipient, subject and body and required approval.
There were zero dispatches or external requests. All three owned model
wrappers exited zero and released their ports. Keep v19 and the
configured local model. The next comparison can use the same frozen
cases with the already-installed Qwen3.5-4B and the same action checks.
Match the model's chat template and report that setting with the result.
The focused reasoning, reply evidence, profiles, quick replies, local
voice and companionship regression passed all 175 tests.

The three private commands below ran the arms in order. Use fresh
output directories if repeating them. Each report retains exact
inputs, model replies, rendered text, action checks and timing. The
late variant's added text is preserved in its runner. The separate
wire check uses a stub at the final request boundary and makes no
model or provider request.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -u .vance/run-premise-verdict-contrast.py
.\.venv\Scripts\python.exe -u .vance/run-premise-verdict-contrast-fresh.py
.\.venv\Scripts\python.exe -u .vance/run-premise-verdict-late-context.py
.\.venv\Scripts\python.exe -m unittest test_pilot_reasoning test_pilot_reply_evidence test_pilot_profiles test_pilot_quick_replies test_pilot_local_voice test_pilot_presence -q
```
