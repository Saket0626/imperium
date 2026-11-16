"""Synthetic provider transport through the real durable pilot and WSGI router."""

from io import BytesIO
import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.pilot.bandwidth import BandwidthAdapter
from imperium.pilot.engine import Pilot
from imperium.pilot.config import Adapters
from imperium.pilot.contracts import ProviderError
from imperium.pilot.service import Application
from imperium.pilot.store import Store


class BandwidthIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1794854000.0
        self.path = Path(temp.name) / "pilot.sqlite3"
        self.store = Store(self.path, clock=lambda: self.now)
        self.store.register(
            "owner", "+13125550101", "+13125550102", "1234567", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("owner", verified=True)
        self.payloads = []

        def send(payload):
            self.payloads.append(payload)
            return dict(
                payload,
                id="message" + str(len(self.payloads)),
                owner=payload["from"],
                direction="out",
                segmentCount=1,
                text="Bandwidth Free Trial Message - " + payload["text"],
            )

        self.adapter = BandwidthAdapter(
            account="1234567",
            application="12345678-1234-1234-1234-123456789abc",
            owner="+13125550101",
            number="+13125550102",
            callback_username="test-user",
            callback_password="synthetic-callback-secret-0123456789",
            client=SimpleNamespace(send=send),
        )
        self.pilot = Pilot(self.store, reasoner=None, sms_adapter=lambda _: self.adapter)
        self.app = Application(self.pilot)

    def event(self, body, receipt="inbound1"):
        return {
            "type": "message-received",
            "to": "+13125550102",
            "message": {
                "id": receipt,
                "owner": "+13125550102",
                "applicationId": self.adapter.application,
                "from": "+13125550101",
                "to": ["+13125550102"],
                "direction": "in",
                "text": body,
            },
        }

    def post(self, events, auth=True):
        raw = json.dumps(events).encode()
        status = []
        env = {
            "REQUEST_METHOD": "POST",
            "PATH_INFO": "/sms/owner/bandwidth",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": BytesIO(raw),
        }
        if auth:
            env["HTTP_AUTHORIZATION"] = (
                "Basic " + base64.b64encode(b"test-user:synthetic-callback-secret-0123456789").decode()
            )
        list(self.app(env, lambda code, headers: status.append(code)))
        return status[0]

    def test_authenticated_link_persists_parts_and_duplicate_does_not_resend(self):
        challenge = self.store.begin_link("owner")
        self.assertTrue(self.post([self.event(challenge)]).startswith("200"))
        while self.pilot.run_once():
            self.now += 11
        self.assertTrue(self.store.account("owner")["enabled"])
        self.assertGreaterEqual(len(self.payloads), 1)
        self.assertTrue(all(len(p["text"]) <= 129 and p["text"].isascii() for p in self.payloads))
        self.assertEqual(len({p["tag"] for p in self.payloads}), len(self.payloads))
        count = len(self.payloads)
        self.assertTrue(self.post([self.event(challenge)]).startswith("200"))
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(self.payloads), count)
        with self.store.db() as db:
            providers = {r[0] for r in db.execute("SELECT DISTINCT provider FROM usage")}
        self.assertEqual(providers, {"bandwidth-attempt", "bandwidth"})

    def test_bad_auth_or_late_bad_event_has_no_partial_effect(self):
        challenge = self.store.begin_link("owner")
        self.assertTrue(self.post([self.event(challenge)], auth=False).startswith("403"))
        invalid = self.event("untrusted", "other")
        invalid["message"]["from"] = "+13125550999"
        self.assertTrue(self.post([self.event(challenge), invalid]).startswith("400"))
        self.assertFalse(self.store.account("owner")["enabled"])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 0)

    def test_terminal_callback_before_submit_return_survives_restart(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        task = self.store.claim()
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        event = {"kind": "delivery", "operation": task["id"], "receipt": "accepted-id", "state": "delivered"}
        self.assertEqual(self.pilot.ingest_bandwidth_events("owner", [event]), ["reconciled"])
        self.assertFalse(self.store.finish(task, "submitted", result={"external_id": "accepted-id"}))
        fresh = Store(self.path, clock=lambda: self.now)
        self.assertEqual(fresh.task(task["id"])["state"], "delivered")
        self.assertEqual(self.pilot.ingest_bandwidth_events("owner", [event]), ["duplicate"])

    def test_configured_zero_allowance_never_calls_provider(self):
        config = {
            "public_base_url": "https://test.invalid",
            "limits": {"sms_per_24h": 0},
            "bandwidth": {
                "owner": {
                    "account_id": "1234567",
                    "application_id": self.adapter.application,
                    "client_id_env": "VANCE_TEST_ID",
                    "client_secret_env": "VANCE_TEST_SECRET",
                    "callback_username_env": "VANCE_TEST_USER",
                    "callback_password_env": "VANCE_TEST_PASSWORD",
                }
            },
        }
        calls = []
        fake = SimpleNamespace(send=lambda payload: calls.append(payload), close=lambda: None)
        environment = {
            "VANCE_TEST_ID": "test-id",
            "VANCE_TEST_SECRET": "test-secret",
            "VANCE_TEST_USER": "test-user",
            "VANCE_TEST_PASSWORD": "x" * 40,
        }
        adapters = Adapters(self.store, config)
        with (
            patch.dict(os.environ, environment),
            patch("imperium.pilot.bandwidth.BandwidthClient", return_value=fake),
        ):
            adapter = adapters("owner")
            with self.assertRaisesRegex(ProviderError, "sms-usage-limit"):
                adapter.submit(
                    account="1234567",
                    sender="+13125550102",
                    recipient="+13125550101",
                    body="test",
                    operation="a" * 32,
                )
        adapters.close()
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
