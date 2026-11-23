"""Context transitions fence conversational output without cancelling business effects."""

from copy import deepcopy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from imperium.pilot import presence, revisions, work_status
from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.reasoning import ChatReasoner
from imperium.pilot.store import Store, encode, identity, utc
from test_pilot_reasoning import Response


PAYLOAD = {"to": "work@example.test", "subject": "Private plan", "body": "Draft seven."}


class Model:
    def __init__(self):
        self.calls = []
        self.plan = {"action": None, "reply": "Private code: HAB-ORBIT-9. This tail was not heard."}

    def respond(self, **context):
        self.calls.append(context)
        return deepcopy(self.plan), {}


class ContextHandoffTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.now = datetime(2026, 11, 17, 18, 7, tzinfo=timezone.utc).timestamp()
        self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        for account, tail in (("owner", "01"), ("other", "03")):
            self.store.register(
                account, "+131255501" + tail, "+131255502" + tail, "AC" + "1" * 32, "America/Chicago"
            )
            self.store.set_provisioned(account, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        self.model = Model()
        self.pilot = Pilot(
            self.store, reasoner=self.model, sms_adapter=None, capabilities=CAPABILITIES, daily_model_calls=50
        )
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)
        self.sequence = 0

    def voice(self, text):
        return self.session.generate(text, *self.session.begin(text))

    def receive(self, text, *, account="owner"):
        self.sequence += 1
        event_id = "handoff-" + str(self.sequence)
        self.assertEqual(self.store.receive(account, event_id, text), "accepted")
        return event_id

    def running(self, text):
        event_id = self.receive(text)
        task_id = identity("owner", "conversation", event_id)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='fixture',lease_until=? WHERE id=?",
                (self.now + 120, task_id),
            )
        return self.store.task(task_id)

    def saved_receipt(self):
        self.model.plan = {"reply": "Proposed.", "action": {"name": "gmail.send", "arguments": PAYLOAD}}
        action_id = self.voice("Draft this exact email for review.")["action_id"]
        # A synthetic persisted receipt; this helper performs no provider write.
        receipt = {
            "provider": "google",
            "operation": "gmail.send",
            "external_id": "fixture-mail",
            "retrieved_at": utc(self.now),
            "verified": True,
            "data": {
                "status": "verified-in-sent-mailbox",
                "to": PAYLOAD["to"],
                "subject": PAYLOAD["subject"],
                "message_id": "<fixture@example.test>",
                "thread_id": "fixture-thread",
                "recipient_delivery": "unknown",
            },
        }
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='verified',stage='issuing',result=? WHERE id=?",
                (encode(receipt), action_id),
            )
        return action_id

    def test_generated_first_voice_greeting_flows_into_substantive_text(self):
        reasoner = ChatReasoner("http://127.0.0.1:8080/v1/chat/completions", "local-model")
        self.pilot.reasoner = reasoner
        self.addCleanup(reasoner.close)
        opening = "Good to hear from you."
        answer = "A hexagon has six sides."
        replies = [Response({"action": None, "reply": reply}) for reply in (opening, answer)]
        with patch("imperium.pilot.reasoning._stream_local", side_effect=replies) as stream:
            spoken = self.voice("Hello, Vance.")
            self.assertEqual(spoken["text"], opening)
            self.assertTrue(self.session.acknowledge(spoken["generation"], len(opening), complete=True))
            task = self.running("How many sides does a hexagon have?")
            self.pilot._conversation(task)
        self.assertEqual(stream.call_count, 2)
        first, second = [call.args[1] for call in stream.call_args_list]
        self.assertIn("Vance greeting v1", first["messages"][-2]["content"])
        self.assertEqual(first["messages"][0], second["messages"][0])
        self.assertEqual(
            first["response_format"]["json_schema"]["schema"]["properties"]["action"],
            {"anyOf": [{"type": "null"}]},
        )
        self.assertIn("gmail.send", second["messages"][0]["content"])
        self.assertIn({"role": "assistant", "content": opening}, second["messages"])
        self.assertEqual(self.store.task(task["id"])["result"]["reply"], answer)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_normal_status_cannot_return_after_company_starts_on_sms(self):
        action_id = self.saved_receipt()
        render = work_status._render

        def switched(*args):
            self.receive("Company on private-crew")
            return render(*args)

        with patch.object(work_status, "_render", side_effect=switched), self.assertRaises(ProviderError):
            self.voice("status " + action_id)

    def test_normal_sms_status_cannot_commit_after_company_starts(self):
        action_id = self.saved_receipt()
        task = self.running("status " + action_id)
        render = work_status._render

        def switched(*args):
            self.receive("Company on private-crew")
            return render(*args)

        with patch.object(work_status, "_render", side_effect=switched):
            self.pilot._conversation(task)
        result = self.store.task(task["id"])
        self.assertEqual(result["state"], "cancelled")
        self.assertIsNone(result["result"])
        with self.store.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM tasks WHERE parent=? AND kind='sms'", (task["id"],)
                ).fetchone()[0],
                0,
            )

    def test_late_ack_does_not_restore_unheard_normal_tail_after_round_trip(self):
        reply = self.voice("Tell me about our project.")
        prefix = "Private code:"
        self.assertTrue(self.session.acknowledge(reply["generation"], len(prefix)))
        self.receive("Company on private-crew")
        self.receive("Company off")
        self.assertFalse(self.session.acknowledge(reply["generation"], len(reply["text"]), complete=True))
        with self.store.db() as db:
            heard = [row[0] for row in db.execute("SELECT content FROM messages WHERE role='assistant'")]
        self.assertEqual(heard, [prefix])

    def test_old_normal_intake_does_not_rebind_into_new_company_context(self):
        text = "Tell me about our project."
        event_id = self.receive(text)
        self.receive("Company on private-crew")
        with self.store.db() as db:
            revisions.prepare(self.store, db, "owner", event_id, text)
        self.assertIsNone(presence.turn(self.store, "owner", event_id))
        self.assertFalse(presence.current(self.store, "owner", event_id))

    def test_another_account_switch_does_not_interrupt_this_owner(self):
        reply = self.voice("Tell me about our project.")
        self.receive("Company on other-crew", account="other")
        self.assertTrue(self.session.acknowledge(reply["generation"], len(reply["text"]), complete=True))

    def test_sms_proposal_cannot_commit_after_context_switch_at_final_boundary(self):
        task = self.running("Draft this exact email for review.")
        self.model.plan = {"reply": "Proposed.", "action": {"name": "gmail.send", "arguments": PAYLOAD}}
        propose = self.store.propose

        def switched(*args, **kwargs):
            self.receive("Company on private-crew")
            return propose(*args, **kwargs)

        with patch.object(self.store, "propose", side_effect=switched):
            self.pilot._conversation(task)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        self.assertEqual(self.store.task(task["id"])["state"], "cancelled")

    def test_queued_normal_reply_is_fenced_but_action_notification_remains_separate(self):
        task = self.running("Tell me about our project.")
        self.pilot._conversation(task)
        with self.store.db() as db:
            reply_id = db.execute(
                "SELECT id FROM tasks WHERE parent=? AND kind='sms'", (task["id"],)
            ).fetchone()[0]
        self.receive("Company on private-crew")
        self.assertFalse(presence.current(self.store, "owner", reply_id))
        action = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": PAYLOAD}, "existing-approved-work"
        )
        notice = self.store.enqueue(
            "owner",
            "sms",
            {"body": "Independently verified work notification."},
            "effect-notice",
            parent=action,
        )
        self.assertTrue(presence.current(self.store, "owner", notice))

    def test_legacy_unbound_conversation_cannot_replay_after_transition(self):
        task = self.running("Tell me about our project.")
        with self.store.db() as db:
            db.execute("DELETE FROM normal_turns WHERE account_id='owner'")
        self.assertTrue(self.store.current(task))  # No recorded transition yet.
        self.receive("Company on private-crew")
        self.receive("Company off")
        self.assertFalse(self.store.current(task))

    def test_actual_loopback_handoff_rejects_late_ack_and_continues_company(self):
        try:
            from websockets.sync.client import connect
            from websockets.sync.server import serve
        except ImportError:
            self.skipTest("optional local voice dependency not installed")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        lab = BrowserVoiceLab(self.pilot, "owner", port=port, lifetime=30)
        with serve(lab.handle, "127.0.0.1", port, process_request=lab.request, close_timeout=0.2) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as ws:
                    ws.send(json.dumps({"token": lab.token}))
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "ready")
                    ws.send(json.dumps({"type": "text", "text": "Tell me about our project."}))
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "turn")
                    reply = json.loads(ws.recv(timeout=2))
                    self.assertEqual(reply["type"], "reply")
                    ws.send(
                        json.dumps(
                            {
                                "type": "played",
                                "generation": reply["generation"],
                                "heard": 3,
                                "complete": False,
                            }
                        )
                    )
                    ws.send(json.dumps({"type": "voice-select", "voice_id": "fixture", "language": "en-US"}))
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "voice-selected")
                    self.receive("Company on private-crew")
                    self.assertEqual(json.loads(ws.recv(timeout=3))["type"], "context-changed")
                    self.assertIsNone(lab.session.reply)
                    ws.send(
                        json.dumps(
                            {
                                "type": "played",
                                "generation": reply["generation"],
                                "heard": len(reply["text"]),
                                "complete": True,
                            }
                        )
                    )
                    ws.send(json.dumps({"type": "text", "text": "Short game"}))
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "turn")
                    self.assertIn("word chain", json.loads(ws.recv(timeout=2))["text"])
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))
        with self.store.db() as db:
            heard = [row[0] for row in db.execute("SELECT content FROM messages WHERE role='assistant'")]
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        self.assertEqual(heard, [reply["text"][:3]])

    def test_actual_process_crash_recovery_uses_existing_read_only_workflow(self):
        path = Path(__file__).resolve().parents[2] / "ops/probe_recovery_handoff.py"
        spec = importlib.util.spec_from_file_location("handoff_recovery_probe", path)
        probe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(probe)
        report = probe.run_matrix(runs=1, profiles=("friend",))
        self.assertEqual((report["passed"], report["total"]), (1, 1))
        record = report["records"][0]
        self.assertEqual(record["mailbox"]["to"], PAYLOAD["to"])
        self.assertEqual(record["mailbox"]["body"].strip(), PAYLOAD["body"])
        self.assertEqual(record["mailbox"]["send_count"], 1)
        self.assertTrue(all(row["method"] == "GET" for row in record["recovery_requests"]))
        self.assertEqual(record["callbacks"], ["reconciled", "duplicate", "refused", "refused"])
