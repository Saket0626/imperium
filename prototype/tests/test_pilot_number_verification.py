"""Provider-authenticated route challenges; all phone/provider values are synthetic."""

import base64
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.pilot.bandwidth import BandwidthAdapter
from imperium.pilot.cli import main
from imperium.pilot.engine import Pilot
from imperium.pilot.service import Application
from imperium.pilot.store import Store, utc


class NumberVerificationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.now = 1794844800.0
        self.path = self.directory / "pilot.sqlite3"
        self.store = Store(self.path, clock=lambda: self.now)
        self.store.register(
            "owner",
            "+13125550101",
            "+13125550102",
            "1234567",
            "America/Chicago",
            sms_provider="bandwidth",
        )

    def assert_unverified(self, account="owner"):
        saved = self.store.account(account)
        self.assertFalse(saved["provisioned"])
        self.assertFalse(saved["enabled"])

    def post(self, challenge, *, receipt="incoming1", auth=True, source="+13125550101", created=None):
        def forbidden_send(_payload):
            self.fail("Verification callback must only queue its welcome, not call a provider")

        adapter = BandwidthAdapter(
            account="1234567",
            application="12345678-1234-1234-1234-123456789abc",
            owner="+13125550101",
            number="+13125550102",
            callback_username="test-user",
            callback_password="synthetic-callback-secret-0123456789",
            client=SimpleNamespace(send=forbidden_send),
        )
        pilot = Pilot(self.store, reasoner=None, sms_adapter=lambda _: adapter)
        application = Application(pilot)
        raw = json.dumps(
            [
                {
                    "type": "message-received",
                    "to": "+13125550102",
                    "message": {
                        "id": receipt,
                        "owner": "+13125550102",
                        "applicationId": adapter.application,
                        "from": source,
                        "to": ["+13125550102"],
                        "direction": "in",
                        "time": utc(self.now if created is None else created),
                        "text": challenge,
                    },
                }
            ]
        ).encode()
        environment = {
            "REQUEST_METHOD": "POST",
            "PATH_INFO": "/sms/owner/bandwidth",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": BytesIO(raw),
        }
        if auth:
            environment["HTTP_AUTHORIZATION"] = (
                "Basic " + base64.b64encode(b"test-user:synthetic-callback-secret-0123456789").decode()
            )
        statuses = []
        try:
            list(application(environment, lambda status, _headers: statuses.append(status)))
        finally:
            pilot.close()
        return statuses[0]

    def test_only_authenticated_bound_callback_provisions_and_queues_one_welcome(self):
        challenge = self.store.begin_number_verification("owner")
        saved = self.store.account("owner")
        self.assertNotEqual(saved["number_verify_hash"], challenge.split()[-1])
        self.assertEqual(saved["number_verify_until"], self.now + 600)
        self.assertTrue(self.post(challenge, auth=False).startswith("403"))
        self.assert_unverified()
        self.assertTrue(self.post(challenge, source="+13125550999").startswith("400"))
        self.assert_unverified()
        self.assertTrue(self.post(challenge).startswith("200"))
        fresh = Store(self.path, clock=lambda: self.now)
        account = fresh.account("owner")
        self.assertTrue(account["provisioned"])
        self.assertTrue(account["enabled"])
        self.assertIsNone(account["number_verify_hash"])
        self.assertIsNone(account["number_verify_until"])
        with fresh.db() as db:
            welcome = db.execute("SELECT id,args FROM tasks WHERE kind='sms' ORDER BY rowid").fetchall()
            self.assertGreaterEqual(len(welcome), 1)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM activity WHERE event='number-route-verified'").fetchone()[0],
                1,
            )
        self.assertTrue(self.post(challenge).startswith("200"))
        self.assertTrue(self.post(challenge, receipt="new-receipt-same-token").startswith("200"))
        with fresh.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], len(welcome))
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM activity WHERE event='number-route-verified'").fetchone()[0],
                1,
            )
        with self.assertRaisesRegex(ValueError, "unverified-inactive-account-required"):
            self.store.begin_number_verification("owner")

    def test_stale_authenticated_nonce_does_not_provision_before_local_expiry(self):
        challenge = self.store.begin_number_verification("owner")
        self.now += 301
        self.assertEqual(self.post(challenge, created=self.now - 301), "200 OK")
        self.assert_unverified()
        self.assertEqual(self.post(challenge, receipt="fresh-inbound"), "200 OK")
        self.assertTrue(self.store.account("owner")["enabled"])

    def test_wrong_expired_replaced_and_cross_account_nonces_cannot_provision(self):
        first = self.store.begin_number_verification("owner")
        self.assertEqual(
            self.store.receive("owner", "wrong", "VANCE VERIFY " + "0" * 32), "number-verification-ignored"
        )
        self.assert_unverified()
        self.store.register(
            "other",
            "+13125550103",
            "+13125550104",
            "1234567",
            "America/Chicago",
            sms_provider="bandwidth",
        )
        self.store.begin_number_verification("other")
        self.assertEqual(self.store.receive("other", "cross", first), "number-verification-ignored")
        self.assert_unverified("other")
        second = self.store.begin_number_verification("owner")
        self.assertEqual(self.store.receive("owner", "replaced", first), "number-verification-ignored")
        self.assertEqual(
            self.store.receive("owner", "not-exact", second + " "), "number-verification-ignored"
        )
        self.now += 600
        self.assertEqual(self.store.receive("owner", "expired", second), "number-verification-ignored")
        self.assert_unverified()

    def test_stop_and_revocation_fence_outstanding_challenges(self):
        for index, revoke in enumerate((False, True)):
            challenge = self.store.begin_number_verification("owner")
            if revoke:
                self.store.revoke("owner", "google")
            else:
                self.store.receive("owner", "stop", "STOP")
            self.store = Store(self.path, clock=lambda: self.now)
            self.assertIsNone(self.store.account("owner")["number_verify_hash"])
            self.assertIsNone(self.store.account("owner")["number_verify_until"])
            self.assertEqual(
                self.store.receive("owner", "stale-" + str(index), challenge), "number-verification-ignored"
            )
            self.assert_unverified()
        current = self.store.begin_number_verification("owner")
        self.assertEqual(self.store.receive("owner", "current", current), "number-route-proved")
        self.store.receive("owner", "stop-after-verification", "STOP")
        self.assertEqual(
            self.store.receive("owner", "replay-after-stop", current), "number-verification-ignored"
        )
        self.assertFalse(self.store.account("owner")["enabled"])

    def test_expiry_is_checked_after_entering_the_write_transaction(self):
        challenge = self.store.begin_number_verification("owner")
        # Receipt time precedes a simulated lock wait; verification occurs at expiry.
        with patch.object(self.store, "clock", side_effect=[self.now, self.now + 600]):
            outcome = self.store.receive("owner", "expired-during-lock-wait", challenge)
        self.assertEqual(outcome, "number-verification-ignored")
        self.assert_unverified()

    def test_regular_link_does_not_bypass_initial_number_proof_and_twilio_is_unchanged(self):
        link = self.store.begin_link("owner")
        self.assertEqual(self.store.receive("owner", "unverified-link", link), "link-ignored")
        self.assert_unverified()
        self.store.register("twilio", "+13125550105", "+13125550106", "AC" + "a" * 32, "America/Chicago")
        with self.assertRaisesRegex(ValueError, "bandwidth-account-required"):
            self.store.begin_number_verification("twilio")
        self.store.set_provisioned("twilio", verified=True)
        self.assertEqual(
            self.store.receive("twilio", "twilio-link", self.store.begin_link("twilio")), "link-proved"
        )

    def test_cli_issues_pending_challenge_without_claiming_verification(self):
        config = self.directory / "config.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": str(self.directory),
                    "bandwidth": {"owner": {"account_id": "1234567"}},
                }
            ),
            encoding="utf-8",
        )
        output, errors = StringIO(), StringIO()
        with (
            redirect_stdout(output),
            redirect_stderr(errors),
            patch("imperium.pilot.cli.Store", side_effect=lambda path: Store(path, clock=lambda: self.now)),
        ):
            result = main(["--config", str(config), "verify-number", "owner"])
        self.assertEqual(result, 0, errors.getvalue())
        self.assertIn("verification are pending", output.getvalue())
        self.assertNotIn("verified", output.getvalue().lower())
        self.assertIsNotNone(re.search(r"^VANCE VERIFY [0-9a-f]{32}$", output.getvalue(), re.MULTILINE))
        self.assert_unverified()
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
