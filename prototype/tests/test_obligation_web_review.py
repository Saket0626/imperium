"""A failed obligation extract must not publish after the source authority changed."""
import json
import tempfile
import threading
import unittest
from unittest import mock

import http.client

from imperium.runtime import RuntimeFault
from imperium.web import create_server


class Predictor:
    def complete(self, prompt, max_tokens=128):
        raise RuntimeFault("model-unavailable")

    def status(self):
        return {"state": "ready", "provider_key_required": False}

    def start(self):
        return self.status()

    def stop(self):
        return {"state": "stopped", "provider_key_required": False}

    def close(self):
        return None


class ObligationWebReviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.predictor = Predictor()
        with mock.patch("imperium.web.LocalRuntime", return_value=self.predictor):
            self.server = create_server(self.temporary.name, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 3)
        self.addCleanup(self.server.shutdown)

    def post(self, payload):
        port = self.server.bound_port
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            connection.request("POST", "/api", json.dumps(payload), {
                "Content-Type": "application/json",
                "Origin": "http://127.0.0.1:" + str(port),
                "Sec-Fetch-Site": "same-origin",
                "X-Imperium-Session": self.server.token,
            })
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode())
        finally:
            connection.close()

    def test_failed_extract_is_not_published_after_authority_changes(self):
        reasons = {
            "revoke": "source grant denied or stale",
            "replace": "source changed during answer",
        }
        for change, reason in reasons.items():
            with self.subTest(change=change):
                self.post({"cmd": "grant", "id": "obligations", "capability": "source-fixture"})
                self.post({"cmd": "load-obligation-fixture"})

                def fail(prompt, max_tokens=128):
                    if change == "revoke":
                        self.server.broker.revoke("obligations")
                    else:
                        self.server.broker.register_source(
                            "fixture:obligations", b"Replacement", "v2", "obligations")
                    raise RuntimeFault("model-unavailable")

                self.predictor.complete = fail
                status, body = self.post({"cmd": "extract-obligations", "id": "fixture:obligations"})
                self.assertEqual(status, 200)
                self.assertEqual(body, {
                    "status": "rejected",
                    "reason": reason,
                    "adapter": "synthetic-only",
                })
                self.assertEqual(self.server.broker.effects(), [])
