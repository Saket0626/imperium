"""Jira metadata-only provider contract through a reviewed owner Studio action."""
from contextlib import contextmanager
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import jira_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.jira_connection import JiraConnectionStore
from imperium.pilot.read_providers import JIRA
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.jira_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_google_workspace_provider import FixtureServer, provider
import test_pilot_google_tasks_workflow as peers

SUBJECT = "712020:fixture-account-id"
CLOUD = "11111111-1111-1111-1111-111111111111"
SITE = "https://synthetic-example.atlassian.net"
ISSUE = "4730136841"
TOKEN = "synthetic-jira-oauth-example"
PRIVATE = "Confidential fixture <img src=x onerror=forbidden()>"
EMAIL = "fixture-private-user@example.invalid"
DESC = "private nested status description"
URL = SITE + "/browse/EXAMPLE-42"
AVATAR = "https://images.invalid/private-avatar"
LAST_MODIFIED = "2026-11-28T12:30:00.123000Z"
CREATED = "2026-11-15T10:00:00Z"
ROOT = "/ex/jira/" + CLOUD + "/rest/api/3"
ISSUE_PATH = ROOT + "/issue/" + ISSUE
IDENTITY_PATH = ROOT + "/myself"
RESOURCE_PATH = "/oauth/token/accessible-resources"
EXACT = f'Read Jira metadata for issue ID "{ISSUE}"'
ARGS = {"issue_id": ISSUE}
ISSUE_PARAMS = {"fields": ["summary,status,issuetype,created,updated"], "fieldsByKeys": ["false"]}

def resource(**changes):
    return provider(RESOURCE_PATH, [{"id": CLOUD, "url": SITE, "scopes": sorted(p.SCOPES),
                                    "name": "Private Jira site", "avatarUrl": AVATAR} | changes])

def identity(**changes):
    return provider(IDENTITY_PATH, {"accountId": SUBJECT, "active": True,
                                    "accountType": "atlassian", "emailAddress": EMAIL,
                                    "avatarUrls": {"16x16": AVATAR}} | changes)

def metadata(**changes):
    return provider(ISSUE_PATH, {"id": ISSUE, "key": "EXAMPLE-42", "self": URL, "expand": "renderedFields",
        "fields": {"summary": PRIVATE, "status": {"name": "In progress", "description": DESC,
                    "self": URL, "iconUrl": AVATAR, "statusCategory": {"name":"In Progress"}},
                   "issuetype": {"name": "Task", "description": DESC, "iconUrl": AVATAR,
                                 "self": URL, "id": "12", "subtask": False},
                   "created": "2026-11-15T10:00:00Z", "updated": "2026-11-28T06:30:00.123-0600"}}
        | changes)

