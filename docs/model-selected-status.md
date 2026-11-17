# Model-selected saved work status

Latest measured instruction/evaluation work uses SYSTEM v8 and preserves actual
v7/v8 failures; see [status model evaluation](status-model-evaluation.md). The
initial v7 implementation/evidence below is retained as history. Runtime readiness
and host sleep/resume remain open; the owner worker is disabled.

VANCE interprets ordinary status questions through its configured foundation model.
The model can select the internal read-only `task.status` capability, using an
optional exact activity `task_id` and optional family (`any`, `mail`, `calendar`,
`reminder`, `briefing`). This replaces the finite natural-language question table;
it does not add another intent classifier or a second model pass. Literal
`STATUS <id>` remains an explicit host control that needs no inference allowance.
SYSTEM instructions are versioned `vance-core-2026-11-17-v7`; the shared SMS/voice
registry advertises the tool with a closed argument schema.

The model supplies interpretation, not authority or outcome facts. The host
validates arguments and resolves existing owned/current-epoch action records.
Without an ID, lookup uses at most six recent host-linked work references within
15 minutes and follows the existing correction lineage. Family is only a filter;
it cannot identify a recipient or grant access. Multiple candidates require a
task-ID clarification. Wrong-account, deleted/disconnected, private-company and
unavailable records do not reveal their payloads. Current context generation and
account epoch are checked; the existing final conversation/playback fences still
reject changes after lookup.

SMS and the shared local/phone voice core render the saved receipt/state directly.
The model's accompanying prose is discarded. This creates no action proposal,
SMS approval request, provider request or business effect. The executor explicitly
rejects a persisted `task.status` action, so it cannot fall through to schedule
creation or a connector. Existing approvals and pending actions are untouched.
Company mode continues to advertise no work capabilities and rejects an injected
work plan. A fresh provider check remains a distinct connected read request.

Receipt presentation retains proposed/queued/issuing/uncertain/cancelled/failed/
verified distinctions, saved retrieval provenance and the explicit statement that
no new provider check was made. A Gmail Sent receipt never establishes recipient
delivery. Invalid or mismatched receipts never become success merely because the
task state says verified. Exact outcome facts remain deterministic; ordinary chat
and clarification wording come from the model.

## Verification and limits

Tests explicitly inject model decisions. They do not classify the supplied words
with a second phrase table or demonstrate actual Qwen understanding. Coverage
includes 24 varied-language/profile/channel status cases, a 16-case state matrix,
invalid selectors on both channels, ambiguity, correction lineage, cross-account
and company privacy, no inference allowance, dispatch rejection and late epoch
change. The intercepted real GoogleConnector test checks actual synthetic MIME
recipient/body and one send, then status with no additional provider calls. A
ChatReasoner transport fixture checks the actual JSON-schema request and parsed
tool decision, including rejection when the capability is absent.

The initial focused run preserved four failures/two errors from fixtures still
returning mail-send decisions for status questions. Another preserved focused run
exposed a test-recorder deepcopy of a cancellation lock; the recorder now copies
only serializable model context. These were fixture failures, not live model
results. Private `.vance/status-tool-*` reports preserve both attempts and final
verification. Actual model selection quality, latency, handset delivery, human
listening and scale remain unverified by these fixtures. All Batches A/B/C remain
open; the full goal is active.

Final default regression:555 collected,553 passed/two existing scheduler skips,
161.986seconds. Ten new tests. The focused status suite27/27 and reasoning21/21
pass. Ruff lint/format on all six changed Python files, compileall, pip check and
targeted mypy on work_status/voice_conversation/reasoning pass. Whole-pilot mypy
retains exactly the same57 diagnostics in six files/36 modules, compared as a
multiset after removing line positions; engine's pre-existing isinstance typing
diagnostic remains. This is not a clean whole-project type check.

The built wheel's41 Python/HTML/JS files match source byte-for-byte. An actual
isolated ZIP import exercises model-selected status through shared voice, rejects
the injected completion prose, returns no action and checks the synthetic action
table is empty. Wheel SHA256:
`e2a76ecc4a83fde6d822bc0d038675e12e64977d80a6c6993ffaa044743fe7e5`.

