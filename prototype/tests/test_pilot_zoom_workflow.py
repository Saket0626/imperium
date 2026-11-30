"""Zoom self-hosted meeting provider contract through a reviewed owner Studio action."""
from contextlib import contextmanager
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import zoom_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.zoom_connection import ZoomConnectionStore
from imperium.pilot.read_providers import ZOOM
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.zoom_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_google_workspace_provider import FixtureServer, provider
import test_pilot_google_tasks_workflow as peers

SUBJECT = "FixtureZoomSubject001"
ZOOM_ACCOUNT_ID = "FixtureZoomAccount001"
TOKEN = "synthetic-zoom-user-oauth-example"
PRIVATE = "Private review <img src=x onerror=forbidden()>"
AGENDA = "fixture private agenda never retained"
EMAIL = "private-fixture@example.invalid"
JOIN_URL = "https://zoom.invalid/j/12345678901?pwd=fixture-join-secret"
PMI = "12345678901"
CURSOR = "synthetic-continuation-not-retained"
START_AT = "2026-12-03T14:30:00Z"
LIST_PATH = "/v2/users/me/meetings"
IDENTITY_PATH = "/v2/users/me"
EXACT = f'Read Zoom upcoming hosted meetings for user ID "{SUBJECT}" limit 5'
ARGS = {"user_id": SUBJECT, "max_results": 5}


def identity(**changes):
    return provider(IDENTITY_PATH, {"id": SUBJECT, "account_id": ZOOM_ACCOUNT_ID, "type": 1,
        "status": "active", "email": EMAIL, "pmi": int(PMI)} | changes)


def meeting(**changes):
    return {"id": 98765432101, "host_id": SUBJECT, "topic": PRIVATE, "type": 2,
            "start_time": START_AT, "duration": 30, "timezone": "America/Chicago",
            "join_url": JOIN_URL, "agenda": AGENDA, "uuid": "synthetic-meeting-instance-id"} | changes


def page(*rows, **changes):
    return provider(LIST_PATH, {"meetings": list(rows) if rows else [meeting()],
        "page_size": 5, "page_count": 2, "page_number": 1, "total_records": 6,
        "next_page_token": CURSOR} | changes)


