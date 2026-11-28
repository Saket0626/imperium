# Exact committed package verification

Use this operations helper to keep the local package regression independent
of open agent/owner edits. It does not stage, change the branch, update
dependencies or operate the owner runtime. It accepts one exact commit SHA and
a new local output directory. It archives only that commit, rejects alias/
unsafe archive paths and symlinks, builds with the existing local build
interpreter without index/dependencies/build isolation, and compares both the
coverage and bytes of the expected Python and voice-lab runtime files with
the single wheel. The test interpreter imports the runtime from that exact
wheel in the archived fixture source environment, not the mutable checkout.
Known provider credential environment names are removed from its fixture
child environment. This is a fixture runner, not a general network sandbox;
choose reviewed local fixture modules only. No actual account, spend or
deployment claims follow from it.

```powershell
$env:PYTHONPATH='ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_verify_pilot_archive -q
.\.vance\activity-env\Scripts\python.exe ops/verify_pilot_archive.py --revision <full-commit-sha> --output .vance/NEW-exact-archive-audit
```

The default fixture set covers the recent provider, local lead/voice,
offline reference/game and exact UI host contracts. For smaller work slices,
repeat `--test` with explicitly named archived fixture test modules. Actual
browser and V8 source-contract evidence remains separate. Use a new output
directory each time; `source.zip`, the extracted source, wheel, fixture/
build logs, and the sanitized status report stay local and ignored. Do not
use a live run as a fixture. A nonzero result, missing exact import or
test-count evidence, byte mismatch or missing/extra runtime file fails the
audit; preserve the original report before diagnosis.

Three isolated source checks passed (coverage/byte mismatch, unsafe and
aliased archive paths, symlink, child environment), Ruff and mypy pass. The
actual first smoke on the independently verified remote revision
`362c3ff859ab7933674b8edd1c87214f53dcdb7a` completed 6.63s total, archive-only
build1.922s, wheel 2,361,128 bytes SHA-256
`b2cfc4474cf57cbc11471381788ca4211d1dc5a263487ddd8c564c879daad5b4`, all 304
runtime file bytes and exact coverage. Exact wheel direct runtime import;
31 archived tests (game reducer/session, listener builder, MCP synthetic
HTTP fixture) passed1.152s, test process1.813s. No simultaneous Chrome
or native inference. Report `.vance/package-audit-game-smoke-20261128/report.json`.
This small smoke verifies the reusable tool and package subset; broader
exact packaged regression remains a separate coherent gate.

## Current broad package (November 28)

Exact independently verified remote `139dfd9b7df36fe5091cd12e361cc34a8594cf26`:
default archived fixture suite completed exit0. Wheel2,369,053 bytes,
SHA-256 `d8280a60a07d1732760fb34474eed366ea07d35ef7908d5763f4a731c345b57c`;
all306 expected runtime file coverage/bytes match, direct exact wheel
runtime import. 309 archived Python tests passed187.463s, fixture process
189.047s, build2.156s. Report
`.vance/package-audit-local-pilot-20261128/report.json`. Local authoritative
fixture modules cover recent provider exact transients, local lead lifecycle
and draft, reply evidence, offline reads/game and wait plus operating labs;
no real external act or live audio. The package includes both new panel JS
assets and the exact same HTML/CSS/runtime bytes.

Thirty-three archived Studio/voice/reference/game deterministic source
contract suites also passed in V8 with equivalent assertion/structuredClone
and VM fixture shims (Node not present on PATH). Current voice chunk bounds
and speech-stream/worklet tests separately pass, total35 groups. This includes
the Copy28, Repeat3, microphone15 and locale8 cases; the previously rejected
post-drain candidate gate explicitly skips without its isolated patch and is
not counted. Early prior-game archive deterministic run29/32 found three
old fixture assumptions: mic/Repeat needed game/wait dependency stubs and
Copy expected uninterrupted source-text adjacency. Their corrected source
fixtures additionally check game/wait retirement call counts and the complete
actual interrupt-handling boundary. They passed against the same earlier
production JS and the final exact archive, without changing runtime behavior.

Additional independent same-wheel regression (not a new wheel build): ten
archived context/revision/privacy/presence/voice/transport suites ran **646
tests** in601.184s, process602.406s. 645 passed and one errored in the legacy
`test_corrected_calendar_work_requires_exact_sms_and_returns_verified_result`
fixture after checking one Friday event, exact fields and no Thursday write.
It attempted JSON-unescaping joined receipt SMS text even though the current
production verified printable receipt intentionally sends literal ASCII quote
marks. The original exact aggregate failure log stays intact at
`.vance/package-audit-local-pilot-20261128/cross-channel-fixtures.log`.

Only the test changed: join the exact numbered literal parts; explicitly
check the quoted title, no JSON escapes, trial size of every outgoing part,
verified Friday and time, old cancellation, one write, and delivered fixture
tasks. Against the **same unchanged archived wheel**, the corrected critical
scenario and the 15 existing SMS part tests passed16/16 in3.376s; the same
corrected scenario independently repeated1.835s and1.816s, both pass. The
complete 646 tests were not rerun after this test-only repair; do not label
the initial aggregate as a full pass. No actual handset/provider was used.

Separate exact same-wheel `test_pilot_profile_threads`, `test_pilot_profiles`,
`test_pilot_reasoning`, `test_pilot_expression_order`, `test_pilot_expression`,
`test_pilot_hume_readiness` passed114/114 in7.285s (process7.969s), private
`style-expression-fixtures.log`. Versioned dialogue/style boundaries and
optional analysis transport/ordering are fixture evidence, not actual Hume
provider access, physical audio or human comfort.

```powershell
# The archived runtime was imported first. Corrected fixture source is from
# the reviewed checkout; no production source change.
$repo=(Get-Location).Path
$audit=Join-Path $repo '.vance/package-audit-local-pilot-20261128'
$source=Join-Path $audit 'source'
$wheel=(Get-Item "$audit/wheel/*.whl").FullName
$python=(Resolve-Path '.vance/activity-env/Scripts/python.exe').Path
$env:PYTHONPATH="$wheel;$repo/prototype/tests;$source/ops;$source"
Push-Location $source
try {
  & $python -m unittest test_pilot_bandwidth_voice.BandwidthVoiceTests.test_corrected_calendar_work_requires_exact_sms_and_returns_verified_result test_pilot_sms_parts -q
} finally { Pop-Location }
```
