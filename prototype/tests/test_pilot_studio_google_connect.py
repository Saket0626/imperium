"""Google consent staging: no write before explicit host publication."""
import tempfile
import unittest
from pathlib import Path
from cryptography.fernet import Fernet
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import EncryptedTokenStore
from imperium.pilot.studio_google_connect import GoogleChatConsent, requested
from test_pilot_local_review import LocalReviewTests


class GoogleChatConsentTests(unittest.TestCase):
    def setUp(self):
        self.fixture = LocalReviewTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.client = Path(temp.name) / "client.json"
        self.client.write_text("{}")
        self.record = self.fixture.tokens.load("owner")
        self.fresh = EncryptedTokenStore(temp.name, Fernet.generate_key())
        self.calls = []

    def collect(self, owner, client, tokens, *, expected_email, publish):
        self.calls.append(expected_email)
        publish(self.record, tokens.revision(owner))

    def job(self, tokens=None):
        return GoogleChatConsent(self.fixture.store, tokens or self.fresh, "owner", self.client, consent=self.collect)

    def test_intent(self):
        for text in ["Connect to Google", "Can you connect to my Google account?", "Link Gmail", "Please reconnect Google."]:
            self.assertTrue(requested(text), text)
        for text in ["Don't connect Google", "Email Joe saying connect Google", "How do I connect Google?", "Google"]:
            self.assertFalse(requested(text), text)

    def test_combined_mail_and_calendar_setup_is_an_offer_only(self):
        for text in ("connect my Gmail and calendar", "Link Google Calendar & my Gmail inbox to VANCE",
                     "Could you reconnect my Gmail account?", "set up my calendar and my Gmail"):
            self.assertTrue(requested(text), text)
        for text in ("connect my calendar", "connect my Gmail and Outlook calendar", "connect my Gmail and send mail",
                     "don't link my Gmail and calendar", "tell Joe to link Gmail and calendar", "connect her Gmail"):
            self.assertFalse(requested(text), text)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.fresh.revision("owner"), 0)

    def test_first_connection_is_staged_then_published(self):
        job = self.job()
        job.collect()
        self.assertEqual(self.calls, [None])
        self.assertEqual(self.fresh.revision("owner"), 0)
        job.publish()
        self.assertTrue(self.fresh.status("owner")["connected"])
        self.assertEqual(self.fresh.revision("owner"), 1)
        with self.assertRaises(ProviderError):
            job.publish()

    def test_abandoned_consent_never_publishes(self):
        self.job().collect()
        self.assertEqual(self.fresh.revision("owner"), 0)

    def test_revocation_before_publication(self):
        job = self.job()
        job.collect()
        self.fresh.revoke("owner")
        with self.assertRaisesRegex(ProviderError, "connection-changed"):
            job.publish()
        self.assertFalse(self.fresh.status("owner")["connected"])

    def test_reconnect_requires_original_identity(self):
        job = self.job(self.fixture.tokens)
        self.record["subject"] = "different"
        with self.assertRaisesRegex(ProviderError, "google-account-mismatch"):
            job.collect()
        self.assertTrue(self.fixture.tokens.status("owner")["connected"])
