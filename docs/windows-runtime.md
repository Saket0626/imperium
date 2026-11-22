# Windows background runtime

The pilot can run its loopback HTTP server and durable worker independently of
the development editor. `ops/vance-background.ps1` registers one manually
started Windows Scheduled Task for the current user and configuration. It uses
the existing DPAPI launcher, limited privileges and an interactive logon token.
It stores no Windows password and installs no logon trigger, public listener,
tunnel or power-policy change. No paid resource is provisioned.

This is local availability while the same user remains signed in and the PC is
awake. Sleep, shutdown and sign-out interrupt availability. With the explicit
`reasoning.local_runtime` configuration below, the task also supervises the local
model. `readiness_scope` distinguishes `web-worker-managed-model` from
`web-worker-only`. Model readiness requires authenticated health and the exact
configured model alias; it does not prove answer quality or provider access.
The separate `providers` fields report configuration presence without making
provider requests. Google grants, phone provisioning, public HTTPS ingress and
external action evidence remain separate checks.

## Managed local inference

The existing Windows CPU runtime and model can be configured without downloading
or purchasing anything. Paths resolve relative to the configuration file:

```json
{
  "reasoning": {
    "endpoint": "http://127.0.0.1:8089/v1/chat/completions",
    "model": "vance-local",
    "api_key_env": "VANCE_LOCAL_MODEL_KEY",
    "daily_call_limit": 50,
    "timeout_seconds": 60,
    "max_tokens": 384,
    "local_runtime": {
      "executable": ".vance/assets/llama-b12428-win-cpu-x64/llama-server.exe",
      "executable_sha256": "e79c1c2d1a6ce09768cb5805f1b349f5676758cb652a5b24a8c047f16577210e",
      "model_file": ".vance/assets/models/Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
      "model_sha256": "2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e",
      "threads": 6,
      "context_size": 8192
    }
  }
}
```

Both file hashes are checked before every native model launch; the original
asset provenance and DLL/archive verification are recorded in
[local model evidence](local-model-evidence.md). Hash checks do not replace OS
trust controls. Only the configured Windows runtime is supported by this wrapper.
The supervised endpoint must use IPv4 loopback and a dedicated model key name.
If no key is supplied, the supervisor generates one per run and supplies it only
to its child environments. No key is stored in arguments, status or configuration.
The native process receives a restricted environment excluding Google/Twilio
credentials and inherited llama argument overrides. Offline/no-agent/no-web-UI
options are fixed; no arbitrary runtime argument list is accepted.

For a separate research configuration using the pinned Vulkan build, add a
`vulkan` object to `reasoning.local_runtime`. It needs the exact device listed
by `llama-server --list-devices`, a layer limit from 1 to 128, and the SHA-256
of the sibling `ggml-vulkan.dll`. The wrapper verifies the library before
launch and binds the selected device, layer limit and library pin to any
startup cache. The CPU configuration remains the default. See the
[device comparison](local-model-device.md) for the measured configuration.

A Windows nested kill-on-close job contains the model wrapper and native child
before the child starts. Wrapper death therefore kills its native descendant;
the supervisor restarts that role with the normal crash budget. Normal shutdown
first drains web/worker, then stops the model. Native no-console termination
cancels local inference after that drain; it performs no provider action. Model
hash/load time can exceed web startup, so `start` checks readiness for about 45
seconds and returns a nonzero result if still degraded; `status` shows progress.
No unattended logon trigger or change to sleep behavior is added.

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
  For a managed model, `health.model_transport_state` shows the latest stage of
  the authenticated loopback check. `health-unavailable` is HTTP 503 and can
  occur during loading. Timeout, connection refusal, authorization rejection,
  invalid responses and alias mismatch have distinct codes. The field contains
  fixed categories only. Stack readiness also requires the inference canary.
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
