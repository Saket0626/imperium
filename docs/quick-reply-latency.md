# Exact local replies and the current model startup gate

November17 owner update: ordinary greetings/thanks/name/identity now use the
foundation model. Only exact arithmetic/local-clock answers remain on this fast
path. The older54-turn timings below describe the prior shortcut implementation;
they do not describe current conversational latency. See
[model-backed continuity](model-backed-continuity.md) for current behavior and
the18-case factual-only measurement. Historical reports remain unchanged.

The full updated goal remains active; all Batches A/B/C remain open. This increment
addresses requirement12's genuinely simple local requests and repeatable shared-path
measurement. It does not establish first intelligible audio, carrier delivery,
human comfort, native iMessage/RCS availability or production scale.

## Behavior

`quick_replies.py` (`vance-quick-replies-v1`) answers whole greetings/thanks,
including the assistant's name, identity, explicit local-time questions and small
binary arithmetic. SMS, the local browser voice core and the authenticated phone
baseline share the same answers. Wording uses the existing profile/channel override;
voice settings and the three exact reference SMS fixtures are unchanged. No model
or connected service is called for these answers, including when the model request
allowance is zero. Other conversation remains on the existing reasoner.

Arithmetic uses bounded decimal operands and exact rational arithmetic, never
`eval` or binary floats. Repeating answers remain exact fractions. Unsupported
multi-step expressions, percentages, large/unbounded inputs and ambiguous compact
dates/ranges such as `1/2` and `11-17` fall through. Mixed greetings/actions and
quoted or source instructions also fall through. Local clock replies use the
account timezone and daylight/standard time; structured host-clock provenance,
UTC capture time and offset-bearing local time accompany the result. No calendar
fact is inferred from a clock answer. Misconfigured host time can still be wrong;
this source is not an externally verified time service.

Contact controls, settings, correction/reconciliation state and exact review take
precedence. Company answers follow context/opt-in/mute controls; local answers can
work during the simulated offline setting without saving new personal facts.
Generation/epoch/context fencing and heard-prefix-only history are unchanged.
Stopping playback does not cancel a saved external proposal. The phone fixture
still needs signed routing, verified owner PIN/session and current authority.

## Reproduction and grading

```powershell
.vance/activity-env/Scripts/python.exe ops/benchmark_voice_replies.py --deterministic-only --runs 3 --profiles friend butler robotic --output .vance/new-quick-report.json
.venv/Scripts/python.exe -m unittest discover -s prototype/tests -p test_pilot_quick_replies.py -v
.venv/Scripts/python.exe -m unittest discover -s prototype/tests -p test_pilot_reply_benchmark.py -v
.venv/Scripts/python.exe -m unittest discover -s prototype/tests -p test_pilot_voice_service.py -v
```

The deterministic benchmark needs no model credentials and rejects any inference
attempt. It runs actual `LocalVoiceSession.begin/generate/acknowledge` and SQL in
temporary synthetic accounts; there is no provider connector or worker. Full
playback acknowledgments are simulated. Reports preserve exact task/payload/
approval/attempt state, complete messages and local-turn state, reasoning usage,
raw model plans when used, failed attempts and failed SQL state. They refuse to
overwrite existing evidence. Known deterministic facts are checked, while ordinary
conversation/style/uncertainty still requires semantic review; no human ratings
or overall acceptance are inferred from phrase checks.

The versioned `voice_replies_v1.json` also includes ordinary factual questions,
earlier-turn references, ambiguous contact identity, exact mail drafts, recipient
corrections, unavailable current weather and greeting-plus-action. Once the local
runtime is permitted to load, the same suite can use actual inference:

```powershell
.vance/activity-env/Scripts/python.exe ops/benchmark_voice_replies.py --endpoint http://127.0.0.1:8089/v1/chat/completions --model vance-local --api-key-env VANCE_LOCAL_MODEL_KEY --runs 2 --output .vance/new-model-report.json
```

This command requires an already-running approved authenticated model; it never
starts owner workers, attaches Google or executes proposals. Only an explicit
IPv4 loopback endpoint is accepted. The first observed model request is labeled
separately; OS/file/prompt-cache coldness is not claimed. Error attempts count and
remain inspectable. Tests deliberately inject a wrong recipient, timeout and raw
invented completion to check grading/host boundaries. These are synthetic model
plans, not successful live-model or connected-service outcomes.

