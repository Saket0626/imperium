# Windows background runtime

The pilot can run its loopback HTTP server and durable worker independently of
the development editor. `ops/vance-background.ps1` registers one manually
started Windows Scheduled Task for the current user and configuration. It uses
the existing DPAPI launcher, limited privileges and an interactive logon token.
It stores no Windows password and installs no logon trigger, public listener,
tunnel or power-policy change. No paid resource is provisioned.

This is local availability while the same user remains signed in and the PC is
awake. Sleep, shutdown and sign-out interrupt availability. The local model is a
separate process; this task supervises the web server and worker only. A ready
runtime does not establish a running model, Google grant, phone number, provider
credentials, public HTTPS ingress or successful external action.

## Use

From the checkout in PowerShell 7.2 or later, after configuring the private
`pilot.local.json` and initializing its protected key if Google is configured:

```powershell
.\ops\vance-background.ps1 -Action start
.\ops\vance-background.ps1 -Action status
.\ops\vance-background.ps1 -Action stop
.\ops\vance-background.ps1 -Action remove
```

`start` registers/enables and starts the task, then checks readiness. Repeating
it reuses the active instance. `stop` disables future scheduler restarts and
waits for the scheduled action and its services to end cooperatively. `remove`
also unregisters that exact task; it preserves configuration, keys, databases
and logs. Concurrent management mutations fail with `runtime-control-busy`.

Optional `-Config`, `-KeyName` and `-Port` parameters must be consistent across
commands for the same registration. The default port is 8787; the supervised
listener always binds `127.0.0.1`. The task is named `Vance-Pilot-` plus a hash of
the current user, checkout and configuration path. A conflicting registration
is refused, never overwritten. If PowerShell's installed executable changes,
use `remove` then `start` to register the current shell. Stop before updating
code, moving the checkout, or changing configuration.

Windows listeners bind with `SO_EXCLUSIVEADDRUSE`, so an existing listener is a
real startup conflict and another process cannot share Vance's port through
`SO_REUSEADDR`. Instance-aware health also refuses a response from another Vance
process. See Microsoft's [Windows socket ownership semantics](https://learn.microsoft.com/en-us/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse).

No task runs automatically at logon. The registration has no execution time
limit and may continue on battery; Windows sleep settings are unchanged. Task
Scheduler can restart a failed supervisor up to three times, one minute apart.
Normal stop returns success and does not request a restart.

For an existing foreground supervisor, the local CLI also exposes
`runtime-status` and `runtime-stop --timeout 90`. `runtime-run --port 8787`
runs in the foreground and is intended to have an external supervisor. The
Windows task routes it through `vance-local.ps1` so the DPAPI key stays in child
process environments, outside arguments and persistent environment settings.

## Recovery and evidence

Each child receives a private stdin pipe. Closing it requests shutdown; loss of
the supervisor also closes it. The web server stops accepting new work and
drains active requests/output for up to 70 seconds. The worker finishes its
current iteration. A child still stuck 80 seconds after owner-pipe closure exits
unsuccessfully; the supervisor has an 85-second shared stop deadline and records
any forced termination. Interrupted external actions retain their existing
uncertain/reconciliation behavior; termination never proves completion.

Held file locks prevent duplicate supervisors and overlapping services. A new
supervisor waits for old children that are still draining without consuming its
crash budget. Each child gets up to three restarts within five minutes, with
bounded exponential delay; further failure stays visible until an explicit
stop/start. Other running children remain available. Emergency termination uses
retained process handles, never PIDs read from saved status. Windows children
use CPython's own multiprocessing approach to retain the virtual environment
while launching the interpreter directly, so the owned handle is the actual
Python process.

Private runtime files live in `<state_directory>/runtime`:

- `status.json`: last supervisor/child state, exits, restarts and health sample.
  `ready` requires the owned child processes, matching web instance and a recent
  heartbeat from the current worker. Health fields are the last sample; an
  inactive supervisor is never reported ready. `services_active` separately
  exposes locks still held by draining services. Unknown current child state is
  not inferred from an old PID.
- `events.log`: lifecycle metadata only, rotated at 128 KiB with two backups.
  Provider responses, message bodies, credentials and child output are excluded.
- Lock and instance-bound stop files: local coordination, not authentication for
  a public management endpoint. Protect the runtime directory using normal OS
  access controls. Do not delete lock files while services are running.

The Windows task is the broker outside the editor's process tree. Native
detachment alone would not prove independence from an editor's Windows Job
Object. See Microsoft's [job-object behavior](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
and [task security contexts](https://learn.microsoft.com/en-us/windows/win32/taskschd/security-contexts-for-running-tasks),
and CPython's [Windows multiprocessing launch](https://github.com/python/cpython/blob/3.11/Lib/multiprocessing/popen_spawn_win32.py).

## Verification

Thirteen actual process/socket tests cover readiness, duplicate protection, worker
crash recovery, exhausted retries, supervisor death, old-child drain, stale
ownership, clean startup failure, malformed foreign health responses, incomplete
requests, exclusive Windows port ownership and active/disconnected HTTP request draining. They use empty-account
temporary configurations and no provider transports.

Two additional opt-in Windows tests register disposable current-user tasks and
generated DPAPI keys. They verify early demand-start/stop and prove that the
scheduled supervisor, web server and worker survive closure of the launcher's
kill-on-close Windows job. Duplicate start preserves the instance; clean stop
returns scheduler result 0 and child exits 0; removal cleans the registration.

```powershell
$env:VANCE_TEST_SCHEDULER = '1'
try {
    .\.venv\Scripts\python -m unittest discover -s prototype\tests -p 'test_pilot_windows_background.py' -v
} finally {
    Remove-Item Env:\VANCE_TEST_SCHEDULER
}
```

These checks verify local Windows supervision. Linux systemd templates remain
undeployed; no reboot, public-host or live SMS availability is claimed.
