# Locate A5 release evidence

**SE-01 source-end revision.** The [separate protection coupon](source-end/README.md) and [pre-ring bench traveler](source-end/bench.md) now define the pack-side assembly, fault fixture and remaining release gates. Ordering the battery-powered ring remains on hold.

**Pack-end reassessment.** The [fault tree, energy bounds and ordering gate](pack-fault-case.md) confirm the ASR00072 PCM and identify the subthreshold lead-fault bypass. Complete the source-end qualification there before ordering.

**Decision: hold fabrication.** The [power addendum](power-closure.md) records the topology change and the open source-side protection issue. The [operator procedure](power-bench.md) has no recorded physical pass.

| Evidence | Reproduce | Fingerprint and boundary |
|---|---|---|
| Native KiCad ERC/DRC, cross-sheet pin names, fitted references, placement, saved/refilled plots and drills | From this directory run `python audit_release.py "C:/Program Files/KiCad/10.0/bin/python.exe"` | [Release manifest](package/checks.json), [geometry](review/geometry.json), [126 named pads](review/pad-review.csv). Eight files compared. CAD checks only. |
| Regulator, current limit, shutdown and voltage-loss calculations | `python power_bounds.py` | [Calculated bounds](review/power-bounds.json), [manufacturer source fingerprints](review/power-sources.json). Table conditions and prospective measurements apply. |
| Capture grader | `python -m unittest discover -p test_grade_power_capture.py` | [Code and test hashes](release-hashes.json). Synthetic samples exercise the grader only. |
| Historical review, supplier allocation and uncovered faults | Inspect [the prior commit](https://github.com/Saket0626/imperium/tree/97728fa696caa85e4acf3f337b898b1cd8a7187c/research/spatial-hand/spatial-A5/electronics/validation-spin) and [current dispositions](power-closure.md) | Earlier CAM, article renders, 20 placements, stock checks and vendor quotes describe their original revision. A fresh vendor review is outstanding. |

Use `Get-FileHash package/Locate-A5-CAM.zip,package/BOM.csv,package/CPL.csv` for the exact upload files. Use the [canonical file register](release-hashes.json) for source bytes from Git. No pouch test, physical closure, board order or acceptance is recorded here.

From the repository root, check each registered SHA-256 against the selected commit’s exact Git bytes:

~~~powershell
python -c "import hashlib,json,subprocess as s; p='research/spatial-hand/spatial-A5/electronics/validation-spin/release-hashes.json'; d=json.loads(s.check_output(['git','show','HEAD:'+p])); bad=[n for n,h in d.items() if hashlib.sha256(s.check_output(['git','show','HEAD:'+n])).hexdigest()!=h]; print(len(d),'entries;',len(bad),'mismatches',bad); raise SystemExit(bool(bad))"
~~~
