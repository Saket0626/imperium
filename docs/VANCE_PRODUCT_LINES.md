# The four VANCE product lines

VANCE has one assistant identity. The four names below describe what someone comes to it to do. A personal Gmail draft, a quiet conversation, a vendor call and a CAD inspection have different success criteria even when they use the same chat window or speech engine. Use these names in plans, demos and release notes. Keep existing implementation names such as **Company**, **Studio** and **spatial-A5** when referring to code. [Launch roadmap](launch-roadmap.md) · [Execution plan](launch-execution-plan.md)

| Product line | What the user comes to do | What would establish success |
| --- | --- | --- |
| **VANCE Everyday** | Use the free, text-first general assistant from phone messaging or the desktop app. Ask questions, learn with a tutor, work through code or research, schedule something, use a connected account with permission, or create a website or study guide to edit later. | The answer is useful, the artifact reopens with the right changes, or the authorized action matches independently checked provider state. A phone claim also needs evidence from the phone. |
| **VANCE Comfort** | Opt into a human-sounding voice companion for supportive conversation, company or listening. The person can finish a thought, interrupt, ask for quiet or end the conversation. | Human listeners can judge whether VANCE waited, interrupted appropriately, sounded natural and respected their choices. Vocal cues are uncertain observations. They may guide a reversible change of pace and confer no authority to label emotion, make medical judgments or act on someone’s behalf. The current scope is nonclinical. |
| **VANCE Business** | Delegate authorized inbound and outbound calls involving leads, vendors or customers. Qualify an inquiry against the owner’s rules, follow up, hand off to a human, and return a post-call summary with the evidence for each promised action. | The intended party is reached, the handoff or outcome is documented, and each reported external action agrees with its own receipt. Call acceptance alone cannot establish what either person heard or agreed to. |
| **VANCE Awoken** | Inspect and manipulate CAD assemblies in 3D and eventually test them against known physical references. **Alive** names the envisioned AR display glasses. **Locate** names the finger-tracking modules. The current interaction work starts on a monitor with a webcam. | An engineer can repeat a defined task on a known assembly. Geometry, tracking error and solver predictions can each be compared with independent measurements over a stated operating range. |

These definitions are product decisions. The free tier, the two hardware names and the intended jobs describe direction. A release claim also needs the evidence below. The NASA habitat analog is an **Awoken + Comfort application**: spatial inspection and interaction on the Awoken side, familiar private conversation, offline continuity and human-channel priority on the Comfort side. The local habitat and dry-crew harness exercises the latter behaviors. It supplies no evidence of integrated glasses, NASA sponsorship, a flight deployment or operational dive use. [Everyday and voice scope](everyday-assistant-and-voice.md) · [Habitat implementation](company-offline-analogs.md) · [Reboot rehearsal and limits](habitat-drycrew-reboot-harness.md) · [Launch roadmap](launch-roadmap.md)

## Where to find the work

| Line | Start here | Follow it into implementation |
| --- | --- | --- |
| **Everyday** | The [repository entry point](../README.md), [Everyday scope](everyday-assistant-and-voice.md) and [launch execution plan](launch-execution-plan.md) connect text requests to the desktop and phone experiences. | In the [portable pilot](../prototype/imperium/pilot/), [Studio chat](../prototype/imperium/pilot/local_voice.py) handles typed owner turns as well as voice. [Chat projects](../prototype/imperium/pilot/site_chat.py) handle page creation and revision. The [signup workspace](../prototype/imperium/pilot/signup_workspace.py) and [paired SMS handler](../prototype/imperium/pilot/signup_sms.py) cover registration and handoff. [Site usage and verification](site-chat.md) |
| **Comfort** | **Company** is the existing implementation term for the opt-in companion context. Start with [preferences and recall](company-preferences.md), [the boundary on ordinary connected work](company-direct-work-boundary.md), [voice direction](everyday-assistant-and-voice.md) and [same-voice listening evaluation](voice-listening-evaluation.md). | The [Company boundary](../prototype/imperium/pilot/company_work_boundary.py) handles direct work requests without inventing recipients. [Voice analysis](../prototype/imperium/pilot/voice_analysis.py) and the [expression adapter](../prototype/imperium/pilot/expression.py) supply optional delivery research. The listening protocol distinguishes rendering, playback and human judgment. |
| **Business** | Read the **Business calling** row in the [roadmap](launch-roadmap.md), section 7 of the [execution plan](launch-execution-plan.md) and [configured lead workflows](lead-workflows.md). Digital lead work can start in Everyday before a call is involved. | [Lead qualification and proposals](../prototype/imperium/pilot/leads.py) use owner configuration. [Bandwidth](../prototype/imperium/pilot/bandwidth.py) implements owner SMS, authenticated messaging callbacks and provider inspection, including voice setup inspection. [Bandwidth voice](../prototype/imperium/pilot/bandwidth_voice.py) handles owner-call BXML callbacks. The [shared call service](voice-service.md) and [voice-provider contract](voice-provider.md) document the owner/PIN restrictions and test boundaries. Comfort and Business share voice infrastructure. Only Business makes a customer or vendor commitment a work outcome. |
| **Awoken** | Start with [spatial-hand](../research/spatial-hand/) for the hand hardware and [engineering-simulation](../research/engineering-simulation/) for the monitor workbench, part selection, triangulated OBJ import and bounded reference calculations. | [spatial-A5](../research/spatial-hand/spatial-A5/) holds electronics, mechanical designs, firmware and runtime artifacts. [spatial-fusion-study](../research/spatial-hand/spatial-fusion-study/) covers camera and inertial tracking, recorded motion, synthetic trials and proposed physical tests. The [board layout](../research/spatial-hand/spatial-A5/electronics/design/digit_a3.kicad_pcb) is a design artifact. The [engineering workbench guide](../research/engineering-simulation/README.md) explains which information survives import. |

