"""Calendly metadata-only provider contract through a reviewed owner Studio action."""
from contextlib import contextmanager
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

from cryptography.fernet import Fernet
import requests

from imperium.pilot import calendly_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.calendly_connection import CalendlyConnectionStore
from imperium.pilot.read_providers import CALENDLY
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.calendly_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_google_workspace_provider import provider
import test_pilot_google_tasks_workflow as peers

SUBJECT = "SyntheticFixtureUser"
ORG = "SyntheticFixtureOrg"
CLIENT = "fixture-calendly-client"
SECRET = "synthetic-calendly-client-secret"
EVENT = "SyntheticFixtureEventType"
TOKEN = "synthetic-calendly-oauth-example"
PRIVATE = "Confidential fixture <img src=x onerror=forbidden()>"
EMAIL = "fixture-private-user@example.invalid"
URL = "https://calendly.com/private-scheduling-fixture"
LOCATION = "fixture conference line"
NOTE = "fixture internal notes"
PROFILE_NAME = "fixture profile name"
EVENT_PATH = "/event_types/" + EVENT
IDENTITY_PATH = "/oauth/introspect"
USER_PATH = "/users/me"
EXACT = f'Read Calendly metadata for event type ID "{EVENT}"'
ARGS = {"event_type_id": EVENT}
IDENTITY_FORM = {"client_id": [CLIENT], "client_secret": [SECRET], "token": [TOKEN]}


def identity(now, **changes):
    return provider(IDENTITY_PATH, {
        "active": True, "token_type": "Bearer", "scope": " ".join(sorted(p.SCOPES)),
        "client_id": CLIENT, "owner": p.API + "/users/" + SUBJECT,
        "organization": p.API + "/organizations/" + ORG,
        "iat": now - 60, "exp": now + 1800,
    } | changes)


def user(**changes):
    return provider(USER_PATH, {"resource": {"uri": p.API + "/users/" + SUBJECT,
        "current_organization": p.API + "/organizations/" + ORG,
        "resource_type": "User", "email": EMAIL, "name": PROFILE_NAME, "scheduling_url": URL,
    } | changes})


def metadata(**changes):
    return provider(EVENT_PATH, {"resource": {"uri": p.API + "/event_types/" + EVENT,
        "profile": {"type": "User", "owner": p.API + "/users/" + SUBJECT, "name": PROFILE_NAME},
        "kind": "solo", "type": "StandardEventType", "deleted_at": None,
        "name": PRIVATE, "duration": 30, "active": True, "scheduling_url": URL,
        "description_plain": NOTE, "locations": [{"name": LOCATION}], "internal_note": NOTE,
        "custom_questions": [{"name": "Private fixture question"}], "secret": True,
    } | changes})


class FixtureServer:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.unexpected = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                parsed = urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode()
                fields = parse_qs(body, keep_blank_values=True)
                outer.calls.append(
                    {
                        "path": parsed.path,
                        "params": parse_qs(parsed.query, keep_blank_values=True),
                        "method": self.command,
                        "body": fields,
                        "authorization": self.headers.get("Authorization"),
                        "accept": self.headers.get("Accept"),
                        "encoding": self.headers.get("Accept-Encoding"),
                        "cookie": self.headers.get("Cookie"),
                    }
                )
                if not outer.responses:
                    outer.unexpected = True
                    self.send_error(500)
                    return
                path, data, status, headers, hook = outer.responses.pop(0)
                if parsed.path != path:
                    outer.unexpected = True
                    self.send_error(500)
                    return
                if hook:
                    hook()
                payload = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
                headers = dict(headers)
                self.send_response(status)
                self.send_header(
                    "Content-Type", headers.pop("Content-Type", "application/json; charset=UTF-8")
                )
                self.send_header("Content-Length", str(len(payload)))
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                try:
                    self.wfile.write(payload)
                except (OSError, ConnectionError):
                    pass

            do_POST = do_GET

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)



