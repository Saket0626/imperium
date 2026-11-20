"""Exercise the local management surface and the shared action dispatch fences.

Every phone number, credential and connector result in this file is synthetic.
"""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.pilot.cli import main
from imperium.pilot.contracts import Evidence
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.service import Application
from imperium.pilot.store import Store, utc
from imperium.text_channel import TwilioTextAdapter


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

    def propose(self, lead):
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