### Full path index

The [searchable path index](VANCE_PRODUCT_LINES.paths.tsv) assigns every one of the **2,806 tracked files** in the audited source revision to one or more of the four lines. Search for a filename or filter the `lines` column. This includes the docs, legacy desktop modules, portable pilot, native shell, browser extension, UI, tests, operations tools, fixtures, evidence, assets and both research trees. A line assignment tells a reader where a file belongs in the project map. It does not grade the file as a working integration. For example, a qualification test appears under Everyday and Business, while an A5 fabrication file belongs to Awoken regardless of whether a unit was built.

The index is pinned to source commit `bca81aec102e9433ef54da5e11ffe44e7eb242e5`, tree `41b8c071ebcdb6e528bf2261c297def52392daee`. Its SHA-256 over UTF-8 text with LF endings is `1a7e058cfea49a1b59c5dda03aa5dd5320bb3b1880793431ce26b6392cf131f2`. Each row gives the full Git blob ID and the SHA-256 of that blob’s exact content. This is a repository map. Local runtime state, working-copy experiments and the glossary’s own publication artifacts are outside that historical tree.

## Reproduce and audit

Run from the repository root. The [working agreement](../AGENTS.md), [project state](../PROJECT_STATE.md) and [master checklist](../MASTER_CHECKLIST.md) distinguish tested code, historical live evidence and open acceptance gates. The source links above and in the final table identify the records behind each claim. To inspect any one of them, substitute its repository-relative path below. The same command works for modules, historical evidence and goals. A source hash authenticates the record. It cannot turn a recorded test into a live outcome.

```powershell
$base = 'bca81aec102e9433ef54da5e11ffe44e7eb242e5'
$path = 'docs/google-live-evidence.md'
Import-Csv docs/VANCE_PRODUCT_LINES.paths.tsv -Delimiter "`t" | Where-Object path -eq $path
git show "${base}:$path"
git rev-parse "${base}:$path"
```

To verify **all** paths, blob IDs, content hashes and line names against the pinned Git tree, run this read-only audit. It reads the full content of every indexed document and module. It also checks that each indexed path exists in the checkout.

```powershell
@'
import csv, hashlib, io, pathlib, subprocess
base = "bca81aec102e9433ef54da5e11ffe44e7eb242e5"
index = pathlib.Path("docs/VANCE_PRODUCT_LINES.paths.tsv").read_bytes().replace(b"\r\n", b"\n")
assert hashlib.sha256(index).hexdigest() == "1a7e058cfea49a1b59c5dda03aa5dd5320bb3b1880793431ce26b6392cf131f2"
rows = list(csv.DictReader(io.StringIO(index.decode()), delimiter="\t"))
tree = subprocess.check_output(["git", "ls-tree", "-rz", base]).split(b"\0")[:-1]
assert len(tree) == len(rows) == 2806
with subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as git:
    for entry, row in zip(tree, rows, strict=True):
        meta, path = entry.decode().split("\t", 1)
        oid = meta.split()[2]
        assert (path, oid) == (row["path"], row["git_blob"]) and pathlib.Path(path).is_file()
        assert set(row["lines"].split("+")) <= {"Everyday", "Comfort", "Business", "Awoken"}
        git.stdin.write((oid + "\n").encode()); git.stdin.flush()
        size = int(git.stdout.readline().split()[2])
        assert hashlib.sha256(git.stdout.read(size)).hexdigest() == row["sha256_git_blob_content"]
        assert git.stdout.read(1) == b"\n"
    git.stdin.close()
    assert git.wait() == 0
