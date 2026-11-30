# Windows browser fixture closure diagnosis

Two actual checklist and showcase runs completed their product checks but
reported `active=0`, `root_exit_code=0`, and `root_wait=258` in the Windows
owned-process marker. Their original incomplete reports remain unchanged.
Later exact-PID queries found neither prior root (888, 12708), but a later PID
absence does not establish closure in the original run.

## Isolated actual observations

Use the existing private, suspended-launch child job and unique CDP endpoint.
No provider, live accounts, owner browsers, machine restart, or spending.
Two small diagnostic probes narrowed the issue without repeating the full
product test:

- `.vance/browser-close-diagnosis-20261201/`: actual Chrome blank page,
  body completed; acknowledged browser close needed the bounded owned-job
  termination fallback. Total 11 processes, final active 0, exact root wait 0,
  exit code 0, verified closure. The root was absent on an independent CIM
  query after close.
- `.vance/browser-close-diagnosis-showcase-20261201/`: actual local showcase
  HTML load (66 image elements; this was not the full product assertion suite).
  Acknowledged browser close completed naturally: 11 processes, active 0,
  wait 0, exit code 0 and strict verified closure. Independent exact PID lookup
  found no root. `exact-handle-transitions.json` captured the important sequence:

  | Elapsed since probe start | Job active | Root wait | Exit status | Raw exit FILETIME |
  |---|---:|---:|---:|---:|
  | 8.141s | 3 | 258 | 259 | 0 |
  | 10.141s | 2 | 258 | 0 | 0 |
  | 10.219s | 0 | 0 | 0 | 134404732902761017 |

  This actual 78ms transition demonstrates why an exit status of zero cannot
  be substituted for the process signal. It does not establish the cause of
  the previous longer shutdown delays or prove those failed runs closed within
  their original bounded waits.

## Diagnostic change, not a relaxed closure gate

`ops/studio_fixture_process.py` now observes the process creation and exit
FILETIME through `GetProcessTimes` on the existing exact root handle. It
records the exit time as authoritative only with a positive root signal. Any
non-signalled value is explicitly labeled undefined; the first early exit
status and first empty-job-before-signal samples are preserved independently.
An optional timing-query failure records the Windows error without changing
the original closure criterion. Neither a zero exit code, a raw timestamp, nor
an empty job alone is sufficient. Only `WaitForSingleObject == 0` and an empty
owned job can pass. The grace/termination time budgets, fail-closed marker,
and armed job-handle fallback are unchanged.

Microsoft documents [`GetProcessTimes`](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes)
and [`WaitForSingleObject`](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitforsingleobject).

10/10 focused boundary tests passed, including an actual isolated owned root
and descendant closure, unrelated synthetic child preservation, natural root
exit, zero-exit-status/empty-job timeout rejection, requiring both the signal
and empty job, and timing-query-error independence. Ruff lint and format and
`git diff --check` pass.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest discover -s ops -p test_studio_fixture_process.py -v
```

## One instrumented checklist rerun

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe ops/test_voice_studio_local_checklist_composer.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-local-checklist-composer-20261201-diagnostic-rerun
```

The one instrumented rerun (while a separate local model benchmark was running,
without another browser fixture) completed all five existing authenticated
checklist product body stages, including normal and Offline exact prefill and
cancel, one reviewed local save each, and private denial without provider calls.
However its original strict closure gate failed again. The report remains
`complete=false`; no retrospective pass is claimed.

The diagnostic marker for exact root 8968 has an acknowledged CDP close,
owned-job termination fallback, total 17, final active 0, wait 258, exit status
0, exact creation FILETIME 134404735282357832 and null signalled exit FILETIME.
Both distinct pre-signal snapshots record active 0, exit status 0, wait 258 and
undefined raw exit FILETIME 0. During the bounded wait, an independent exact-PID
CIM query observed the exact owned command-line profile with one thread and
zero handles. A postcheck after timeout still observed that PID with one thread
and zero handles but without the exact command line. Both independent readings
and the original incomplete product/ownership reports are preserved in that
output folder. These observations support incomplete native root teardown,
not merely a wrong application result or a stale job-process count. The cause
within Chromium/Windows is not established. No unrelated process was touched,
and no further fixture retries or host restart were attempted.

One final independent query (`independent-process-final-observation.json`)
at 00:54:20 UTC found root 8968 absent. Its exact private temporary profile
remained on disk and was left untouched. The later disappearance is consistent
with eventual teardown and does not retroactively pass the bounded close gate.

The older and instrumented full browser acceptance failures remain unaccepted.
Future changed product workflows can use the new exact-root timing diagnostics
and unchanged strict closure gate when the native host permits; don't repeatedly
rerun this unchanged checklist to try to manufacture a pass. A native process
shutdown investigation outside these bounded harnesses would need its own
evidence and may require an owner-controlled host maintenance window.
