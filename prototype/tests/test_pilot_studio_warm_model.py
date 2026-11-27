"""Warm lease protocol over actual loopback HTTP and Windows file locks/DPAPI.

The provider is a disposable synthetic native model, not a real Qwen load.
"""

from contextlib import suppress
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from uuid import uuid4

from imperium.pilot import studio_warm_model as warm
from imperium.pilot.model_runtime import model_health
from imperium.pilot.supervision import RuntimeLock


NATIVE_KEY = "nativefixture" + "x" * 35
ALIAS = "vance-local"


def request(port, key, method="GET", path="/health", body=None, *, timeout=3):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request(
            method,
            path,
            None if body is None else json.dumps(body),
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
            },
        )
        with connection.getresponse() as response:
            return response.status, response.read()
    finally:
        connection.close()


def closed(port):
    with socket.socket() as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def until(check, seconds=8):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.04)
    return False


def config_at(folder, port):
    return {
        "version": 1,
        "state_directory": str(folder),
        "reasoning": {
            "endpoint": f"http://127.0.0.1:{port}/v1/chat/completions",
            "model": ALIAS,
            "api_key_env": "VANCE_LOCAL_MODEL_KEY",
            "local_runtime": {
                "executable": str(folder / "fixture.exe"),
                "model_file": str(folder / "fixture.gguf"),
                "executable_sha256": "1" * 64,
                "model_sha256": "2" * 64,
                "threads": 6,
                "context_size": 4096,
            },
        },
    }


class NativeFixture:
    def __init__(self):
        self.cache = []
        self.erase_count = 0
        self.fail_reset = False
        self.processing = False
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def send_json(self, status, value):
                data = json.dumps(value).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                with suppress(OSError):
                    self.wfile.write(data)

            def _auth(self):
                if self.headers.get("Authorization") != "Bearer " + NATIVE_KEY:
                    self.send_json(401, {"error": "unauthorized"})
                    return False
                outer.requests.append((self.command, self.path))
                return True

            def do_GET(self):
                if not self._auth():
                    return
                if self.path == "/health":
                    return self.send_json(200, {"status": "ok"})
                if self.path == "/v1/models":
                    return self.send_json(200, {"data": [{"id": ALIAS}]})
                if self.path == "/slots":
                    return self.send_json(200, [{"id": 0, "is_processing": outer.processing}])
                self.send_json(404, {})

            def do_POST(self):
                if not self._auth():
                    return
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                if self.path == "/slots/0?action=erase":
                    if outer.processing:
                        return self.send_json(503, {})
                    outer.erase_count += 1
                    count = len(outer.cache)
                    outer.cache.clear()
                    return self.send_json(200, {"id_slot": 1 if outer.fail_reset else 0, "n_erased": count})
                if self.path != "/v1/chat/completions":
                    return self.send_json(404, {})
                outer.cache.append(body["messages"][0]["content"])
                outer.processing = True
                try:
                    if body.get("stream"):
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream")
                        self.end_headers()
                        # Write until the gateway closes this fixture transport.
                        for _ in range(100):
                            self.wfile.write(b"data: fixture\n\n" * 64)
                            self.wfile.flush()
                            time.sleep(0.025)
                    else:
                        self.send_json(200, {"choices": [{"message": {"content": "fixture-only"}}]})
                except OSError:
                    pass
                finally:
                    outer.processing = False

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class FakeWarmHost:
    def __init__(self, root):
        self.root = root
        root.mkdir()
        self.instance = uuid4().hex
        (root / self.instance).mkdir()
        self.native = NativeFixture()
        self.config = config_at(root, self.native.port)
        self.recipe = warm.recipe_fingerprint(self.config)
        self.stop = threading.Event()
        self.alive = True
        self.lock = RuntimeLock(root / "supervisor.lock")
        assert self.lock.claim()
        self.broker = warm.WarmBroker(
            root,
            self.instance,
            self.recipe,
            time.time() + 3600,
            self.native.port,
            NATIVE_KEY,
            ALIAS,
            healthy=lambda: (
                self.alive
                and model_health(self.config, environment={"VANCE_LOCAL_MODEL_KEY": NATIVE_KEY})["ready"]
            ),
            alive=lambda: self.alive,
            reset=lambda: warm.erase_native_slot(
                self.config, NATIVE_KEY, stop=self.stop, alive=lambda: self.alive
            ),
        )
        self.error = None
        self.broker.publish("ready")

        def run():
            try:
                while not self.stop.wait(0.05):
                    if warm._read(root / self.instance / "stop.json") == {"instance": self.instance}:
                        break
                    if not self.broker.tick():
                        break
            except BaseException as exc:
                self.error = exc
            finally:
                try:
                    self.broker.retire(reset=False)
                finally:
                    self.lock.close()

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join(8)
        self.native.close()
        assert not self.thread.is_alive()
        if self.error is not None:
            raise self.error

    def lease(self):
        return warm.WarmLease(self.root, self.recipe, 1, timeout=6)


