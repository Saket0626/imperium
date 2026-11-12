from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from imperium.broker import Broker
from imperium.selected_uploads import UploadSession
from imperium.simulated_email import Receipt, SimulatedEmailSend, SimulatedMailProvider


class SimulatedEmailTests(unittest.TestCase):
    def setUp(self):
        directory = self.enter_directory()
        runtime = Mock()
        session = UploadSession(Broker(str(directory)), runtime)
        self.addCleanup(runtime.complete.assert_not_called)
        self.addCleanup(session.close)
        row = session.store.admit(
            "00000000-0000-4000-8000-000000000001",
            "Synthetic.txt", ["prof@example.com\n"], True, True,
        )
        preview = session.contact_preview(row["id"], "text")
        binding = session.contact_bind(row["id"], "text", preview["review_id"], 0, True, True)
        self.draft = session.local_draft(row["id"], "text", binding["binding_id"], "Please explain #11.")
        self.path = directory / "simulated-sends.sqlite3"
        self.provider = SimulatedMailProvider()
        self.sender = SimulatedEmailSend(self.path, self.provider)

    def enter_directory(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name)

    def test_existing_draft_submitted_and_receipt_verified(self):
        with patch.object(self.provider, "submit", wraps=self.provider.submit) as submit:
            result = self.sender.send(self.draft, authorized=True)
            self.assertEqual(result.status, "simulated-sent")
            submit.assert_called_once_with(
                result.fingerprint, ("prof@example.com", None, "Please explain #11.")
            )
            self.assertEqual(result.receipt, self.provider.lookup(result.fingerprint))
            self.assertEqual(result, self.sender.send(self.draft, authorized=True))
        self.assertFalse(self.draft["send_capable"])

    def test_lost_ack_after_acceptance_reconciles_without_resubmission(self):
        original = self.provider.submit

        def lose_ack(*args):
            original(*args)
            raise TimeoutError("synthetic acknowledgement loss")

        with patch.object(self.provider, "submit", side_effect=lose_ack) as submit:
            first = self.sender.send(self.draft, authorized=True)
            self.assertEqual(first.status, "outcome-unknown")
            self.assertIsNone(first.receipt)
            reopened = SimulatedEmailSend(self.path, self.provider)
            result = reopened.send(self.draft, authorized=True)
            self.assertEqual(result.status, "simulated-sent")
            self.assertEqual(result.receipt, self.provider.lookup(first.fingerprint))
            submit.assert_called_once()
        self.assertEqual(SimulatedEmailSend(self.path, SimulatedMailProvider()).verify(first.fingerprint), result)

    def test_timeout_without_receipt_stays_unknown_across_restart(self):
        with patch.object(self.provider, "submit", side_effect=TimeoutError) as submit:
            first = self.sender.send(self.draft, authorized=True)
            self.assertEqual(first.status, "outcome-unknown")
            submit.assert_called_once()
        new_provider = SimulatedMailProvider()
        reopened = SimulatedEmailSend(self.path, new_provider)
        with patch.object(new_provider, "submit") as submit:
            self.assertEqual(reopened.send(self.draft, authorized=True), first)
            submit.assert_not_called()

    def test_mismatched_receipt_is_not_verified(self):
        with patch.object(self.provider, "lookup", return_value=Receipt("wrong", "0" * 64)):
            result = self.sender.send(self.draft, authorized=True)
        self.assertEqual(result.status, "outcome-unknown")
        self.assertEqual(self.sender.verify(result.fingerprint).status, "simulated-sent")

    def test_overlapping_attempt_does_not_submit_again(self):
        original = self.provider.submit

        def during_submit(*args):
            other = SimulatedEmailSend(self.path, self.provider)
            self.assertEqual(other.send(self.draft, authorized=True).status, "outcome-unknown")
            original(*args)

        with patch.object(self.provider, "submit", side_effect=during_submit) as submit:
            self.assertEqual(self.sender.send(self.draft, authorized=True).status, "simulated-sent")
            submit.assert_called_once()

    def test_draft_does_not_authorize_sending(self):
        with self.assertRaisesRegex(ValueError, "authorization"):
            self.sender.send(self.draft, authorized=1)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
