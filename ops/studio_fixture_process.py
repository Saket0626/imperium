"""Own one disposable browser process tree, never search/kill other browsers."""

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import signal
import subprocess
import time


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_longlong),
        ("job_time", ctypes.c_longlong),
        ("flags", wintypes.DWORD),
        ("minimum", ctypes.c_size_t),
        ("maximum", ctypes.c_size_t),
        ("active", wintypes.DWORD),
        ("affinity", ctypes.c_size_t),
        ("priority", wintypes.DWORD),
        ("scheduling", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("basic", _BasicLimits),
        ("io", ctypes.c_ulonglong * 6),
        ("process_memory", ctypes.c_size_t),
        ("job_memory", ctypes.c_size_t),
        ("peak_process", ctypes.c_size_t),
        ("peak_job", ctypes.c_size_t),
    ]


class _Accounting(ctypes.Structure):
    _fields_ = [
        ("user_time", ctypes.c_longlong),
        ("kernel_time", ctypes.c_longlong),
        ("period_user_time", ctypes.c_longlong),
        ("period_kernel_time", ctypes.c_longlong),
        ("faults", wintypes.DWORD),
        ("total_processes", wintypes.DWORD),
        ("active_processes", wintypes.DWORD),
        ("terminated_processes", wintypes.DWORD),
    ]


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("reserved", wintypes.LPWSTR),
        ("desktop", wintypes.LPWSTR),
        ("title", wintypes.LPWSTR),
        *[
            (name, wintypes.DWORD)
            for name in ("x", "y", "x_size", "y_size", "x_chars", "y_chars", "fill", "flags")
        ],
        ("show", wintypes.WORD),
        ("reserved_size", wintypes.WORD),
        ("reserved_bytes", ctypes.POINTER(ctypes.c_ubyte)),
        ("stdin", wintypes.HANDLE),
        ("stdout", wintypes.HANDLE),
        ("stderr", wintypes.HANDLE),
    ]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [
        ("process", wintypes.HANDLE),
        ("thread", wintypes.HANDLE),
        ("pid", wintypes.DWORD),
        ("thread_id", wintypes.DWORD),
    ]


