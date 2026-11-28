"""Exact reviewed Contacts workflow, receipt privacy and independent removal."""

from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import (
    google_contacts_provider as p,
    google_contacts_plan,
    local_review,
    studio_activity,
    studio_state,
)
from imperium.pilot.google_contacts_connection import GoogleContactsConnectionStore
from imperium.pilot.contracts import ProviderError
from imperium.pilot.config import build_contacts_services, configured_contacts_capabilities
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
import test_pilot_google_contacts_provider as fixture
import test_pilot_google_sheets_workflow as peers


EXACT = f"Read Google Contacts resource {fixture.RESOURCE}"
PRIVATE = "Private <img src=x> name"
ADDRESS = "first@example.test"


class ContactsWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.SheetsWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = GoogleContactsConnectionStore(
            self.f.path / "google-contacts",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change,
            clock=lambda: self.f.now,
        )
        self.manager.publish(
            self.account,
            expected_revision=self.manager.revision(self.account),
            expected_epoch=self.epoch(),
            credentials={
                "subject": fixture.SUBJECT,
                "scopes": sorted(p.SCOPES),
                "contacts": [{"resource_name": fixture.RESOURCE, "source_id": fixture.PIN}],
                "access_token": fixture.TOKEN,
                "expires_at": self.f.now + 3600,
            },
        )
        self.http_session = None
        self.f.pilot.google_contacts_manager = self.manager
        self.f.pilot.google_contacts_connector = self.connector
        self.f.pilot.google_contacts_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(
            self.account, expected_revision=self.manager.revision(self.account), expected_epoch=self.epoch()
        )

    def peers(self):
        return self.peer.peer_grants() + (self.peer.manager.load(self.account),)

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("Missing Contacts loopback fixture")
        return p.GoogleContactsConnector(
            account,
            grant.subject,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=self.http_session,
            clock=lambda: self.f.now,
        )

    @contextmanager
    def server(self, responses=None):
        if responses is None:
            responses = [
                fixture.verified_identity(),
                fixture.provider(fixture.PATH, fixture.record()),
                fixture.verified_identity(),
            ]
        server = fixture.FixtureServer(responses)
        server.thread.start()
        session = fixture.LocalOnlySession(server)
        self.http_session = session
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            self.assertTrue(all(call["method"] == "GET" for call in server.calls))
        finally:
            self.http_session = None
            session.close()
            server.close()

    def test_signed_review_only_literal_activity_and_exact_revocation(self):
        f = self.f
        grants = self.peers()
        with self.store.read_db() as db:
            saved_contacts = [tuple(row) for row in db.execute("SELECT * FROM mail_contacts")]
        self.assertEqual(f.ingest(EXACT, signed=False), "refused")
        self.assertEqual(f.ingest(EXACT, sender="+15555550999"), "refused")
        self.assertFalse(f.reasoning.calls)
        self.assertNotIn(p.CONTACT_GET, f.pilot.model_capabilities(self.account))
        with self.server() as http:
            action = f.plan(EXACT, p.CONTACT_GET, fixture.ARGS)
            self.assertIsNotNone(action)
            self.assertEqual(action["state"], "proposed")
            self.assertEqual(action["args"]["arguments"], fixture.ARGS)
            f.drain()
            self.assertFalse(http.calls)
            self.assertEqual(f.ingest("APPROVE " + action["id"], signed=False), "refused")
            self.assertEqual(f.ingest("APPROVE " + action["id"]), "accepted")
            f.drain()
            saved = self.store.task(action["id"])
            self.assertEqual(saved["state"], "verified", saved)
            self.assertEqual(saved["result"]["data"]["contact"]["names"], [PRIVATE])
            self.assertFalse(saved["result"]["data"]["recipient_authorized"])
            self.assertTrue(any("2 email fields" in row["body"] for row in f.sent))
            self.assertNotIn(PRIVATE, json.dumps(f.sent))
            self.assertNotIn(ADDRESS, json.dumps(self.store.history(self.account, for_reasoning=True)))
            with self.store.read_db() as db:
                self.assertEqual(
                    [tuple(row) for row in db.execute("SELECT * FROM mail_contacts")], saved_contacts
                )
            self.assertEqual(f.ingest("APPROVE " + action["id"]), "accepted")
            f.drain()
            self.assertEqual(len(http.calls), 3)
        self.revoke()
        self.assertIsNone(self.store.task(action["id"])["result"])
        self.assertEqual(self.peers(), grants)

    def test_wrong_unknown_and_compound_target_cannot_get_or_select_recipient(self):
        f = self.f
        for text in (
            EXACT.replace(fixture.RESOURCE, fixture.OTHER),
            "Read Google Contacts for Joe",
            EXACT + " and email Joe",
        ):
            self.assertEqual(f.ingest(text), "accepted")
            f.drain()
            self.assertEqual(self.peer.peer.n.g.action_count(), 0)
        # The shared proposal checker still refuses an attempted model rewrite.
        # Exact owner-literal planning now compiles without consulting that
        # adversarial fixture response, preserving the owner's actual target.
        selection = f.pilot.external_selection(self.store.account(self.account), EXACT)
        with self.assertRaisesRegex(ProviderError, "contacts-owner-details-unconfirmed"):
            f.pilot.check_external_action(
                selection, self.account, EXACT, {"name": p.CONTACT_GET, "arguments": {"resource_name": fixture.OTHER}}
            )
        before = len(f.reasoning.calls)
        action = f.plan(EXACT, p.CONTACT_GET, {"resource_name": fixture.OTHER})
        f.drain()
        self.assertEqual(len(f.reasoning.calls), before)
        self.assertEqual(action["state"], "proposed")
        self.assertEqual(action["args"]["arguments"], fixture.ARGS)
        self.assertEqual(self.peer.peer.n.g.action_count(), 1)

    def test_unconfigured_contacts_in_connected_peer_session_is_honest_and_model_free(self):
        f = self.f
        self.revoke()
        f.pilot.google_contacts_capabilities = {}
        f.pilot.capabilities.pop(p.CONTACT_GET)
        f.pilot.google_contacts_manager = None
        f.pilot.google_contacts_connector = None
        # Remove the independent service after exact local revocation; an
        # unrelated protected grant must not become a Contacts read.
        before = len(f.reasoning.calls)
        self.assertEqual(f.ingest(EXACT), "accepted")
        f.drain()
        self.assertEqual(len(f.reasoning.calls), before)
        self.assertTrue(any("Google Contacts read isn't available" in item["body"] for item in f.sent))
        self.assertFalse(google_contacts_plan.explicit_request("Explain how to read Google Contacts"))
        for claim in (
            "I retrieved your Google Contacts record.",
            "Your Google Contacts record shows Joe's phone.",
        ):
            self.assertEqual(present(claim, {}, channel="sms", user_text=EXACT).reason, "source-result")
        self.assertIsNone(
            present(
                "Google Contacts is an address book service.",
                {},
                channel="sms",
                user_text="What is Google Contacts?",
            ).reason
        )

    def test_studio_review_and_offline_hide_raw_contact(self):
        f = self.f
        f.pilot.sms_adapter = None
        session = LocalVoiceSession(f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        snap = studio_state.snapshot(session, external_execution=True)
        self.assertEqual(snap["google_contacts"]["state"], "connected")
        self.assertIn(p.NAMESPACE, {row["namespace"] for row in snap["removable_read_connections"]})
        f.reasoning.response = Response(
            {"reply": "", "action": {"name": p.CONTACT_GET, "arguments": fixture.ARGS}}
        )

        def transport(endpoint, request, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return f.reasoning.post(endpoint, json=request, headers=headers, timeout=timeout)

        with patch("imperium.pilot.reasoning._stream_local", side_effect=transport), self.server() as http:
            reply = session.generate(EXACT, *session.begin(EXACT))
            action = reply["action_id"]
            review = local_review.prepare(session, action)
            self.assertEqual(review["arguments"], fixture.ARGS)
            self.assertFalse(http.calls)
            self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
            self.assertTrue(local_review.run_approved(f.pilot, self.account, action))
            status = local_review.status(session, action)
            self.assertTrue(status["verified"])
            self.assertNotIn(ADDRESS, status["receipt"])
            self.assertIn(ADDRESS, json.dumps(studio_activity.detail(session, action, 0)["result"]))
            self.assertFalse(local_review.run_approved(f.pilot, self.account, action))
            self.assertEqual(len(http.calls), 3)
        session.close()
        model = LocalModel()
        offline = build_owner_pilot(
            {"state_directory": str(f.path)},
            self.store,
            model,
            self.account,
            daily_model_calls=30,
            allow_local_only=True,
            offline=True,
        )
        self.addCleanup(offline.close)
        private = LocalVoiceSession(offline, self.account)
        self.addCleanup(private.close)
        private.local_review_enabled = True
        snap = studio_state.snapshot(private, external_execution=True)
        self.assertTrue(snap["offline"])
        self.assertNotIn("google_contacts", snap)
        self.assertIsNone(studio_activity.detail(private, action, 0))
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected offline provider call")
        ) as outbound:
            answer = private.generate(EXACT, *private.begin(EXACT))
            self.assertIn("connected apps", answer["text"])
            self.assertEqual(answer["timing"]["planning_path"], "local-capability-unavailable")
            self.assertFalse(model.calls)
            self.assertEqual(outbound.call_count, 0)

    def test_standalone_config_separate_key_grant_and_owner_builder(self):
        path = self.f.path / "configured-contacts"
        ref = "VANCE_GOOGLE_CONTACTS_FIXTURE_ENCRYPTION_KEY"
        config = {
            "state_directory": str(path),
            "google_contacts": {"enabled": True, "operations": [p.CONTACT_GET], "encryption_key_env": ref},
        }
        store = Store(path / "pilot.sqlite3", clock=lambda: self.f.now)
        store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        key = Fernet.generate_key().decode()
        with patch.dict("os.environ", {ref: key, "VANCE_PEER_KEY": key}):
            manager, _, offered = build_contacts_services(config, store)
            self.assertEqual(offered, p.CAPABILITIES)
            with self.assertRaisesRegex(ValueError, "local-owner-provider-not-connected"):
                build_owner_pilot(config, store, None, "owner")
            manager.publish(
                "owner",
                expected_revision=0,
                expected_epoch=store.read_admission_epoch(p.NAMESPACE, "owner"),
                credentials={
                    "subject": fixture.SUBJECT,
                    "scopes": sorted(p.SCOPES),
                    "contacts": [{"resource_name": fixture.RESOURCE, "source_id": fixture.PIN}],
                    "access_token": fixture.TOKEN,
                    "expires_at": self.f.now + 3600,
                },
            )
            pilot = build_owner_pilot(config, store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertEqual(pilot.external_capabilities, p.CAPABILITIES)
            self.assertEqual(configured_contacts_capabilities(config), p.CAPABILITIES)
            with self.assertRaisesRegex(ValueError, "contacts-key-not-independent"):
                build_contacts_services(
                    config | {"google_sheets": {"encryption_key_env": "VANCE_PEER_KEY"}}, store
                )
            with self.assertRaisesRegex(ValueError, "invalid-contacts-profile"):
                configured_contacts_capabilities(
                    config
                    | {
                        "google_contacts": config["google_contacts"]
                        | {"operations": ["people.updateContact"]}
                    }
                )


if __name__ == "__main__":
    unittest.main()
