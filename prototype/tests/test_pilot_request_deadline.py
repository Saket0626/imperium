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
                packet = (
                    b"data: "
                    + json.dumps(
                        {"choices": [{"delta": {"content": content}, "finish_reason": "stop"}]}
                    ).encode()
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

    def test_dripping_incomplete_line_cannot_restart_timeout(self):
        began = time.monotonic()
        with self.assertRaises(ProviderError) as error:
            self.ask("drip", {})
        self.assertEqual(error.exception.code, "reasoning-deadline-exceeded")
        self.assertLess(time.monotonic() - began, 1.8)