class _WindowsOwned:
    """An unnamed, child-only kill-on-close job, attached before any code runs."""

    def __init__(self, command):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, args, result in (
            ("CreateJobObjectW", [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            (
                "SetInformationJobObject",
                [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD],
                wintypes.BOOL,
            ),
            (
                "QueryInformationJobObject",
                [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p],
                wintypes.BOOL,
            ),
            ("AssignProcessToJobObject", [wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            (
                "CreateProcessW",
                [
                    wintypes.LPCWSTR,
                    wintypes.LPWSTR,
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                    wintypes.BOOL,
                    wintypes.DWORD,
                    ctypes.c_void_p,
                    wintypes.LPCWSTR,
                    ctypes.POINTER(_StartupInfo),
                    ctypes.POINTER(_ProcessInfo),
                ],
                wintypes.BOOL,
            ),
            ("ResumeThread", [wintypes.HANDLE], wintypes.DWORD),
            ("TerminateProcess", [wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            ("TerminateJobObject", [wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            ("GetExitCodeProcess", [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            (
                "GetProcessTimes",
                [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4,
                wintypes.BOOL,
            ),
            ("WaitForSingleObject", [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
            ("CloseHandle", [wintypes.HANDLE], wintypes.BOOL),
        ):
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = args, result
        self.job = self.kernel.CreateJobObjectW(None, None)
        self.root = None
        self.pid = None
        if not self.job:
            raise ctypes.WinError(ctypes.get_last_error())
        info = _ProcessInfo()
        try:
            limits = _ExtendedLimits()
            limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            self._require(
                self.kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            )
            startup = _StartupInfo()
            startup.size = ctypes.sizeof(startup)
            cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(x) for x in command]))
            # Do not inherit handles; create suspended so Chrome cannot create
            # escaping descendants before the exact process enters our job.
            self._require(
                self.kernel.CreateProcessW(
                    str(Path(command[0])),
                    cmdline,
                    None,
                    None,
                    False,
                    0x4 | 0x08000000,
                    None,
                    None,
                    ctypes.byref(startup),
                    ctypes.byref(info),
                )
            )
            self.root, self.pid = info.process, int(info.pid)
            self._require(self.kernel.AssignProcessToJobObject(self.job, self.root))
            if self.kernel.ResumeThread(info.thread) == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            # Even job-assignment failure leaves only our suspended child;
            # terminate that exact handle, not a process name or reused PID.
            if self.root:
                self.kernel.TerminateProcess(self.root, 1)
                self.kernel.WaitForSingleObject(self.root, 3000)
                self.kernel.CloseHandle(self.root)
                self.root = None
            self.kernel.CloseHandle(self.job)
            self.job = None
            raise
        finally:
            if info.thread:
                self.kernel.CloseHandle(info.thread)

    @staticmethod
    def _require(value):
        if not value:
            raise ctypes.WinError(ctypes.get_last_error())

    def counts(self):
        info = _Accounting()
        self._require(
            self.kernel.QueryInformationJobObject(self.job, 1, ctypes.byref(info), ctypes.sizeof(info), None)
        )
        return {"total": int(info.total_processes), "active": int(info.active_processes)}

    def _observe_root_times(self, report, wait):
        """Record timing on the exact owned handle, not a PID lookup.

        The exit FILETIME is undefined until the process terminates. Preserve
        unsignalled exit status as a diagnostic, never as closure authority.
        A timing-query error cannot turn a timeout into a successful close or
        invalidate a signalled root and empty job.
        """
        creation, exit_time, kernel_time, user_time = [wintypes.FILETIME() for _ in range(4)]
        times = self.kernel.GetProcessTimes(
            self.root, *map(ctypes.byref, (creation, exit_time, kernel_time, user_time))
        )
        raw_exit = None
        if times:
            report["root_creation_filetime"] = (int(creation.dwHighDateTime) << 32) | int(
                creation.dwLowDateTime
            )
            raw_exit = (int(exit_time.dwHighDateTime) << 32) | int(exit_time.dwLowDateTime)
        else:
            report["root_process_times_error"] = ctypes.get_last_error()
        report["root_exit_filetime"] = raw_exit if wait == 0 else None
        if wait == 258:
            observation = {
                "job_active": report["after"]["active"],
                "root_wait": wait,
                "root_exit_code": report["root_exit_code"],
                "undefined_raw_exit_filetime": raw_exit,
            }
            if report["root_exit_code"] != 259:
                report.setdefault("root_exit_status_before_signal", observation)
            if report["after"]["active"] == 0:
                report.setdefault("root_empty_job_before_signal", observation)

    def _await_closed(self, report, seconds):
        deadline = time.monotonic() + seconds
        while True:
            report["after"] = self.counts()
            wait = int(self.kernel.WaitForSingleObject(self.root, 100))
            report["root_wait"] = wait
            if wait == 0xFFFFFFFF:
                report["root_wait_error"] = ctypes.get_last_error()
                raise ctypes.WinError(report["root_wait_error"])
            exit_code = wintypes.DWORD()
            self._require(self.kernel.GetExitCodeProcess(self.root, ctypes.byref(exit_code)))
            report["root_exit_code"] = int(exit_code.value)
            self._observe_root_times(report, wait)
            if report["after"]["active"] == 0 and wait == 0:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)

    def close(self, *, graceful_wait=False):
        report = self.close_report = {
            "mechanism": "windows-child-job",
            "root_pid": self.pid,
            "verified_closed": False,
            "forced_job_termination": False,
        }
        try:
            report["before"] = self.counts()
            # Chrome may have kernel I/O and nested sandbox processes in
            # flight. Give an explicit Browser.close request time to let
            # Chromium finish naturally, rather than forcing every process
            # down mid-write. A bounded job termination remains the fallback.
            if graceful_wait and self._await_closed(report, 12):
                report["verified_closed"] = True
                return report
            if self.counts()["active"]:
                report["forced_job_termination"] = True
                self._require(self.kernel.TerminateJobObject(self.job, 0))
            if not self._await_closed(report, 25):
                raise TimeoutError("owned browser job did not close")
            report["verified_closed"] = True
            return report
        finally:
            # Armed job close is a second fail-closed boundary if accounting
            # or explicit termination failed. Never disarm a live job.
            if self.job:
                self.kernel.CloseHandle(self.job)
                self.job = None
            if self.root:
                self.kernel.CloseHandle(self.root)
                self.root = None


class _PosixOwned:
    """A new process group dedicated to the disposable fixture on POSIX."""

    def __init__(self, command):
        self.process = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
        )
        self.pid = self.process.pid

    def close(self, *, graceful_wait=False):
        report = self.close_report = {
            "mechanism": "posix-process-group",
            "root_pid": self.pid,
            "verified_closed": False,
        }
        try:
            if graceful_wait:
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline:
                    self.process.poll()
                    try:
                        os.killpg(self.pid, 0)
                    except ProcessLookupError:
                        report["verified_closed"] = True
                        return report
                    time.sleep(0.05)
            for signum, timeout in ((signal.SIGTERM, 3), (signal.SIGKILL, 5)):
                try:
                    os.killpg(self.pid, signum)
                except ProcessLookupError:
                    break
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    self.process.poll()
                    try:
                        os.killpg(self.pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.05)
                else:
                    continue
                break
            self.process.wait(timeout=3)
            try:
                os.killpg(self.pid, 0)
            except ProcessLookupError:
                report["verified_closed"] = True
            if not report["verified_closed"]:
                raise TimeoutError("owned browser group did not close")
            return report
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(timeout=3)


def owned_process(command):
    """Start one child only; safe failure if a Windows child-only job is unavailable."""
    return _WindowsOwned(command) if os.name == "nt" else _PosixOwned(command)
