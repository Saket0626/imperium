# Offline engineering examples

Run a rigid planetary gear calculation using the A5 tooth geometry, or a small-deflection cantilever calculation using a rectangular beam and a downward tip force. Each run emits the input, its canonical JSON digest, solver schema, assumptions, numerical results and local scene coordinates. Both examples run offline. The current entry point is the CLI below.

From the repo root on the Windows development machine, choose a fresh output filename for each run.

```powershell
$lab = 'research/engineering-simulation'
$python = '.vance/activity-env/Scripts/python.exe'
& $python -B "$lab/solver.py" "$lab/examples/a5-fixed-ring.json" --output .vance/a5-reference.json
& $python -B "$lab/solver.py" "$lab/examples/cantilever.json" --output .vance/beam-reference.json
$env:Path = "$env:ProgramFiles\nodejs;$env:Path"
& $python -B -m unittest discover -s $lab -v
```

The solver uses Python 3.11+ and the beam calculation uses NumPy (tested with 2.4.6). Node runs the parity test against the checked-in A5 JavaScript module. If Node is unavailable that test reports a skip.

| Fixture | Measured software result | What was compared |
| --- | --- | --- |
| A5, 18-tooth sun, 18-tooth planets, 54-tooth fixed ring, sun at 60 rpm | Carrier +15 rpm, planet spin −30 rpm in the stationary frame | Both mesh-rate equations have zero residual. All four angular outputs match the existing A5 pose module at 61 times over one second. |
| Rectangular beam, 500 × 20 × 10 mm, elastic modulus 70 GPa, 1 N tip force | Tip displacement −0.357143 mm | Eight-element stiffness solve versus the closed-form solution. Maximum nodal difference was 4.1 × 10⁻¹⁸ m or less. Tests repeat at 1, 2, 4, 8, 16 and 32 elements. |

The gear model prescribes the sun and ring speeds. Angles are changes from the initial pose and the planet centers lie in the local XY plane. The beam model assumes a perfect clamp, a homogeneous linear elastic material and small displacement. The exact solution here is cubic and is representable by the beam elements. Agreement on this case gives no general mesh-convergence rate. These scene coordinates do not measure physical alignment, gear contact, backlash, strength, real material behavior or headset latency.

## Language-model experiment

```powershell
$env:PYTHONPATH = 'prototype;ops'
& .vance/activity-env/Scripts/python.exe -B research/engineering-simulation/probe_routes.py
```

This exercises Studio's pinned local model on eight synthetic intents twice using disposable state. The model sees the task contract and conversation. The host-side catalog adapter receives a separate, synthetic selected input for that turn. It compares the proposed catalog item, parameter and value with the selection before solving. Missing or mismatched selections request clarification. The grader compares the raw proposal, resolved decision and actual numerical result with the case expectations. Other routes are labels in this experiment. The script emits per-case values and timings and exits nonzero on a resolved mismatch. This development benchmark uses supplied prior turns and has a separate entry point from Studio chat.

The first model-only run matched 14 of 16 proposals. Twice the model supplied zero for the sun speed when only the ring was described as stationary. Those guesses produced no solver result in the baseline evaluator. The adapter preserves an explicit zero and requires a separate selected value before solving. Unit tests also cover a stale speed after a correction, a selection for the wrong tool, malformed proposals and unsupported loads. A future Studio integration must bind the selected value to the current turn, part revision and owner session.

With the same eight cases repeated twice and the same model and prompt digests, 14/16 raw proposals and 16/16 resolved outcomes matched. Six calls reached a solver. Both missing-speed turns returned clarification with no computation. Median model request latency was 1.468 seconds across the 16 requests after readiness. Model startup took 7.203 seconds on this run. These are single-machine CPU measurements. [First run](evidence/model-only.json) · [Independent input check](evidence/selected-input.json)

Twelve engineering unit tests passed with Node parity enabled. Four existing disposable-fixture test modules passed 26 tests in total. Ruff lint and format checks passed. The installed mypy executable could not load its compiled extension under Windows Application Control, so static typing remains unchecked for this increment.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
& .venv/Scripts/python.exe -B -m unittest test_pilot_studio_gmail_inbox test_pilot_studio_lead_followup test_companion_runtime test_pilot_studio_conversation_lanes -q
```
