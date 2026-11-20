"""Real local process/socket lifecycle checks; no providers or scheduled tasks.

Each runtime uses temporary empty-account configuration. Destructive checks use
retained handles for children advertised by this test's live supervisor, never
process IDs copied from stale runtime state.
"""

import base64
import ctypes
import http.client
import json
import os
from pathlib import Path
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest.mock import patch
from xml.etree import ElementTree

from imperium.pilot.config import read_config
from imperium.pilot.lifecycle import run_web
from imperium.pilot.store import Store, utc
from imperium.pilot.supervision import RuntimeLock, runtime_directory, runtime_status, stop_runtime


REPO = Path(__file__).resolve().parents[2]


def unused_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def eventually(predicate, *, timeout=12, description="condition"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for {description}")


def listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.15):
            return True
    except OSError:
        return False


def interpreter_environment():
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(REPO / "prototype")
    executable = sys.executable
    if os.name == "nt" and sys.executable != sys._base_executable:
        # Match CPython's multiprocessing launcher: retain the venv while the
        # Popen handle identifies the interpreter, not its redirector process.
        executable = sys._base_executable
        environment["__PYVENV_LAUNCHER__"] = sys.executable
    return executable, environment


class ProcessHandle:
    """Keep OS identity stable between ownership verification and termination."""

    def __init__(self, pid):
        self.pid, self.handle = pid, None
        if os.name == "nt":
            from ctypes import wintypes

            self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            self.kernel.OpenProcess.restype = wintypes.HANDLE
            self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            self.kernel.WaitForSingleObject.restype = wintypes.DWORD
            self.kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
            self.kernel.TerminateProcess.restype = wintypes.BOOL
            self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            self.kernel.CloseHandle.restype = wintypes.BOOL
            self.handle = self.kernel.OpenProcess(0x100001, False, pid)  # SYNCHRONIZE | TERMINATE
            if not self.handle:
                raise ctypes.WinError(ctypes.get_last_error())
        elif hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
            self.handle = os.pidfd_open(pid)
        else:
            raise unittest.SkipTest("Retained child process handles require Windows or Linux pidfd")

    def alive(self):
        if os.name == "nt":
            result = self.kernel.WaitForSingleObject(self.handle, 0)
            if result not in (0, 258):
                raise ctypes.WinError(ctypes.get_last_error())
            return result == 258
        return not select.select([self.handle], [], [], 0)[0]

    def kill(self):
        if self.alive():
            if os.name == "nt":
                if not self.kernel.TerminateProcess(self.handle, 23):
                    raise ctypes.WinError(ctypes.get_last_error())
            else:
                signal.pidfd_send_signal(self.handle, signal.SIGKILL)

    def close(self):
        if self.handle is not None:
            if os.name == "nt":
                self.kernel.CloseHandle(self.handle)
            else:
                os.close(self.handle)
            self.handle = None


