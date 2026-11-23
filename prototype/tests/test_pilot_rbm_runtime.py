"""Provider-shaped RBM transport and the configured split ingress/worker path."""

import base64
from contextlib import redirect_stdout
from dataclasses import replace
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import requests

from imperium.pilot import contacts
from imperium.pilot.bandwidth import BandwidthAdapter
from imperium.pilot.company_controls import configure, settings
from imperium.pilot.cli import main
from imperium.pilot.contracts import Evidence
from imperium.pilot.config import build
from imperium.pilot.engine import Pilot
from imperium.pilot.google import EncryptedTokenStore
from imperium.pilot.policy import contact_decision
from imperium.pilot.privacy import erase_company
from imperium.pilot.rbm_runtime import RbmSessions, TesterCache, inspect_readiness
from imperium.pilot.receipts import render_receipt
from imperium.pilot.service import Application, WebhookIngress
from imperium.pilot.store import Store, utc
from test_pilot_rbm import AGENT, OTHER, OWNER, TOKEN
import test_pilot_rbm as fixtures


def service_account_json():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return json.dumps(
        {
            "type": "service_account",
            "client_email": "fixture@example.test",
            "private_key": key.decode(),
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    )


def oauth_scope(request):
    body = request.body.decode() if isinstance(request.body, bytes) else request.body
    claim = parse_qs(body)["assertion"][0].split(".")[1]
    data = json.loads(base64.urlsafe_b64decode(claim + "=" * (-len(claim) % 4)))
    return data["scope"].rsplit("/", 1)[-1]


class Response:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status
        self.headers = {"x-goog-request-id": "fixture-rbm-request", "x-request-id": "private\ninvalid"}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        pass

    def json(self):
        return self.body


class Provider:
    def __init__(self):
        self.gets = []
        self.posts = []
        self.capability_gets = []
        self.capability_status = 200
        self.invite = "ACCEPTED"
        self.phone = OWNER
        self.states = {}
        self.offline = False
        self.closed = False
        self.post_status = 200
        self.management = SimpleNamespace(get=self.get)
        self.messages = SimpleNamespace(get=self.get_capabilities, post=self.post)

    def get_capabilities(self, url, **kwargs):
        self.capability_gets.append((url, kwargs))
        return Response(
            {"features": ["RICHCARD_STANDALONE"], "carrier": "private-carrier"}, self.capability_status
        )

    def get(self, url, **kwargs):
        self.gets.append((url, kwargs))
        if self.offline:
            raise requests.Timeout()
        if url.endswith("/launch"):
            return Response(
                {
                    "name": "brands/fixture-brand/agents/vance-test/launch",
                    "rcsBusinessMessaging": {"launchDetails": self.states},
                }
            )
        assert url == f"https://businesscommunications.googleapis.com/v1/testers/{OWNER}"
        return Response(
            {
                "name": f"testers/{OWNER}",
                "phoneNumber": self.phone,
                "agentId": "vance-test",
                "inviteStatus": self.invite,
            }
        )

    def post(self, url, **kwargs):
        if "auth" in kwargs:
            kwargs["auth"](requests.PreparedRequest())
        self.posts.append((url, kwargs))
        message_id = kwargs["params"]["messageId"]
        return Response({"name": f"phones/{OWNER}/agentMessages/{message_id}"}, self.post_status)

    def close(self):
        self.closed = True


class RbmRuntimeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        state = Path(directory.name)
        self.store = Store(state / "pilot.sqlite3")
        self.store.register("owner", OWNER, OTHER, "1234567", "America/Chicago", sms_provider="bandwidth")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1,provisioned=1")
        self.config = {
            "version": 1,
            "state_directory": str(state),
            "rbm": {
                "owner": {
                    "agent": AGENT,
                    "brand_id": "fixture-brand",
                    "region": "us",
                    "webhook_token_env": "VANCE_FIXTURE_RBM_TOKEN",
                    "service_account_env": "VANCE_FIXTURE_RBM_KEY",
                }
            },
        }
        self.route = "/rcs/owner/callback"
        self.provider = Provider()
        self.environment = patch.dict(os.environ, {"VANCE_FIXTURE_RBM_TOKEN": TOKEN})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.ingress_owner = build(self.config, with_reasoning=False, rbm_role="ingress")
        self.addCleanup(self.ingress_owner.close)
        self.ingress = WebhookIngress(Application(self.ingress_owner, include_sms=False))

    def test_cli_readiness_stays_local_and_reports_an_unconfigured_owner(self):
        database = Path(self.store.path)
        config_path = database.with_name("readiness.json")
        config = dict(self.config)
        config.pop("rbm")
        config_path.write_text(json.dumps(config))
        before = database.read_bytes()
        console = StringIO()
        with (
            patch("imperium.pilot.cli.Store") as writer,
            patch("imperium.pilot.rbm_runtime.RbmSessions") as sessions,
            redirect_stdout(console),
        ):
            code = main(["--config", str(config_path), "rcs-readiness", "owner"])
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(console.getvalue()),
            {
                "route": "unconfigured",
                "account": "owner-phone-account",
                "provider": "not-requested",
                "handset_delivery": "unverified",
                "enabled": True,
                "provisioned": True,
            },
        )
        writer.assert_not_called()
        sessions.assert_not_called()
        self.assertEqual(before, database.read_bytes())

    def test_readiness_checks_exact_tester_launch_and_reachability_without_changing_authority(self):
        database = Path(self.store.path)
        before = database.read_bytes()
        with (
            patch.dict(os.environ, {"VANCE_FIXTURE_RBM_KEY": "fixture-secret"}),
            patch("imperium.pilot.rbm_runtime.RbmSessions", return_value=self.provider) as sessions,
        ):
            self.assertEqual(inspect_readiness(self.config, database, "owner")["service_account"], "present")
            sessions.assert_not_called()
            result = inspect_readiness(self.config, database, "owner", check_provider=True)
        self.assertEqual(result["tester"]["state"], "accepted")
        self.assertEqual(result["launch"]["state"], "tester-only")
        self.assertEqual(
            result["capabilities"],
            {"state": "reachable", "http_status": 200, "request_id": "fixture-rbm-request"},
        )
        self.assertEqual(result["handset_delivery"], "unverified")
        self.assertEqual(result["callback_token"], "valid")
        [(tester_url, tester_params), (launch_url, launch_params)] = self.provider.gets
        self.assertEqual(tester_url, f"https://businesscommunications.googleapis.com/v1/testers/{OWNER}")
        self.assertEqual(tester_params["params"], {"agentId": "vance-test"})
        self.assertEqual(
            launch_url,
            "https://businesscommunications.googleapis.com/v1/brands/fixture-brand/agents/vance-test/launch",
        )
        [(device_url, options)] = self.provider.capability_gets
        self.assertEqual(
            device_url, f"https://us-rcsbusinessmessaging.googleapis.com/v1/phones/{OWNER}/capabilities"
        )
        self.assertEqual(options["params"]["agentId"], AGENT)
        self.assertRegex(options["params"]["requestId"], "^[a-f0-9-]{36}$")
        self.assertTrue(
            all(args["allow_redirects"] is False for args in (options, tester_params, launch_params))
        )
        for hidden in (OWNER, AGENT, TOKEN, "fixture-secret", "private-carrier", "private\ninvalid"):
            self.assertNotIn(hidden, json.dumps(result))
        self.assertEqual(self.provider.posts, [])
        self.assertTrue(self.provider.closed)
        self.assertEqual(before, database.read_bytes())

    def test_readiness_distinguishes_missing_access_pending_approval_and_unverified_reachability(self):
        database = Path(self.store.path)
        self.assertEqual(
            inspect_readiness(self.config, database, "owner", check_provider=True)["provider"],
            "service-account-missing",
        )
        with (
            patch.dict(os.environ, {"VANCE_FIXTURE_RBM_KEY": "fixture"}),
            patch("imperium.pilot.rbm_runtime.RbmSessions", return_value=self.provider),
        ):
            for invite in ("PENDING", "DECLINED"):
                with self.subTest(invite=invite):
                    self.provider.invite = invite
                    result = inspect_readiness(self.config, database, "owner", check_provider=True)
                    self.assertEqual(result["tester"]["state"], invite.lower())
                    self.assertEqual(result["launch"]["state"], "not-checked")
            self.provider.invite = "ACCEPTED"
            self.provider.phone = OTHER
            result = inspect_readiness(self.config, database, "owner", check_provider=True)
            self.assertEqual(result["tester"]["state"], "wrong-resource")
            self.provider.phone = OWNER
            self.provider.states = {"region": {"launchState": "LAUNCH_STATE_PENDING"}}
            result = inspect_readiness(self.config, database, "owner", check_provider=True)
            self.assertEqual(result["launch"]["state"], "not-tester-only")
            self.assertEqual(self.provider.capability_gets, [])

            self.provider.states = {}
            self.provider.capability_status = 404
            result = inspect_readiness(self.config, database, "owner", check_provider=True)
            self.assertEqual(result["capabilities"]["state"], "reachability-unverified")
            self.assertEqual(result["capabilities"]["http_status"], 404)
            self.assertEqual(result["handset_delivery"], "unverified")
            self.assertEqual(self.provider.posts, [])

    def test_readiness_uses_separate_sdk_scopes_and_does_not_follow_a_redirect(self):
        calls = []

        def send(_adapter, request, **kwargs):
            reply = requests.Response()
            reply.url, reply.request, reply.status_code = request.url, request, 200
            url = urlsplit(request.url)
            if request.url == "https://oauth2.googleapis.com/token":
                scope = oauth_scope(request)
                calls.append(("oauth", scope))
                body = {"access_token": "fixture-" + scope, "expires_in": 600, "token_type": "Bearer"}
            elif url.netloc == "businesscommunications.googleapis.com":
                calls.append((request.method, "management"))
                self.assertEqual(request.headers["Authorization"], "Bearer fixture-businesscommunications")
                body = self.provider.get(f"https://{url.netloc}{url.path}").json()
            else:
                calls.append((request.method, "capabilities"))
                self.assertEqual(url.netloc, "us-rcsbusinessmessaging.googleapis.com")
                self.assertEqual(url.path, f"/v1/phones/{OWNER}/capabilities")
                self.assertEqual(request.headers["Authorization"], "Bearer fixture-rcsbusinessmessaging")
                reply.status_code = 307
                reply.headers["Location"] = "https://unexpected.example.test"
                body = {}
            reply._content = json.dumps(body).encode()
            return reply

        with (
            patch.dict(os.environ, {"VANCE_FIXTURE_RBM_KEY": service_account_json()}),
            patch.object(requests.adapters.HTTPAdapter, "send", autospec=True, side_effect=send),
        ):
            result = inspect_readiness(self.config, Path(self.store.path), "owner", check_provider=True)
        self.assertEqual(result["capabilities"], {"state": "http-error", "http_status": 307})
        self.assertEqual(result["handset_delivery"], "unverified")
        self.assertEqual(
            calls,
            [
                ("oauth", "businesscommunications"),
                ("GET", "management"),
                ("GET", "management"),
                ("oauth", "rcsbusinessmessaging"),
                ("GET", "capabilities"),
            ],
        )

    def worker(self):
        with (
            patch.dict(os.environ, {"VANCE_FIXTURE_RBM_KEY": "fixture"}),
            patch("imperium.pilot.rbm_runtime.RbmSessions", return_value=self.provider),
        ):
            worker = build(self.config, with_reasoning=False, rbm_role="worker")
        self.addCleanup(worker.close)
        return worker

    def request(self, body=b"", *, app=None, path=None, kind="message_callback", signature="", **extra):
        statuses = []
        environ = {
            "PATH_INFO": path or self.route,
            "REQUEST_METHOD": "POST",
            "wsgi.input": BytesIO(body),
            "CONTENT_LENGTH": str(len(body)),
            "CONTENT_TYPE": "application/json",
            "HTTP_X_GOOG_WEBHOOK_TYPE": kind,
            "HTTP_X_GOOG_SIGNATURE": signature,
        } | extra
        payload = b"".join(
            (app or self.ingress)(environ, lambda status, headers: statuses.append((status, headers)))
        )
        return statuses[0][0], payload

    def text(self, identifier="fixture-text", text="bye", **extra):
        return fixtures.RbmTests.signed(
            {
                "agentId": AGENT,
                "senderPhoneNumber": OWNER,
                "messageId": identifier,
                "text": text,
                "sendTime": utc(self.store.clock()),
            }
            | extra
        )

    def launch_event(self, sent_at, *, state="PENDING", **extra):
        return fixtures.RbmTests.signed(
            {
                "agentId": AGENT,
                "eventId": f"launch/{sent_at}",
                "brandId": "fixture-brand",
                "regionId": "/v1/regions/us-fixture",
                "newLaunchState": state,
                "sendTime": utc(sent_at),
            }
            | extra
        )

    def launch_callback(self, envelope, *, authenticated=True):
        return self.request(
            envelope.body, signature=envelope.signature if authenticated else "", kind="agent_callback"
        )[0]

    def test_cli_mounts_only_the_rcs_callback_and_verifies_challenge(self):
        path = Path(self.config["state_directory"]) / "fixture.json"
        path.write_text(json.dumps(self.config | {"google": {"encryption_key_env": "FIXTURE_ABSENT"}}))

        def run(app, host, port, stop):
            self.assertEqual((host, port), ("127.0.0.1", 8790))
            self.assertEqual(list(app.routes), [self.route])
            for unopened in ("/health", "/sms/owner/inbound", "/voice/owner", "/rcs/other/callback"):
                self.assertEqual(self.request(app=app, path=unopened)[0], "404 Not Found")
            raw = json.dumps({"clientToken": TOKEN, "secret": "fixture-challenge"}).encode()
            self.assertEqual(
                self.request(raw, app=app, kind="verification"), ("200 OK", b"fixture-challenge")
            )
            self.assertEqual(
                self.request(raw, app=app, kind="verification", QUERY_STRING="bypass=1")[0], "404 Not Found"
            )
            self.assertEqual(
                self.request(raw, app=app, kind="verification", REQUEST_METHOD="GET")[0], "404 Not Found"
            )
            return True

        with patch("imperium.pilot.lifecycle.run_web", side_effect=run):
            self.assertEqual(main(["--config", str(path), "ingress", "--channel", "rcs"]), 0)
        self.assertEqual(self.provider.gets, [])

    def test_isolated_ingress_retries_without_tester_evidence_and_worker_posts_once(self):
        envelope = self.text()
        self.assertEqual(self.request(envelope.body)[0], "403 Forbidden")
        self.assertEqual(
            self.request(envelope.body, signature=envelope.signature)[0], "503 Service Unavailable"
        )
        self.assertEqual(self.store.history("owner"), [])
        worker = self.worker()
        self.assertFalse(worker.run_once())
        self.assertEqual(len(self.provider.gets), 2)
        self.assertEqual(self.provider.gets[0][1]["params"], {"agentId": "vance-test"})
        self.assertFalse(self.provider.gets[0][1]["allow_redirects"])
        for _ in range(2):
            self.assertEqual(self.request(envelope.body, signature=envelope.signature)[0], "200 OK")
        self.assertTrue(worker.run_once())
        self.assertTrue(worker.run_once())
        self.assertFalse(worker.run_once())
        self.assertEqual(len(self.provider.posts), 1)
        self.assertEqual(len(self.provider.gets), 4)
        url, sent = self.provider.posts[0]
        self.assertEqual(sent["json"]["ttl"], "300s")
        self.assertEqual(
            url, f"https://us-rcsbusinessmessaging.googleapis.com/v1/phones/{OWNER}/agentMessages"
        )
        message_id = sent["params"]["messageId"]
        with self.store.db() as db:
            operation = db.execute(
                "SELECT id FROM tasks WHERE native_message_id=?", (message_id,)
            ).fetchone()[0]
            observation = db.execute(
                "SELECT detail FROM activity WHERE event='provider-boundary' AND task_id=?", (operation,)
            ).fetchone()[0]
        self.assertEqual(
            json.loads(observation),
            {
                "provider": "google-rbm",
                "phase": "http-response",
                "status": 200,
                "correlations": {"x-goog-request-id": "fixture-rbm-request"},
            },
        )
        self.assertEqual(self.store.task(operation)["state"], "submitted")
        delivery = fixtures.RbmTests.signed(
            {
                "agentId": AGENT,
                "senderPhoneNumber": OWNER,
                "eventType": "DELIVERED",
                "eventId": "fixture-event",
                "messageId": message_id,
            }
        )
        for _ in range(2):
            self.assertEqual(self.request(delivery.body, signature=delivery.signature)[0], "200 OK")
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        worker.close()
        self.assertTrue(self.provider.closed)

    def test_expired_or_invalid_text_acknowledges_without_intake(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        invalid_times = (
            None,
            utc(now - 301),
            utc(now + 31),
            utc(now).removesuffix("+00:00"),
            "2027-02-30T08:00:00Z",
        )

        def send(envelope):
            return self.request(envelope.body, signature=envelope.signature)[0]

        for index, invalid in enumerate(invalid_times):
            self.assertEqual(send(self.text(f"before-{index}", sendTime=invalid)), "200 OK")

        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        for index, invalid in enumerate(invalid_times):
            self.assertEqual(send(self.text(f"after-{index}", sendTime=invalid)), "200 OK")
        self.assertFalse(worker.run_once())
        self.assertEqual(self.store.history("owner"), [])
        self.assertEqual(self.provider.posts, [])

        first = self.text("delayed", sendTime=utc(now - 250).replace("+00:00", ".012345678+00:00"))
        now += 52
        self.assertEqual(send(first), "200 OK")
        self.assertFalse(worker.run_once())
        self.assertEqual(self.store.history("owner"), [])
        fresh = utc(now - 1).replace("+00:00", ".012345678Z")
        self.assertEqual(send(self.text("fresh", sendTime=fresh)), "200 OK")
        self.assertTrue(worker.run_once())
        self.assertTrue(worker.run_once())
        self.assertEqual(len(self.provider.posts), 1)

    def test_launch_or_lost_tester_blocks_after_queue_before_dispatch(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        for change in ("launch", "removed", "wrong-phone", "offline"):
            with self.subTest(change=change):
                self.provider.states = {}
                self.provider.invite = "ACCEPTED"
                self.provider.phone = OWNER
                self.provider.offline = False
                worker = self.worker()
                worker.store.clock = lambda: now
                self.assertFalse(worker.run_once())
                # A new message must be sent strictly after a renewed grant.
                now += 1
                envelope = self.text(change)
                self.assertEqual(self.request(envelope.body, signature=envelope.signature)[0], "200 OK")
                self.assertTrue(worker.run_once())
                if change == "launch":
                    self.provider.states = {"regions/fixture": {"launchState": "LAUNCH_STATE_LAUNCHED"}}
                elif change == "removed":
                    self.provider.invite = "DECLINED"
                elif change == "wrong-phone":
                    self.provider.phone = OTHER
                else:
                    self.provider.offline = True
                self.assertTrue(worker.run_once())
                self.assertFalse(self.provider.posts)
                retry = self.text(change + "-retry")
                self.assertEqual(self.request(retry.body, signature=retry.signature)[0], "200 OK")

    def timed_text_routes(self):
        adapter = BandwidthAdapter(
            account="1234567",
            application="12345678-1234-1234-1234-123456789abc",
            owner=OWNER,
            number=OTHER,
            callback_username="fixture-user",
            callback_password="fixture-contact-callback-value-0123456",
            client=SimpleNamespace(send=lambda _: self.fail("The inbound fixture must not send")),
        )
        sms = Application(Pilot(self.store, reasoner=None, sms_adapter=lambda _: adapter))
        auth = base64.b64encode(b"fixture-user:fixture-contact-callback-value-0123456").decode()

        def bandwidth(identifier, text, sent_at):
            body = json.dumps(
                [
                    {
                        "type": "message-received",
                        "to": OTHER,
                        "time": utc(self.store.clock()),
                        "message": {
                            "id": identifier,
                            "owner": OTHER,
                            "applicationId": adapter.application,
                            "from": OWNER,
                            "to": [OTHER],
                            "direction": "in",
                            "time": utc(sent_at),
                            "text": text,
                        },
                    }
                ]
            ).encode()
            self.assertEqual(
                self.request(body, app=sms, path="/sms/owner/bandwidth", HTTP_AUTHORIZATION="Basic " + auth)[
                    0
                ],
                "200 OK",
            )

        def rcs(identifier, text, sent_at):
            event = self.text(identifier, text, sendTime=utc(sent_at))
            self.assertEqual(self.request(event.body, signature=event.signature)[0], "200 OK")

        return bandwidth, rcs

    def test_sms_and_rcs_pauses_share_order_without_merging_independent_channels(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 20
        bandwidth, rcs = self.timed_text_routes()

        def preferences():
            return Store(self.store.path, clock=lambda: now).account("owner")["preferences"]

        bandwidth("text-pause", "Don't text me today", now - 2)
        rcs("old-resume", "Resume contact", now - 4)
        self.assertFalse(contact_decision(preferences(), now)["allowed"])
        rcs("independent-call-pause", "Don't call me today", now - 3)
        rcs("same-time-resume", "Resume contact", now - 2)
        prefs = preferences()
        self.assertFalse(contact_decision(prefs, now)["allowed"])
        self.assertFalse(contact_decision(prefs, now, channel="voice")["allowed"])
        rcs("new-resume", "Resume contact", now)
        bandwidth("old-call-pause", "Don't call me today", now - 1)
        prefs = preferences()
        self.assertTrue(contact_decision(prefs, now)["allowed"])
        self.assertTrue(contact_decision(prefs, now, channel="voice")["allowed"])
        bandwidth("tied-stricter", "Don't text me today", now)
        rcs("tied-weaker", "Don't text me today unless something important happens", now)
        prefs = preferences()
        self.assertFalse(contact_decision(prefs, now, urgency="urgent", category="important")["allowed"])
        self.assertTrue(contact_decision(prefs, now, channel="voice")["allowed"])
        now += 2
        self.store.set_preferences("owner", {"temporary_restriction": None})
        now += 2
        bandwidth("before-local-resume", "Don't text me today", now - 3)
        self.assertTrue(contact_decision(preferences(), now)["allowed"])
        with self.store.db() as db:
            applied = db.execute(
                "SELECT COUNT(*) FROM activity WHERE event='preferences-updated' AND "
                "json_type(detail,'$.update.temporary_restriction') IS NOT NULL"
            ).fetchone()[0]
            ignored = db.execute(
                "SELECT COUNT(*) FROM tasks WHERE json_extract(args,'$.preference_update_ignored')='superseded'"
            ).fetchone()[0]
        self.assertEqual((applied, ignored), (5, 5))

    def test_delayed_cross_channel_checkin_optin_cannot_reopen_or_replace_a_schedule(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 20
        bandwidth, rcs = self.timed_text_routes()
        schedule = "Company check-ins daily at 18:00 America/Chicago"
        bandwidth("company-active", "Company on habitat", now - 10)
        bandwidth("company-off", "Company check-ins off", now)
        rcs("stale-enable", schedule, now - 2)
        rcs("tied-enable", schedule, now)
        saved = settings(self.store, "owner", "habitat")
        self.assertEqual((saved["cadence"], saved["anchor"]), ("off", None))

        now += 4
        rcs("fresh-enable", schedule, now)
        saved = settings(self.store, "owner", "habitat")
        self.assertEqual(saved["cadence"], "daily")
        self.assertEqual(
            self.store.task(saved["anchor"])["args"]["messages_binding"], worker.messages["owner"].binding()
        )
        bandwidth("stale-replacement", "Company check-ins daily at 19:00 America/Chicago", now - 1)
        self.assertEqual(settings(self.store, "owner", "habitat"), saved)
        reopened = Store(self.store.path, clock=lambda: now)
        self.assertEqual(settings(reopened, "owner", "habitat"), saved)
        with self.store.db() as db:
            skipped = db.execute(
                "SELECT COUNT(*) FROM company_turns c JOIN receipts r "
                "ON c.account_id=r.account_id AND c.event_id=r.event_id WHERE c.command='settings-superseded'"
            ).fetchone()[0]
            schedules = db.execute(
                "SELECT COUNT(*) FROM tasks WHERE kind='company_checkin_schedule'"
            ).fetchone()[0]
        self.assertEqual(skipped, 3)
        self.assertEqual(schedules, 1)

    def test_delayed_checkin_optin_respects_an_older_journal_stop_before_any_schedule(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 20
        bandwidth, rcs = self.timed_text_routes()
        bandwidth("company-active", "Company on habitat", now - 10)
        bandwidth("legacy-off", "Company check-ins off", now)
        with self.store.db() as db:
            db.execute("DELETE FROM company_checkin_order WHERE account_id='owner'")
        reopened = Store(self.store.path, clock=lambda: now)
        self.ingress_owner.store = reopened
        rcs("before-off", "Company check-ins daily at 18:00 America/Chicago", now - 1)
        saved = settings(reopened, "owner", "habitat")
        self.assertEqual((saved["cadence"], saved["anchor"]), ("off", None))

    def test_local_checkin_edit_takes_precedence_over_a_delayed_rcs_optin(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 20
        _, rcs = self.timed_text_routes()
        rcs("company-active", "Company on habitat", now - 10)
        configure(self.store, "owner", "habitat", "Company check-ins off")
        rcs("before-local-off", "Company check-ins daily at 18:00 America/Chicago", now - 2)
        self.assertEqual(settings(self.store, "owner", "habitat")["cadence"], "off")
        now += 1
        rcs("after-local-off", "Company check-ins daily at 18:00 America/Chicago", now)
        self.assertEqual(settings(self.store, "owner", "habitat")["cadence"], "daily")

    def test_delayed_native_optin_does_not_attach_to_the_new_company_context(self):
        self.company_context_switch()

    def test_delayed_native_optin_respects_a_context_switch_saved_by_an_older_build(self):
        self.company_context_switch(legacy=True)

    def test_reordered_rcs_checkin_optout_applies_without_disabling_the_account(self):
        self.reordered_company_stop("RCS", "Company check-ins off.")

    def test_reordered_sms_company_off_stops_the_context_and_its_checkins(self):
        self.reordered_company_stop("SMS", "Company off!")

    def test_delayed_private_text_cannot_enter_ordinary_conversation_after_company_off(self):
        self.late_company_text(leave_company=True)

    def test_delayed_ordinary_text_cannot_enter_the_new_company_context(self):
        self.late_company_text(leave_company=False)

    def test_reopen_retires_queued_legacy_text_admitted_after_a_company_switch(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 20
        bandwidth, rcs = self.timed_text_routes()
        private = "The private fixture greenhouse was quiet."
        late = "Please email Sam the private fixture note about the greenhouse."
        late_running = "Send Sam an email with our private fixture checklist."
        current = "I'd like to talk about the rainy weather."
        bandwidth("company-private", "Company on habitat", now - 10)
        rcs("valid-private", private, now - 8)
        bandwidth("company-transition", "Company off", now - 2)
        # Recreate the saved rows made by the old, authenticated intake.
        with patch("imperium.pilot.presence.rejects_earlier_context_text", return_value=False):
            rcs("legacy-waiting", late, now - 6)
            rcs("legacy-running", late_running, now - 5)
        now += 1
        rcs("valid-current", current, now)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='fixture',lease_until=? "
                "WHERE kind='conversation' AND json_extract(args,'$.text')=?",
                (now + 60, late_running),
            )

        for _ in range(2):
            reopened = Store(self.store.path, clock=lambda: now)
        with reopened.db() as db:
            rows = db.execute(
                "SELECT json_extract(args,'$.text') AS text,state,error,lease FROM tasks WHERE kind='conversation'"
            ).fetchall()
            outcomes = {row["text"]: tuple(row)[1:] for row in rows}
            current_id = db.execute("SELECT event_id FROM messages WHERE content=?", (current,)).fetchone()[0]
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM activity WHERE event='company-context-legacy-retired'"
                ).fetchone()[0],
                2,
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM messages WHERE content IN (?,?)", (late, late_running)
                ).fetchone()[0],
                2,
            )
        self.assertEqual(outcomes[late], ("cancelled", "company-context-stale-input", None))
        self.assertEqual(outcomes[late_running], ("cancelled", "company-context-stale-input", None))
        self.assertEqual(outcomes[private], ("waiting", None, None))
        self.assertEqual(outcomes[current], ("waiting", None, None))
        history = [
            item["content"] for item in reopened.history("owner", event_id=current_id, for_reasoning=True)
        ]
        self.assertNotIn(late, history)
        self.assertNotIn(late_running, history)
        self.assertIn(current, history)
        claimed = []
        for _ in range(8):
            task = reopened.claim()
            if task is None:
                break
            wording = task["args"].get("text")
            claimed.append(wording)
            if wording == current:
                break
            reopened.finish(task, "cancelled", error="fixture-consumed")
        self.assertIn(current, claimed)
        self.assertNotIn(late, claimed)
        self.assertNotIn(late_running, claimed)
        self.assertEqual(self.provider.posts, [])

    def late_company_text(self, *, leave_company):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 20
        bandwidth, rcs = self.timed_text_routes()
        if leave_company:
            bandwidth("company-private", "Company on habitat", now - 10)
        transition = "Company off" if leave_company else "Company on drycrew"
        bandwidth("company-transition", transition, now - 2)
        delayed = "Send Sam an email with the private fixture note about the greenhouse."
        current = "I'd like to talk about the rainy weather."
        rcs("old-scope-text", delayed, now - 4)
        rcs("old-scope-text", delayed, now - 4)
        if leave_company:
            rcs("owner-contact-pause", "Don't text me today", now - 3)
            self.assertFalse(contact_decision(self.store.account("owner")["preferences"], now)["allowed"])
            now += 1
        rcs("new-scope-text", current, now if leave_company else now - 1)

        reopened = Store(self.store.path, clock=lambda: now)
        with reopened.db() as db:
            current_id = db.execute("SELECT event_id FROM messages WHERE content=?", (current,)).fetchone()[0]
            self.assertIsNone(db.execute("SELECT 1 FROM messages WHERE content=?", (delayed,)).fetchone())
            self.assertIsNone(
                db.execute("SELECT 1 FROM tasks WHERE json_extract(args,'$.text')=?", (delayed,)).fetchone()
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM activity WHERE event='company-context-stale-input'"
                ).fetchone()[0],
                1,
            )
            binding = db.execute(
                "SELECT context FROM company_turns WHERE event_id=?", (current_id,)
            ).fetchone()
            self.assertEqual(binding[0] if binding else None, None if leave_company else "drycrew")
        history = [
            item["content"] for item in reopened.history("owner", event_id=current_id, for_reasoning=True)
        ]
        self.assertNotIn(delayed, history)
        self.assertIn(current, history)
        self.assertEqual(self.provider.posts, [])

    def reordered_company_stop(self, transport, command):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 20
        bandwidth, rcs = self.timed_text_routes()
        text, other = (rcs, bandwidth) if transport == "RCS" else (bandwidth, rcs)
        schedule = "Company check-ins daily at 18:00 America/Chicago"
        text("company-active", "Company on habitat", now - 10)
        text("original-optin", schedule, now - 8)
        text("newer-chat", "How are you today?", now)
        saved = settings(self.store, "owner", "habitat")
        self.assertEqual(saved["cadence"], "daily")
        text("mixed-request", command.rstrip(".!") + " and send a message", now - 4)
        self.assertEqual(settings(self.store, "owner", "habitat"), saved)
        if transport == "SMS":
            text("expired-company-stop", command, now - 301)
        else:
            wrong_signature = self.text("forged-company-stop", command, sendTime=utc(now - 3))
            status, _ = self.request(wrong_signature.body, signature="incorrect-signature")
            self.assertEqual(status, "403 Forbidden")
        self.assertEqual(settings(self.store, "owner", "habitat"), saved)

        text("reordered-stop", command, now - 3)
        stopped = settings(self.store, "owner", "habitat")
        self.assertEqual(stopped["cadence"], "off")
        self.assertTrue(self.store.account("owner")["enabled"])
        with self.store.db() as db:
            self.assertEqual(
                bool(db.execute("SELECT enabled FROM company_state").fetchone()[0]), transport == "RCS"
            )
        text("reordered-stop", command, now - 3)
        other("before-stop-applied", schedule, now - 1)
        self.assertEqual(settings(Store(self.store.path, clock=lambda: now), "owner", "habitat"), stopped)

        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM activity WHERE event='company-stop-reordered'").fetchone()[
                    0
                ],
                1,
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM tasks WHERE kind='company_checkin_schedule'").fetchone()[0],
                1,
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM messages WHERE content LIKE '%and send a message%' "
                ).fetchone()[0],
                0,
            )
        self.assertEqual(self.provider.posts, [])

    def company_context_switch(self, *, legacy=False):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 20
        bandwidth, rcs = self.timed_text_routes()
        bandwidth("company-habitat", "Company on habitat", now - 10)
        bandwidth("company-drycrew", "Company on drycrew", now - 2)
        if legacy:
            with self.store.db() as db:
                db.execute("ALTER TABLE company_state DROP COLUMN selected_at")
        self.ingress_owner.store = Store(self.store.path, clock=lambda: now)

        schedule = "Company check-ins daily at 18:00 America/Chicago"
        old_schedule = "Company check-ins daily at 19:00 America/Chicago"
        rcs("wrong-context-optin", old_schedule, now - 4)
        self.assertEqual(settings(self.store, "owner", "drycrew")["cadence"], "off")
        rcs("old-habitat-selection", "Company on habitat", now - 3)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT context FROM company_state").fetchone()[0], "drycrew")

        # A text sent after the switch is still usable when both carriers deliver in a batch.
        rcs("new-context-optin", schedule, now - 1)
        saved = settings(self.store, "owner", "drycrew")
        self.assertEqual(saved["cadence"], "daily")
        self.assertEqual(
            self.store.task(saved["anchor"])["args"]["messages_binding"], worker.messages["owner"].binding()
        )
        self.assertEqual(settings(self.store, "owner", "habitat")["cadence"], "off")
        with self.store.db() as db:
            ignored = db.execute(
                "SELECT c.command FROM company_turns c JOIN receipts r ON r.account_id=c.account_id "
                "AND r.event_id=c.event_id WHERE c.command IN ('settings-context-changed','context-selection-superseded')"
            ).fetchall()
            current = db.execute(
                "SELECT event_id FROM messages WHERE role='user' AND content=?", (schedule,)
            ).fetchone()[0]
        self.assertCountEqual(
            [row[0] for row in ignored], ["settings-context-changed", "context-selection-superseded"]
        )
        history = [item["content"] for item in self.store.history("owner", event_id=current)]
        self.assertNotIn(old_schedule, history)
        self.assertNotIn("Company on habitat", history)

        now += 2
        bandwidth("stop-company", "Company off", now)
        rcs("before-company-stop", "Company on drycrew", now - 1)
        with self.store.db() as db:
            self.assertFalse(db.execute("SELECT enabled FROM company_state").fetchone()[0])
        self.assertEqual(settings(self.store, "owner", "drycrew")["cadence"], "off")

    def test_provider_revision_preserved_only_during_continuous_fresh_evidence(self):
        worker = self.worker()
        channel = worker.messages["owner"]
        now = [100.0]
        worker.store.clock = lambda: now[0]
        self.ingress_owner.store.clock = lambda: now[0]
        self.assertTrue(channel.refresh_if_due(force=True))
        first = channel.binding()
        now[0] = 131
        self.assertTrue(channel.refresh_if_due())
        self.assertEqual(channel.binding(), first)
        self.assertEqual(self.ingress_owner.messages["owner"].binding(), first)
        now[0] = 222
        self.assertIsNone(self.ingress_owner.messages["owner"].binding())
        self.assertTrue(channel.refresh_if_due(force=True))
        self.assertNotEqual(channel.binding(), first)

    def test_legacy_tester_cache_uses_last_verified_time_after_reopen(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "pilot.sqlite3"
            now = 100
            store = Store(path, clock=lambda: now)
            with store.db() as db:
                db.execute(
                    "CREATE TABLE rbm_tester_cache ("
                    "scope TEXT PRIMARY KEY, revision TEXT NOT NULL, checked REAL NOT NULL, expires REAL NOT NULL)"
                )
                db.execute("INSERT INTO rbm_tester_cache VALUES('route','old-revision',95,185)")
            cache = TesterCache(store, "route", "owner")
            self.assertEqual(cache.lookup(), ("old-revision", 185, 95))
            self.assertTrue(cache.update(True, 0))
            self.assertEqual(cache.lookup(), ("old-revision", 190, 95))
            self.assertFalse(cache.update(False, 0))
            reopened = TesterCache(Store(path, clock=lambda: now), "route", "owner")
            self.assertIsNone(reopened.lookup())
            now += 1
            self.assertTrue(reopened.update(True, 0))
            revision, _, input_since = reopened.lookup()
            self.assertNotEqual(revision, "old-revision")
            self.assertEqual(input_since, now)

    def test_recovery_uses_previous_rcs_work_when_an_older_worker_deleted_the_grant(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        with self.store.db() as db:
            db.execute(
                "INSERT INTO receipts(account_id,event_id,digest,created,rcs_sent_at) VALUES(?,?,?,?,?)",
                ("owner", "rcs:legacy-message", "fixture-digest", now - 20, now - 20),
            )
        held = self.text("held-during-upgrade", sendTime=utc(now + 10))
        self.assertEqual(self.request(held.body, signature=held.signature)[0], "200 OK")
        worker = self.worker()
        worker.store.clock = lambda: now
        now += 1
        self.assertTrue(worker.messages["owner"].refresh_if_due(force=True))
        self.assertEqual(self.request(held.body, signature=held.signature)[0], "200 OK")
        delayed = self.text("delayed-during-upgrade", sendTime=utc(now - 1))
        self.assertEqual(self.request(delayed.body, signature=delayed.signature)[0], "200 OK")
        self.assertFalse(worker.run_once())
        self.assertEqual(self.store.history("owner"), [])
        self.assertEqual(self.provider.posts, [])

    def test_launch_callback_retires_test_access_across_processes(self):
        worker = self.worker()
        channel = worker.messages["owner"]
        ingress = self.ingress_owner.messages["owner"]
        now = 1_800_000_000.0
        self.store.clock = worker.store.clock = self.ingress_owner.store.clock = lambda: now
        self.assertTrue(channel.refresh_if_due(force=True))
        binding = channel.binding()
        event = self.launch_event(now)
        self.assertEqual(self.launch_callback(event, authenticated=False), "403 Forbidden")
        for unrelated in (
            self.launch_event(now, brandId="other-brand"),
            self.launch_event(now, agentId="other@rbm.goog"),
            self.launch_event(now, regionId="not-a-region"),
            self.launch_event(now + 31),
        ):
            self.assertEqual(self.launch_callback(unrelated), "200 OK")
        self.assertEqual(ingress.binding(), binding)

        pending = self.text("before-launch-event")
        self.assertEqual(self.request(pending.body, signature=pending.signature)[0], "200 OK")
        self.assertEqual(self.launch_callback(event), "200 OK")
        self.assertIsNone(ingress.binding())
        self.assertTrue(worker.run_once())
        self.assertFalse(self.provider.posts)
        held = self.text("during-launch-event", sendTime=utc(now + 8))
        delayed = self.text("delayed-during-launch", "Carried over from the old grant")
        self.assertEqual(self.request(held.body, signature=held.signature)[0], "200 OK")

        reopened = self.worker()
        reopened.store.clock = lambda: now
        current = reopened.messages["owner"]
        self.assertIsNone(current.binding())
        self.provider.states = {"/v1/regions/us-fixture": {"launchState": "LAUNCH_STATE_PENDING"}}
        self.assertFalse(current.refresh_if_due(force=True))
        self.provider.states = {}
        now += 5
        self.assertTrue(current.refresh_if_due(force=True))
        restored = current.binding()
        self.assertNotEqual(restored, binding)
        self.assertEqual(self.launch_callback(event), "200 OK")
        self.assertEqual(
            self.launch_callback(self.launch_event(now - 6, regionId="regions/us-fixture")), "200 OK"
        )
        self.assertEqual(ingress.binding(), restored)
        before = self.store.history("owner")
        for _ in range(2):
            self.assertEqual(self.request(held.body, signature=held.signature)[0], "200 OK")
        self.assertEqual(self.request(delayed.body, signature=delayed.signature)[0], "200 OK")
        at_recovery = self.text("at-recovery", "Sent exactly at the recovery timestamp")
        self.assertEqual(self.request(at_recovery.body, signature=at_recovery.signature)[0], "200 OK")
        self.assertEqual(self.store.history("owner"), before)
        with self.store.db() as db:
            rejected = db.execute(
                "SELECT rcs_sent_at FROM receipts WHERE account_id='owner' AND rcs_sent_at IS NULL"
            ).fetchall()
        self.assertEqual(len(rejected), 3)
        now += 1
        fresh = self.text("after-recovery")
        self.assertEqual(self.request(fresh.body, signature=fresh.signature)[0], "200 OK")
        self.assertEqual(len(self.store.history("owner")), len(before) + 1)
        for _ in range(6):
            if not reopened.run_once():
                break
        self.assertEqual(len(self.provider.posts), 1)
        other_region = self.launch_event(now - 6, regionId="/v1/regions/second-fixture")
        self.assertEqual(self.launch_callback(other_region), "200 OK")
        self.assertIsNone(current.binding())

    def test_launch_callback_fences_an_inflight_management_read(self):
        worker = self.worker()
        channel = worker.messages["owner"]
        read = self.provider.get
        now = self.store.clock()

        def with_transition(url, **kwargs):
            response = read(url, **kwargs)
            if url.endswith("/launch"):
                self.assertEqual(self.launch_callback(self.launch_event(now)), "200 OK")
            return response

        with patch.object(self.provider.management, "get", side_effect=with_transition):
            self.assertFalse(channel.refresh_if_due(force=True))
        self.assertIsNone(channel.binding())
        self.assertIsNone(self.ingress_owner.messages["owner"].binding())
        self.assertFalse(self.provider.posts)

    def test_malformed_and_irrelevant_callbacks_do_not_enqueue(self):
        raw = json.dumps({"clientToken": "wrong", "secret": "private-challenge"}).encode()
        self.assertEqual(self.request(raw, kind="verification"), ("403 Forbidden", b""))
        self.assertEqual(self.request(raw, kind="verification", CONTENT_LENGTH="30000")[0], "400 Bad Request")
        self.assertEqual(
            self.request(raw, kind="verification", CONTENT_TYPE="text/plain")[0], "415 Unsupported Media Type"
        )
        typing = fixtures.RbmTests.signed(
            {"senderPhoneNumber": OWNER, "agentId": AGENT, "eventType": "IS_TYPING"}
        )
        self.assertEqual(self.request(typing.body, signature=typing.signature)[0], "200 OK")
        wrong = fixtures.RbmTests.signed(
            {"senderPhoneNumber": OTHER, "agentId": AGENT, "messageId": "x", "text": "bye"}
        )
        self.assertEqual(self.request(wrong.body, signature=wrong.signature)[0], "200 OK")
        text = self.text()
        broken = replace(text, body=text.body[:-3])
        self.assertEqual(self.request(broken.body, signature=broken.signature)[0], "403 Forbidden")
        self.assertFalse(self.store.history("owner"))

    def test_credential_rejects_non_google_token_endpoint_before_network(self):
        with self.assertRaisesRegex(ValueError, "invalid-rbm-service-account"):
            RbmSessions(json.dumps({"type": "service_account", "token_uri": "https://example.test"}))

    def test_scoped_oauth_transport_does_not_replay_a_message_after_401(self):
        sessions = RbmSessions(service_account_json())
        self.addCleanup(sessions.close)
        calls = []

        def send(_adapter, request, **kwargs):
            response = requests.Response()
            response.url, response.request = request.url, request
            response.status_code = 200
            if request.url == "https://oauth2.googleapis.com/token":
                scope = oauth_scope(request)
                calls.append(("token", scope))
                result = {"access_token": "fixture-" + scope, "expires_in": 600, "token_type": "Bearer"}
            else:
                calls.append((request.method, request.headers["Authorization"]))
                response.status_code = 401 if request.method == "POST" else 200
                result = {}
            response._content = json.dumps(result).encode()
            return response

        with patch.object(requests.adapters.HTTPAdapter, "send", autospec=True, side_effect=send):
            with sessions.management.get(
                "https://businesscommunications.googleapis.com/v1/testers"
            ) as response:
                self.assertEqual(response.status_code, 200)
            with sessions.messages.post(
                "https://us-rcsbusinessmessaging.googleapis.com/v1/phones"
            ) as response:
                self.assertEqual(response.status_code, 401)
        self.assertEqual(
            calls,
            [
                ("token", "businesscommunications"),
                ("GET", "Bearer fixture-businesscommunications"),
                ("token", "rcsbusinessmessaging"),
                ("POST", "Bearer fixture-rcsbusinessmessaging"),
            ],
        )

    def sdk_delivery(self, operation):
        receipt = fixtures.RbmTests.signed(
            {
                "agentId": AGENT,
                "senderPhoneNumber": OWNER,
                "eventType": "DELIVERED",
                "eventId": "fixture-sdk-delivery",
                "messageId": self.store.task(operation)["native_message_id"],
            }
        )
        self.assertEqual(self.request(receipt.body, signature=receipt.signature)[0], "200 OK")

    def sdk_dispatch(
        self, during_oauth=None, *, post_status=200, delivery_during_post=False, rejected_review=False
    ):
        key = Fernet.generate_key()
        tokens = EncryptedTokenStore(Path(self.config["state_directory"]) / "google", key)
        config = self.config | {"google": {"encryption_key_env": "VANCE_FIXTURE_GOOGLE_KEY"}}
        token_scopes, posts = [], []
        epoch = self.store.account("owner")["epoch"]
        review_modes = {"review-corrected", "review-early-receipt", "review-contact"}

        def send(_adapter, request, **kwargs):
            response = requests.Response()
            response.url, response.request = request.url, request
            response.status_code = 200
            url = urlsplit(request.url)
            if request.url == "https://oauth2.googleapis.com/token":
                scope = oauth_scope(request)
                token_scopes.append(scope)
                if scope == "rcsbusinessmessaging":
                    self.assertEqual(self.store.task(operation)["stage"], "issuing")
                    if during_oauth == "disconnect":
                        self.assertTrue(tokens.revoke("owner"))
                        self.assertEqual(self.store.account("owner")["epoch"], epoch)
                    elif during_oauth == "launch":
                        self.assertEqual(
                            self.launch_callback(self.launch_event(self.store.clock())), "200 OK"
                        )
                    elif during_oauth == "stop":
                        stop = self.text("fixture-oauth-stop", "STOP")
                        self.assertEqual(self.request(stop.body, signature=stop.signature)[0], "200 OK")
                        self.assertFalse(self.store.account("owner")["enabled"])
                    elif during_oauth == "status":
                        self.assertTrue(self.store.cancel("owner", work["id"]))
                    elif during_oauth in {"receipt-mismatch", "read-receipt-changed"}:
                        if during_oauth == "read-receipt-changed":
                            receipt["data"]["message"]["texts"][0]["text"] = "The saved message changed."
                        else:
                            receipt["data"]["to"] = "different@example.test"
                        with self.store.db() as db:
                            db.execute("UPDATE tasks SET result=? WHERE id=?", (json.dumps(receipt), action))
                    elif during_oauth == "review-corrected":
                        correction = self.text(
                            "fixture-sdk-correction", f'REVISE {action}: subject exactly: "Friday"'
                        )
                        self.assertEqual(
                            self.request(correction.body, signature=correction.signature)[0], "200 OK"
                        )
                        self.assertEqual(self.store.task(action)["state"], "cancelled")
                    elif during_oauth == "review-contact":
                        contacts.save(self.store, "owner", "Sam", "updated-sam@example.test")
                    elif during_oauth == "review-early-receipt":
                        self.sdk_delivery(operation)
                        incoming = self.text("sdk-premature-approval", f"APPROVE {action}")
                        self.assertEqual(
                            self.request(incoming.body, signature=incoming.signature)[0], "200 OK"
                        )
                result = {"access_token": "fixture-" + scope, "expires_in": 600, "token_type": "Bearer"}
            elif url.netloc == "businesscommunications.googleapis.com":
                self.assertEqual(request.method, "GET")
                result = self.provider.get(f"https://{url.netloc}{url.path}").json()
            else:
                self.assertEqual(url.netloc, "us-rcsbusinessmessaging.googleapis.com")
                self.assertEqual(request.method, "POST")
                self.assertEqual(request.headers.get("Authorization"), "Bearer fixture-rcsbusinessmessaging")
                self.assertEqual(url.path, f"/v1/phones/{OWNER}/agentMessages")
                query = parse_qs(url.query)
                self.assertEqual(query["agentId"], ["vance-test"])
                [message_id] = query["messageId"]
                posts.append((message_id, json.loads(request.body)))
                if delivery_during_post:
                    self.sdk_delivery(operation)
                    if rejected_review:
                        early = self.text("approval-during-rejected-post", f"APPROVE {action}")
                        self.assertEqual(self.request(early.body, signature=early.signature)[0], "200 OK")
                response.status_code = post_status
                result = {"name": f"phones/{OWNER}/agentMessages/{message_id}"} if post_status == 200 else {}
                response.headers["x-goog-request-id"] = "fixture-sdk-request"
            response._content = json.dumps(result).encode()
            return response

        with (
            patch.dict(
                os.environ,
                {"VANCE_FIXTURE_RBM_KEY": service_account_json(), "VANCE_FIXTURE_GOOGLE_KEY": key.decode()},
            ),
            patch.object(requests.adapters.HTTPAdapter, "send", autospec=True, side_effect=send),
        ):
            worker = build(config, with_reasoning=False, rbm_role="worker")
            self.addCleanup(worker.close)
            self.assertFalse(worker.run_once())
            if during_oauth == "status":
                target = self.store.enqueue(
                    "owner", "action", {"name": "gmail.search", "arguments": {"query": "fixture"}}, "sdk-task"
                )
                work = self.store.claim()
                self.assertEqual(work["id"], target)
                incoming = self.text("fixture-sdk-status", "STATUS " + target)
                self.assertEqual(self.request(incoming.body, signature=incoming.signature)[0], "200 OK")
                worker._run_task(self.store.claim_status_for(work), status_only=True)
                stale = self.store.claim_status_for(work)
                self.assertIn("No provider dispatch is recorded yet.", stale["args"]["body"])
                operation = stale["id"]
                worker._run_task(stale, status_only=True)
                worker.run_once()  # A refreshed reply can be ready after the transport check.
            elif during_oauth in {"receipt-mismatch", "read-receipt-changed"}:
                reading = during_oauth == "read-receipt-changed"
                incoming = self.text(
                    "sdk-result-source",
                    "Read the rehearsal email." if reading else "Email the review to sam@example.test.",
                )
                self.assertEqual(self.request(incoming.body, signature=incoming.signature)[0], "200 OK")
                turn = self.store.claim()
                if reading:
                    name, external_id = "gmail.read", "fixture-mail"
                    args = {"message_id": external_id}
                    data = {
                        "message": {
                            "status": "gmail-message",
                            "id": external_id,
                            "coverage": "complete",
                            "headers": [{"name": "Subject", "value": "Rehearsal"}],
                            "texts": [{"text": "The original rehearsal note."}],
                        },
                        "attachments_retrieved": False,
                    }
                else:
                    name, external_id = "gmail.send", "sent-id"
                    args = {"to": "sam@example.test", "subject": "Review", "body": "The exact note."}
                    data = {
                        "status": "verified-in-sent-mailbox",
                        "to": args["to"],
                        "subject": args["subject"],
                        "message_id": "sent-id",
                        "thread_id": "thread-id",
                    }
                action = self.store.enqueue(
                    "owner", "action", {"name": name, "arguments": args}, "sdk-result", parent=turn["id"]
                )
                self.assertTrue(self.store.finish(turn, "verified"))
                work = self.store.claim()
                self.assertEqual(work["id"], action)
                if not reading:
                    self.assertTrue(self.store.mark_issuing(work))
                receipt = Evidence("google", name, external_id, utc(self.store.clock()), data).as_dict()
                reply = render_receipt(name, receipt, args)
                self.assertTrue(self.store.finish(work, "verified", result=receipt, reply=reply))
                notice = self.store.claim()
                operation = notice["id"]
                self.assertEqual(notice["args"]["messages_binding"], turn["args"]["messages_binding"])
                self.assertIn(
                    "The original rehearsal note." if reading else args["to"], notice["args"]["body"]
                )
                worker._run_task(notice)
            elif during_oauth in review_modes or rejected_review:
                text = "Draft an email to sam@example.test"
                binding = None
                if during_oauth == "review-contact":
                    text = "Email Sam saying we can meet."
                    contacts.save(self.store, "owner", "Sam", "sam@example.test")
                    binding = contacts.for_turn(self.store, "owner", text)
                incoming = self.text("fixture-sdk-review", text)
                self.assertEqual(self.request(incoming.body, signature=incoming.signature)[0], "200 OK")
                turn = self.store.claim()
                self.assertTrue(
                    self.store.propose(
                        turn,
                        "gmail.send",
                        {
                            "to": "sam@example.test",
                            "subject": "Thursday",
                            "body": "Can you come?",
                        },
                        False,
                        mail_contact=binding,
                    )
                )
                review = self.store.claim()
                operation, action = review["id"], review["sms_review_action"]
                self.assertIsNotNone(action)
                worker._run_task(review)
                if during_oauth in {"review-corrected", "review-contact"}:
                    self.assertFalse(self.store.approve("owner", action))
                else:
                    early = self.store.claim()
                    self.assertEqual(early["args"]["text"], f"APPROVE {action}")
                    worker._run_task(early)
            else:
                incoming = self.text("fixture-sdk-message")
                self.assertEqual(self.request(incoming.body, signature=incoming.signature)[0], "200 OK")
                self.assertTrue(worker.run_once())
                with self.store.db() as db:
                    operation = db.execute("SELECT id FROM tasks WHERE kind='sms'").fetchone()[0]
                self.assertTrue(worker.run_once())
            if during_oauth not in review_modes and not rejected_review:
                self.assertFalse(worker.run_once())
        self.assertEqual(token_scopes, ["businesscommunications", "rcsbusinessmessaging"])
        return operation, posts

    def test_status_is_refreshed_after_rcs_sdk_oauth(self):
        operation, posts = self.sdk_dispatch("status")
        [(_, payload)] = posts
        self.assertIn("cancelled", payload["contentMessage"]["text"].lower())
        task = self.store.task(operation)
        self.assertEqual(
            (task["state"], task["stage"], task["error"]), ("cancelled", "ready", "status-replaced")
        )

    def test_disconnect_during_sdk_oauth_blocks_rcs_reply(self):
        operation, posts = self.sdk_dispatch("disconnect")
        self.assertEqual(len(posts), 0)
        task = self.store.task(operation)
        self.assertEqual((task["state"], task["error"]), ("cancelled", "google-disconnected"))
        with self.store.db() as db:
            self.assertFalse(
                db.execute(
                    "SELECT 1 FROM activity WHERE task_id=? AND event='provider-boundary'", (operation,)
                ).fetchone()
            )

    def test_verified_action_notice_with_mismatched_receipt_cannot_post_on_rcs(self):
        operation, posts = self.sdk_dispatch("receipt-mismatch")
        self.assertEqual(posts, [])
        task = self.store.task(operation)
        self.assertEqual(
            (task["state"], task["stage"], task["error"]), ("cancelled", "ready", "status-no-longer-current")
        )

    def test_verified_gmail_read_notice_with_replaced_receipt_cannot_post_on_rcs(self):
        operation, posts = self.sdk_dispatch("read-receipt-changed")
        self.assertEqual(posts, [])
        self.assertEqual(self.store.task(operation)["error"], "status-no-longer-current")

    def test_signed_launch_change_during_sdk_oauth_blocks_rcs_reply(self):
        operation, posts = self.sdk_dispatch("launch")
        self.assertEqual(len(posts), 0)
        task = self.store.task(operation)
        self.assertEqual((task["state"], task["error"]), ("failed", "rcs-binding-refused"))

    def test_signed_stop_during_sdk_oauth_blocks_rcs_reply(self):
        operation, posts = self.sdk_dispatch("stop")
        self.assertEqual(len(posts), 0)
        task = self.store.task(operation)
        self.assertEqual((task["state"], task["error"]), ("failed", "rcs-binding-refused"))

    def test_signed_correction_during_sdk_oauth_blocks_rcs_review(self):
        operation, posts = self.sdk_dispatch("review-corrected")
        self.assertEqual(posts, [])
        task = self.store.task(operation)
        self.assertEqual((task["state"], task["error"]), ("failed", "work-notice-stale"))

    def test_contact_review_stops_before_rcs_post_after_oauth_change(self):
        operation, posts = self.sdk_dispatch("review-contact")
        self.assertEqual(posts, [])
        review = self.store.task(operation)
        self.assertEqual((review["state"], review["error"]), ("failed", "review-contact-stale"))
        self.assertEqual(review["rcs_submit_phase"], "reserved")
        self.assertIsNone(self.store.task(review["sms_review_action"])["approved_until"])

    def test_signed_delivery_during_sdk_oauth_cannot_unlock_unsent_review(self):
        operation, posts = self.sdk_dispatch("review-early-receipt")
        review = self.store.task(operation)
        action = self.store.task(review["sms_review_action"])
        self.assertEqual(action["state"], "proposed")
        self.assertIsNone(action["approved_until"])
        self.assertEqual(review["state"], "submitted")
        [(message_id, payload)] = posts
        self.assertEqual(message_id, review["native_message_id"])
        self.assertEqual(payload["contentMessage"]["text"], review["args"]["body"])

        self.sdk_delivery(operation)
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        # Approval must follow the delivery clock even on a coarse platform timer.
        now = self.store.clock() + 1
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        fresh = self.text("sdk-fresh-approval", f"APPROVE {action['id']}")
        self.assertEqual(self.request(fresh.body, signature=fresh.signature)[0], "200 OK")
        worker = self.worker()
        worker.store.clock = self.store.clock
        self.assertTrue(worker.run_once())  # Submit the previous approval's refusal message.
        self.assertTrue(worker.run_once())  # Apply the fresh authenticated approval.
        self.assertEqual(self.store.task(action["id"])["state"], "waiting")

    def test_configured_delivery_during_post_preserves_exact_terminal_receipt(self):
        operation, posts = self.sdk_dispatch(delivery_during_post=True)
        saved = self.store.task(operation)
        self.assertEqual(saved["state"], "delivered")
        self.assertEqual([message_id for message_id, _ in posts], [saved["native_message_id"]])
        before = saved["result"]
        self.sdk_delivery(operation)
        self.assertEqual(self.store.task(operation)["result"], before)

    def test_delivery_during_rejected_post_cannot_unlock_approval(self):
        operation, posts = self.sdk_dispatch(post_status=403, delivery_during_post=True, rejected_review=True)
        review = self.store.task(operation)
        action = self.store.task(review["sms_review_action"])
        self.assertEqual(action["state"], "proposed")
        self.assertIsNone(action["approved_until"])
        self.assertEqual((review["state"], review["error"]), ("failed", "rcs-rejected"))
        self.assertEqual([message_id for message_id, _ in posts], [review["native_message_id"]])
        self.sdk_delivery(operation)
        self.assertEqual(self.store.task(operation), review)

    def test_configured_delivery_waits_for_worker_outcome_and_recovers_after_crash(self):
        worker, task = self.claim_company_reply()
        state_at_callback = []

        def crash_after_callback(url, **kwargs):
            self.provider.post(url, **kwargs)
            self.sdk_delivery(task["id"])
            state_at_callback.append(self.store.task(task["id"])["state"])
            raise SystemExit(23)

        with (
            patch.object(self.provider.messages, "post", side_effect=crash_after_callback),
            self.assertRaises(SystemExit),
        ):
            worker._run_task(task)
        self.assertEqual(state_at_callback, ["running"])
        with self.store.db() as db:
            db.execute("UPDATE tasks SET lease_until=0 WHERE id=?", (task["id"],))
        reopened = Store(self.store.path)
        self.assertIsNone(reopened.claim())
        saved = reopened.task(task["id"])
        self.assertEqual(saved["state"], "delivered")
        self.assertEqual(saved["result"]["provider_message_id"], saved["native_message_id"])
        self.sdk_delivery(task["id"])
        self.assertEqual(reopened.task(task["id"]), saved)
        self.assertEqual(len(self.provider.posts), 1)

    def test_rcs_erasure_during_rejected_post_retains_rejection(self):
        worker, task = self.claim_company_reply()
        self.provider.post_status = 403
        operation = task["id"]
        observed = {}

        def erase_and_deliver(url, **kwargs):
            response = self.provider.post(url, **kwargs)
            observed["job"] = erase_company(self.store, "owner", "habitat")
            self.sdk_delivery(operation)
            observed["state"] = self.store.task(operation)["state"]
            return response

        with patch.object(self.provider.messages, "post", side_effect=erase_and_deliver):
            worker._run_task(task)
        self.assertEqual(observed["job"]["unresolved_tasks"], [operation])
        self.assertEqual(observed["state"], "uncertain")
        rejected = self.store.task(operation)
        self.assertEqual((rejected["state"], rejected["error"]), ("failed", "rcs-rejected"))
        self.assertIsNone(rejected["result"])
        complete = erase_company(self.store, "owner", None, resume_job=observed["job"]["job_id"])
        self.assertTrue(complete["local_content_erased"])
        self.assertEqual(len(self.provider.posts), 1)

    def test_rcs_held_receipt_order_preserves_expiry_and_delivery(self):
        worker, task = self.claim_company_reply()
        operation = task["id"]
        states = []

        def receive_reordered_callbacks(url, **kwargs):
            response = self.provider.post(url, **kwargs)
            expiry = fixtures.RbmTests.signed(
                {
                    "agentId": AGENT,
                    "phoneNumber": OWNER,
                    "eventType": "TTL_EXPIRATION_REVOKED",
                    "messageId": self.store.task(operation)["native_message_id"],
                }
            )
            for _ in range(2):
                self.assertEqual(self.request(expiry.body, signature=expiry.signature)[0], "200 OK")
                states.append(self.store.task(operation)["state"])
            self.sdk_delivery(operation)
            states.append(self.store.task(operation)["state"])
            return response

        with patch.object(self.provider.messages, "post", side_effect=receive_reordered_callbacks):
            worker._run_task(task)
        self.assertEqual(states, ["running", "running", "running"])
        delivered = self.store.task(operation)
        self.assertEqual(delivered["state"], "delivered")
        self.assertIn("revocation_received_at", delivered["result"])
        self.assertEqual(len(self.provider.posts), 1)

    def test_configured_receipts_cannot_settle_a_crash_before_request_authority(self):
        now = 1_800_000_000.0
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        now += 1
        inbound = self.text("sdk-before-crash")
        self.assertEqual(self.request(inbound.body, signature=inbound.signature)[0], "200 OK")
        self.assertTrue(worker.run_once())
        task = self.store.claim()
        self.assertEqual(task["kind"], "sms")
        with (
            patch.object(self.provider.messages, "post", side_effect=SystemExit(23)),
            self.assertRaises(SystemExit),
        ):
            worker._run_task(task)
        self.assertEqual(self.store.task(task["id"])["stage"], "issuing")
        self.assertEqual(self.provider.posts, [])

        now += 121
        reopened = Store(self.store.path, clock=lambda: now)
        self.assertIsNone(reopened.claim())
        failed = reopened.task(task["id"])
        self.assertEqual((failed["state"], failed["error"]), ("failed", "rcs-request-not-started"))
        self.sdk_delivery(task["id"])
        self.assertEqual(reopened.task(task["id"]), failed)
        self.assertIsNone(reopened.claim())

    def claim_company_reply(self):
        worker = self.worker()
        self.assertFalse(worker.run_once())
        for label, text in (("enter", "Company on habitat"), ("question", "Can we talk?")):
            incoming = self.text("erase-rcs-" + label, text)
            self.assertEqual(self.request(incoming.body, signature=incoming.signature)[0], "200 OK")
            turn = self.store.claim()
            self.assertEqual(turn["args"]["text"], text)
            reply = "There is a private fixture note." if label == "question" else None
            self.assertTrue(self.store.finish(turn, "verified", reply=reply))
        task = self.store.claim()
        self.assertEqual(task["args"]["body"], reply)
        return worker, task

    def test_rcs_erasure_during_request_setup_clears_unsent_reply(self):
        worker, task = self.claim_company_reply()
        operation = task["id"]

        def erase_during_setup(url, **kwargs):
            self.assertEqual(self.store.task(operation)["rcs_submit_phase"], "reserved")
            erase = self.text("erase-before-rcs-request", "Company erase")
            self.assertEqual(self.request(erase.body, signature=erase.signature)[0], "200 OK")
            return self.provider.post(url, **kwargs)

        with patch.object(self.provider.messages, "post", side_effect=erase_during_setup):
            worker._run_task(task)
        self.assertEqual(self.store.task(operation)["state"], "cancelled")
        self.assertEqual(self.provider.posts, [])
        erase = self.store.claim()
        self.assertEqual(erase["args"]["text"], "Company erase")
        worker._run_task(erase)
        self.assertIn("local content was erased", self.store.task(erase["id"])["result"]["reply"])
        self.assertEqual(self.store.status("owner")["privacy"][0]["state"], "complete")
        self.assertEqual(self.store.task(operation)["args"], {"content_erased": True})
        self.assertNotIn(task["args"]["body"].encode(), Path(self.store.path).read_bytes())
        self.assertEqual(self.provider.posts, [])

    def test_rcs_erasure_of_legacy_uncertain_reservation_clears_without_receipt(self):
        worker, task = self.claim_company_reply()
        with (
            patch.object(self.provider.messages, "post", side_effect=SystemExit(23)),
            self.assertRaises(SystemExit),
        ):
            worker._run_task(task)
        # Earlier workers classified these interrupted reservations as uncertain.
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='uncertain',error='worker-interrupted',lease=NULL WHERE id=?",
                (task["id"],),
            )
        result = erase_company(self.store, "owner", "habitat")
        self.assertTrue(result["local_content_erased"])
        saved = self.store.task(task["id"])
        self.assertEqual((saved["state"], saved["stage"]), ("cancelled", "erased"))
        self.assertEqual(saved["args"], {"content_erased": True})
        self.assertEqual(self.provider.posts, [])

    def test_rcs_erasure_after_submission_preserves_exact_receipt_path(self):
        worker, task = self.claim_company_reply()
        operation = task["id"]
        worker._run_task(task)
        accepted = self.store.task(operation)
        self.assertEqual((accepted["state"], accepted["rcs_submit_phase"]), ("submitted", "finished"))
        job = erase_company(self.store, "owner", "habitat")
        self.assertEqual(job["unresolved_tasks"], [operation])
        self.assertEqual(self.store.task(operation)["state"], "uncertain")
        self.sdk_delivery(operation)
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        complete = erase_company(self.store, "owner", None, resume_job=job["job_id"])
        self.assertTrue(complete["local_content_erased"])
        self.assertEqual(self.store.task(operation)["args"], {"content_erased": True})
        self.assertEqual(len(self.provider.posts), 1)

    def test_rcs_failure_before_final_request_check_reports_unsent(self):
        worker, task = self.claim_company_reply()
        with patch.object(self.provider.messages, "post", side_effect=requests.Timeout):
            worker._run_task(task)
        failed = self.store.task(task["id"])
        self.assertEqual((failed["state"], failed["error"]), ("failed", "rcs-request-not-started"))
        self.sdk_delivery(task["id"])
        self.assertEqual(self.store.task(task["id"]), failed)
        self.assertEqual(self.provider.posts, [])

    def test_rcs_disconnect_before_final_request_check_cancels_unsent_reply(self):
        worker, task = self.claim_company_reply()

        def disconnect_during_setup(url, **kwargs):
            self.assertTrue(self.store.revoke("owner", "google"))
            return self.provider.post(url, **kwargs)

        with patch.object(self.provider.messages, "post", side_effect=disconnect_during_setup):
            worker._run_task(task)
        saved = self.store.task(task["id"])
        self.assertEqual((saved["state"], saved["error"]), ("cancelled", "google-disconnected"))
        self.sdk_delivery(task["id"])
        self.assertEqual(self.store.task(task["id"]), saved)
        self.assertEqual(self.provider.posts, [])

    def test_rcs_timeout_after_final_request_check_keeps_original_receipt_path(self):
        worker, task = self.claim_company_reply()

        def timeout_after_post(url, **kwargs):
            self.provider.post(url, **kwargs)
            raise requests.Timeout

        with patch.object(self.provider.messages, "post", side_effect=timeout_after_post):
            worker._run_task(task)
        saved = self.store.task(task["id"])
        self.assertEqual((saved["state"], saved["rcs_submit_phase"]), ("uncertain", "finished"))
        self.sdk_delivery(task["id"])
        self.assertEqual(self.store.task(task["id"])["state"], "delivered")
        self.assertEqual(len(self.provider.posts), 1)

    def test_signed_checkin_opt_out_after_reservation_blocks_provider_post(self):
        worker = self.worker()
        self.assertFalse(worker.run_once())
        for identifier, wording in (
            ("company", "Company on habitat"),
            ("checkin", "Company check-ins daily at 18:00 America/Chicago"),
        ):
            incoming = self.text(identifier, wording)
            self.assertEqual(self.request(incoming.body, signature=incoming.signature)[0], "200 OK")
            self.assertTrue(worker.run_once())
            self.assertTrue(worker.run_once())
        self.provider.posts.clear()
        with self.store.db() as db:
            db.execute("UPDATE company_controls SET next_at=?", (self.store.clock(),))

        def stop_after_reservation(url, **kwargs):
            now = self.store.clock()
            newer = self.text("company-message-first", "How are you?", sendTime=utc(now))
            self.assertEqual(self.request(newer.body, signature=newer.signature)[0], "200 OK")
            stop = self.text("company-stop", "Company check-ins off", sendTime=utc(now - 1))
            self.assertEqual(self.request(stop.body, signature=stop.signature)[0], "200 OK")
            self.assertTrue(self.store.account("owner")["enabled"])
            return self.provider.post(url, **kwargs)

        with patch.object(self.provider.messages, "post", side_effect=stop_after_reservation) as boundary:
            self.assertTrue(worker.run_once())
        self.assertEqual(boundary.call_count, 1)
        self.assertEqual(self.provider.posts, [])
        with self.store.db() as db:
            task = db.execute(
                "SELECT state,error FROM tasks WHERE kind='sms' AND json_type(args,'$.company_checkin')='object'"
            ).fetchone()
        self.assertEqual(tuple(task), ("failed", "contact-revoked"))

    def test_reserved_rcs_briefing_uses_current_categories(self):
        worker = self.worker()
        self.assertFalse(worker.run_once())
        incoming = self.text("briefing-request", "Schedule a briefing")
        self.assertEqual(self.request(incoming.body, signature=incoming.signature)[0], "200 OK")
        turn = self.store.claim()
        self.assertTrue(self.store.finish(turn, "verified"))
        self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
        self.store.enqueue(
            "owner", "briefing", {"messages_binding": turn["args"]["messages_binding"]}, "rcs-daily-briefing"
        )
        self.assertTrue(worker.run_once())
        message = self.store.claim()
        self.assertIn("Completed work", message["args"]["body"])

        def change_categories(url, **kwargs):
            self.assertEqual(self.store.task(message["id"])["rcs_submit_phase"], "reserved")
            self.store.set_preferences("owner", {"briefing_categories": ["meetings"]})
            return self.provider.post(url, **kwargs)

        with patch.object(self.provider.messages, "post", side_effect=change_categories) as boundary:
            worker._run_task(message)
        self.assertEqual(boundary.call_count, 1)
        self.assertEqual(self.provider.posts, [])
        saved = self.store.task(message["id"])
        self.assertEqual((saved["state"], saved["error"]), ("cancelled", "briefing-no-longer-current"))
        self.sdk_delivery(message["id"])
        self.assertEqual(self.store.task(message["id"]), saved)
        self.assertFalse(worker.run_once())

    def test_reserved_company_checkin_cannot_leave_old_context_after_rcs_reconnect(self):
        now = 1_794_959_990.0  # Ten seconds before the first daily slot in Chicago.
        self.store.clock = self.ingress_owner.store.clock = lambda: now
        worker = self.worker()
        worker.store.clock = lambda: now
        self.assertFalse(worker.run_once())
        _, rcs = self.timed_text_routes()
        for identifier, wording in (
            ("company-start", "Company on habitat"),
            ("company-consent", "Company check-ins daily at 18:00 America/Chicago"),
        ):
            now += 1
            rcs(identifier, wording, now)
            self.assertTrue(self.store.finish(self.store.claim(), "verified"))
        original = settings(self.store, "owner", "habitat")
        now = original["next_at"]
        worker.tick_schedules()
        checkin = self.store.claim()
        self.assertIn("company_checkin", checkin["args"])

        def reconnect_after_reservation(url, **kwargs):
            nonlocal now
            self.assertEqual(self.store.task(checkin["id"])["stage"], "issuing")
            for identifier, wording in (
                ("company-disconnected", "Company offline"),
                ("company-reconnected", "Company online"),
            ):
                now += 1
                rcs(identifier, wording, now)
            return self.provider.post(url, **kwargs)

        with patch.object(self.provider.messages, "post", side_effect=reconnect_after_reservation):
            worker._run_task(checkin)
        self.assertEqual(self.provider.posts, [])
        reopened = Store(self.store.path, clock=lambda: now)
        saved = reopened.task(checkin["id"])
        self.assertEqual((saved["state"], saved["error"]), ("failed", "contact-revoked"))
        self.assertIsNone(saved["result"])
        with reopened.db() as db:
            self.assertEqual(db.execute("SELECT link FROM company_state").fetchone()[0], "online")
        current = settings(reopened, "owner", "habitat")
        self.assertEqual(current["revision"], original["revision"])
        self.assertGreater(current["next_at"], original["next_at"])
        transitions = {}
        while task := reopened.claim():
            self.assertEqual(task["kind"], "conversation")
            reopened.finish(task, "verified")
            transitions[task["args"]["text"]] = reopened.task(task["id"])["state"]
        self.assertEqual(transitions, {"Company offline": "cancelled", "Company online": "verified"})
        self.assertFalse(worker.run_once())
        self.assertEqual(self.provider.posts, [])

    def test_sdk_401_does_not_replay_the_reserved_rcs_reply(self):
        operation, posts = self.sdk_dispatch(post_status=401)
        task = self.store.task(operation)
        self.assertEqual((task["state"], task["error"]), ("failed", "rcs-rejected"))
        self.assertEqual([message_id for message_id, _ in posts], [task["native_message_id"]])

    def test_current_sdk_route_submits_exactly_once_and_accepts_its_delivery(self):
        operation, posts = self.sdk_dispatch()
        task = self.store.task(operation)
        self.assertEqual(task["state"], "submitted")
        self.assertEqual(
            posts,
            [
                (
                    task["native_message_id"],
                    {
                        "contentMessage": {"text": task["args"]["body"]},
                        "messageTrafficType": "SERVICEREQUEST",
                        "ttl": "300s",
                    },
                )
            ],
        )
        with self.store.db() as db:
            [observation] = db.execute(
                "SELECT detail FROM activity WHERE task_id=? AND event='provider-boundary'", (operation,)
            ).fetchall()
        self.assertEqual(
            json.loads(observation["detail"]),
            {
                "provider": "google-rbm",
                "phase": "http-response",
                "status": 200,
                "correlations": {"x-goog-request-id": "fixture-sdk-request"},
            },
        )
        self.assertTrue(self.store.revoke("owner", "google", provider_revision=1))
        retired = self.store.task(operation)
        self.assertNotIn("body", retired["args"])
        self.assertEqual(retired["result"]["provider_message_id"], task["native_message_id"])
        self.assertNotIn("reply", self.store.task(task["parent"])["result"])
        receipt = fixtures.RbmTests.signed(
            {
                "agentId": AGENT,
                "senderPhoneNumber": OWNER,
                "eventType": "DELIVERED",
                "eventId": "fixture-sdk-delivery",
                "messageId": task["native_message_id"],
            }
        )
        for _ in range(2):
            self.assertEqual(self.request(receipt.body, signature=receipt.signature)[0], "200 OK")
        self.assertEqual(self.store.task(operation)["state"], "delivered")

    def test_signed_stop_works_without_tester_evidence(self):
        envelope = self.text("opt-out", "STOP", sendTime=utc(self.store.clock() - 3600))
        self.assertEqual(self.request(envelope.body)[0], "403 Forbidden")
        for _ in range(2):
            self.assertEqual(self.request(envelope.body, signature=envelope.signature)[0], "200 OK")
        account = self.store.account("owner")
        self.assertFalse(account["enabled"])
        self.assertEqual(account["epoch"], 1)
        self.assertFalse(self.provider.posts)

    def test_configured_rbm_expiry_failure_marks_the_exact_message_uncertain_until_delivery(self):
        operation, posts = self.sdk_dispatch()
        initial = self.store.task(operation)
        self.assertEqual(initial["state"], "submitted")
        event = {
            "agentId": AGENT,
            "phoneNumber": OWNER,
            "eventType": "TTL_EXPIRATION_REVOKE_FAILED",
            "eventId": "fixture-expiry-failed",
            "messageId": initial["native_message_id"],
        }

        def callback(fields):
            notice = fixtures.RbmTests.signed(fields)
            return self.request(notice.body, signature=notice.signature)[0]

        self.assertEqual(callback(event | {"phoneNumber": "+13125550199"}), "200 OK")
        self.assertEqual(self.store.task(operation), initial)
        self.assertEqual(callback(event), "200 OK")
        saved = self.store.task(operation)
        self.assertEqual(saved["state"], "uncertain")
        self.assertEqual(saved["result"]["delivery"], "unknown")
        self.assertEqual(saved["result"]["provider_message_id"], initial["native_message_id"])
        self.assertIn("rcs_revocation_unconfirmed_at", saved["result"])
        self.assertEqual(callback(event), "200 OK")
        self.assertEqual(self.store.task(operation), saved)
        delivered = {
            "agentId": AGENT,
            "senderPhoneNumber": OWNER,
            "eventType": "DELIVERED",
            "eventId": "fixture-expiry-late-delivery",
            "messageId": initial["native_message_id"],
        }
        self.assertEqual(callback(delivered), "200 OK")
        terminal = self.store.task(operation)
        self.assertEqual(terminal["state"], "delivered")
        self.assertEqual(
            terminal["result"]["rcs_revocation_unconfirmed_at"],
            saved["result"]["rcs_revocation_unconfirmed_at"],
        )
        self.assertEqual(callback(event), "200 OK")
        self.assertEqual(self.store.task(operation), terminal)
        self.assertEqual(len(posts), 1)

    def test_rbm_rejection_remains_terminal_after_recovery(self):
        worker = self.worker()
        self.assertFalse(worker.run_once())
        envelope = self.text()
        self.assertEqual(self.request(envelope.body, signature=envelope.signature)[0], "200 OK")
        self.assertTrue(worker.run_once())
        self.provider.post_status = 403
        with patch.object(worker.store, "finish", return_value=False):
            self.assertTrue(worker.run_once())
        self.assertEqual(len(self.provider.posts), 1)
        message_id = self.provider.posts[0][1]["params"]["messageId"]
        with self.store.db() as db:
            db.execute("UPDATE tasks SET lease_until=0 WHERE native_message_id=?", (message_id,))
        self.assertFalse(worker.run_once())
        delivery = fixtures.RbmTests.signed(
            {
                "agentId": AGENT,
                "senderPhoneNumber": OWNER,
                "eventType": "DELIVERED",
                "eventId": "late-after-rejection",
                "messageId": message_id,
            }
        )
        self.assertEqual(self.request(delivery.body, signature=delivery.signature)[0], "200 OK")
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT state FROM tasks WHERE native_message_id=?", (message_id,)).fetchone()[0],
                "failed",
            )
        self.assertEqual(len(self.provider.posts), 1)
