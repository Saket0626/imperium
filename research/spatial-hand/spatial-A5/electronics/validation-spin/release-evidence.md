# Validation release evidence

The [ranked production findings](production-review.md) and [independent land ledger](review/pad-review.csv) accompany this revision. Prior vendor observations apply only to their recorded upload digests.

Run from the repository root on the released revision. [The SHA-256 register](release-hashes.json) covers the canonical Git bytes of the changed research files, including the board, tests, PDF drawings, both fabrication inputs and physical-discovery logs. The register excludes itself. Use this check on a checkout of the release:

~~~powershell
python -c "import hashlib,json,subprocess; p='research/spatial-hand/spatial-A5/electronics/validation-spin/release-hashes.json'; h=json.load(open(p)); bad=[n for n,d in h.items() if hashlib.sha256(subprocess.check_output(['git','show','HEAD:'+n])).hexdigest()!=d]; print(len(h),'files checked;', 'mismatches',bad); raise SystemExit(bool(bad))"
~~~

| Observation | Reproduce and inspect |
|---|---|
| Fresh KiCad build matched all eight package files. Locate ERC and DRC reported zero violations, zero unconnected items and zero schematic parity issues. The draft Alive connectivity projection had 34 named nets. | `python research/spatial-hand/spatial-A5/electronics/validation-spin/audit_release.py "C:/Program Files/KiCad/10.0/bin/python.exe"`. Compare the [Locate report](package/checks.json) and [Alive net projection](../../../../engineering-simulation/alive/evidence/v1-netlist.json). Both runs passed, including a fresh export of staged repository bytes. |
| Saved zones and independently refilled zones produced the same four layers. The CAM, actual drill tools, placement count, assembly sides, pad centers and schematic pin/net associations were checked by the build. | Same audit command. [Per-output hashes](package/checks.json) and [placement review](placement-approval.md). The historic guest observation identifies the previous, superseded CAM separately. |
| 25 JavaScript tests and 11 radio tests passed in a clean export. | `node --test research/engineering-simulation/alive/control.test.mjs research/engineering-simulation/workspace.test.mjs` and `python -m unittest discover -s research/spatial-hand/spatial-A5/electronics/five-role-first`. These are software tests with controlled inputs. |
| Chromium rendered and changed the CAD view from fixture radio input. The host scanner ran after an earlier blocked import. The scanner records contain zero accepted samples. | [Browser, radio and monitor reproduction procedures](../../../../engineering-simulation/alive/README.md#reproduce-the-software-evidence). Use the register above for the raw logs, browser record and display inventory. |
| Open purchase and bench decisions | [C2 exact-source checks](c2-sourcing.json), [previous JLC matcher and submitted hashes](jlc-live-review.json), [historical quote fields](quote-observation.json), [vendor document hashes](sources.json) and [ordered physical tests](validation-protocol.md). Supplier availability changes, and the carrier drawing and exact assembly quote must come from JLC. Measure a physical article before marking any bench criterion passed. |
