"""Local reviewed effects survive journal interruption without replay authority."""

import json
import multiprocessing
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import local_review, studio_activity
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.studio_state import snapshot
import test_pilot_local_review as fixture_module
from test_pilot_google import GoogleHTTP


class SimulatedProcessLoss(BaseException):
    pass


def _abrupt_worker(store_path, token_path, key, now, action, observed_path):
    """Really terminate after the fixture provider accepted an exact MIME send."""
    store = Store(store_path, clock=lambda: now)
    tokens = EncryptedTokenStore(token_path, key)

    class DiskFixture(GoogleHTTP):
        def request(self, method, url, **kwargs):
            result = super().request(method, url, **kwargs)
            if method == "POST" and url.endswith("/messages/send"):
                message = self.parsed("sent1")
                with Path(observed_path).open("a", encoding="utf-8") as output:
                    output.write(
                        json.dumps(
                            {
                                "to": str(message["To"]),
                                "subject": str(message["Subject"]),
                                "body": message.get_body().get_content().strip(),
                            }
                        )
                        + "\n"
                    )
                    output.flush()
                    os.fsync(output.fileno())
            return result

    provider = DiskFixture()
    pilot = Pilot(
        store,
        reasoner=None,
        sms_adapter=None,
        capabilities=CAPABILITIES,
        local_token_store=tokens,
        connector=lambda owner: GoogleConnector(owner, tokens, session=provider, clock=lambda: now),
    )
    finish = tokens.finish

    def terminate(account, op, digest, state, payload=None, **kwargs):
        result = finish(account, op, digest, state, payload, **kwargs)
        if state == "submitted":
            os._exit(73)
        return result

    with (
        patch.object(tokens, "finish", side_effect=terminate),
        patch("requests.Session.send", side_effect=AssertionError("Unexpected network")),
    ):
        local_review.run_approved(pilot, "owner", action)
    os._exit(74)


