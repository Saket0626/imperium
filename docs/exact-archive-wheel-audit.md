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
