"""Loopback tests for the assistant's reduced native inference surface."""

import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import select
import threading
import unittest

from imperium.pilot.model_gateway import ModelGateway
from imperium.pilot.reasoning import _stream_local, Cancellation


APP_KEY = "app-fixture"
NATIVE_KEY = "native-fixture"


class ModelGatewayTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.cancellable = False
        self.native_received = threading.Event()
        self.native_disconnected = threading.Event()
        fixture = self

        class Native(BaseHTTPRequestHandler):
            def do_GET(self):
                fixture.calls.append((self.path, self.headers.get("Authorization")))
                value = {
                    "/health": {"status": "ok", "other": "private fixture"},
                    "/v1/models": {"data": [{"id": "test-model", "unneeded": "private fixture"}]},
                    "/slots": [{"is_processing": False, "prompt": "private fixture"}],
                }[self.path]
                body = json.dumps(value).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fixture.calls.append((self.path, self.headers.get("Authorization"), json.loads(body)))
                fixture.native_received.set()
                if fixture.cancellable:
                    self.connection.settimeout(2)
                    if self.rfile.read(1) == b"":
                        fixture.native_disconnected.set()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                values = [
                    {"choices": [{"delta": {"content": '{"reply":"fixture","action":null}'}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                    {"usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18}},
                ]
                for value in values:
                    self.wfile.write(b"data: " + json.dumps(value).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *_):
                pass

        native = ThreadingHTTPServer(("127.0.0.1", 0), Native)
        native.daemon_threads = True
        self.start_server(native)
        self.gateway = ModelGateway(0, APP_KEY, NATIVE_KEY, "test-model")
        self.gateway.native_port = native.server_port
        self.gateway.cache_state = "restored"
        self.start_server(self.gateway)

    def start_server(self, server):
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()

        def cleanup():
            server.shutdown()
            thread.join(2)
            server.server_close()

        self.addCleanup(cleanup)

    def request(self, method, path, *, key=APP_KEY, body=None, headers=None):
        request_headers = dict(headers or {})
        if key:
            request_headers["Authorization"] = "Bearer " + key
        connection = http.client.HTTPConnection("127.0.0.1", self.gateway.server_port, timeout=3)
        try:
            connection.request(method, path, body, headers=request_headers)
            with connection.getresponse() as response:
                return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_only_exact_routes_forward_with_separate_key_and_public_slot_state(self):
        for method, path, key, status in (
            ("GET", "/health", None, 401),
            ("GET", "/health", NATIVE_KEY, 401),
            ("POST", "/slots/0?action=save", APP_KEY, 404),
            ("POST", "/slots/0?action=restore", APP_KEY, 404),
            ("POST", "/slots/0?action=erase", APP_KEY, 404),
            ("POST", "/v1/chat/completions?other=1", APP_KEY, 404),
            ("GET", "/metrics", APP_KEY, 404),
        ):
            with self.subTest(path=path, status=status):
                self.assertEqual(self.request(method, path, key=key)[0], status)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.request("GET", "/health"), (200, {"status": "ok", "startup_cache": "restored"}))
        self.assertEqual(self.request("GET", "/slots"), (200, [{"is_processing": False}]))
        self.assertEqual(self.request("GET", "/v1/models"), (200, {"data": [{"id": "test-model"}]}))
        self.assertEqual([auth for _, auth in self.calls], ["Bearer " + NATIVE_KEY] * 3)

    def test_existing_sse_parser_keeps_usage_and_never_shares_the_app_key(self):
        response = _stream_local(
            f"http://127.0.0.1:{self.gateway.server_port}/v1/chat/completions",
            {"model": "test-model"},
            {"Authorization": "Bearer " + APP_KEY, "Content-Type": "application/json"},
            3,
            Cancellation(),
        )
        parsed = json.loads(response.body)
        self.assertEqual(parsed["usage"]["total_tokens"], 18)
        self.assertEqual(
            json.loads(parsed["choices"][0]["message"]["content"]), {"reply": "fixture", "action": None}
        )
        self.assertEqual(self.calls[0][0:2], ("/v1/chat/completions", "Bearer " + NATIVE_KEY))
        self.assertTrue(self.calls[0][2]["stream"])
        self.assertEqual(
            self.request("POST", "/v1/chat/completions", body=b"{}", headers={"Content-Type": "text/plain"})[
                0
            ],
            400,
        )
        self.assertEqual(len(self.calls), 1)

    def test_wrong_content_type_is_rejected_after_its_bounded_body_arrives(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.gateway.server_port, timeout=3)
        try:
            connection.putrequest("POST", "/v1/chat/completions")
            connection.putheader("Authorization", "Bearer " + APP_KEY)
            connection.putheader("Content-Type", "text/plain")
            connection.putheader("Content-Length", "2")
            connection.endheaders()
            ready, _, _ = select.select([connection.sock], [], [], 0.5)
            self.assertEqual(ready, [])
            connection.send(b"{}")
            with connection.getresponse() as response:
                self.assertEqual(response.status, 400)
                self.assertEqual(json.loads(response.read()), {"error": "invalid-request-body"})
        finally:
            connection.close()
        self.assertEqual(self.calls, [])

    def test_disconnect_reaches_native_during_prefill(self):
        self.cancellable = True
        client = http.client.HTTPConnection("127.0.0.1", self.gateway.server_port, timeout=3)
        try:
            client.request(
                "POST",
                "/v1/chat/completions",
                "{}",
                headers={"Authorization": "Bearer " + APP_KEY, "Content-Type": "application/json"},
            )
            self.assertTrue(self.native_received.wait(1))
        finally:
            client.close()
        self.assertTrue(self.native_disconnected.wait(1))