class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        expected = (method == "POST" and parsed.netloc == "auth.calendly.com" and parsed.path == IDENTITY_PATH
                    or method == "GET" and parsed.netloc == "api.calendly.com" and parsed.path in {USER_PATH, EVENT_PATH})
        if (not expected or parsed.scheme != "https" or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected fixture Calendly request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


def check_calls(calls):
    assert [c["path"] for c in calls] == [IDENTITY_PATH, USER_PATH, EVENT_PATH, USER_PATH, IDENTITY_PATH]
    for i,c in enumerate(calls):
        post = i in (0, 4)
        assert c["cookie"] is None
        assert c["method"] == ("POST" if post else "GET")
        assert c["params"] == {}
        assert c["body"] == (IDENTITY_FORM if post else {})
        assert c["authorization"] == (None if post else "Bearer " + TOKEN)


class CalendlyWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = CalendlyConnectionStore(
            self.f.path / "calendly", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.calendly_manager = self.manager
        self.f.pilot.calendly_connector = self.connector
        self.f.pilot.calendly_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return {"subject": SUBJECT, "organization_id": ORG, "client_id": CLIENT, "client_secret": SECRET, "scopes": sorted(p.SCOPES), "targets": [EVENT],
                "access_token": TOKEN, "expires_at": self.f.now + 1800}

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account),
                                   expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected Calendly HTTP")
        return p.CalendlyConnector(account, grant.subject, grant.organization_id, grant.client_id, grant.revision, grant.account_epoch,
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
        self.assertEqual(response["timing"]["planning_path"], "calendly-exact-owner-read-review", response)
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
        for value in (PRIVATE, LOCATION, EMAIL, SUBJECT, TOKEN, URL, NOTE, ORG, CLIENT, SECRET, PROFILE_NAME, "Private fixture question", '"identity_before"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (EVENT, PRIVATE, URL, NOTE, SUBJECT, EMAIL, LOCATION, ORG, CLIENT, SECRET, PROFILE_NAME):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_read_review_transient_receipt_and_revoke(self):
        session = self.session()
        other_grant = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare event type metadata", "text": EXACT}])
        with self.server([identity(self.f.now), user(), metadata(), user(), identity(self.f.now)]) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            record = self.store.task(action)
            self.assertEqual(record["state"], "verified", record)
            self.assertEqual(record["result"], {"provider": p.PROVIDER, "operation": p.EVENT_TYPE_GET,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            check_calls(http.calls)
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection, {"metadata_retention": "transient-only",
                "event_type": {"name": PRIVATE, "duration_minutes": 30, "active": True, "meeting_type": "solo"},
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

    def test_wrong_identity_scope_expiry_or_content_rejected(self):
        now = self.f.now
        for responses in (
            [identity(now, active=False)], [identity(now, scope="default")],
            [identity(now, scope="users:read")], [identity(now, scope="users:read event_types:write")],
            [identity(now, scope="users:read event_types:read availability:read")],
            [identity(now, owner=p.API+"/users/WrongOwner")],
            [identity(now, organization=p.API+"/organizations/WrongOrg")],
            [identity(now, client_id="wrong-client")], [identity(now, exp=now-1)],
            [identity(now, exp=now+7210)], [identity(now, iat=now+1)],
            [identity(now), user(uri=p.API+"/users/WrongOwner")],
            [identity(now), user(current_organization=p.API+"/organizations/WrongOrg")],
            [identity(now), user(), metadata(uri=p.API+"/event_types/WrongEvent")],
            [identity(now), user(), metadata(profile={"type": "User", "owner": p.API+"/users/WrongOwner"})],
            [identity(now), user(), metadata(profile={"type": "Team", "owner": p.API+"/users/"+SUBJECT})],
            [identity(now), user(), metadata(kind="group")], [identity(now), user(), metadata(type="AdhocEventType")],
            [identity(now), user(), metadata(deleted_at="removed")],
            [identity(now), user(), metadata(duration=True)], [identity(now), user(), metadata(active=1)],
            [identity(now), user(), metadata(), user(uri="wrong")],
            [identity(now), user(), metadata(), user(), identity(now, active=False)],
        ):
            with self.subTest(count=len(responses)), self.server(responses):
                grant = self.manager.load(self.account)
                connector = self.connector(self.account, grant)
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.EVENT_TYPE_GET, ARGS, "fixture", lambda: True)
                connector.close()
        self.no_private_persistence()

    def test_closed_configuration_scope_and_unadmitted_event_no_http(self):
        self.assertEqual(exact_arguments(EXACT, p.EVENT_TYPE_GET), ARGS)
        for malformed in (EXACT + " render it", EXACT.replace(EVENT, "../file"), "Read Calendly metadata for event type ID " + URL):
            self.assertIsNone(exact_arguments(malformed, p.EVENT_TYPE_GET))
        profile = {"enabled": True, "expected_subject": SUBJECT, "expected_organization_id": ORG, "client_id": CLIENT, "account_context": "scoped-oauth", "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_CALENDLY_ENCRYPTION_KEY", "operations": [p.EVENT_TYPE_GET]}
        self.assertEqual(configured_read_capabilities({"calendly": profile}, CALENDLY), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": 123},
                        {"access_token": TOKEN}, {"client_secret": SECRET}, {"expected_organization_id": "bad"}, {"client_id": None}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"calendly": profile | changes}, CALENDLY)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"calendly": profile, "google": {"encryption_key_env": "vance_calendly_encryption_key"}}, CALENDLY)
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for candidate, args, error in (
                (grant, {"event_type_id": "OtherFixtureEvent"}, "calendly-target-not-admitted"),
                (replace(grant, scopes=grant.scopes | {"event_types:write"}), ARGS, "calendly-scope-missing-or-unapproved"),
                (replace(grant, scopes=grant.scopes - {"users:read"}), ARGS, "calendly-scope-missing-or-unapproved"),
                (replace(grant, expires_at=self.f.now-1), ARGS, "calendly-reconnect-required"),
            ):
                connector = p.CalendlyConnector(self.account, grant.subject, grant.organization_id, grant.client_id, grant.revision, grant.account_epoch,
                                             lambda _: candidate, transient_output=True, clock=lambda: self.f.now)
                self.addCleanup(connector.close)
                with self.assertRaisesRegex(p.ProviderError, error):
                    connector.execute(p.EVENT_TYPE_GET, args, "fixture", lambda: True)
            outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