class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (method != "GET" or parsed.scheme != "https" or parsed.netloc != "api.atlassian.com"
            or parsed.path not in {RESOURCE_PATH, IDENTITY_PATH, ISSUE_PATH} or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("data", "json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected fixture Jira request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


def check_calls(calls):
    assert [c["path"] for c in calls] == [RESOURCE_PATH, IDENTITY_PATH, ISSUE_PATH, IDENTITY_PATH, RESOURCE_PATH]
    for i,c in enumerate(calls):
        assert c["cookie"] is None and c["method"] == "GET"
        assert c["params"] == (ISSUE_PARAMS if i == 2 else {})
        assert c["authorization"] == "Bearer " + TOKEN


class JiraWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = JiraConnectionStore(
            self.f.path / "jira", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.jira_manager = self.manager
        self.f.pilot.jira_connector = self.connector
        self.f.pilot.jira_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return {"subject": SUBJECT, "cloud_id": CLOUD, "site_url": SITE, "grant_context": "site-restricted", "scopes": sorted(p.SCOPES), "targets": [ISSUE],
                "access_token": TOKEN, "expires_at": self.f.now + 1800}

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account),
                                   expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Jira HTTP")
        return p.JiraConnector(account, grant.subject, grant.cloud_id, grant.site_url, grant.revision, grant.account_epoch,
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
        self.assertEqual(response["timing"]["planning_path"], "jira-exact-owner-read-review", response)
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
        for value in (PRIVATE, DESC, EMAIL, SUBJECT, TOKEN, URL, AVATAR, CLOUD, SITE, "EXAMPLE-42", "Private Jira site", '"identity_before"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (ISSUE, PRIVATE, URL, AVATAR, SUBJECT, EMAIL, DESC, CLOUD, SITE):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_read_review_transient_receipt_and_revoke(self):
        session = self.session()
        other_grant = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare issue metadata", "text": EXACT}])
        with self.server([resource(), identity(), metadata(), identity(), resource()]) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            record = self.store.task(action)
            self.assertEqual(record["state"], "verified", record)
            self.assertEqual(record["result"], {"provider": p.PROVIDER, "operation": p.ISSUE_GET,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            check_calls(http.calls)
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection, {"metadata_retention": "transient-only",
                "issue": {"summary": PRIVATE, "status": "In progress", "issue_type": "Task", "created_at": CREATED, "updated_at": LAST_MODIFIED},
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

    def test_wrong_identity_scope_resource_or_content_rejected(self):
        for responses in (
            [resource(id="222")], [resource(url="https://other.atlassian.net")],
            [resource(scopes=["read:jira-work"])], [resource(scopes=sorted(p.SCOPES | {"write:jira-work"}))],
            [provider(RESOURCE_PATH, [])], [provider(RESOURCE_PATH, [resource()[1][0], resource()[1][0]])],
            [resource(), identity(accountId="wrong-account")],
            [resource(), identity(active=False)], [resource(), identity(accountType="app")],
            [resource(), identity(), metadata(id="999")],
            [resource(), identity(), metadata(fields=metadata()[1]["fields"] | {"description": DESC})],
            [resource(), identity(), metadata(fields=metadata()[1]["fields"] | {"comment": {"comments":[]}})],
            [resource(), identity(), metadata(fields=metadata()[1]["fields"] | {"updated": "invalid"})],
            [resource(), identity(), metadata(), identity(accountId="wrong-account")],
            [resource(), identity(), metadata(), identity(), resource(scopes=["read:jira-work"])],
        ):
            with self.subTest(count=len(responses)), self.server(responses):
                grant = self.manager.load(self.account)
                connector = self.connector(self.account, grant)
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.ISSUE_GET, ARGS, "fixture", lambda: True)
                connector.close()
        self.no_private_persistence()

    def test_closed_configuration_scope_and_unadmitted_issue_no_http(self):
        self.assertEqual(exact_arguments(EXACT, p.ISSUE_GET), ARGS)
        for malformed in (EXACT + " render it", EXACT.replace(ISSUE, "../file"), "Read Jira metadata for issue ID " + URL):
            self.assertIsNone(exact_arguments(malformed, p.ISSUE_GET))
        profile = {"enabled": True, "expected_subject": SUBJECT, "expected_cloud_id": CLOUD, "expected_site_url": SITE, "account_context": "site-restricted", "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_JIRA_ENCRYPTION_KEY", "operations": [p.ISSUE_GET]}
        self.assertEqual(configured_read_capabilities({"jira": profile}, JIRA), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": 123},
                        {"access_token": TOKEN}, {"expected_site_url": "https://evil.invalid"}, {"expected_cloud_id": "wrong"}, {"account_context": "account-level"}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"jira": profile | changes}, JIRA)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"jira": profile, "google": {"encryption_key_env": "vance_jira_encryption_key"}}, JIRA)
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for candidate, args, error in (
                (grant, {"issue_id": "999"}, "jira-target-not-admitted"),
                (replace(grant, scopes=grant.scopes | {"write:jira-work"}), ARGS, "jira-scope-missing-or-unapproved"),
                (replace(grant, scopes=grant.scopes - {"read:jira-user"}), ARGS, "jira-scope-missing-or-unapproved"),
                (replace(grant, expires_at=self.f.now-1), ARGS, "jira-reconnect-required"),
                (replace(grant, grant_context="account-level"), ARGS, "jira-connection-changed"),
            ):
                connector = p.JiraConnector(self.account, grant.subject, grant.cloud_id, grant.site_url, grant.revision, grant.account_epoch,
                                             lambda _: candidate, transient_output=True, clock=lambda: self.f.now)
                self.addCleanup(connector.close)
                with self.assertRaisesRegex(p.ProviderError, error):
                    connector.execute(p.ISSUE_GET, args, "fixture", lambda: True)
            outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
