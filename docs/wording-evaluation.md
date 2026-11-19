# Wording profiles across a conversation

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