@unittest.skipUnless(
    os.name == "nt" or hasattr(os, "pidfd_open"), "Windows or Linux process handles required"
)
class RuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="vance supervision test ")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.config = self.directory / "pilot config.json"
        self.config.write_text(json.dumps({"version": 1, "state_directory": "state"}), encoding="utf-8")
        self.runtime = runtime_directory(read_config(self.config))
        self.processes, self.handles, self.logs = [], [], []
        self.addCleanup(self.cleanup_processes)

    def launch(self, *arguments, stdin=subprocess.DEVNULL):
        output = (self.directory / f"process-{len(self.processes)}.log").open("wb")
        self.logs.append(output)
        executable, environment = interpreter_environment()
        process = subprocess.Popen(
            [executable, "-m", "imperium.pilot.cli", "--config", str(self.config), *arguments],
            cwd=self.directory,
            env=environment,
            stdin=stdin,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        self.processes.append(process)
        if process.stdin is not None:
            self.addCleanup(process.stdin.close)
        return process

    def current_handle(self, supervisor, role):
        before = runtime_status(self.runtime)
        self.assertIsNone(supervisor.poll())
        self.assertEqual(before.get("pid"), supervisor.pid)
        self.assertTrue(before["active"])
        self.assertTrue(before["children"][role]["running"])
        pid = before["children"][role]["pid"]
        handle = ProcessHandle(pid)
        self.handles.append(handle)
        after = runtime_status(self.runtime)
        self.assertIsNone(supervisor.poll())
        self.assertEqual(after.get("instance"), before["instance"])
        self.assertEqual(after["children"][role]["pid"], pid)
        self.assertTrue(after["children"][role]["running"])
        self.assertTrue(handle.alive())
        return handle

    def start(self, port=None):
        port = unused_port() if port is None else port
        supervisor = self.launch("runtime-run", "--port", str(port))

        def ready():
            if supervisor.poll() is not None:
                self.fail(f"Supervisor exited during startup with {supervisor.returncode}")
            status = runtime_status(self.runtime)
            return status if status.get("ready") and status.get("pid") == supervisor.pid else None

        status = eventually(ready, description="real web and worker readiness")
        handles = {role: self.current_handle(supervisor, role) for role in ("web", "worker")}
        return supervisor, port, status, handles

    def health(self, port):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            connection.request("GET", "/health")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            return json.loads(response.read())
        finally:
            connection.close()

    def test_bandwidth_voice_ingress_shares_the_managed_web_lifecycle(self):
        with socket.socket() as web, socket.socket() as voice:
            web.bind(("127.0.0.1", 0))
            voice.bind(("127.0.0.1", 0))
            web_port, voice_port = web.getsockname()[1], voice.getsockname()[1]
        account, owner, number = "1234567", "+13125550101", "+13125550102"
        voice_application = "12345678-1234-1234-1234-123456789abc"
        voice_origin = "https://voice.example.test"
        store = Store(self.directory / "state" / "pilot.sqlite3")
        store.register("owner", owner, number, account, "America/Chicago", sms_provider="bandwidth")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.grant("owner", "voice.inbound", {}, time.time() + 600)
        self.config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": "state",
                    "public_base_url": "https://text.example.test",
                    "bandwidth": {
                        "owner": {
                            "account_id": account,
                            "application_id": "87654321-1234-1234-1234-123456789abc",
                            "client_id_env": "FIXTURE_BW_ID",
                            "client_secret_env": "FIXTURE_BW_SECRET",
                            "callback_username_env": "FIXTURE_BW_SMS_USER",
                            "callback_password_env": "FIXTURE_BW_SMS_KEY",
                        }
                    },
                    "voice": {
                        "bandwidth_ingress": {"account": "owner", "port": voice_port},
                        "accounts": {
                            "owner": {
                                "provider": "bandwidth",
                                "enabled": True,
                                "application_id": voice_application,
                                "public_base_url": voice_origin,
                                "callback_username_env": "FIXTURE_BW_VOICE_USER",
                                "callback_password_env": "FIXTURE_BW_VOICE_KEY",
                            }
                        },
                    },
                }
            ),
            encoding="utf-8",
        )
        secret = "fixture-dedicated-voice-password"
        with patch.dict(
            os.environ,
            {
                "FIXTURE_BW_ID": "fixture-id",
                "FIXTURE_BW_SECRET": "fixture-secret",
                "FIXTURE_BW_SMS_USER": "sms-fixture",
                "FIXTURE_BW_SMS_KEY": "fixture-sms-password-123456789000",
                "FIXTURE_BW_VOICE_USER": "voice-fixture",
                "FIXTURE_BW_VOICE_KEY": secret,
            },
        ):
            supervisor, _, status, handles = self.start(web_port)

        def request(method, path, event=None, *, authorized=False):
            credentials = base64.b64encode(f"voice-fixture:{secret}".encode()).decode()
            headers = {"Content-Type": "application/json"}
            if authorized:
                headers["Authorization"] = "Basic " + credentials
            connection = http.client.HTTPConnection("127.0.0.1", voice_port, timeout=2)
            try:
                connection.request(method, path, None if event is None else json.dumps(event), headers)
                response = connection.getresponse()
                return response.status, response.read()
            finally:
                connection.close()

        notice = {
            "eventType": "initiate",
            "eventTime": utc(time.time()),
            "accountId": account,
            "applicationId": voice_application,
            "from": owner,
            "to": number,
            "direction": "inbound",
            "callId": "c-95ac8d6e-1a31c52e-b38f-4198-93c1-51633ec68f8d",
        }
        initiate = "/voice/bandwidth/initiate"
        close = "/voice/bandwidth/disconnect"
        for path in ("/health", "/v1/chat/completions", "/sms/owner/bandwidth", "/voice/inbound"):
            self.assertEqual(request("POST", path, notice, authorized=True), (404, b""))
        self.assertEqual(request("GET", "/health"), (404, b""))
        self.assertEqual(self.health(web_port)["runtime_instance"], status["instance"])
        self.assertEqual(request("POST", initiate, notice), (403, b""))
        code, body = request("POST", initiate, notice, authorized=True)
        self.assertEqual(code, 200)
        self.assertTrue(ElementTree.fromstring(body).find("Gather").get("gatherUrl").startswith(voice_origin))
        self.assertEqual(
            request("POST", close, notice | {"eventType": "disconnect"}, authorized=True), (204, b"")
        )
        handles["web"].kill()

        def restarted():
            data = runtime_status(self.runtime)
            return (
                data.get("ready") and data["children"]["web"].get("restarts") == 1 and listening(voice_port)
            )

        eventually(restarted, description="both managed listeners after web restart")
        code, body = request("POST", initiate, notice, authorized=True)
        self.assertEqual(code, 200)
        self.assertEqual([element.tag for element in ElementTree.fromstring(body)], ["Hangup"])
        self.assertTrue(stop_runtime(self.runtime, timeout=10)["stop_complete"])
        self.assertEqual(supervisor.wait(timeout=5), 0)
        self.assertFalse(listening(web_port))
        self.assertFalse(listening(voice_port))

    def cleanup_processes(self):
        # Capture only children still advertised by one of our live Popen objects.
        status = runtime_status(self.runtime)
        owner = next((p for p in self.processes if p.pid == status.get("pid") and p.poll() is None), None)
        if owner is not None:
            for role, child in status.get("children", {}).items():
                if child.get("running"):
                    try:
                        self.current_handle(owner, role)
                    except (AssertionError, OSError):
                        pass  # Child exited while it was being observed.
            stop_runtime(self.runtime, timeout=8)
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
        deadline = time.monotonic() + 5
        while any(handle.alive() for handle in self.handles) and time.monotonic() < deadline:
            time.sleep(0.05)
        for handle in self.handles:
            handle.kill()
        for handle in self.handles:
            try:
                eventually(lambda: not handle.alive(), timeout=5, description="owned process termination")
            finally:
                handle.close()
        for output in self.logs:
            output.close()

    def test_real_readiness_duplicate_run_and_clean_stop(self):
        self.runtime.mkdir(parents=True)
        (self.runtime / "stop.json").write_text(json.dumps({"instance": uuid.uuid4().hex}), encoding="utf-8")
        supervisor, port, status, handles = self.start()
        health = self.health(port)
        self.assertEqual(health["runtime_instance"], status["instance"])
        self.assertTrue(health["worker"]["recent"])
        self.assertEqual(health["live_acceptance"], "unverified")
        self.assertEqual(status["state"], "running")
        self.assertTrue(
            all(
                status["health"][name]
                for name in ("web", "worker_heartbeat_recent", "worker_heartbeat_current")
            )
        )
        self.assertIsNone(status["health"]["model"])
        self.assertEqual(status["readiness_scope"], "web-worker-only")

        duplicate = self.launch("runtime-run", "--port", str(unused_port()))
        self.assertEqual(duplicate.wait(timeout=8), 2)
        after = runtime_status(self.runtime)
        self.assertEqual(after["instance"], status["instance"])
        self.assertEqual(after["children"], status["children"])
        self.assertTrue(all(handle.alive() for handle in handles.values()))

        stopped = stop_runtime(self.runtime, timeout=10)
        self.assertTrue(stopped["stop_complete"])
        self.assertEqual(supervisor.wait(timeout=5), 0)
        self.assertFalse(stopped["active"])
        self.assertFalse(stopped["ready"])
        self.assertEqual(stopped["state"], "stopped")
        self.assertTrue(all(not child["running"] for child in stopped["children"].values()))
        self.assertTrue(all(child["last_exit"] == 0 for child in stopped["children"].values()))
        self.assertTrue(all(not child["forced_stop"] for child in stopped["children"].values()))
        self.assertTrue(all(not handle.alive() for handle in handles.values()))
        self.assertFalse(listening(port))

    def test_worker_crash_restarts_without_replacing_web(self):
        supervisor, port, before, handles = self.start()
        previous_heartbeat = self.health(port)["worker"]["last_seen"]
        handles["worker"].kill()

        def recovered():
            status = runtime_status(self.runtime)
            worker = status.get("children", {}).get("worker", {})
            if status.get("ready") and worker.get("restarts") == 1 and worker.get("running"):
                if self.health(port)["worker"]["last_seen"] > previous_heartbeat:
                    return status
            return None

        after = eventually(recovered, description="worker replacement and fresh heartbeat")
        replacement = self.current_handle(supervisor, "worker")
        self.assertTrue(replacement.alive())
        self.assertFalse(handles["worker"].alive())
        self.assertTrue(handles["web"].alive())
        self.assertEqual(after["instance"], before["instance"])
        self.assertEqual(after["children"]["web"]["pid"], before["children"]["web"]["pid"])
        self.assertEqual(after["children"]["web"]["restarts"], 0)
        self.assertNotEqual(after["children"]["worker"]["last_exit"], 0)

    def test_occupied_port_exhausts_restart_budget_visibly(self):
        with socket.socket() as occupied:
            if os.name == "nt":
                occupied.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            port = occupied.getsockname()[1]
            supervisor = self.launch("runtime-run", "--port", str(port))

            def exhausted():
                status = runtime_status(self.runtime)
                web = status.get("children", {}).get("web", {})
                return status if web.get("failed") else None

            status = eventually(exhausted, timeout=25, description="bounded web restart budget")
            self.assertIsNone(supervisor.poll())
            self.assertTrue(status["active"])
            self.assertEqual(status["state"], "degraded")
            self.assertFalse(status["ready"])
            self.assertFalse(status["health"]["web"])
            self.assertEqual(status["children"]["web"]["restarts"], 3)
            self.assertEqual(status["children"]["web"]["last_exit"], 2)
            self.assertFalse(status["children"]["web"]["running"])
            self.assertTrue(self.current_handle(supervisor, "worker").alive())
            events = [json.loads(line) for line in (self.runtime / "events.log").read_text().splitlines()]
            failures = [item for item in events if item["event"] == "exited" and item["role"] == "web"]
            self.assertEqual(len(failures), 4)
            self.assertFalse(failures[-1]["retry"])

    def test_supervisor_death_closes_child_pipes_and_releases_roles(self):
        supervisor, port, before, handles = self.start()
        supervisor.kill()  # Actual Popen handle owned by this test.
        supervisor.wait(timeout=5)
        eventually(
            lambda: all(not handle.alive() for handle in handles.values()),
            description="children to stop after supervisor EOF",
        )
        self.assertFalse(listening(port))
        status = runtime_status(self.runtime)
        self.assertFalse(status["active"])
        self.assertFalse(status["ready"])
        self.assertEqual(status["state"], "not-running")

        replacement, _, restarted, _ = self.start(port)
        self.assertNotEqual(restarted["instance"], before["instance"])
        self.assertIsNone(replacement.poll())

    def test_stop_never_uses_untrusted_saved_pids(self):
        executable, environment = interpreter_environment()
        unrelated = subprocess.Popen(
            [executable, "-c", "import sys; sys.stdin.buffer.read()"],
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        self.processes.append(unrelated)
        self.addCleanup(unrelated.stdin.close)
        lock = RuntimeLock(self.runtime / "supervisor.lock")
        self.assertTrue(lock.acquire())
        self.addCleanup(lock.close)
        (self.runtime / "status.json").write_text(
            json.dumps(
                {
                    "instance": uuid.uuid4().hex,
                    "pid": unrelated.pid,
                    "state": "running",
                    "ready": True,
                    "updated_at": time.time(),
                    "children": {"web": {"pid": unrelated.pid, "running": True}},
                }
            ),
            encoding="utf-8",
        )
        result = stop_runtime(self.runtime, timeout=0.2)
        self.assertFalse(result["stop_complete"])
        self.assertEqual(result["reason"], "stop-timeout")
        self.assertIsNone(unrelated.poll())
        lock.close()
        result = stop_runtime(self.runtime, timeout=0.2)
        self.assertTrue(result["stop_complete"])
        self.assertEqual(result["state"], "not-running")
        self.assertFalse(result["ready"])
        self.assertIsNone(unrelated.poll())

    def test_supervised_short_commands_exit_while_owner_pipe_remains_open(self):
        worker = self.launch("worker", "--supervised", "--once", stdin=subprocess.PIPE)
        self.assertEqual(worker.wait(timeout=5), 0)
        self.assertFalse(worker.stdin.closed)
        with socket.socket() as occupied:
            if os.name == "nt":
                occupied.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            web = self.launch(
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(occupied.getsockname()[1]),
                "--supervised",
                stdin=subprocess.PIPE,
            )
            self.assertEqual(web.wait(timeout=5), 2)
            self.assertFalse(web.stdin.closed)

    def test_stop_waits_for_child_role_after_supervisor_is_gone(self):
        role = RuntimeLock(self.runtime / "web.lock")
        self.assertTrue(role.acquire())
        self.addCleanup(role.close)
        waiting = stop_runtime(self.runtime, timeout=0.2)
        self.assertFalse(waiting["stop_complete"])
        self.assertEqual(waiting["state"], "draining")
        self.assertTrue(waiting["services_active"]["web"])
        finished, result = threading.Event(), []

        def stop():
            result.append(stop_runtime(self.runtime, timeout=3))
            finished.set()

        thread = threading.Thread(target=stop, daemon=True)
        thread.start()
        self.assertFalse(finished.wait(0.2), "Stop claimed completion while a child still owned its role")
        role.close()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertTrue(result[0]["stop_complete"])
        self.assertFalse(any(result[0]["services_active"].values()))

    def test_replacement_waits_for_old_child_without_consuming_restart_budget(self):
        role = RuntimeLock(self.runtime / "web.lock")
        self.assertTrue(role.acquire())
        self.addCleanup(role.close)
        port = unused_port()
        supervisor = self.launch("runtime-run", "--port", str(port))

        def waiting():
            status = runtime_status(self.runtime)
            children = status.get("children", {})
            return status if children.get("worker", {}).get("running") else None

        status = eventually(waiting, description="supervisor waiting for old web role")
        self.assertFalse(status["ready"])
        self.assertIsNone(status["children"]["web"]["pid"])
        self.assertEqual(status["children"]["web"]["restarts"], 0)
        self.assertFalse(status["children"]["web"]["failed"])
        role.close()
        ready = eventually(
            lambda: value if (value := runtime_status(self.runtime)).get("ready") else None,
            description="replacement after role release",
        )
        self.assertEqual(ready["children"]["web"]["restarts"], 0)
        self.assertTrue(self.current_handle(supervisor, "web").alive())


class WebDrainTests(unittest.TestCase):
    def test_conflicting_dedicated_port_releases_private_listener(self):
        stop = threading.Event()
        stop.set()
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            voice_port = occupied.getsockname()[1]
            private_port = unused_port()

            def application(environ, start_response):
                raise AssertionError("A partially started server handled a request.")

            with self.assertRaisesRegex(ValueError, "invalid-dedicated-ingress-port"):
                run_web(application, "127.0.0.1", private_port, stop, ingress=(application, private_port))
            with self.assertRaises(OSError):
                run_web(application, "127.0.0.1", private_port, stop, ingress=(application, voice_port))
            self.assertFalse(listening(private_port))
            self.assertTrue(listening(voice_port))

    @unittest.skipUnless(os.name == "nt", "Windows socket ownership semantics")
    def test_windows_listener_cannot_share_an_existing_or_owned_port(self):
        def application(environ, start_response):
            start_response("200 OK", [("Content-Length", "2")])
            return [b"ok"]

        with socket.socket() as foreign:
            foreign.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            foreign.bind(("127.0.0.1", 0))
            foreign.listen()
            already_stopped = threading.Event()
            already_stopped.set()
            with self.assertRaises(OSError):
                run_web(application, "127.0.0.1", foreign.getsockname()[1], already_stopped)

        port, stop, result, thread = self.launch_web(application)
        with socket.socket() as contender:
            contender.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with self.assertRaises(OSError):
                contender.bind(("127.0.0.1", port))
        stop.set()
        thread.join(timeout=5)
        self.assertEqual(result, [True])

    def launch_web(self, application, *, ingress=None, port=None):
        port, stop, result = unused_port() if port is None else port, threading.Event(), []

        def serve():
            try:
                result.append(run_web(application, "127.0.0.1", port, stop, drain_seconds=3, ingress=ingress))
            except BaseException as exc:
                result.append(exc)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()

        def cleanup():
            stop.set()
            thread.join(timeout=6)
            self.assertFalse(thread.is_alive(), "Web event loop leaked after cleanup")

        self.addCleanup(cleanup)
        eventually(lambda: listening(port) or result, description="loopback listener")
        self.assertEqual(result, [])
        return port, stop, result, thread

    def test_private_health_responds_during_ingress_load_and_shutdown_drains_both(self):
        entered, release = threading.Barrier(3), threading.Event()
        body = b"fixture-voice-response\n" * 16384

        def private(environ, start_response):
            start_response("200 OK", [("Content-Length", "2")])
            return [b"ok"]

        def ingress(environ, start_response):
            entered.wait(timeout=4)
            if not release.wait(6):
                raise RuntimeError("An accepted ingress request did not drain.")
            start_response("200 OK", [("Content-Length", str(len(body)))])
            return [body]

        with socket.socket() as web, socket.socket() as callbacks:
            web.bind(("127.0.0.1", 0))
            callbacks.bind(("127.0.0.1", 0))
            private_port, ingress_port = web.getsockname()[1], callbacks.getsockname()[1]
        port, stop, result, thread = self.launch_web(
            private, ingress=(ingress, ingress_port), port=private_port
        )
        self.addCleanup(release.set)
        eventually(lambda: listening(ingress_port), description="dedicated ingress listener")
        connections = [http.client.HTTPConnection("127.0.0.1", ingress_port, timeout=5) for _ in range(2)]
        for connection in connections:
            self.addCleanup(connection.close)
            connection.request("POST", "/fixture")
        entered.wait(timeout=4)
        health = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        self.addCleanup(health.close)
        health.request("GET", "/health")
        response = health.getresponse()
        self.assertEqual((response.status, response.read()), (200, b"ok"))
        stop.set()
        eventually(
            lambda: not listening(port) and not listening(ingress_port),
            description="both listeners to stop accepting",
        )
        self.assertTrue(thread.is_alive())
        release.set()
        for connection in connections:
            response = connection.getresponse()
            self.assertEqual((response.status, response.read()), (200, body))
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [True])

    def test_stop_drains_active_request_and_complete_response(self):
        entered, release = threading.Event(), threading.Event()
        body = b"completed-response\n" * 32768  # Exceeds Waitress's immediate socket buffer.

        def application(environ, start_response):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("Test request was not released")
            start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", str(len(body)))])
            return [body]

        port, stop, result, thread = self.launch_web(application)
        self.addCleanup(release.set)
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self.addCleanup(connection.close)
        connection.request("GET", "/slow")
        self.assertTrue(entered.wait(3))
        stop.set()
        eventually(lambda: not listening(port), description="listener to stop accepting")
        self.assertTrue(thread.is_alive(), "Server exited before accepted request completed")
        release.set()
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.read(), body)
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [True])
        self.assertFalse(listening(port))

    def test_incomplete_request_does_not_hold_shutdown_open(self):
        calls = []

        def application(environ, start_response):
            calls.append(environ["PATH_INFO"])
            start_response("200 OK", [("Content-Length", "0")])
            return []

        port, stop, result, thread = self.launch_web(application)
        with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
            connection.sendall(b"GET /incomplete HTTP/1.1\r\nHost: localhost\r\n")
            stop.set()
            thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [True])
        self.assertEqual(calls, [])

    def test_disconnected_request_still_drains_active_application(self):
        entered, release = threading.Event(), threading.Event()
        disconnected = []
        body = b"x" * (8 * 1024 * 1024)

        def application(environ, start_response):
            disconnected.append(environ["waitress.client_disconnected"])
            write = start_response("200 OK", [("Content-Length", str(len(body)))])
            write(body)
            entered.set()
            if not release.wait(5):
                raise RuntimeError("Test application was not released")
            return []

        port, stop, result, thread = self.launch_web(application)
        self.addCleanup(release.set)
        with socket.create_connection(("127.0.0.1", port), timeout=3) as connection:
            connection.sendall(b"GET /stream HTTP/1.1\r\nHost: localhost\r\n\r\n")
            self.assertTrue(connection.recv(4096))
            self.assertTrue(entered.wait(3))
            # A real connection reset makes Waitress remove its channel even
            # though the WSGI application still owns a dispatcher thread.
            linger = struct.pack("hh" if os.name == "nt" else "ii", 1, 0)
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
        eventually(lambda: disconnected[0](), description="Waitress to observe the client reset")
        stop.set()
        # Outlast Waitress's short dispatcher shutdown timeout: merely entering
        # that shutdown path must not masquerade as draining the application.
        thread.join(timeout=1.5)
        self.assertTrue(thread.is_alive(), "Disconnected active application was abandoned during stop")
        release.set()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [True])

    def test_foreign_or_malformed_health_never_claims_readiness(self):
        from imperium.pilot.supervision import _health

        instance = uuid.uuid4().hex
        payloads = [
            [],
            {"runtime_instance": "other", "worker": {"recent": True}},
            {"runtime_instance": instance, "worker": []},
        ]

        def application(environ, start_response):
            body = json.dumps(payloads.pop(0)).encode()
            start_response(
                "200 OK", [("Content-Type", "application/json"), ("Content-Length", str(len(body)))]
            )
            return [body]

        port, _, _, _ = self.launch_web(application)
        for _ in range(3):
            self.assertFalse(all(_health(port, instance).values()))


if __name__ == "__main__":
    unittest.main()
