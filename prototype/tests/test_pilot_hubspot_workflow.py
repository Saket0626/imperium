"""HubSpot metadata-only provider contract through a reviewed owner Studio action."""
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

from imperium.pilot import hubspot_provider as p, local_review, transient_read, studio_read_targets
from imperium.pilot.hubspot_connection import HubSpotConnectionStore
from imperium.pilot.read_providers import HUBSPOT
from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.hubspot_plan import exact_arguments
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_google_workspace_provider import provider
import test_pilot_google_tasks_workflow as peers

SUBJECT = "12345678901"
PORTAL = "528419534"
APP = "33984419"
CLIENT = "11111111-1111-1111-1111-111111111111"
SECRET = "22222222-2222-2222-2222-222222222222"
COMPANY = "7784941941"
TOKEN = "synthetic-hubspot-oauth-example"
PRIVATE = "Confidential fixture <img src=x onerror=forbidden()>"
INDUSTRY = "ENGINEERING"
EMAIL = "fixture-private-user@example.invalid"
URL = "https://app.hubspot.com/contacts/" + PORTAL + "/record/0-2/" + COMPANY
DOMAIN = "private-fixture.example"
LAST_MODIFIED = "2026-11-28T12:30:00Z"
CREATED = "2026-11-15T10:00:00Z"
COMPANY_PATH = "/crm/objects/2026-09/companies/" + COMPANY
IDENTITY_PATH = "/oauth/2026-09/token/introspect"
EXACT = f'Read HubSpot metadata for company ID "{COMPANY}"'
ARGS = {"company_id": COMPANY}
IDENTITY_FORM = {"client_id": [CLIENT], "client_secret": [SECRET],
                 "token_type_hint": ["access_token"], "token": [TOKEN]}
COMPANY_PARAMS = {"properties": ["name,industry"], "archived": ["false"]}

def identity(**changes):
    return provider(IDENTITY_PATH, {
        "active": True, "token": TOKEN, "token_type": "Bearer", "token_use": "access_token",
        "user_id": int(SUBJECT), "hub_id": int(PORTAL), "app_id": int(APP), "client_id": CLIENT,
        "scopes": sorted(p.SCOPES), "expires_in": 1790, "user": EMAIL, "hub_domain": DOMAIN,
        "signed_access_token": {"signature": "secret-signed-fixture", "scopes": "opaque"},
    } | changes)

def metadata(**changes):
    return provider(COMPANY_PATH, {"id": COMPANY, "createdAt": CREATED, "updatedAt": LAST_MODIFIED,
        "archived": False, "properties": {"name": PRIVATE, "industry": INDUSTRY, "hs_object_id": COMPANY},
        "url": URL,
    } | changes)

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
        expected = (method == "POST" and parsed.netloc == "api.hubspot.com" and parsed.path == IDENTITY_PATH
                    or method == "GET" and parsed.netloc == "api.hubapi.com" and parsed.path == COMPANY_PATH)
        if (not expected or parsed.scheme != "https" or parsed.query or parsed.fragment
            or self.trust_env or not self.verify or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True or any(k in kwargs for k in ("json", "files"))):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected fixture HubSpot request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs)


def check_calls(calls):
    assert [c["path"] for c in calls] == [IDENTITY_PATH, COMPANY_PATH, IDENTITY_PATH]
    for i,c in enumerate(calls):
        assert c["cookie"] is None
        assert c["method"] == ("GET" if i == 1 else "POST")
        assert c["params"] == (COMPANY_PARAMS if i == 1 else {})
        assert c["body"] == ({} if i == 1 else IDENTITY_FORM)
        assert c["authorization"] == ("Bearer " + TOKEN if i == 1 else None)


class HubSpotWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.peer = peers.TasksWorkflowTests()
        self.peer.setUp()
        self.addCleanup(self.peer.doCleanups)
        self.f = self.peer.f
        self.store, self.account = self.f.store, self.f.account
        self.manager = HubSpotConnectionStore(
            self.f.path / "hubspot", Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.apply_external_read_connection_change, clock=lambda: self.f.now,
        )
        self.manager.publish(self.account, expected_revision=0, expected_epoch=self.epoch(), credentials=self.credentials())
        self.http_session = None
        self.f.pilot.hubspot_manager = self.manager
        self.f.pilot.hubspot_connector = self.connector
        self.f.pilot.hubspot_capabilities = dict(p.CAPABILITIES)
        self.f.pilot.capabilities.update(p.CAPABILITIES)
        self.f.pilot.reasoner = NoReadyModel()
        self.f.pilot.daily_model_calls = 0

    def credentials(self):
        return {"subject": SUBJECT, "portal_id": PORTAL, "app_id": APP, "client_id": CLIENT, "client_secret": SECRET, "scopes": sorted(p.SCOPES), "targets": [COMPANY],
                "access_token": TOKEN, "expires_at": self.f.now + 1800}

    def epoch(self):
        return self.store.read_admission_epoch(p.NAMESPACE, self.account)

    def revoke(self):
        return self.manager.revoke(self.account, expected_revision=self.manager.revision(self.account),
                                   expected_epoch=self.epoch())

    def connector(self, account, grant):
        if self.http_session is None:
            raise AssertionError("unexpected HubSpot HTTP")
        return p.HubSpotConnector(account, grant.subject, grant.portal_id, grant.app_id, grant.client_id, grant.revision, grant.account_epoch,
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
        self.assertEqual(response["timing"]["planning_path"], "hubspot-exact-owner-read-review", response)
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
        for value in (PRIVATE, INDUSTRY, EMAIL, SUBJECT, TOKEN, URL, DOMAIN, PORTAL, APP, CLIENT, SECRET, "secret-signed-fixture", '"identity_before"'):
            self.assertNotIn(value, dump)
        history = json.dumps(self.store.history(self.account, for_reasoning=True))
        for value in (COMPANY, PRIVATE, URL, DOMAIN, SUBJECT, EMAIL, INDUSTRY, PORTAL, APP, CLIENT, SECRET):
            self.assertNotIn(value, history)
        self.assertEqual(self.f.pilot.reasoner.calls, 0)

    def test_read_review_transient_receipt_and_revoke(self):
        session = self.session()
        other_grant = self.peer.manager.load(self.account)
        chooser = studio_read_targets.project(session, p.NAMESPACE, session.context_generation(), session.generation)
        self.assertEqual(chooser["targets"][0]["commands"], [{"label": "Prepare company metadata", "text": EXACT}])
        with self.server([identity(), metadata(), identity()]) as http:
            action, slot = self.approve(session)
            self.assertFalse(http.calls)
            self.assertFalse(local_review.run_approved(self.f.pilot, self.account, action))
            self.assertFalse(http.calls)
            self.assertTrue(local_review.run_approved(self.f.pilot, self.account, action, transient=slot))
            record = self.store.task(action)
            self.assertEqual(record["state"], "verified", record)
            self.assertEqual(record["result"], {"provider": p.PROVIDER, "operation": p.COMPANY_GET,
                "verified": True, "retrieved_at": p._utc(self.f.now), "provider_metadata_persisted": False})
            check_calls(http.calls)
            with session.lock:
                frame = slot.consume()
                self.assertTrue(slot.presentation_current())
            projection = frame["projection"]
            self.assertEqual(projection, {"metadata_retention": "transient-only",
                "company": {"name": PRIVATE, "industry": INDUSTRY, "created_at": CREATED, "updated_at": LAST_MODIFIED},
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
        for responses in (
            [identity(active=False)], [identity(user_id=222)], [identity(hub_id=333)],
            [identity(app_id=444)], [identity(client_id=SECRET)], [identity(token="wrong-token")],
            [identity(expires_in=0)], [identity(expires_in=1801)],
            [identity(scopes=["oauth"])], [identity(scopes=sorted(p.SCOPES | {"crm.objects.companies.write"}))],
            [identity(), metadata(id="999")], [identity(), metadata(archived=True)],
            [identity(), metadata(properties={"name": PRIVATE, "phone": "hidden"})],
            [identity(), metadata(associations={"contacts": {"results": [{"id": "99"}]}})],
            [identity(), metadata(updatedAt="2026-11-28T12:30:00-06:00")],
            [identity(), metadata(), identity(user_id=222)],
        ):
            with self.subTest(count=len(responses)), self.server(responses):
                grant = self.manager.load(self.account)
                connector = self.connector(self.account, grant)
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.COMPANY_GET, ARGS, "fixture", lambda: True)
                connector.close()
        self.no_private_persistence()

    def test_closed_configuration_scope_and_unadmitted_company_no_http(self):
        self.assertEqual(exact_arguments(EXACT, p.COMPANY_GET), ARGS)
        for malformed in (EXACT + " render it", EXACT.replace(COMPANY, "../file"), "Read HubSpot metadata for company ID " + URL):
            self.assertIsNone(exact_arguments(malformed, p.COMPANY_GET))
        profile = {"enabled": True, "expected_subject": SUBJECT, "expected_portal_id": PORTAL, "expected_app_id": APP, "client_id": CLIENT, "account_context": "oauth-installation", "metadata_retention": "transient-only",
                   "encryption_key_env": "VANCE_HUBSPOT_ENCRYPTION_KEY", "operations": [p.COMPANY_GET]}
        self.assertEqual(configured_read_capabilities({"hubspot": profile}, HUBSPOT), p.CAPABILITIES)
        for changes in ({"metadata_retention": "durable"}, {"expected_subject": 123},
                        {"access_token": TOKEN}, {"client_secret": SECRET}, {"expected_portal_id": 12}, {"expected_app_id": None}, {"encryption_key_env": "VANCE_GOOGLE_KEY"}):
            with self.assertRaises(ValueError):
                configured_read_capabilities({"hubspot": profile | changes}, HUBSPOT)
        with self.assertRaises(ValueError):
            configured_read_capabilities({"hubspot": profile, "google": {"encryption_key_env": "vance_hubspot_encryption_key"}}, HUBSPOT)
        grant = self.manager.load(self.account)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound:
            for candidate, args, error in (
                (grant, {"company_id": "999"}, "hubspot-target-not-admitted"),
                (replace(grant, scopes=grant.scopes | {"crm.objects.companies.write"}), ARGS, "hubspot-scope-missing-or-unapproved"),
                (replace(grant, scopes=grant.scopes - {"oauth"}), ARGS, "hubspot-scope-missing-or-unapproved"),
                (replace(grant, expires_at=self.f.now-1), ARGS, "hubspot-reconnect-required"),
            ):
                connector = p.HubSpotConnector(self.account, grant.subject, grant.portal_id, grant.app_id, grant.client_id, grant.revision, grant.account_epoch,
                                             lambda _: candidate, transient_output=True, clock=lambda: self.f.now)
                self.addCleanup(connector.close)
                with self.assertRaisesRegex(p.ProviderError, error):
                    connector.execute(p.COMPANY_GET, args, "fixture", lambda: True)
            outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