@unittest.skipUnless(sys.platform == "win32", "real Windows DPAPI and locks")
class StudioWarmModelTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "warm"

    def host(self):
        host = FakeWarmHost(self.root)
        self.addCleanup(host.close)
        return host

    def test_dpapi_transient_key_bound_to_instance_and_lease(self):
        key = secrets.token_urlsafe(36)
        instance, lease = uuid4().hex, uuid4().hex
        sealed = warm.seal_key(key, instance, lease)
        self.assertNotIn(key, sealed)
        self.assertEqual(warm.open_key(sealed, instance, lease), key)
        with self.assertRaises(warm.WarmModelError):
            warm.open_key(sealed, instance, uuid4().hex)

    def test_two_joins_same_native_fresh_keys_and_erased_previous_context(self):
        host = self.host()
        native_port = host.native.port
        first = host.lease()
        self.addCleanup(first.close, wait=False)
        first_port, first_key = first.port, first.key
        self.assertIsNone(first.poll())
        self.assertEqual(request(first_port, first_key)[0], 200)
        status = warm.warm_status(self.root)
        self.assertNotIn(first_key, json.dumps(status))
        self.assertNotIn(NATIVE_KEY, json.dumps(status))
        raw = (self.root / host.instance / "request.json").read_text()
        self.assertNotIn(first_key, raw)
        self.assertNotIn(NATIVE_KEY, raw)
        with self.assertRaisesRegex(warm.WarmModelError, "already-leased"):
            host.lease()
        body = {"messages": [{"role": "user", "content": "FIRST CONTEXT FIXTURE"}]}
        self.assertEqual(request(first_port, first_key, "POST", "/v1/chat/completions", body)[0], 200)
        self.assertEqual(host.native.cache, ["FIRST CONTEXT FIXTURE"])
        self.assertEqual(request(first_port, first_key, "POST", "/slots/0?action=erase", {})[0], 404)
        self.assertEqual(host.native.erase_count, 0)
        self.assertTrue(first.close())
        self.assertTrue(closed(first_port))
        self.assertEqual(host.native.cache, [])
        self.assertEqual(host.native.erase_count, 1)
        second = host.lease()
        self.addCleanup(second.close, wait=False)
        self.assertNotEqual(second.key, first_key)
        self.assertEqual(request(second.port, first_key)[0], 401)
        self.assertEqual(host.native.cache, [])
        self.assertEqual(
            request(
                second.port,
                second.key,
                "POST",
                "/v1/chat/completions",
                {
                    "messages": [{"role": "user", "content": "SECOND CONTEXT FIXTURE"}],
                },
            )[0],
            200,
        )
        self.assertEqual(host.native.cache, ["SECOND CONTEXT FIXTURE"])
        self.assertTrue(second.close())
        self.assertEqual(host.native.cache, [])
        self.assertEqual(host.native.erase_count, 2)
        self.assertEqual(host.native.port, native_port)
        self.assertFalse(closed(native_port))

    def test_abrupt_join_process_loss_retires_gateway_and_erases_slot(self):
        host = self.host()
        script = (
            "import os,sys,http.client,json; from pathlib import Path; "
            "from imperium.pilot.studio_warm_model import WarmLease; "
            "l=WarmLease(Path(sys.argv[1]),sys.argv[2],1); "
            "c=http.client.HTTPConnection('127.0.0.1',l.port,timeout=3); "
            "c.request('POST','/v1/chat/completions',json.dumps({'messages':[{'role':'user','content':'CRASHED CONTEXT'}]}),"
            "{'Content-Type':'application/json','Authorization':'Bearer '+l.key}); "
            "assert c.getresponse().status==200; os._exit(0)"
        )
        process = subprocess.run(
            [sys.executable, "-c", script, str(self.root), host.recipe], timeout=15, capture_output=True
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stdout, b"")
        self.assertTrue(
            until(
                lambda: host.native.erase_count == 1 and warm.warm_status(self.root).get("phase") == "ready"
            )
        )
        self.assertEqual(host.native.cache, [])
        self.assertFalse((self.root / host.instance / "request.json").exists())
        second = host.lease()
        self.addCleanup(second.close, wait=False)
        self.assertTrue(second.close())

    def test_revoke_inflight_stream_before_next_join(self):
        host = self.host()
        lease = host.lease()
        self.addCleanup(lease.close, wait=False)
        connection = http.client.HTTPConnection("127.0.0.1", lease.port, timeout=3)
        self.addCleanup(connection.close)
        connection.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(
                {
                    "messages": [{"role": "user", "content": "INTERRUPTED FIXTURE"}],
                    "stream": True,
                }
            ),
            headers={"Authorization": "Bearer " + lease.key, "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        self.addCleanup(response.close)
        self.assertEqual(response.status, 200)
        self.assertTrue(host.native.processing)
        old_port = lease.port
        self.assertTrue(lease.close())
        self.assertTrue(closed(old_port))
        self.assertFalse(host.native.processing)
        self.assertEqual(host.native.cache, [])
        self.assertEqual(host.native.erase_count, 1)
        second = host.lease()
        self.addCleanup(second.close, wait=False)
        self.assertTrue(second.close())

    def test_unverified_reset_stops_host_and_never_admits_new_lease(self):
        host = self.host()
        lease = host.lease()
        self.addCleanup(lease.close, wait=False)
        port = lease.port
        host.native.fail_reset = True
        self.assertFalse(lease.close())
        self.assertTrue(until(lambda: not warm.warm_host_active(self.root)))
        self.assertTrue(closed(port))
        self.assertTrue(host.broker.fault)
        with self.assertRaisesRegex(warm.WarmModelError, "not-ready"):
            host.lease()

    def test_recipe_and_stale_heartbeat_stop_are_instance_bound(self):
        host = self.host()
        with self.assertRaisesRegex(warm.WarmModelError, "recipe-mismatch"):
            warm.WarmLease(self.root, "a" * 64, 1)
        lease = host.lease()
        self.addCleanup(lease.close, wait=False)
        host.alive = False
        self.assertTrue(until(lambda: lease.poll() is not None))
        self.assertTrue(until(lambda: closed(lease.port)))
        self.assertTrue(until(lambda: not warm.warm_host_active(self.root)))

        # A stale descriptor cannot be reused, even with a held active lock.
        lock = RuntimeLock(self.root / "supervisor.lock")
        self.assertTrue(lock.claim())
        try:
            snapshot = {
                "instance": host.instance,
                "recipe": host.recipe,
                "phase": "ready",
                "updated_at": time.time() - 10,
                "expires_at": time.time() + 3600,
                "last_released": None,
            }
            warm._write(self.root / "status.json", snapshot)
            self.assertFalse(warm.warm_status(self.root)["fresh"])
            with self.assertRaisesRegex(warm.WarmModelError, "not-ready"):
                warm.WarmLease(self.root, host.recipe, 1)
            self.assertTrue(warm.request_host_stop(self.root))
            self.assertEqual(warm._read(self.root / host.instance / "stop.json"), {"instance": host.instance})
        finally:
            lock.close()


if __name__ == "__main__":
    unittest.main()
