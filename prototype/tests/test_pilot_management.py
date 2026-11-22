"""Exercise the local management surface and the shared action dispatch fences.

Every phone number, credential and connector result in this file is synthetic.
"""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot.cli import main
from imperium.pilot.contracts import Evidence, ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.service import Application
from imperium.pilot.store import Store, utc
from imperium.text_channel import TwilioTextAdapter
from test_pilot_google import GoogleHTTP


class ManagementTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.now = 1794844800.0
        self.config = self.file("config.json", {"version": 1, "state_directory": str(self.directory)})
        self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        sid = "AC" + "a" * 32
        self.store.register("owner", "+13125550101", "+13125550102", sid, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        self.calls, self.sent = [], []

        def create(**kwargs):
            self.sent.append(kwargs)
            return SimpleNamespace(
                sid="SM" + f"{len(self.sent):032x}",
                account_sid=sid,
                from_="+13125550102",
                to="+13125550101",
                direction="outbound-api",
            )

        adapter = TwilioTextAdapter(
            account=sid,
            user_number="+13125550101",
            service_number="+13125550102",
            inbound_url="https://test.invalid/sms/owner/inbound",
            delivery_url="https://test.invalid/sms/owner/delivery",
            validate=lambda *_: False,
            create=create,
            fetch=lambda _: None,
        )

        def execute(name, arguments, operation, authorized):
            self.assertTrue(authorized())
            self.calls.append((name, arguments, operation))
            data = {
                "status": "verified-in-sent-mailbox",
                "to": arguments["to"],
                "subject": arguments["subject"],
            }
            return Evidence("google", name, "synthetic-sent-id", utc(self.now), data)

        self.pilot = Pilot(
            self.store,
            reasoner=None,
            sms_adapter=lambda _: adapter,
            capabilities=CAPABILITIES,
            connector=lambda _: SimpleNamespace(execute=execute),
        )
        self.workflow = {
            "workflow_id": "default",
            "allowed_recipients": ["test@example.test"],
            "required_fields": ["email", "need"],
            "allowed_calendars": ["primary"],
        }
        self.config_file = self.file("workflow.json", self.workflow)
        self.fields_file = self.file("lead.json", {"email": "test@example.test", "need": "Test inquiry"})
        self.followup_file = self.file("followup.json", {"subject": "Test subject", "body": "Test body"})
        self.drain()
        self.sent.clear()

    def file(self, name, value):
        path = self.directory / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def cli(self, *arguments, expected=0):
        output, errors = StringIO(), StringIO()
        with (
            redirect_stdout(output),
            redirect_stderr(errors),
            patch("imperium.pilot.cli.build", return_value=self.pilot),
            patch("imperium.pilot.cli.Store", side_effect=lambda path: Store(path, clock=lambda: self.now)),
        ):
            status = main(["--config", self.config, *arguments])
        self.assertEqual(status, expected, errors.getvalue())
        return output.getvalue()

    def intake(self):
        self.cli("lead-configure", "owner", "--file", self.config_file)
        return json.loads(
            self.cli("lead-intake", "owner", "--file", self.fields_file, "--event-id", "test-input")
        )

    def propose(self, lead, *options):
        return json.loads(
            self.cli(
                "lead-followup",
                "owner",
                lead["id"],
                "--file",
                self.followup_file,
                "--new-message",
                "--request-id",
                "test-followup",
                *options,
            )
        )

    def drain(self):
        for _ in range(30):
            if not self.pilot.run_once():
                return
        self.fail("Worker did not settle within the bounded test pass.")

    def test_management_to_exact_approval_and_verified_lead_progression(self):
        lead = self.intake()
        self.assertEqual(lead["id"], self.intake()["id"])
        proposed = self.propose(lead)
        self.now += 1
        self.drain()
        self.assertEqual(proposed["state"], "proposed")
        self.assertEqual(self.calls, [])
        self.assertTrue(any("APPROVE " + proposed["id"] in message["body"] for message in self.sent))
        self.assertTrue(self.store.approve("owner", proposed["id"]))
        self.drain()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.store.task(proposed["id"])["state"], "verified")
        self.assertEqual(self.propose(lead)["id"], proposed["id"])
        self.drain()
        self.assertEqual(len(self.calls), 1)
        # A new CLI Store connection projects only the executor's provider evidence.
        result = json.loads(self.cli("lead-list", "owner"))[0]
        self.assertEqual(result["stage"], "followup_verified")
        self.assertTrue(result["actions"][0]["provider_verified"])

    def test_scheduled_lead_review_and_restart_preserve_the_exact_send_time(self):
        lead = self.intake()
        due = self.now + 900
        task = self.propose(lead, "--due", utc(due))
        self.now += 1
        self.drain()
        operation = task["id"]
        review = "".join(message["body"] for message in self.sent)
        self.assertIn("2026-11-16 10:15:00-06:00 (America/Chicago)", review)
        self.assertIn(f"APPROVE {operation}", review)

        self.assertEqual(self.store.receive("owner", "early", f"APPROVE {operation}"), "accepted")
        self.now = due - 100  # Processing delay cannot renew an approval sent too early.
        self.drain()
        self.assertEqual(self.store.task(operation)["state"], "proposed")
        self.assertIsNone(self.store.task(operation)["approved_until"])
        self.assertIn("closer to", self.sent[-1]["body"])
        self.assertEqual(self.calls, [])

        self.assertEqual(self.store.receive("owner", "fresh", f"APPROVE {operation}"), "accepted")
        self.drain()
        self.assertEqual(self.store.task(operation)["state"], "waiting")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now, operation))
        self.pilot.store = self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        self.drain()
        self.assertEqual(self.store.task(operation)["state"], "waiting")
        self.assertEqual(self.calls, [])

        self.now = due
        self.drain()
        self.assertEqual(self.calls, [("gmail.send", task["args"]["arguments"], operation)])
        self.assertEqual(self.store.task(operation)["state"], "verified")
        self.assertEqual(self.store.receive("owner", "fresh", f"APPROVE {operation}"), "duplicate")
        self.drain()
        self.assertEqual(len(self.calls), 1)

    def test_configuration_revocation_blocks_already_queued_standing_action(self):
        lead = self.intake()
        self.store.grant("owner", "gmail.send", {"to": ["test@example.test"]}, self.now + 3600)
        task = self.propose(lead)
        self.assertEqual(task["state"], "waiting")
        changed = self.file("revoked.json", self.workflow | {"allowed_recipients": []})
        self.cli("lead-configure", "owner", "--file", changed)
        self.now += 1
        self.drain()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.store.task(task["id"])["error"], "permission-missing-or-revoked")

    def test_expired_voice_approval_cannot_fall_back_to_standing_grant(self):
        arguments = {"to": "test@example.test", "subject": "Voice test", "body": "Test body"}
        self.store.grant("owner", "gmail.send", {}, self.now + 3600)
        action = self.store.propose_from_channel(
            "owner",
            "voice-test",
            "gmail.send",
            arguments,
            current=lambda: True,
        )
        self.assertTrue(self.store.approve("owner", action))
        self.now += 601
        self.drain()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.store.task(action)["error"], "permission-missing-or-revoked")

    def test_voice_audit_grant_does_not_enter_model_capability_registry(self):
        self.cli("grant", "owner", "voice.audit", "--hours", "1")
        self.assertTrue(self.store.permitted("owner", "voice.audit", {}))
        self.assertNotIn("voice.audit", self.pilot.capabilities)

    def google_fixture(self):
        key = Fernet.generate_key().decode()
        settings = json.loads(Path(self.config).read_text(encoding="utf-8"))
        settings["google"] = {
            "encryption_key_env": "VANCE_TEST_GOOGLE_PUBLICATION_KEY",
            "client_secrets_file": "fixture-client.json",
        }
        Path(self.config).write_text(json.dumps(settings), encoding="utf-8")
        environment = patch.dict(os.environ, {"VANCE_TEST_GOOGLE_PUBLICATION_KEY": key})
        environment.start()
        self.addCleanup(environment.stop)
        tokens = EncryptedTokenStore(self.directory / "google", key)
        previous = {
            "subject": "old-subject",
            "email": "owner@example.test",
            "access_token": "old-fixture",
            "scopes": list(SCOPES),
            "expires_at": self.now + 3600,
        }
        replacement = previous | {
            "subject": "new-subject",
            "email": "replacement@example.test",
            "access_token": "new-fixture",
        }
        tokens.save("owner", previous)
        mailbox = GoogleHTTP()
        self.pilot.local_token_store = tokens
        self.pilot.connector = lambda account: GoogleConnector(
            account,
            tokens,
            session=mailbox,
            clock=lambda: self.now,
            connection_ready=lambda: self.store.google_connection_change(account) is None,
        )
        return tokens, mailbox, replacement

    def google_review(self, key):
        action = self.store.enqueue(
            "owner",
            "action",
            {
                "name": "gmail.send",
                "arguments": {"to": "crew@example.test", "subject": "Test", "body": "Local fixture."},
            },
            key,
            state="proposed",
        )
        self.assertTrue(self.store.approve("owner", action))
        return action

    def test_google_connect_retires_the_review_approved_while_consent_is_open(self):
        tokens, mailbox, replacement = self.google_fixture()
        prior_action = None

        def finish_consent(account, _file, store, **options):
            nonlocal prior_action
            revision = store.revision(account)
            prior_action = self.google_review("during-google-consent")
            if "publish" in options:
                options["publish"](replacement, revision)
            else:
                store.save(account, replacement, expected_revision=revision)

        with patch("imperium.pilot.google.authorize_google", side_effect=finish_consent):
            self.cli("google-connect", "owner")
        self.drain()
        self.assertEqual(mailbox.send_count, 0)
        self.assertEqual(self.store.task(prior_action)["state"], "cancelled")
        self.assertEqual(tokens.status("owner")["subject"], "new-subject")
        self.google_review("after-google-consent")
        self.drain()
        self.assertEqual(mailbox.send_count, 1)
        self.assertEqual(str(mailbox.parsed("sent1")["From"]), replacement["email"])

    def test_cancelled_google_consent_preserves_existing_review_and_connection(self):
        tokens, _, _ = self.google_fixture()
        existing = self.google_review("before-cancelled-consent")
        epoch = self.store.account("owner")["epoch"]
        with patch(
            "imperium.pilot.google.authorize_google", side_effect=ProviderError("google-authorization-failed")
        ):
            self.cli("google-connect", "owner", expected=2)
        self.assertEqual(self.store.account("owner")["epoch"], epoch)
        self.assertEqual(self.store.task(existing)["state"], "waiting")
        self.assertEqual(tokens.status("owner")["subject"], "old-subject")

    def test_stale_google_consent_keeps_the_newer_connection_and_review(self):
        from imperium.pilot.google import publish_google_connection

        tokens, _, replacement = self.google_fixture()
        revision = tokens.revision("owner")
        publish_google_connection(self.store, tokens, "owner", replacement, revision)
        newer = self.google_review("newer-connection-review")
        with self.assertRaisesRegex(ProviderError, "connection-changed"):
            publish_google_connection(self.store, tokens, "owner", replacement, revision)
        self.assertEqual(self.store.task(newer)["state"], "waiting")
        self.assertIsNone(self.store.google_connection_change("owner"))
        self.assertEqual(tokens.revision("owner"), revision + 1)

    def crash_google_publication(self, replacement, *, before_save=False):
        program = r"""
import json, os, sys
from imperium.pilot.google import EncryptedTokenStore, publish_google_connection
from imperium.pilot.store import Store

root, now, boundary = sys.argv[1:]
store = Store(root + '/pilot.sqlite3', clock=lambda: float(now))
tokens = EncryptedTokenStore(root + '/google', os.environ['VANCE_TEST_GOOGLE_PUBLICATION_KEY'])
if boundary == "before-save":
    tokens.save = lambda *args, **kwargs: os._exit(23)
else:
    store.finish_google_connection_change = lambda *_: os._exit(23)
publish_google_connection(store, tokens, 'owner', json.load(sys.stdin), tokens.revision('owner'))
raise SystemExit(24)
"""
        process = subprocess.run(
            [
                sys.executable,
                "-c",
                program,
                str(self.directory),
                str(self.now),
                "before-save" if before_save else "before-release",
            ],
            input=json.dumps(replacement),
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(process.returncode, 23, process.stderr)

    def test_google_publication_recovers_across_process_exit_and_keeps_new_local_work(self):
        tokens, mailbox, replacement = self.google_fixture()
        issuing = self.google_review("issuing-before-publication")
        claimed = self.store.claim()
        self.assertEqual(claimed["id"], issuing)
        self.assertTrue(self.store.mark_issuing(claimed))
        old = self.google_review("before-publication-crash")
        self.crash_google_publication(replacement)
        self.assertEqual(tokens.status("owner")["subject"], "new-subject")
        self.assertIsNotNone(self.store.google_connection_change("owner"))
        self.assertEqual(self.store.task(old)["state"], "cancelled")
        self.assertEqual(self.store.task(issuing)["state"], "uncertain")
        with self.assertRaisesRegex(ProviderError, "google-connection-changing"):
            with self.pilot.connected("owner") as connector:
                connector.execute("gmail.search", {"query": "in:inbox"}, "pending-connection", lambda: True)
        with self.assertRaisesRegex(ProviderError, "google-connection-changing"):
            self.google_review("blocked-during-publication")
        with self.assertRaisesRegex(ValueError, "google-connection-changing"):
            self.store.grant("owner", "calendar.list", {}, self.now + 60)
        reminder = self.store.enqueue(
            "owner", "reminder", {"text": "Local reminder"}, "local-during-publication"
        )
        self.pilot.sync_google_disconnect("owner")
        self.assertIsNone(self.store.google_connection_change("owner"))
        self.assertEqual(self.store.task(reminder)["state"], "waiting")
        self.assertEqual(mailbox.calls, [])
        self.google_review("after-publication-recovery")
        self.drain()
        self.assertEqual(mailbox.send_count, 1)
        self.assertEqual(str(mailbox.parsed("sent1")["From"]), replacement["email"])

    def test_interrupted_google_publication_does_not_reopen_the_previous_token(self):
        from imperium.pilot.google import publish_google_connection

        tokens, mailbox, replacement = self.google_fixture()
        self.crash_google_publication(replacement, before_save=True)
        pending = self.store.google_connection_change("owner")
        self.assertIsNotNone(pending)
        self.assertEqual(tokens.status("owner")["subject"], "old-subject")
        self.pilot.sync_google_disconnect("owner")
        self.assertEqual(self.store.google_connection_change("owner"), pending)
        with self.assertRaisesRegex(ProviderError, "google-connection-changing"):
            with self.pilot.connected("owner") as connector:
                connector.execute("gmail.search", {"query": "in:inbox"}, "pending-credentials", lambda: True)
        self.assertEqual(mailbox.calls, [])
        publish_google_connection(self.store, tokens, "owner", replacement, tokens.revision("owner"))
        self.assertIsNone(self.store.google_connection_change("owner"))
        self.assertEqual(tokens.status("owner")["subject"], "new-subject")

    def test_read_only_reconciliation_records_activity_and_checks_late_revocation(self):
        arguments = {"to": "test@example.test", "subject": "Test", "body": "Test body"}
        self.pilot.local_token_store = SimpleNamespace(
            status=lambda _: {"connected": True, "subject": "fixture-subject"}
        )

        def reconcile(name, _arguments, operation, current):
            self.assertTrue(current())
            return Evidence(
                "google",
                name,
                operation,
                utc(self.now),
                {
                    "status": "verified-in-sent-mailbox",
                    "to": arguments["to"],
                    "subject": arguments["subject"],
                    "message_id": operation,
                    "thread_id": "fixture-thread",
                },
            )

        self.pilot.connector = lambda _: SimpleNamespace(reconcile=reconcile)
        task = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": arguments},
            "reconcile-1",
            state="uncertain",
        )
        self.cli("reconcile", "owner", task)
        status = self.store.status("owner")
        self.assertEqual(self.store.task(task)["state"], "verified")
        self.assertTrue(
            any(
                event["task_id"] == task and event["event"] == "verified" and event["detail"]["reconciled"]
                for event in status["activity"]
            )
        )

        def revoke_before_result(name, args, operation, current):
            evidence = reconcile(name, args, operation, current)
            self.store.revoke("owner", "google")
            return evidence

        self.pilot.connector = lambda _: SimpleNamespace(reconcile=revoke_before_result)
        task = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": arguments},
            "reconcile-2",
            state="uncertain",
        )
        self.cli("reconcile", "owner", task, expected=2)
        self.assertEqual(self.store.task(task)["state"], "uncertain")
        self.assertEqual(self.calls, [])

    def test_optional_voice_routes_coexist_with_sms_and_health(self):
        visits = []

        def voice_application(environ, start_response):
            visits.append(environ["PATH_INFO"])
            start_response("403 Forbidden", [("Content-Length", "0")])
            return []

        application = Application(self.pilot, voice=SimpleNamespace(application=voice_application))
        statuses = []
        list(
            application(
                {"PATH_INFO": "/voice/inbound", "REQUEST_METHOD": "POST"},
                lambda code, _: statuses.append(code),
            )
        )
        self.assertEqual(statuses, ["403 Forbidden"])
        body = b"".join(application({"PATH_INFO": "/health", "REQUEST_METHOD": "GET"}, lambda *_: None))
        self.assertEqual(json.loads(body)["webhook"], "ready")
        self.assertEqual(visits, ["/voice/inbound"])
        list(
            application(
                {"PATH_INFO": "/voice-pin", "REQUEST_METHOD": "POST"}, lambda code, _: statuses.append(code)
            )
        )
        self.assertEqual(statuses[-1], "404 Not Found")


if __name__ == "__main__":
    unittest.main()