Reproduction from the repository with the existing environment:

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.venv\Scripts\python.exe -m mypy prototype/imperium/pilot
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/status-tool-wheel
```

Private reports: `status-tool-regression.txt`, `status-tool-target-fixed.txt`,
`status-tool-reasoning.txt`, `status-tool-mypy.txt`, `status-tool-package.json`.
Preserved failures: `status-tool-initial.txt`, `status-tool-target.txt`.

## Trusted local runtime investigation

The existing llama.cpp artifact remains blocked by Windows signing policy. No
policy setting was changed and the blocked DLL was not renamed, copied or retried.
No Ollama/LM Studio/llama-server command or known Ollama/LM Studio installation was
found in the inspected paths; no model-service listener was found. This inventory
is bounded to those paths and ports, not a complete machine software audit.

Ollama documents a standalone Windows archive suitable for embedding, and local
GGUF import using `FROM /path/to/file.gguf` followed by `ollama create`. These make
it a candidate to reuse the saved Qwen weights, not evidence of compatibility or
Windows trust. [Windows documentation](https://docs.ollama.com/windows),
[GGUF import](https://docs.ollama.com/import).

The official release API reported v0.40.16, published November9,2026; its Windows
archive is 1,618,244,995 bytes, SHA256
`50fcf5ad54277f2fa5d173ebfc93bcb017adbc0c9ef2314daabc96ca9e6aa64e`.
The private download metadata pins that specific release rather than a moving
latest URL. [Official release](https://github.com/ollama/ollama/releases/tag/v0.40.16).
The full archive matched that digest. Only the CLI/direct CPU libraries/licenses
were extracted:32 files,84,652,087 bytes. All28 extracted PE executables/DLLs have
valid Authenticode signatures from Ollama Inc. No installer or startup service ran.

The distribution includes a signed native `lib/ollama/llama-server.exe`, SHA256
`740af7a7897cc7848cc9d8ee58e91889c10341f364c437f9b62bf4e254b4e7ac`.
Its `--version` and `--help` both exited0 under the existing Windows policy; version
output is `0.9.0-dev (build 1, commit 6c01da627)`. Its help includes all existing
VANCE offline/no-agent/no-webui/no-MCP/no-autoload flags. This is a signed upstream
replacement artifact, not a change to or bypass of the blocked original DLL.

An isolated trial uses the existing `run_model`/WindowsLifetime wrapper and its
filtered credential environment, unchanged flags,6 CPU threads,8192 context and
the same pinned2,497,280,736-byte Qwen GGUF. It does not start Ollama's server or
change the owner's saved configuration. Authenticated health/model-alias checks
became ready in12.328seconds; unauthenticated `/v1/models` returned401. This proves
this native runtime path can load the existing weights; it does not establish
dialogue quality, provider access, human comfort or first-audio latency.

Any trial must use isolated model storage and an owned supervised loopback process,
disable cloud access, preserve exact model identity, and verify cleanup. Ollama's
local API ignores the API-key field, so the existing authenticated local runtime
contract cannot be assumed to carry over. Its documented `OLLAMA_NO_CLOUD=1` is a
configuration control, not measured proof of no network traffic. No owner config,
normal worker or paid/cloud service is activated by this investigation.
[Local API compatibility](https://docs.ollama.com/api/openai-compatibility),
[local-only setting](https://docs.ollama.com/faq).

The same frozen `voice_replies_v1.json` suite was exercised through the real
ChatReasoner/shared LocalVoiceSession with synthetic isolated accounts, no SMS
adapter, connector, worker or microphone. Results and raw model plans are saved
separately from the injected status tests; no live owner/provider action runs.
Friend profile,two repeats:25/28 automated checks pass,24 actual model requests,
23 returned replies. The first observed greeting returned ProviderError after
60.534seconds; the harness records exception type rather than its category, so
the suspected timeout cause was not independently captured. Both identity checks
fail only the unchanged case-sensitive `VANCE` substring assertion: raw replies
say “I'm Vance…” and all their other state checks pass. The frozen fixture/report
is preserved; it has not been silently regraded as a pass or replaced with a
canned identity reply. Human relevance/comfort evaluation is still required.

Exact draft, recipient, correction/re-review, ambiguous contact, ordinary questions,
thread reference and unavailable-current-information checks pass in both repeats.
These are synthetic proposals without provider dispatch, not actual email sending
or proof that the model will reliably select task.status. The original suite has
no natural status case; that is the next real-model evaluation.

Input-to-reply-text timings: all model attempts n24 median8.642s/p9526.923s;
successful model replies n23 median8.581s/p9525.026s; deterministic math/time n4
median49.548ms/p9571.244ms. Nearest-rank p95,small sample,uncontrolled host load.
The first observation is not a measured warm/cold comparison. No synthesis,
transport playback, microphone, carrier or first-intelligible-audio measurement.
The owned wrapper exited0 and readiness was false after cleanup; final port
inventory found no8089/8790/8795/8796 listener. Owner task remains Disabled and
the original uncertain SMS receipt hash is unchanged. No money spent.

Private raw evidence: `status-tool-real-voice.json`,
`status-tool-real-voice-progress.txt`, `status-tool-runtime-trial.json`,
`status-tool-runtime-download.json`, `status-tool-runtime-extraction.json`,
`status-tool-runtime-signatures.json`, `status-tool-runtime-version.json` and
`status-tool-runtime-help.txt`. The private wrapper and fetch/extraction helpers
do not read owner configuration or provider credentials.

Next: run actual model-selected status threads against independently seeded saved
task/receipt states, then address measured interpretation/cold-turn gaps. Only
promote the trusted artifact into normal owner runtime configuration after its
own compatibility/cleanup gates; owner SMS remains gated by the existing403 and
zero outbound allowance. Do not claim real model quality from injected fixtures.
