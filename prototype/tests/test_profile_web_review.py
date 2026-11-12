"""Overlapping profile-open must not replace an active profile grant."""
import json
import tempfile
import threading
import unittest
from unittest import mock

import http.client

from imperium.web import create_server


class Predictor:
    def complete(self, prompt, max_tokens=128):
        raise AssertionError("profile route called the model")

    def status(self):
        return {"state": "stopped", "provider_key_required": False}

    def start(self):
        return self.status()

    def stop(self):
        return self.status()

    def close(self):
        return None


class ProfileWebReviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        with mock.patch("imperium.web.LocalRuntime", return_value=Predictor()):
            self.server = create_server(self.temporary.name, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 3)
        self.addCleanup(self.server.shutdown)

    def post(self, payload):
        port = self.server.bound_port
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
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

    def test_overlapping_open_preserves_generation_and_saved_statement(self):
        original = self.server.broker.grant
        calls = []
        entered = [threading.Event(), threading.Event()]
        release = [threading.Event(), threading.Event()]
        call_lock = threading.Lock()

        def delayed(grant_id, capability, **kwargs):
            with call_lock:
                index = len(calls)
                calls.append(kwargs.get("reuse_active"))
            entered[index].set()
            release[index].wait(2)
            return original(grant_id, capability, **kwargs)

        self.server.broker.grant = delayed
        results = []

        def opener():
            results.append(self.post({"cmd": "profile-open"}))

        first = threading.Thread(target=opener)
        second = threading.Thread(target=opener)
        first.start()
        self.assertTrue(entered[0].wait(2))
        second.start()
        self.assertTrue(entered[1].wait(1))
        release[0].set()
        first.join(3)
        status, saved = self.post({
            "cmd": "profile-author", "kind": "preference", "subject": "Study place",
            "text": "Synthetic quiet library", "valid_from": "2030-12-03",
            "valid_until": "2030-12-04", "supersedes": "",
        })
        self.assertEqual(status, 200)
        release[1].set()
        second.join(3)
        listed = self.post({"cmd": "profile-list", "as_of": "2030-12-03"})[1]
        self.assertEqual([row["id"] for row in listed["rows"]], [saved["id"]])
        self.assertEqual([body["generation"] for _, body in results], [1, 1])
        self.assertEqual(calls, [True, True])
        self.assertEqual(self.server.broker.effects(), [])
