"""A disposable native child plus descendant; no browser or provider required."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from studio_fixture_process import _WindowsOwned, owned_process


@unittest.skipUnless(os.name == "nt", "Windows child-job accounting test")
class OwnedFixtureProcessTests(unittest.TestCase):
    def test_owned_root_and_grandchild_closed_without_touching_unrelated_child(self):
        with TemporaryDirectory(prefix="vance-fixture-process-test-") as folder:
            marker = Path(folder) / "child.json"
            program = """import json, os, pathlib, subprocess, sys, time
child=subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])
pathlib.Path(sys.argv[1]).write_text(json.dumps({'root':os.getpid(),'descendant':child.pid}))
time.sleep(120)
"""
            outside = subprocess.Popen(
                [sys._base_executable, "-c", "import time; time.sleep(120)"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            owned = None
            report = None
            try:
                owned = owned_process([sys._base_executable, "-c", program, str(marker)])
                deadline = time.monotonic() + 10
                while not marker.is_file() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(marker.is_file(), "owned child never wrote fixture marker")
                pids = json.loads(marker.read_text())
                self.assertNotEqual(pids["root"], pids["descendant"])
                self.assertGreaterEqual(owned.counts()["active"], 2)
                report = owned.close()
                owned = None
                self.assertEqual(report["mechanism"], "windows-child-job")
                self.assertTrue(report["verified_closed"])
                self.assertEqual(report["after"]["active"], 0)
                self.assertGreaterEqual(report["after"]["total"], 2)
                self.assertIsNone(outside.poll(), "unrelated synthetic process was terminated")
            finally:
                if owned is not None:
                    owned.close()
                if outside.poll() is None:
                    outside.terminate()
                outside.wait(timeout=5)

    def test_invalid_executable_fails_before_any_fixture_process(self):
        with TemporaryDirectory(prefix="vance-fixture-invalid-") as folder:
            with self.assertRaises(OSError):
                owned_process([str(Path(folder) / "not-a-real.exe")])

    def test_graceful_wait_reports_natural_exit_without_forced_job_termination(self):
        owned = owned_process([sys._base_executable, "-c", "import time; time.sleep(.25)"])
        report = owned.close(graceful_wait=True)
        self.assertTrue(report["verified_closed"])
        self.assertEqual(report["after"]["active"], 0)
        self.assertEqual(report["root_wait"], 0)
        self.assertEqual(report["root_exit_code"], 0)
        self.assertGreater(report["root_creation_filetime"], 0)
        self.assertGreaterEqual(report["root_exit_filetime"], report["root_creation_filetime"])
        self.assertFalse(report["forced_job_termination"])


class BrowserStartupBoundaryTests(unittest.TestCase):
    def test_owned_port_file_must_be_complete_and_valid(self):
        from test_voice_studio_workflow import _startup_devtools_port

        with TemporaryDirectory() as folder:
            port_file = Path(folder) / "DevToolsActivePort"
            self.assertIsNone(_startup_devtools_port(port_file))
            with patch.object(Path, "open", side_effect=PermissionError("transient writer lock")):
                self.assertIsNone(_startup_devtools_port(port_file))
            for malformed in (
                b"",
                b"12345\n",
                b"-1\n/devtools/browser/01234567-0123-0123-0123-0123456789ab\n",
                b"65536\n/devtools/browser/01234567-0123-0123-0123-0123456789ab\n",
                b"12345\nhttps://example.test/session\n",
                b"12345\n/devtools/browser/partial",
                b"\xff\n",
                b"0" * 1025,
            ):
                port_file.write_bytes(malformed)
                self.assertIsNone(_startup_devtools_port(port_file))
            port_file.write_bytes(b"12345\n/devtools/browser/01234567-0123-0123-0123-0123456789ab\n")
            self.assertEqual(_startup_devtools_port(port_file), 12345)


class WindowsClosureSignalBoundaryTests(unittest.TestCase):
    """Exit status can precede completed process termination on the owned handle."""

    @staticmethod
    def fixture(counts, waits):
        fixture = object.__new__(_WindowsOwned)
        fixture.root = 12
        fixture.counts = Mock(side_effect=counts)
        fixture.kernel = Mock()
        fixture.kernel.WaitForSingleObject.side_effect = waits

        def exited_status(_handle, result):
            result._obj.value = 0
            return True

        fixture.kernel.GetExitCodeProcess.side_effect = exited_status

        def process_times(_handle, creation, exit_time, _kernel_time, _user_time):
            creation._obj.dwHighDateTime = 10
            creation._obj.dwLowDateTime = 20
            exit_time._obj.dwHighDateTime = 10
            exit_time._obj.dwLowDateTime = 21
            return True

        fixture.kernel.GetProcessTimes.side_effect = process_times
        return fixture

    def test_exit_zero_empty_job_unsignalled_root_remains_unverified(self):
        fixture = self.fixture([{"total": 11, "active": 0}], [258])
        report = {}
        self.assertFalse(fixture._await_closed(report, 0))
        self.assertEqual(report["after"]["active"], 0)
        self.assertEqual(report["root_wait"], 258)
        self.assertEqual(report["root_exit_code"], 0)
        self.assertGreater(report["root_creation_filetime"], 0)
        self.assertIsNone(report["root_exit_filetime"])
        self.assertGreater(report["root_empty_job_before_signal"]["undefined_raw_exit_filetime"], 0)
        self.assertEqual(report["root_exit_status_before_signal"], report["root_empty_job_before_signal"])

    def test_await_requires_both_root_signal_and_empty_job(self):
        fixture = self.fixture(
            [{"total": 11, "active": 2}, {"total": 11, "active": 1}, {"total": 11, "active": 0}],
            [258, 0, 0],
        )
        report = {}
        with patch("studio_fixture_process.time.sleep"):
            self.assertTrue(fixture._await_closed(report, 1))
        self.assertEqual(fixture.kernel.WaitForSingleObject.call_count, 3)
        self.assertEqual(report["after"]["active"], 0)
        self.assertEqual(report["root_wait"], 0)
        self.assertGreater(report["root_exit_filetime"], report["root_creation_filetime"])
        self.assertEqual(report["root_exit_status_before_signal"]["job_active"], 2)
        self.assertNotIn("root_empty_job_before_signal", report)

    def test_optional_times_error_does_not_change_strict_signal_gate(self):
        for wait, verified in ((258, False), (0, True)):
            fixture = self.fixture([{"total": 11, "active": 0}], [wait])
            fixture.kernel.GetProcessTimes.side_effect = None
            fixture.kernel.GetProcessTimes.return_value = False
            report = {}
            with patch("studio_fixture_process.ctypes.get_last_error", return_value=5, create=True):
                self.assertIs(fixture._await_closed(report, 0), verified)
            self.assertEqual(report["root_process_times_error"], 5)
            self.assertIsNone(report["root_exit_filetime"])


class BrowserCleanupBoundaryTests(unittest.TestCase):
    def test_preserve_body_error_and_record_cleanup_failure(self):
        from test_voice_studio_workflow import _owned_browser_profile

        with TemporaryDirectory() as folder:
            output = Path(folder)
            fixture = Mock(pid=1234)
            fixture.close_report = {
                "root_pid": 1234,
                "verified_closed": False,
                "after": {"active": 0},
                "root_wait": 258,
            }
            fixture.close.side_effect = TimeoutError("cleanup failed")
            with (
                patch("test_voice_studio_workflow.owned_process", return_value=fixture),
                patch("test_voice_studio_workflow._request_browser_close", return_value="sent"),
                self.assertRaisesRegex(ValueError, "original body error") as error,
            ):
                with _owned_browser_profile("fixture-chrome.exe", output, "vance-close-fixture-"):
                    raise ValueError("original body error")
            self.assertIn("cleanup also failed", error.exception.__notes__[0])
            marker = json.loads(next(output.glob("browser-ownership-*.json")).read_text())
            self.assertEqual(marker["body_state"], "failed")
            self.assertEqual(marker["state"], "cleanup-unverified")
            self.assertEqual(marker["root_wait"], 258)
            fixture.close.assert_called_once_with(graceful_wait=True)

    def test_successful_body_unverified_cleanup_fails_fixture(self):
        from test_voice_studio_workflow import _owned_browser_profile

        with TemporaryDirectory() as folder:
            output = Path(folder)
            fixture = Mock(pid=1234)
            fixture.close_report = {"root_pid": 1234, "verified_closed": False}
            fixture.close.side_effect = TimeoutError("cleanup failed")
            with (
                patch("test_voice_studio_workflow.owned_process", return_value=fixture),
                patch(
                    "test_voice_studio_workflow._request_browser_close", return_value="endpoint-unavailable"
                ),
                self.assertRaisesRegex(TimeoutError, "cleanup failed"),
            ):
                with _owned_browser_profile("fixture-chrome.exe", output, "vance-close-fixture-"):
                    pass
            marker = json.loads(next(output.glob("browser-ownership-*.json")).read_text())
            self.assertEqual(marker["body_state"], "completed")
            self.assertEqual(marker["state"], "cleanup-unverified")
            fixture.close.assert_called_once_with(graceful_wait=False)

    def test_graceful_close_refuses_unrelated_endpoint(self):
        from test_voice_studio_workflow import _request_browser_close

        with TemporaryDirectory() as folder, patch("test_voice_studio_workflow.connect") as connect:
            profile = Path(folder)
            self.assertEqual(_request_browser_close(profile), "endpoint-unavailable")
            (profile / "DevToolsActivePort").write_text("1234\nws://external.invalid/devtools/browser/no\n")
            self.assertEqual(_request_browser_close(profile), "invalid-endpoint")
            connect.assert_not_called()