def example_page():
    return page(
        meeting(),
        meeting(id=98765432102, type=8, topic="private recurring title omitted"),
        meeting(id=98765432103, start_time="2020-01-01T00:00:00Z", topic="private elapsed title omitted"),
        meeting(id=98765432104, pmi=PMI, topic="private PMI title omitted"),
    )


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (method != "GET" or parsed.scheme != "https" or parsed.netloc != "api.zoom.us"
            or parsed.path not in {IDENTITY_PATH, LIST_PATH} or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("data", "json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected fixture Zoom request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


class ZoomWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = ZoomConnectionStore(
            self.f.path / "zoom", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.zoom_manager = self.manager
        self.f.pilot.zoom_connector = self.connector
        self.f.pilot.zoom_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return {"subject": SUBJECT, "zoom_account_id": ZOOM_ACCOUNT_ID, "scopes": sorted(p.SCOPES), "targets": [SUBJECT],
                "access_token": TOKEN, "expires_at": self.f.now + 1800}

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account),
                                   expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Zoom HTTP")
        return p.ZoomConnector(account, grant.subject, grant.zoom_account_id, grant.revision, grant.account_epoch,
                                 self.manager.load, transient_output=True, session=self.http_session,
                                 clock=lambda: self.f.now)

    @contextmanager
    def server(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        self.http_session = LocalSession(server)
        try:
            yield server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
        finally:
            self.http_session.close()
            self.http_session = None
            server.close()

    def session(self):
        self.f.pilot.sms_adapter = None
        session = LocalVoiceSession(self.f.pilot, self.account)
        self.addCleanup(session.close)
        session.local_review_enabled = True
        return session

    def approve(self, session):
        response = session.generate(EXACT, *session.begin(EXACT))
        self.assertEqual(response["timing"]["model_ms"], 0)
        self.assertEqual(response["timing"]["planning_path"], "zoom-exact-owner-read-review", response)
        action = response["action_id"]
        review = local_review.prepare(session, action)
        self.assertEqual(review["arguments"], ARGS)
        self.assertEqual(local_review.approve(session, action, "f"*64), "unavailable")
        self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
        slot = transient_read.capture(session, action, p.NAMESPACE, p.PROVIDER)
        self.assertIsNotNone(slot)
        self.addCleanup(slot.close)
        return action, slot

    def no_private_persistence(self):
        with self.store.read_db() as db:
            dump = "\n".join(db.iterdump())
        for value in (PRIVATE, AGENDA, EMAIL, ZOOM_ACCOUNT_ID, TOKEN, JOIN_URL, PMI, CURSOR,
                      "private recurring title omitted", "private elapsed title omitted", "private PMI title omitted",
                      "synthetic-meeting-instance-id", '"identity_before"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (SUBJECT, PRIVATE, JOIN_URL, PMI, CURSOR, ZOOM_ACCOUNT_ID, EMAIL, AGENDA):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_read_review_transient_receipt_and_revoke(self):
        session = self.session()
        other_grant = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare 5-meeting page", "text": EXACT}])
        with self.server([identity(), example_page(), identity()]) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            record = self.store.task(action)
            self.assertEqual(record["state"], "verified", record)
            self.assertEqual(record["result"], {"provider": p.PROVIDER, "operation": p.MEETINGS_LIST,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            self.assertEqual([c["path"] for c in http.calls], [IDENTITY_PATH, LIST_PATH, IDENTITY_PATH])
            self.assertTrue(all(c["method"] == "GET" and c["authorization"] == "Bearer " + TOKEN
                                and c["cookie"] is None for c in http.calls))
            self.assertEqual(http.calls[1]["params"], {"type": ["upcoming"], "page_size": ["5"]})
            self.assertEqual(http.calls[0]["params"], {})
            self.assertEqual(http.calls[2]["params"], {})
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection, {"metadata_retention": "transient-only",
                "page": {"rows": [{"topic": PRIVATE, "start_at": START_AT, "duration_minutes": 30}],
                         "omitted_count": 3, "more_available": True,
                         "coverage": "bounded-first-page-future-single-hosted-meetings"},
                "ownership_verified": False, "recipient_authorized": False, "auto_import": False})
            self.assertIsNone(slot.consume())
            self.no_private_persistence()
        self.assertEqual(self.revoke(), 2)
        self.assertIsNone(self.manager.load(self.account))
        self.assertEqual(self.peer.manager.load(self.account), other_grant)
        self.assertIsNone(self.store.task(action)["result"])

    def test_revoke_before_dispatch(self):
        session = self.session()
        action, slot = self.approve(session)
        self.assertEqual(self.revoke(), 2)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            local_review.run_approved(self.f.pilot, self.account, action, transient=slot)
            outbound.assert_not_called()
        self.assertIsNone(slot.consume())
        self.assertNotEqual(self.store.task(action)["state"], "verified")
        self.no_private_persistence()

    def test_wrong_identity_tenant_host_entitlement_or_sensitive_shape_rejected(self):
        for responses in (
            [identity(id="WrongSubject")],
            [identity(account_id="WrongTenant")],
            [identity(type=4)],
            [identity(status="pending")],
            [identity(), page(meeting(host_id="WrongHost"))],
            [identity(), page(meeting(password="unexpected"))],
            [identity(), page(meeting(start_url="unexpected-host-secret"))],
            [identity(), page(meeting(participants=[]))],
            [identity(), page(meeting(recordings=[]))],
            [identity(), page(meeting(type=1))],
            [identity(), page(meeting(), meeting())],
            [identity(), page(page_number=2)],
            [identity(), page(page_size=11)],
            [identity(), page(), identity(id="WrongSubject")],
            [identity(), page(), identity(type=2)],
        ):
            with self.subTest(case=len(responses)), self.server(responses):
                grant = self.manager.load(self.account)
                connector = self.connector(self.account, grant)
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.MEETINGS_LIST, ARGS, "fixture", lambda: True)
                connector.close()
        self.no_private_persistence()

    def test_closed_configuration_scope_and_unadmitted_user_no_http(self):
        self.assertEqual(exact_arguments(EXACT, p.MEETINGS_LIST), ARGS)
        for malformed in (EXACT + " render it", EXACT.replace(SUBJECT, "../user"), EXACT.replace("limit 5", "limit 11")):
            self.assertIsNone(exact_arguments(malformed, p.MEETINGS_LIST))
        profile = {"enabled": True, "expected_subject": SUBJECT, "expected_account_id": ZOOM_ACCOUNT_ID,
                   "account_context": "user-managed", "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_ZOOM_ENCRYPTION_KEY", "operations": [p.MEETINGS_LIST]}
        self.assertEqual(configured_read_capabilities({"zoom": profile}, ZOOM), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": 123}, {"account_context": "admin-managed"},
                        {"access_token": TOKEN}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"zoom": profile | changes}, ZOOM)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"zoom": profile, "google": {"encryption_key_env": "vance_zoom_encryption_key"}}, ZOOM)
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for candidate, args, error in (
                (grant, {"user_id": "OtherFixtureUser", "max_results": 5}, "zoom-target-not-admitted"),
                (replace(grant, scopes=grant.scopes | {"meeting:read:meeting"}), ARGS, "zoom-scope-missing-or-unapproved"),
                (replace(grant, scopes=grant.scopes - {"user:read:user"}), ARGS, "zoom-scope-missing-or-unapproved"),
            ):
                connector = p.ZoomConnector(self.account, grant.subject, grant.zoom_account_id, grant.revision, grant.account_epoch,
                                             lambda _: candidate, transient_output=True, clock=lambda: self.f.now)
                self.addCleanup(connector.close)
                with self.assertRaisesRegex(p.ProviderError, error):
                    connector.execute(p.MEETINGS_LIST, args, "fixture", lambda: True)
            outbound.assert_not_called()

    def test_copied_link_and_passcode_literals_are_not_displayed_as_topic(self):
        self.assertEqual(p._preview("Project review https://zoom.invalid/j/12345"), "Project review [link hidden]")
        self.assertEqual(p._preview(JOIN_URL), "(Meeting topic withheld)")
        self.assertEqual(p._preview("Meeting passcode: synthetic-secret"), "(Meeting topic withheld)")

    def test_empty_first_page_does_not_invent_meetings_or_complete_coverage(self):
        raw = {"meetings": [], "page_size": 0, "page_count": 0, "page_number": 1,
               "total_records": 0, "next_page_token": ""}
        checked = p._meeting_page(raw, ARGS, self.f.now)
        self.assertEqual(checked, {"rows": [], "omitted_count": 0, "more_available": False,
                                  "coverage": "bounded-first-page-future-single-hosted-meetings"})
        with self.assertRaises(p.ProviderError):
            p._meeting_page(raw | {"next_page_token": CURSOR}, ARGS, self.f.now)


if __name__ == "__main__":
    unittest.main()