## Observed evidence, November17

Private `reply-deterministic-initial.json` and `reply-deterministic-frozen.json`
each have54/54 passed turns (six quick cases × three profiles × three runs),
0 model calls,0 action/SMS tasks and0 model/provider usage. Input→reply-text
median/p95 were32.551/38.082 ms and52.822/69.710 ms respectively. The latter ran
beside regression/build work; host load was not controlled. This variability is
preserved rather than advertised as a before/after model speedup. These direct
core timings exclude browser/ASR/network/synthesis/playback. They cannot be added
to or substituted for the earlier whole-turn audio measurements. Final
`reply-deterministic-verified.json`, run after project tests/build finished, again
passes54/54 with0 model calls/tasks/usage: median32.617 ms, p9538.369 ms, n54.
Other host workload and actual speech playback remain uncontrolled/unmeasured.
Final reporter separates failed model-attempt time from successful reply time;
four benchmark tests pass after this reporting fix. The release replay from that
exact source (`reply-deterministic-release.json`) passes54/54 with0 inference/
tasks/usage: median32.991/p9536.533ms,n54. Earlier reports remain unchanged.

Fifteen new Python tests cover local/profile/clock/DST/zero-budget/bounds/privacy/
revocation/corrections, grader failures and the actual signed phone fixture.
The existing signed-SMS replay test now checks the fast greeting survives restart
without a model call; the transient-model test uses an ordinary knowledge request
so it still exercises real retry control. Initial508-test regression exposed
those two obsolete greeting assumptions; results remain preserved. A subsequent
513-test run passed511/two existing scheduler skips in123.438s. Final verification
after the compact-date guard passed511/two skips (513 collected) in118.696s,
preserved in `reply-regression-verified.txt` and the newest `PROJECT_STATE.md`.

Five changed modules pass targeted mypy; whole-package mypy retains the same57
normalized existing diagnostics in six files, now checking34 modules. Lint/format/
compile/dependency/build checks pass. The actual isolated wheel ZIP imports the
changed modules/assets and all39 packaged Python/HTML/JS files match source bytes.
Verified wheel SHA256:
`593ff0fe7ec1c61769c95bc14a35d0a4f3d0b0648ceceedd0fc7a3169badc1ba`.
No JavaScript was changed; earlier source-VM and listening evidence is not relabeled.

## Actual startup failure, not a model latency result

The existing pinned Qwen GGUF and llama executable hashes match their established
values. Two owned model-only wrappers exited before readiness; an independent
`llama-server --version` diagnostic exited `0xC0E90002`. Windows Code Integrity
events3033/3077 explicitly identify Smart App Control rejecting
`llama-server-impl.dll` under the current signing policy. Native diagnostic output
was empty. DLL SHA256:
`0c3fd30e109f3404321ab8f8fc49767821dd9532b91aa350e3f42d92241b1aef`.

Private evidence: `reply-baseline`, `reply-baseline2`,
`reply-model-policy-evidence.json`. No model HTTP request succeeded; no actual
Qwen reply or warm/cold comparison is claimed this increment. Historical5–32s
model probes remain historical. No security setting, trust bypass, downloaded
replacement, model/provider switch, new account permission or paid resource was
used. The owned wrappers are terminal and no model listener remains.

The exact model dependency is a runtime/DLL trusted by this host's current signing
policy, with artifact provenance and the same approved model/configuration. Do
not disable Smart App Control or silently substitute a different model to pass.
Until that dependency is resolved, keep the new model suite visibly unverified
and continue independent host-side authority/receipt/voice work.

The owner task stays Disabled, SMS allowance0/public origin empty, original uncertain
SMS journal hash unchanged and recorded outbound403 unresolved. No new owner/provider
write, microphone access, live audio, account activation or spending occurred.
Next independent work: strengthen receipt-based handling of actionless model
completion/work promises across ordinary SMS and voice, while preserving natural
conversation and exact action state. Live handset, Hume, call, native messaging,
human listening and scale gates remain separate and open.
