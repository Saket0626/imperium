"""Actual loopback drip/header faults exercise the shared owned HTTP transport."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
import unittest

from imperium.pilot.contracts import ProviderError
from imperium.pilot.reasoning import ChatReasoner


class DeadlineTests(unittest.TestCase):
    def setUp(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                text = data["messages"][-1]["content"]
                if text == "headers-delay":
                    time.sleep(0.7)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if text == "headers-delay":
                    time.sleep(0.7)
                content = json.dumps({"action": None, "reply": "A fixture reply."})
                telemetry = {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 250,
                        "completion_tokens": 12,
                        "total_tokens": 262,
                        "prompt_tokens_details": {"cached_tokens": 200},
                    },
                    "timings": {"prompt_n": 50, "prompt_ms": 125.5, "predicted_ms": 240.0},
                    "private_context": "Never copy this field into metrics.",
                }
                if text == "bad-telemetry":
                    telemetry["usage"]["prompt_tokens_details"]["cached_tokens"] = 251
                    telemetry["timings"] = {"prompt_n": True, "prompt_ms": "NaN", "predicted_ms": -1}
                packet = (
                    b"data: "
                    + json.dumps(
                        {"choices": [{"delta": {"content": content}, "finish_reason": "stop"}]}
                    ).encode()
                    + b"\n\ndata: "
                    + json.dumps(telemetry).encode()
                    + b"\n\ndata: [DONE]\n\n"
                )
                try:
                    size = 1 if text == "drip" else 7
                    for start in range(0, len(packet), size):
                        self.wfile.write(packet[start : start + size])
                        self.wfile.flush()
                        if text == "drip":
                            time.sleep(0.04)
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def ask(self, text, metrics):
        reasoner = ChatReasoner(
            f"http://127.0.0.1:{self.server.server_port}/v1/chat/completions", "fixture", timeout=1
        )
        self.addCleanup(reasoner.close)
        return reasoner.respond(
            history=[{"role": "user", "content": text}],
            memories=[],
            capabilities={},
            now="2026-11-17T18:07:00Z",
            timezone="UTC",
            metrics=metrics,
        )

    def test_fragmented_default_sms_transport_validates_whole_plan(self):
        metrics = {}
        plan, _ = self.ask("fragmented", metrics)
        self.assertEqual(plan, {"action": None, "reply": "A fixture reply."})
        self.assertLessEqual(metrics["connect_ms"], metrics["headers_ms"])
        self.assertLessEqual(metrics["headers_ms"], metrics["first_fragment_ms"])
        self.assertLessEqual(metrics["first_fragment_ms"], metrics["complete_ms"])

    def test_headers_and_body_share_one_budget(self):
        began = time.monotonic()
        with self.assertRaises(ProviderError) as error:
            self.ask("headers-delay", {})
        self.assertEqual(error.exception.code, "reasoning-deadline-exceeded")
        self.assertLess(time.monotonic() - began, 1.8)

    def test_native_telemetry_is_numeric_content_free_and_separate_from_usage(self):
        metrics = {}
        plan, usage = self.ask("telemetry", metrics)
        self.assertEqual(plan["action"], None)
        self.assertEqual(usage, {"prompt_tokens": 250, "completion_tokens": 12, "total_tokens": 262})
        self.assertEqual(metrics["provider_cached_tokens"], 200)
        self.assertEqual(metrics["provider_prompt_evaluated_tokens"], 50)
        self.assertEqual(metrics["provider_prompt_ms"], 125.5)
        self.assertEqual(metrics["provider_output_ms"], 240.0)
        self.assertNotIn("Never copy", json.dumps(metrics))

    def test_invalid_optional_telemetry_does_not_change_plan_or_grant_authority(self):
        metrics = {}
        plan, usage = self.ask("bad-telemetry", metrics)
        self.assertEqual(plan, {"action": None, "reply": "A fixture reply."})
        self.assertEqual(usage["total_tokens"], 262)
        self.assertNotIn("provider_cached_tokens", metrics)
        self.assertNotIn("provider_prompt_evaluated_tokens", metrics)
        self.assertNotIn("provider_prompt_ms", metrics)
        self.assertNotIn("provider_output_ms", metrics)

    def test_dripping_incomplete_line_cannot_restart_timeout(self):
        began = time.monotonic()
        with self.assertRaises(ProviderError) as error:
            self.ask("drip", {})
        self.assertEqual(error.exception.code, "reasoning-deadline-exceeded")
        self.assertLess(time.monotonic() - began, 1.8)
