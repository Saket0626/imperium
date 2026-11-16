"""Opt-in real Windows scheduler/DPAPI checks, with no provider or paid actions.

Run with VANCE_TEST_SCHEDULER=1. Each test registers only a uniquely named,
current-user task using an empty-account temporary configuration, then removes
that exact task, its generated DPAPI key, and its temporary state.
"""

import ctypes
from ctypes import wintypes
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import uuid


REPO = Path(__file__).resolve().parents[2]
BACKGROUND = REPO / "ops" / "vance-background.ps1"
LOCAL = REPO / "ops" / "vance-local.ps1"
PWSH = shutil.which("pwsh")
KEY_ENV = "VANCE_RUNTIME_TEST_KEY"
ENABLED = sys.platform == "win32" and PWSH and os.environ.get("VANCE_TEST_SCHEDULER") == "1"


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_longlong),
        ("job_time", ctypes.c_longlong),
        ("flags", wintypes.DWORD),
        ("minimum_working_set", ctypes.c_size_t),
        ("maximum_working_set", ctypes.c_size_t),
        ("active_process_limit", wintypes.DWORD),
        ("affinity", ctypes.c_size_t),
        ("priority", wintypes.DWORD),
        ("scheduling", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("basic", _BasicLimits),
        ("io_counters", ctypes.c_ulonglong * 6),
        ("process_memory", ctypes.c_size_t),
        ("job_memory", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t),
        ("peak_job_memory", ctypes.c_size_t),
    ]


class _WindowsHandles:
    """All destructive operations require a retained handle owned by this test."""

    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "CreateJobObjectW": ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            "SetInformationJobObject": (
                [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD],
                wintypes.BOOL,
            ),
            "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            "IsProcessInJob": (
                [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)],
                wintypes.BOOL,
            ),
            "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            "WaitForSingleObject": ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
            "TerminateProcess": ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        }
        for name, (arguments, result) in signatures.items():
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = arguments, result

    @staticmethod
    def checked(value):
        if not value:
            raise ctypes.WinError(ctypes.get_last_error())
        return value

    def job(self):
        job = self.checked(self.kernel.CreateJobObjectW(None, None))
        limits = _ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        try:
            self.checked(
                self.kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            )
            return job
        except Exception:
            self.close(job)
            raise

    def process(self, pid):
        # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE
        return self.checked(self.kernel.OpenProcess(0x101001, False, pid))

    def in_job(self, process, job):
        answer = wintypes.BOOL()
        self.checked(self.kernel.IsProcessInJob(process, job, ctypes.byref(answer)))
        return bool(answer.value)

    def alive(self, handle):
        result = self.kernel.WaitForSingleObject(handle, 0)
        if result not in (0, 258):
            raise ctypes.WinError(ctypes.get_last_error())
        return result == 258

    def terminate(self, handle):
        if self.alive(handle):
            self.checked(self.kernel.TerminateProcess(handle, 29))
            if self.kernel.WaitForSingleObject(handle, 5000) != 0:
                raise AssertionError("Owned test process did not exit")

    def close(self, handle):
        if handle:
            self.checked(self.kernel.CloseHandle(handle))


