"""Owner-initiated reconnect binds existing identity; consent transport is disposable."""

from pathlib import Path
import unittest

from imperium.pilot.contracts import ProviderError
from imperium.pilot.studio_google_setup import reconnect_existing
import test_pilot_studio_owner as owner_fixture


class StudioGoogleReconnectTests(unittest.TestCase):
    def setUp(self):
        self.fixture = owner_fixture.StudioOwnerTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.store = self.fixture.store
        self.tokens = self.fixture.tokens
        self.config = self.fixture.config
        client = Path(self.fixture.path) / "fixture-client.json"
        client.write_text("{}", encoding="utf-8")
        self.config["google"]["client_secrets_file"] = str(client)
        self.invocations = 0

    def consent(self, *, changes=None, before=None):
        def run(owner, client, tokens, *, expected_email, publish):
            self.invocations += 1
            self.assertEqual(owner, "owner")
            self.assertEqual(expected_email, "private@example.test")
            current = tokens.load(owner)
            rev = current["_revision"]
            if before:
                before(tokens)
            record = {
                **current,
                "access_token": "new-fixture-token",
                "refresh_token": "new-fixture-refresh",
                **(changes or {}),
            }
            publish(record, rev)
            return tokens.status(owner)

        return run

    def test_same_identity_publication_no_resource_read(self):
        epoch = self.store.account("owner")["epoch"]
        rev = self.tokens.revision("owner")
        result = reconnect_existing(self.config, self.store, "owner", consent=self.consent())
        self.assertEqual(result, {"connected": True, "same_identity": True, "provider_read_verified": False})
        self.assertEqual(self.tokens.revision("owner"), rev + 1)
        self.assertEqual(self.tokens.status("owner")["subject"], "private-subject")
        self.assertGreater(self.store.account("owner")["epoch"], epoch)
        self.assertIsNone(self.store.google_connection_change("owner"))
        self.assertEqual(self.invocations, 1)

    def test_reject_wrong_google_subject_and_preserve_previous_grant(self):
        before = self.tokens.status("owner")
        with self.assertRaisesRegex(ProviderError, "google-account-mismatch"):
            reconnect_existing(
                self.config, self.store, "owner", consent=self.consent(changes={"subject": "different"})
            )
        self.assertEqual(self.tokens.status("owner"), before)
        self.assertIsNone(self.store.google_connection_change("owner"))

    def test_revocation_during_consent_cannot_restore_old_identity(self):
        with self.assertRaisesRegex(ProviderError, "connection-changed"):
            reconnect_existing(
                self.config,
                self.store,
                "owner",
                consent=self.consent(before=lambda tokens: tokens.revoke("owner")),
            )
        self.assertFalse(self.tokens.status("owner")["connected"])

    def test_no_saved_identity_or_owner_means_no_consent_launch(self):
        self.fixture.enable(False)
        with self.assertRaisesRegex(ProviderError, "studio-google-owner-unavailable"):
            reconnect_existing(self.config, self.store, "owner", consent=self.consent())
        self.fixture.enable(True)
        self.tokens.revoke("owner")
        with self.assertRaisesRegex(ProviderError, "studio-google-existing-identity-unavailable"):
            reconnect_existing(self.config, self.store, "owner", consent=self.consent())
        self.assertEqual(self.invocations, 0)
