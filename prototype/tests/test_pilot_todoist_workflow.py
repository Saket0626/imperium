"""Todoist provider contract tested through exact owner review in local Studio."""
from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import todoist_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.todoist_connection import TodoistConnectionStore
from imperium.pilot.read_providers import TODOIST
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.todoist_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_google_workspace_provider import FixtureServer, provider
import test_pilot_google_tasks_workflow as peers

SUBJECT = "123456789"
PROJECT = "6XGgm6PHrGgMpCFX"
TOKEN = "synthetic-todoist-oauth-example"
PRIVATE = "Take notes <img src=x onerror=forbidden()>"
PROJECT_NAME = "Fixture private project"
CURSOR = "never-display-or-retain-cursor"
PROJECT_PATH = "/api/v1/projects/" + PROJECT
TASKS_PATH = "/api/v1/tasks"
IDENTITY_PATH = "/api/v1/user"
EXACT = f'Read Todoist active tasks for project ID "{PROJECT}" limit 5'
ARGS = {"project_id": PROJECT, "max_results": 5}


def identity(**changes):
    return provider(IDENTITY_PATH, {"id": SUBJECT} | changes)


def project(**changes):
    return provider(PROJECT_PATH, {"id": PROJECT, "creator_uid": SUBJECT, "role": "admin",
        "is_archived": False, "is_deleted": False, "is_frozen": False, "is_shared": False,
        "access": None, "name": PROJECT_NAME, "description": "non-selected project description"} | changes)


def task(**changes):
    return {"id": "6XGgmFVcrG5RRjVr", "project_id": PROJECT, "user_id": SUBJECT, "checked": False, "is_deleted": False,
            "priority": 3, "content": PRIVATE, "description": "non-selected task description",
            "due": {"date": "2026-12-03", "string": "next Thursday"}} | changes


def page(*rows):
    return provider(TASKS_PATH, {"results": list(rows) if rows else [task()], "next_cursor": CURSOR})


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (method != "GET" or parsed.scheme != "https" or parsed.netloc != "api.todoist.com"
            or parsed.path not in {IDENTITY_PATH, PROJECT_PATH, TASKS_PATH} or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("data", "json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected fixture Todoist request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


class TodoistWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = TodoistConnectionStore(
            self.f.path / "todoist", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials={
            "subject": SUBJECT, "scopes": sorted(p.SCOPES), "targets": [PROJECT],
            "access_token": TOKEN, "expires_at": self.f.now + 1800,
        })
        self.http_session = None
        self.f.pilot.todoist_manager = self.manager
        self.f.pilot.todoist_connector = self.connector
        self.f.pilot.todoist_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account),
                                   expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Todoist HTTP")
        return p.TodoistConnector(account, grant.subject, grant.revision, grant.account_epoch,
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
        self.assertEqual(response["timing"]["planning_path"], "todoist-exact-owner-read-review", response)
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
        for value in (PRIVATE, PROJECT_NAME, SUBJECT, TOKEN, CURSOR, "non-selected task description", '"identity_before"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        self.assertNotIn(PROJECT, history)
        self.assertNotIn(PRIVATE, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_read_review_transient_receipt_and_revoke(self):
        session = self.session()
        other_grant = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare 5-task page", "text": EXACT}])
        with self.server([identity(), project(), page(), project(), identity()]) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            record = self.store.task(action)
            self.assertEqual(record["state"], "verified", record)
            self.assertEqual(record["result"], {"provider": p.PROVIDER, "operation": p.TASKS_LIST,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            self.assertEqual([c["path"] for c in http.calls], [IDENTITY_PATH, PROJECT_PATH, TASKS_PATH, PROJECT_PATH, IDENTITY_PATH])
            self.assertEqual(http.calls[2]["params"], {"project_id": [PROJECT], "limit": ["5"]})
            self.assertTrue(all(c["authorization"] == "Bearer " + TOKEN for c in http.calls))
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            self.assertEqual(frame["projection"]["page"]["rows"], [{"title": PRIVATE, "priority": 3,
                "due_date": "2026-12-03", "due_precision": "date"}])
            self.assertTrue(frame["projection"]["page"]["more_available"])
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

    def test_private_project_changes_or_wrong_project_rejected(self):
        for responses in (
            [identity(), project(is_shared=True)],
            [identity(), project(parent_id="SharedParent")],
            [identity(), project(), page(task(project_id="OtherProject"))],
            [identity(), project(), page(task(user_id="OtherSubject"))],
            [identity(), project(), page(task(checked=True))],
            [identity(), project(), page(), project(is_archived=True)],
            [identity(), project(), page(), project(), identity(id="OtherSubject")],
        ):
            with self.subTest(responses=responses), self.server(responses):
                grant = self.manager.load(self.account)
                connector = self.connector(self.account, grant)
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.TASKS_LIST, ARGS, "fixture", lambda: True)
                connector.close()

    def test_closed_arguments_and_independent_configuration(self):
        self.assertEqual(exact_arguments(EXACT, p.TASKS_LIST), ARGS)
        for malformed in (EXACT + " then create a task", EXACT.replace("limit 5", "limit 11"),
                          EXACT.replace(PROJECT, "../user")):
            self.assertIsNone(exact_arguments(malformed, p.TASKS_LIST))
        profile = {"enabled": True, "expected_subject": SUBJECT, "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_TODOIST_ENCRYPTION_KEY", "operations": [p.TASKS_LIST]}
        self.assertEqual(configured_read_capabilities({"todoist": profile}, TODOIST), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": "../../user"},
                        {"access_token": TOKEN}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"todoist": profile | changes}, TODOIST)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"todoist": profile, "google": {"encryption_key_env": "vance_todoist_encryption_key"}}, TODOIST)

    def test_wrong_target_no_http_and_grant_scope_validation(self):
        session = self.session()
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            reply = session.generate(EXACT.replace(PROJECT, "OtherProject"), *session.begin(EXACT.replace(PROJECT, "OtherProject")))
            self.assertIsNone(reply.get("action_id"), reply)
            connector = p.TodoistConnector(self.account, grant.subject, grant.revision, grant.account_epoch,
                                           self.manager.load, transient_output=True, clock=lambda: self.f.now)
            self.addCleanup(connector.close)
            with self.assertRaisesRegex(p.ProviderError, "todoist-target-not-admitted"):
                connector.execute(p.TASKS_LIST, ARGS | {"project_id":"OtherProject"}, "fixture", lambda: True)
            outbound.assert_not_called()