@unittest.skipUnless(ENABLED, "Opt-in requires Windows, PowerShell 7 and VANCE_TEST_SCHEDULER=1")
class WindowsBackgroundTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="vance background test ")
        self.directory = Path(self.temporary.name).resolve()
        self.assertTrue(self.directory.is_relative_to(Path(tempfile.gettempdir()).resolve()))
        self.identity = uuid.uuid4().hex
        self.key_name = "runtime-test-" + self.identity
        self.key_file = Path(os.environ["LOCALAPPDATA"]) / "Vance" / "secrets" / (self.key_name + ".dpapi")
        self.config = self.directory / "pilot config.json"
        self.config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": "state",
                    "google": {"encryption_key_env": KEY_ENV},
                }
            ),
            encoding="utf-8",
        )
        self.handles, self.processes, self.jobs = [], [], []
        self.task_name = None
        self.windows = _WindowsHandles()
        self.addCleanup(self.cleanup_owned_resources)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        self.environment = dict(os.environ)
        self.environment.pop(KEY_ENV, None)
        self.environment.update(
            VANCE_TEST_CONFIG=str(self.config),
            VANCE_TEST_BACKGROUND=str(BACKGROUND),
            VANCE_TEST_LOCAL=str(LOCAL),
            VANCE_TEST_KEY_NAME=self.key_name,
            VANCE_TEST_PORT=str(self.port),
        )
        self.pwsh = PWSH
        resolved = self.ps("[Console]::Write((Get-Process -Id $PID).Path)")
        self.assertEqual(resolved.returncode, 0, resolved.stderr)
        self.pwsh = resolved.stdout.strip()
        self.assertEqual(Path(self.pwsh).name.lower(), "pwsh.exe")
        baseline = self.background("status")
        self.task_name = baseline["scheduler"]["task_name"]
        self.assertFalse(baseline["scheduler"]["installed"])
        self.environment["VANCE_TEST_TASK"] = self.task_name
        self.environment["VANCE_TEST_DESCRIPTION"] = (
            "Vance local runtime v1; current-user manual start; "
            + self.task_name.removeprefix("Vance-Pilot-")
        )
        initialized = self.ps("""
            & $env:VANCE_TEST_LOCAL -Config $env:VANCE_TEST_CONFIG -KeyName $env:VANCE_TEST_KEY_NAME `
                -InitializeGoogleKey -PilotArguments @('doctor')
            exit $LASTEXITCODE
        """)
        self.assertEqual(initialized.returncode, 0, initialized.stderr)
        self.assertTrue(json.loads(initialized.stdout)["google_key_configured"])
        self.assertTrue(self.key_file.is_file())

    def ps(self, command, *, timeout=45):
        return subprocess.run(
            [
                self.pwsh,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-Command",
                command,
            ],
            env=self.environment,
            cwd=self.directory,
            text=True,
            capture_output=True,
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def background(self, action, *, timeout=115):
        # Only fixed test-selected actions are embedded; paths and values remain data.
        self.assertIn(action, {"start", "status", "stop", "remove"})
        result = self.ps(
            f"""
            & $env:VANCE_TEST_BACKGROUND -Action {action} -Config $env:VANCE_TEST_CONFIG `
                -KeyName $env:VANCE_TEST_KEY_NAME -Port ([int]$env:VANCE_TEST_PORT)
            exit $LASTEXITCODE
        """,
            timeout=timeout,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def capture_runtime(self, before):
        runtime = before["runtime"]
        self.assertTrue(runtime["active"])
        self.assertTrue(runtime["ready"])
        pids = [runtime["pid"], *(runtime["children"][role]["pid"] for role in ("web", "worker"))]
        opened = []
        for pid in pids:
            handle = self.windows.process(pid)
            self.handles.append(handle)
            opened.append(handle)
        after = self.background("status")["runtime"]
        self.assertEqual(runtime["instance"], after["instance"])
        self.assertEqual(
            pids, [after["pid"], *(after["children"][role]["pid"] for role in ("web", "worker"))]
        )
        self.assertTrue(all(self.windows.alive(handle) for handle in opened))
        return opened

    def health(self, instance):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            connection.request("GET", "/health")
            response = connection.getresponse()
            value = json.loads(response.read())
            self.assertEqual(response.status, 200)
            self.assertEqual(value["runtime_instance"], instance)
            self.assertTrue(value["worker"]["recent"])
        finally:
            connection.close()

    def assert_stopped(self, status):
        self.assertFalse(status["runtime"]["active"])
        self.assertFalse(status["runtime"]["ready"])
        self.assertFalse(any(status["runtime"]["services_active"].values()))
        self.assertTrue(all(not self.windows.alive(handle) for handle in self.handles))
        self.assertNotIn(status["scheduler"].get("state"), ("Running", "Queued"))

    def cleanup_owned_resources(self):
        # First prevent a failed/gated launcher from registering anything after
        # cleanup's task lookup. The scheduled runtime lives outside these jobs.
        for job in self.jobs:
            self.windows.close(job)
        self.jobs.clear()
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream:
                    stream.close()
        removal_error = None
        if self.task_name and hasattr(self, "environment"):
            try:
                removed = self.background("remove")
                self.assertFalse(removed["scheduler"]["installed"])
            except Exception as exc:
                removal_error = exc
                # Failure cleanup is restricted to the uniquely named task and
                # exact configuration created by this test, never a PID scan.
                fallback = self.ps("""
                    $ErrorActionPreference = 'Stop'
                    $vanceTask = Get-ScheduledTask -TaskName $env:VANCE_TEST_TASK -ErrorAction SilentlyContinue
                    if ($vanceTask) {
                        if ($vanceTask.Description -cne $env:VANCE_TEST_DESCRIPTION -or
                            @($vanceTask.Actions).Count -ne 1 -or
                            -not $vanceTask.Actions[0].Arguments.Contains('-Config "' + $env:VANCE_TEST_CONFIG + '"')) {
                            throw 'Refusing to remove an unowned task'
                        }
                        Disable-ScheduledTask -TaskName $env:VANCE_TEST_TASK | Out-Null
                        Stop-ScheduledTask -TaskName $env:VANCE_TEST_TASK
                        Unregister-ScheduledTask -TaskName $env:VANCE_TEST_TASK -Confirm:$false
                    }
                """)
                if fallback.returncode:
                    removal_error = AssertionError("Exact test task cleanup failed: " + fallback.stderr)
        for handle in self.handles:
            try:
                self.windows.terminate(handle)
            finally:
                self.windows.close(handle)
        self.handles.clear()
        self.assertEqual(self.key_file.name, "runtime-test-" + self.identity + ".dpapi")
        self.key_file.unlink(missing_ok=True)
        if self.task_name:
            digest = self.task_name.removeprefix("Vance-Pilot-")
            self.assertRegex(digest, r"^[a-f0-9]{20}$")
            (Path(os.environ["LOCALAPPDATA"]) / "Vance" / "runtime" / (digest + ".lock")).unlink(
                missing_ok=True
            )
        self.assertTrue(self.directory.is_relative_to(Path(tempfile.gettempdir()).resolve()))
        self.temporary.cleanup()
        if removal_error:
            raise removal_error

    def test_task_survives_launcher_job_closure_and_stops_cleanly(self):
        """An editor-like kill-on-close job must not own the scheduled runtime."""
        gate = self.directory / "gated start.ps1"
        result_file = self.directory / "gated result.json"
        natural_exit = self.directory / "launcher natural exit.txt"
        gate.write_text(
            """
            $ErrorActionPreference = 'Stop'
            if ([Console]::ReadLine() -cne 'start') { exit 90 }
            $vanceOutput = & $env:VANCE_TEST_BACKGROUND -Action start -Config $env:VANCE_TEST_CONFIG `
                -KeyName $env:VANCE_TEST_KEY_NAME -Port ([int]$env:VANCE_TEST_PORT)
            $vanceResult = @{ code = $LASTEXITCODE; output = ($vanceOutput -join "`n") }
            [IO.File]::WriteAllText($env:VANCE_TEST_RESULT, ($vanceResult | ConvertTo-Json -Depth 12))
            [void][Console]::ReadLine()
            [IO.File]::WriteAllText($env:VANCE_TEST_NATURAL_EXIT, 'exited after gate release')
        """,
            encoding="utf-8",
        )
        environment = self.environment | {
            "VANCE_TEST_RESULT": str(result_file),
            "VANCE_TEST_NATURAL_EXIT": str(natural_exit),
        }
        launcher = subprocess.Popen(
            [
                self.pwsh,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-File",
                str(gate),
            ],
            env=environment,
            cwd=self.directory,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.processes.append(launcher)
        job = self.windows.job()
        self.jobs.append(job)
        self.windows.checked(self.windows.kernel.AssignProcessToJobObject(job, int(launcher._handle)))
        self.assertTrue(self.windows.in_job(int(launcher._handle), job))
        launcher.stdin.write("start\n")
        launcher.stdin.flush()
        deadline = time.monotonic() + 45
        while not result_file.exists() and time.monotonic() < deadline:
            self.assertIsNone(launcher.poll(), "Gated launcher exited before completing start")
            time.sleep(0.1)
        self.assertTrue(result_file.is_file(), "Scheduled start did not finish")
        result = json.loads(result_file.read_text(encoding="utf-8-sig"))
        self.assertEqual(result["code"], 0, result["output"])
        started = json.loads(result["output"])
        self.assertTrue(started["scheduler"]["installed"])
        self.assertEqual(started["scheduler"]["state"], "Running")
        runtime = started["runtime"]
        handles = self.capture_runtime(started)
        self.assertTrue((self.directory / "state" / "google" / "google.sqlite").is_file())
        self.assertTrue(all(not self.windows.in_job(handle, job) for handle in handles))
        # A normal duplicate launcher exits, without replacing this instance.
        duplicate = self.background("start")
        self.assertEqual(duplicate["runtime"]["instance"], runtime["instance"])
        self.assertIsNone(launcher.poll())
        self.windows.close(job)
        self.jobs.remove(job)
        launcher.wait(timeout=5)  # Windows job-close termination can use exit code zero.
        self.assertFalse(
            natural_exit.exists(), "Launcher exited naturally instead of being terminated by its job"
        )
        self.assertTrue(all(self.windows.alive(handle) for handle in handles))
        self.health(runtime["instance"])
        after_closure = self.background("status")
        self.assertEqual(after_closure["runtime"]["instance"], runtime["instance"])
        self.assertTrue(after_closure["runtime"]["ready"])
        stopped = self.background("stop")
        self.assert_stopped(stopped)
        self.assertEqual(stopped["scheduler"]["last_result"], 0)
        self.assertTrue(all(child["last_exit"] == 0 for child in stopped["runtime"]["children"].values()))
        self.assertTrue(all(not child["forced_stop"] for child in stopped["runtime"]["children"].values()))
        removed = self.background("remove")
        self.assertFalse(removed["scheduler"]["installed"])

    def test_stop_immediately_after_scheduled_demand_start(self):
        # Retain exactly the normal product action. Demand-start it directly so
        # stop can race startup without start's mutation-control lock being held.
        first = self.background("start")
        self.capture_runtime(first)
        self.assert_stopped(self.background("stop"))
        result = self.ps(
            """
            $ErrorActionPreference = 'Stop'
            Enable-ScheduledTask -TaskName $env:VANCE_TEST_TASK | Out-Null
            Start-ScheduledTask -TaskName $env:VANCE_TEST_TASK
            $vanceStartingState = [string](Get-ScheduledTask -TaskName $env:VANCE_TEST_TASK).State
            $vanceBefore = & (Join-Path (Split-Path (Split-Path $env:VANCE_TEST_BACKGROUND)) '.venv\Scripts\python.exe') `
                -m imperium.pilot.cli --config $env:VANCE_TEST_CONFIG runtime-status
            $vanceStopped = & $env:VANCE_TEST_BACKGROUND -Action stop -Config $env:VANCE_TEST_CONFIG `
                -KeyName $env:VANCE_TEST_KEY_NAME -Port ([int]$env:VANCE_TEST_PORT)
            $vanceCode = $LASTEXITCODE
            @{ starting_task_state = $vanceStartingState;
               before = (($vanceBefore -join "`n") | ConvertFrom-Json);
               after = (($vanceStopped -join "`n") | ConvertFrom-Json) } | ConvertTo-Json -Depth 12
            exit $vanceCode
        """,
            timeout=115,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        values = json.loads(result.stdout)
        self.assertEqual(values["starting_task_state"], "Running")
        # Startup can finish before the observation on a fast host. The contract
        # is identical in both phases: stop must wait for the scheduled action
        # and services, without a late supervisor appearing after it succeeds.
        self.assert_stopped(values["after"])
        # A second external status call must not observe a late-starting service.
        self.assert_stopped(self.background("status"))


if __name__ == "__main__":
    unittest.main()
