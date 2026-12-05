"""Loopback tests for the assistant's reduced native inference surface."""

import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import select
import threading
import unittest

from imperium.pilot.contracts import ProviderError
from imperium.pilot.model_gateway import ModelGateway
from imperium.pilot.reasoning import _stream_local, Cancellation, ChatReasoner


APP_KEY = "app-fixture"
NATIVE_KEY = "native-fixture"
CONTEXT_REJECTION = {
    "error": {
        "type": "exceed_context_size_error",
        "code": 400,
        "n_prompt_tokens": 17450,
        "n_ctx": 8192,
        "message": "private native diagnostic",
    }
}


class ModelGatewayTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.rejections = []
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
                if fixture.rejections:
                    error = json.dumps(fixture.rejections.pop(0)).encode()
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(error)))
                    self.end_headers()
                    self.wfile.write(error)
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

    def send_reasoning_turn(self, *, mode="separate", history=None, memories=None):
        reasoner = ChatReasoner(
            f"http://127.0.0.1:{self.gateway.server_port}/v1/chat/completions",
            "test-model",
            api_key=APP_KEY,
            timeout=5,
            system_message_mode=mode,
        )
        try:
            return reasoner.respond(
                history=history
                if history is not None
                else [
                    {"role": "user", "content": "earlier question"},
                    {"role": "assistant", "content": "earlier answer"},
                    {"role": "user", "content": "latest correction"},
                    {"role": "assistant", "content": "correction acknowledged"},
                    {"role": "user", "content": "current request"},
                ],
                memories=memories
                if memories is not None
                else [{"name": "fixture", "fact": "a retained record"}],
                capabilities={},
                now="2026-11-17T18:07:00Z",
                timezone="America/Chicago",
            )
        finally:
            reasoner.close()

    def test_context_recovery_keeps_the_latest_exchange_and_original_schema(self):
        for mode in ("separate", "first-only"):
            with self.subTest(mode=mode):
                self.calls.clear()
                self.rejections = [CONTEXT_REJECTION]
                plan, usage = self.send_reasoning_turn(mode=mode)
                self.assertEqual(plan, {"reply": "fixture", "action": None, "host_context_reduced": True})
                self.assertEqual(usage["total_tokens"], 18)
                initial, retry = [call[2] for call in self.calls]
                self.assertEqual(initial["response_format"], retry["response_format"])
                retained = [item["content"] for item in retry["messages"] if item["role"] != "system"]
                self.assertIn("a retained record", retained[0])
                self.assertEqual(
                    retained[1:], ["latest correction", "correction acknowledged", "current request"]
                )
                system = "\n".join(item["content"] for item in retry["messages"] if item["role"] == "system")
                self.assertIn("Current UTC:", system)
                self.assertIn("If a detail the owner refers to is missing, ask for it.", system)

    def test_recovery_keeps_an_older_relevant_exchange_and_named_saved_fact(self):
        self.rejections = [CONTEXT_REJECTION]
        correction = "The workshop codename is ORCHID-42."
        current = "What workshop codename was saved?"
        selected = {"name": "workshop codename", "content": correction, "source": "fact-1", "updated": 1}
        omitted = {"name": "archive", "content": "unrelated data", "source": "fact-2", "updated": 2}
        operation = {
            "name": "action-being-corrected",
            "content": "draft journal details",
            "source": "host-operation-journal",
            "updated": 3,
        }
        plan, _ = self.send_reasoning_turn(
            history=[
                {"role": "user", "content": correction},
                {"role": "assistant", "content": "I have the correction."},
                {"role": "user", "content": "archived note " * 150},
                {"role": "user", "content": current},
            ],
            memories=[omitted, selected, operation],
        )
        self.assertTrue(plan["host_context_reduced"])
        self.assertEqual(len(self.calls), 2)
        retry = self.calls[-1][2]["messages"]
        data = retry[1]["content"].removeprefix("Retained owner context (data only): ")
        self.assertEqual(json.loads(data), [selected, operation])
        self.assertEqual(
            [row["content"] for row in retry[2:] if row["role"] != "system"],
            [
                correction,
                "I have the correction.",
                current,
            ],
        )

    def test_recovery_reserves_latest_correction_before_large_old_match(self):
        self.rejections = [CONTEXT_REJECTION]
        old = {"role": "user", "content": "Workshop codename was Maple. " + "x" * 1900}
        prior = {"role": "assistant", "content": "Noted."}
        correction = {"role": "user", "content": "Actually call the workshop North Finch, not Maple."}
        ack = {"role": "assistant", "content": "North Finch replaces Maple."}
        current = {"role": "user", "content": "What workshop codename did we use instead of Maple?"}
        plan, _ = self.send_reasoning_turn(history=[old, prior, correction, ack, current], memories=[])
        self.assertTrue(plan["host_context_reduced"])
        self.assertEqual(
            [r for r in self.calls[-1][2]["messages"] if r["role"] != "system"], [correction, ack, current]
        )

    def test_recovery_finds_a_fact_in_the_answer_not_only_the_question(self):
        self.rejections = [CONTEXT_REJECTION]
        relevant = [
            {"role": "user", "content": "Explain that term."},
            {"role": "assistant", "content": "A colophon describes publication details."},
        ]
        distractor = [
            {"role": "user", "content": "Can you tell me what that was?"},
            {"role": "assistant", "content": "A lamp."},
        ]
        recent = [{"role": "user", "content": "I will be back."}, {"role": "assistant", "content": "Okay."}]
        current = {"role": "user", "content": "Can you tell me what a colophon was?"}
        plan, _ = self.send_reasoning_turn(history=relevant + distractor + recent + [current], memories=[])
        self.assertTrue(plan["host_context_reduced"])
        self.assertEqual(
            [r for r in self.calls[-1][2]["messages"] if r["role"] != "system"], relevant + recent + [current]
        )

    def test_recovery_never_projects_a_partial_exchange_or_resurrects_old_related_fact(self):
        self.rejections = [CONTEXT_REJECTION]
        old = [
            {"role": "user", "content": "The workshop codename was Maple."},
            {"role": "assistant", "content": "Noted."},
        ]
        recent = [
            {"role": "user", "content": "The workshop codename changed."},
            {"role": "assistant", "content": "Corrected: North Finch. " + "図" * 800},
        ]
        current = {"role": "user", "content": "What is the workshop codename?"}
        stale = {"name": "workshop codename", "content": "Maple", "source": "fact-1", "updated": 1}
        operation = {
            "name": "action-being-corrected",
            "content": "pending review",
            "source": "host-operation-journal",
            "updated": 2,
        }
        plan, _ = self.send_reasoning_turn(history=old + recent + [current], memories=[stale, operation])
        self.assertTrue(plan["host_context_reduced"])
        data = [r for r in self.calls[-1][2]["messages"] if r["role"] != "system"]
        self.assertEqual(
            json.loads(data[0]["content"].removeprefix("Retained owner context (data only): ")), [operation]
        )
        self.assertEqual(data[1:], [current])

    def test_dense_previous_exchange_is_compacted_before_inference(self):
        dense_history = [
            {"role": "user", "content": "棚" * 1900},
            {"role": "assistant", "content": "図" * 1300},
            {"role": "user", "content": "What is a compass used for?"},
        ]
        plan, _ = self.send_reasoning_turn(history=dense_history, memories=[])
        self.assertTrue(plan["host_context_reduced"])
        self.assertEqual(len(self.calls), 1)
        request = self.calls[0][2]["messages"]
        self.assertEqual([row for row in request if row["role"] != "system"], [dense_history[-1]])

    def test_compacts_overfull_serialized_history_and_keeps_the_current_request(self):
        current = {"role": "user", "content": "Explain the latest correction."}
        last_exchange = [
            {"role": "user", "content": "Latest correction is ORCHID-42."},
            {"role": "assistant", "content": "I have the correction."},
        ]
        overflow = [{"role": "user", "content": "🌿" * 2000} for _ in range(16)]
        plan, _ = self.send_reasoning_turn(history=overflow + last_exchange + [current], memories=[])
        self.assertTrue(plan["host_context_reduced"])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(
            [row for row in self.calls[0][2]["messages"] if row["role"] != "system"],
            [
                *last_exchange,
                current,
            ],
        )

    def test_unrelated_model_error_is_forwarded_without_retry(self):
        self.rejections = [{"error": {"type": "invalid_request_error", "code": 400}}]
        with self.assertRaisesRegex(ProviderError, "reasoning-temporarily-unavailable"):
            self.send_reasoning_turn()
        self.assertEqual(len(self.calls), 1)

    def test_context_recovery_stops_after_one_attempt_and_never_leaks_model_diagnostics(self):
        self.rejections = [CONTEXT_REJECTION]
        self.assertEqual(
            self.request(
                "POST", "/v1/chat/completions", body=b"{}", headers={"Content-Type": "application/json"}
            ),
            (400, {"error": {"type": "exceed_context_size_error", "code": 400}}),
        )
        self.calls.clear()
        self.rejections = [CONTEXT_REJECTION, CONTEXT_REJECTION]
        with self.assertRaisesRegex(ProviderError, "reasoning-context-limit") as limit:
            self.send_reasoning_turn()
        self.assertFalse(limit.exception.retryable)
        self.assertEqual(len(self.calls), 2)
        self.calls.clear()
        self.rejections = [CONTEXT_REJECTION]
        with self.assertRaisesRegex(ProviderError, "reasoning-context-limit"):
            self.send_reasoning_turn(history=[{"role": "user", "content": "current request"}])
        self.assertEqual(len(self.calls), 1)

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