print("2806 paths and blob contents matched")
'@ | python -
```

### Four checks with bounded conclusions

Commands below use the existing Windows Studio Python, local Chromium and the source revision above. New output goes to temporary directories. The browser check uses a disposable account. The two unit suites use local test state. None requires a carrier call, a new Google authorization or a hardware purchase.

**Everyday — actual browser and saved page.** Create the car-meet page in normal Studio chat, change the date and section order, undo, then reopen it in another session. The hash is for the corrected HTML saved before undo.

```powershell
$env:PYTHONPATH = 'ops;prototype;prototype/tests'
$py = '.vance/activity-env/Scripts/python.exe'
$out = Join-Path $env:TEMP ("vance-site-" + [guid]::NewGuid())
& $py ops/verify_site_chat.py --output $out
if ($LASTEXITCODE) { throw 'Studio browser check failed' }
(Get-FileHash (Join-Path $out 'Car Meet.html') -Algorithm SHA256).Hash
```

**Comfort and Business — separate test receipts.** Reuse the Python and path settings above. The hash covers the sorted identifiers of tests that actually succeeded. The assertions reject errors, skips or a partially successful run. The two test files also have independent source hashes in the index.

```powershell
@'
import hashlib, io, unittest
for name in ("test_pilot_company_work_boundary", "test_pilot_leads"):
    seen = []
    class Receipt(unittest.TextTestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            seen.append(test.id())
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=Receipt).run(suite)
    assert result.wasSuccessful() and len(seen) == result.testsRun and seen
    print(name, len(seen), hashlib.sha256("\n".join(sorted(seen)).encode()).hexdigest())
'@ | & $py -
```

**Awoken — analytical reference.** Run the fixed-ring gear scenario and inspect its explicit physical-validation field. The hash is for the generated JSON on Windows.

```powershell
$out = Join-Path $env:TEMP ("vance-gear-" + [guid]::NewGuid() + ".json")
& $py research/engineering-simulation/solver.py research/engineering-simulation/examples/a5-fixed-ring.json --output $out
if ($LASTEXITCODE) { throw 'Reference solver failed' }
(Get-Content -Raw $out | ConvertFrom-Json).physical_validation
(Get-FileHash $out -Algorithm SHA256).Hash
```

## Verified or tested versus research goal

| Line | Verified or tested, with evidence class | Research goal and remaining evidence |
| --- | --- | --- |
| **VANCE Everyday** | **Local browser:** two Studio sessions exercised creation, correction, undo and reopening. Corrected HTML SHA-256 `573ce517acd351c09165b3bc5ee1b7f612d0848914503e70be153eb5ef5c34d6`. **Historical real account:** the Google record documents Calendar and Gmail operations and a subsequent reconnect-required check. Present account access was not exercised in this audit. [Browser check](../ops/verify_site_chat.py) · [Google evidence](google-live-evidence.md) | A public free text service across messaging and the desktop app, with durable handoff, coding, research, tutoring and authorized account work at launch quality. Actual outbound handset receipt and cellular project opening still require their own proof. [Carrier evidence](batch-a-evidence.md) · [Project state](../PROJECT_STATE.md) · [Execution plan](launch-execution-plan.md) |
| **VANCE Comfort** | **Local policy tests:** four cases passed covering direct-work boundaries, ordinary requests, offline scope and crew priority. Passed-test digest `a0fe8ad249ac51856e8d307945348bcd8eb1d9f96762a0350bbb99b48edfdd06`. The listening record distinguishes actual rendered audio from synthetic speech inputs and human ratings. [Boundary tests](../prototype/tests/test_pilot_company_work_boundary.py) · [Listening evidence](voice-listening-evaluation.md) | A human-sounding companion whose timing, tone, listening and comfort hold up in real conversations, including when silence is preferred. That judgment requires human listening. Clinical use has a separate research and review track. [Voice scope](everyday-assistant-and-voice.md) · [Launch roadmap](launch-roadmap.md) |
| **VANCE Business** | **Local workflow tests:** 28 lead cases passed, including owner-defined qualification, recipient restrictions, exact approval and duplicate prevention. Passed-test digest `ea64053b1acef1b8a938b385f0587e5e45979b9c60b35533b11f931cbb5bb832`. The carrier service documents an owner-only calling boundary. [Lead tests](../prototype/tests/test_pilot_leads.py) · [Voice service](voice-service.md) | An authorized inbound or outbound call with the intended lead, vendor or customer; a human handoff when needed; and a post-call summary checked against the conversation and each external action. A synthetic callback, SMS receipt or completed-call status cannot close that gate. [Business calling milestone](launch-roadmap.md) · [Execution plan](launch-execution-plan.md) |
| **VANCE Awoken** | **Repository artifacts:** A5 board and mechanical designs, a webcam/monitor workbench and fusion studies are present. **Analytical test:** the fixed-ring scenario ran locally and returned `physical_validation: false`; JSON SHA-256 `6674edf3323179a753b2718eec6499a7203f050b4e898d258e13c92f85fd39d8`. [A5 hardware](../research/spatial-hand/spatial-A5/) · [Fusion evidence](../research/spatial-hand/spatial-fusion-study/README.md) · [Solver](../research/engineering-simulation/solver.py) | Real Locate wear and tracking measurements, Alive display registration and latency, and repeatable CAD inspections and simulations validated against measured hardware. Recorded motion, analytic agreement and rendered geometry do not establish physical accuracy or readiness for operational use. [Hand hardware limits](../research/spatial-hand/README.md) · [Engineering launch gates](launch-roadmap.md) |