class StudioActivityTests(unittest.TestCase):
    def setUp(self):
        fixture = self.fixture = fixture_module.LocalReviewTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        no_network = patch("requests.Session.send", side_effect=AssertionError("Unexpected network"))
        no_network.start()
        self.addCleanup(no_network.stop)

    def approve(self):
        fixture = self.fixture
        action = fixture.propose()
        review = local_review.prepare(fixture.session, action)
        self.assertEqual(local_review.approve(fixture.session, action, review["digest"]), "approved")
        return action, review

    def reconnect(self):
        self.fixture.session.close()
        session = LocalVoiceSession(self.fixture.pilot, "owner")
        session.local_review_enabled = True
        self.addCleanup(session.close)
        return session

    def test_verified_connector_journal_survives_crash_before_task_finish(self):
        fixture = self.fixture
        action, review = self.approve()
        with patch.object(fixture.store, "finish", side_effect=SimulatedProcessLoss):
            with self.assertRaises(SimulatedProcessLoss):
                local_review.run_approved(fixture.pilot, "owner", action)
        task = fixture.store.task(action)
        self.assertEqual((task["state"], task["stage"]), ("running", "issuing"))
        self.assertEqual(fixture.http.send_count, 1)
        calls = list(fixture.http.calls)
        receipt = fixture.tokens.read_verified_write("owner", action, "gmail.send", review["arguments"])
        self.assertIsNotNone(receipt)
        # An unexpired worker lease does not authorize recovery.
        self.assertEqual(studio_activity.recover(fixture.pilot, "owner")["restored"], 0)
        self.assertEqual(fixture.store.task(action)["state"], "running")
        fixture.now += 121
        session = self.reconnect()
        self.assertEqual(
            studio_activity.recover(fixture.pilot, "owner"), {"retired": 0, "uncertain": 1, "restored": 1}
        )
        detail = studio_activity.detail(session, action, 0)
        self.assertTrue(detail["verified"], detail)
        self.assertTrue(detail["read_only"])
        self.assertIn("recipient@example.test", detail["receipt"])
        self.assertIn("delivery is unconfirmed", detail["receipt"])
        self.assertEqual(detail["result"], receipt)
        self.assertEqual(detail["result"]["retrieved_at"], receipt["retrieved_at"])
        self.assertEqual(detail["arguments"], review["arguments"])
        self.assertIsNone(local_review.prepare(session, action))
        self.assertEqual(local_review.approve(session, action, review["digest"]), "unavailable")
        self.assertFalse(local_review.run_approved(fixture.pilot, "owner", action))
        self.assertEqual(
            studio_activity.recover(fixture.pilot, "owner"), {"retired": 0, "uncertain": 0, "restored": 0}
        )
        self.assertEqual(fixture.http.calls, calls)
        fixture.assert_no_carrier()

    def test_accepted_id_without_verified_receipt_stays_uncertain(self):
        fixture = self.fixture
        action, review = self.approve()
        finish = fixture.tokens.finish

        def crash_after_acceptance(account_id, op_id, digest, state, payload=None, **kwargs):
            result = finish(account_id, op_id, digest, state, payload, **kwargs)
            if state == "submitted":
                raise SimulatedProcessLoss
            return result

        with patch.object(fixture.tokens, "finish", side_effect=crash_after_acceptance):
            with self.assertRaises(SimulatedProcessLoss):
                local_review.run_approved(fixture.pilot, "owner", action)
        self.assertEqual(fixture.http.send_count, 1)
        self.assertIsNone(
            fixture.tokens.read_verified_write("owner", action, "gmail.send", review["arguments"])
        )
        calls = list(fixture.http.calls)
        fixture.now += 121
        session = self.reconnect()
        counts = studio_activity.recover(fixture.pilot, "owner")
        self.assertEqual(counts, {"retired": 0, "uncertain": 1, "restored": 0})
        result = studio_activity.detail(session, action, 0)
        self.assertEqual(result["state"], "uncertain")
        self.assertFalse(result["verified"])
        self.assertIsNone(result["receipt"])
        self.assertFalse(local_review.run_approved(fixture.pilot, "owner", action))
        self.assertEqual(fixture.http.calls, calls)
        fixture.assert_no_carrier()

    def test_abandoned_review_requires_fresh_approval_and_detail_is_scoped(self):
        fixture = self.fixture
        action, review = self.approve()
        session = self.reconnect()
        self.assertEqual(studio_activity.recover(fixture.pilot, "owner")["retired"], 1)
        activity = studio_activity.detail(session, action, 0)
        self.assertEqual(activity["state"], "failed")
        self.assertEqual(activity["stage"], "ready")
        self.assertIsNone(activity["receipt"])
        self.assertEqual(activity["error"], "local-review-ended-before-dispatch")
        metadata = snapshot(session, external_execution=True)
        self.assertTrue(next(t for t in metadata["tasks"] if t["id"] == action)["details_available"])
        self.assertIsNone(studio_activity.detail(session, action, 1))
        session.local_review_enabled = False
        self.assertIsNone(studio_activity.detail(session, action, 0))
        session.local_review_enabled = True
        self.assertFalse(local_review.run_approved(fixture.pilot, "owner", action))
        self.assertEqual(local_review.approve(session, action, review["digest"]), "unavailable")
        generation, event, token = session.begin("Company on habitat")
        session.generate("Company on habitat", generation, event, token)
        self.assertIsNone(studio_activity.detail(session, action, 0))
        self.assertIsNone(studio_activity.detail(session, action, 1))
        self.assertEqual(fixture.http.calls, [])

    def test_revoked_google_grant_never_restores_saved_receipt(self):
        fixture = self.fixture
        action, _ = self.approve()
        with patch.object(fixture.store, "finish", side_effect=SimulatedProcessLoss):
            with self.assertRaises(SimulatedProcessLoss):
                local_review.run_approved(fixture.pilot, "owner", action)
        fixture.tokens.revoke("owner")
        fixture.now += 121
        session = self.reconnect()
        self.assertEqual(studio_activity.recover(fixture.pilot, "owner")["restored"], 0)
        self.assertIsNone(studio_activity.detail(session, action, 0))
        self.assertEqual(fixture.http.send_count, 1)

    def test_actual_abrupt_process_exit_after_accepted_id_never_replays(self):
        fixture = self.fixture
        key = Fernet.generate_key()
        private = Path(fixture.store.path).parent / "abrupt-fixture"
        record = fixture.tokens.load("owner")
        fixture.tokens = EncryptedTokenStore(private, key)
        fixture.tokens.save("owner", record)
        fixture.pilot.local_token_store = fixture.tokens
        action, review = self.approve()
        observed = private / "provider-effect.jsonl"
        worker = multiprocessing.get_context("spawn").Process(
            target=_abrupt_worker,
            args=(fixture.store.path, str(private), key, fixture.now, action, str(observed)),
        )
        worker.start()
        worker.join(15)
        if worker.is_alive():
            worker.terminate()
            worker.join(5)
            self.fail("Owned fixture worker did not reach the acceptance boundary")
        self.assertEqual(worker.exitcode, 73)
        self.assertEqual(
            [json.loads(line) for line in observed.read_text().splitlines()], [review["arguments"]]
        )
        task = fixture.store.task(action)
        self.assertEqual((task["state"], task["stage"]), ("running", "issuing"))
        fixture.now += 121
        session = self.reconnect()
        self.assertEqual(
            studio_activity.recover(fixture.pilot, "owner"), {"retired": 0, "uncertain": 1, "restored": 0}
        )
        self.assertEqual(studio_activity.detail(session, action, 0)["state"], "uncertain")
        self.assertFalse(local_review.run_approved(fixture.pilot, "owner", action))
        self.assertEqual(len(observed.read_text().splitlines()), 1)
        self.assertEqual(fixture.http.calls, [])
        fixture.assert_no_carrier()
