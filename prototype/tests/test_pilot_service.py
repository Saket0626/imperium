"""Portable end-to-end service checks. Provider/model fakes are explicitly synthetic."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from urllib.parse import urlencode

from twilio.request_validator import RequestValidator

from imperium.text_channel import TwilioTextAdapter
from imperium.pilot.contracts import Evidence, ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.service import Application
from imperium.pilot.store import Store, encode, identity, utc


SID = "AC" + "a" * 32
OWNER, NUMBER = "+13125550101", "+13125550102"
BASE = "https://test.invalid"
CAPABILITIES = {
    "calendar.create": {
        "mutation": True,
        "parameters": {"properties": {"summary": {"type": "string"}}, "required": ["summary"]},
    },
    "gmail.send": {
        "mutation": True,
        "parameters": {
            "properties": {"to": {"type": "string"}, "body": {"type": "string"}},
            "required": ["to", "body"],
        },
    },
}


class Model:
    def __init__(self):
        self.contexts = []
        self.plan = {"reply": "I'm Vance. How can I help?", "action": None}
        self.errors = 0

    def respond(self, **kwargs):
        self.contexts.append(kwargs)
        if self.errors:
            self.errors -= 1
            raise ProviderError("temporary-model-failure", retryable=True)
        return self.plan, {"total_tokens": 10}


class Connector:
    def __init__(self, clock):
        self.calls, self.clock, self.error = [], clock, None

    def execute(self, name, args, operation_id, authorized):
        if not authorized():
            raise ProviderError("revoked")
        self.calls.append((name, args, operation_id))
        if self.error:
            raise self.error
        return Evidence(
            "synthetic-google", name, "external-test-id", utc(self.clock()), {"summary": "test meeting"}
        )


class PilotServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = 1794844800.0
        self.clock = lambda: self.now
        self.path = Path(self.temp.name) / "pilot.sqlite3"
        self.store = Store(self.path, clock=self.clock)
        self.store.register("owner", OWNER, NUMBER, SID, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        self.validator = RequestValidator("synthetic-secret")
        self.sends = []

        def create(**kwargs):
            self.sends.append(kwargs)
            return SimpleNamespace(
                sid="SM" + f"{len(self.sends):032x}",
                account_sid=SID,
                from_=NUMBER,
                to=OWNER,
                direction="outbound-api",
            )

        self.adapter = TwilioTextAdapter(
            account=SID,
            user_number=OWNER,
            service_number=NUMBER,
            inbound_url=BASE + "/sms/owner/inbound",
            delivery_url=BASE + "/sms/owner/delivery",
            validate=self.validator.validate,
            create=create,
            fetch=lambda _: None,
        )
        self.model, self.connector = Model(), Connector(self.clock)
        self.pilot = self.make_pilot(self.store)
        self.app = Application(self.pilot)
        code = self.store.begin_link("owner")
        self.assertEqual(self.post(code, 1), "200 OK")
        self.drain()
        self.sends.clear()

    def test_queued_notice_uses_the_current_grant_on_the_conversation_route(self):
        for receipt, grant_live in ((80, True), (81, False)):
            with self.subTest(grant_live=grant_live):
                self.store.grant("owner", "gmail.search", {"query": ["fixture"]}, self.now + 20)
                self.assertEqual(self.post("Search my inbox", receipt), "200 OK")
                turn = self.store.claim()
                self.assertTrue(self.store.propose(turn, "gmail.search", {"query": "fixture"}, True))
                notice = identity("owner", "sms", turn["id"] + ":reply")
                self.assertEqual(self.store.task(notice)["parent"], turn["id"])
                if not grant_live:
                    self.now += 21
                self.sends.clear()
                self.assertTrue(self.pilot.run_once())
                self.assertEqual(len(self.sends), int(grant_live))
                self.assertEqual(self.store.task(notice)["state"], "submitted" if grant_live else "failed")
                self.assertEqual(
                    self.store.task(notice)["error"], None if grant_live else "work-notice-stale"
                )
                action = self.store.task(turn["id"])["result"]["action"]
                self.assertTrue(self.store.cancel("owner", action))

    def test_status_refreshes_if_work_is_cancelled_during_adapter_setup(self):
        action_id = self.store.enqueue(
            "owner", "action", {"name": "gmail.search", "arguments": {"query": "fixture"}}, "status-setup"
        )
        action = self.store.claim()
        self.assertEqual(action["id"], action_id)
        self.assertEqual(self.post("STATUS " + action_id, 2), "200 OK")
        self.pilot._run_task(self.store.claim_status_for(action), status_only=True)
        stale = self.store.claim_status_for(action)
        self.assertIn("No provider dispatch is recorded yet.", stale["args"]["body"])

        def setup(_):
            self.assertEqual(self.store.task(stale["id"])["stage"], "issuing")
            self.assertTrue(self.store.cancel("owner", action_id))
            return self.adapter

        self.pilot.sms_adapter = setup
        self.pilot._run_task(stale, status_only=True)
        self.assertEqual(self.sends, [])
        self.assertEqual(self.store.task(stale["id"])["error"], "status-replaced")
        self.pilot.sms_adapter = lambda _: self.adapter
        self.drain()
        [message] = self.sends
        self.assertIn("cancelled", message["body"].lower())
        self.assertEqual(self.connector.calls, [])

    def test_correction_status_replaces_stale_approval_prompt_at_sms_submission(self):
        targets = []
        for number, name in ((95, "Practice"), (96, "Planning")):
            self.assertEqual(self.post(f"Prepare {name} for review", number), "200 OK")
            turn = self.store.claim()
            self.assertTrue(self.store.propose(turn, "calendar.create", {"summary": name}, False))
            targets.append(self.store.task(turn["id"])["result"]["action"])
            self.drain()
        self.sends.clear()
        target = targets[0]
        self.assertEqual(self.post("STATUS " + target, 97), "200 OK")
        self.assertTrue(self.pilot.run_once())

        def capture_correction(_):
            self.pilot.sms_adapter = lambda _: self.adapter
            self.assertEqual(self.post("Actually, Friday", 98), "200 OK")
            return self.adapter

        self.pilot.sms_adapter = capture_correction
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.sends, [])
        self.drain()
        bodies = [item["body"] for item in self.sends]
        self.assertTrue(any("while the correction is unresolved" in body for body in bodies), bodies)
        self.assertFalse(any("waiting for exact approval" in body for body in bodies))
        self.assertEqual(self.post("STATUS", 99), "200 OK")
        self.drain()
        overview = self.sends[-1]["body"]
        for sequence, action_id in enumerate(targets, start=100):
            self.assertIn(action_id + " is on hold for a correction.", overview)
            self.assertEqual(self.post("APPROVE " + action_id, sequence), "200 OK")
            self.drain()
            self.assertEqual(self.store.task(action_id)["state"], "proposed")
            self.assertIsNone(self.store.task(action_id)["approved_until"])
        self.assertEqual(self.connector.calls, [])
        self.assertEqual(self.model.contexts, [])

    def test_status_lineage_targetless_reply_reaches_signed_sms_without_selecting_new_task(self):
        from imperium.pilot.google import CAPABILITIES as GOOGLE_CAPABILITIES
        from imperium.pilot.local_voice import LocalVoiceSession

        self.pilot.capabilities["gmail.send"] = GOOGLE_CAPABILITIES["gmail.send"]
        self.assertEqual(self.post("Draft an email to sam@example.test", 106), "200 OK")
        draft = self.store.claim()
        args = {"to": "sam@example.test", "subject": "Before correction", "body": "Meet Thursday?"}
        self.assertTrue(self.store.propose(draft, "gmail.send", args, False))
        original = self.store.task(draft["id"])["result"]["action"]
        self.drain()
        self.sends.clear()

        self.assertEqual(self.post("Where are we with that draft?", 107), "200 OK")
        question = identity("owner", "conversation", "SM" + f"{107:032x}")
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        correction = f'REVISE {original}: subject exactly: "Changed subject"'
        self.model.plan = {
            "action": {"name": "gmail.send", "arguments": args | {"subject": "Changed subject"}},
            "reply": "Draft.",
        }
        replacement = session.generate(correction, *session.begin(correction))["action_id"]
        self.assertIsNotNone(replacement)
        self.model.plan = {
            "action": {"name": "task.status", "arguments": {"task_id": replacement}},
            "reply": "",
        }
        self.drain()
        # The correction produces its own review. Check the older question's reply.
        with self.store.read_db() as db:
            [(old_outbox,)] = db.execute("SELECT id FROM tasks WHERE kind='sms' AND parent=?", (question,))
        [reply] = [message for message in self.sends if message["status_callback"].endswith(old_outbox)]
        self.assertEqual(reply["body"], "That request changed. Ask me again for its current status.")
        self.assertIsNone(self.store.task(replacement)["approved_until"])
        self.assertEqual(self.connector.calls, [])

    def test_proposal_review_expires_at_the_proposal_deadline(self):
        self.store.set_preferences("owner", {"quiet_start": "00:00", "quiet_end": "00:00"})
        self.assertEqual(self.post("Draft the message for review", 90), "200 OK")
        turn = self.store.claim()
        self.assertTrue(
            self.store.propose(turn, "gmail.send", {"to": "exact@example.test", "body": "Fixture"}, False)
        )
        action = self.store.task(self.store.task(turn["id"])["result"]["action"])
        review_id = identity("owner", "sms", turn["id"] + ":reply")
        review = self.store.task(review_id)
        self.assertEqual(review["sms_review_action"], action["id"])
        self.assertEqual(review["expires"], action["expires"])
        self.assertIn("APPROVE " + action["id"], review["args"]["body"])
        self.store.set_preferences("owner", {"quiet_start": None, "quiet_end": None})
        self.now = action["expires"]
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.app = Application(self.pilot)
        self.drain()
        self.assertEqual(self.store.task(review_id)["error"], "expired")
        self.assertEqual(self.store.task(review_id)["attempts"], 0)
        self.assertEqual(self.store.task(action["id"])["error"], "expired")
        self.assertFalse(self.store.approve("owner", action["id"]))
        self.assertEqual(self.sends, [])
        self.assertEqual(self.connector.calls, [])

    def test_legacy_proposal_review_rechecks_deadline_during_adapter_setup(self):
        self.assertEqual(self.post("Draft the message for review", 91), "200 OK")
        turn = self.store.claim()
        self.assertTrue(
            self.store.propose(turn, "gmail.send", {"to": "exact@example.test", "body": "Fixture"}, False)
        )
        action_id = self.store.task(turn["id"])["result"]["action"]
        review_id = identity("owner", "sms", turn["id"] + ":reply")
        cutoff = self.now + 10
        with self.store.db() as db:
            db.execute("UPDATE tasks SET expires=? WHERE id=?", (cutoff, action_id))
            db.execute(
                "UPDATE tasks SET sms_review_action=NULL,expires=? WHERE id=?",
                (self.now + 86400, review_id),
            )
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.app = Application(self.pilot)

        def setup(_):
            self.assertEqual(self.store.task(review_id)["stage"], "issuing")
            self.now = cutoff
            return self.adapter

        self.pilot.sms_adapter = setup
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(review_id)["error"], "work-notice-stale")
        self.assertEqual(self.store.task(review_id)["state"], "failed")
        self.assertFalse(self.store.approve("owner", action_id))
        self.drain()
        self.assertEqual(self.sends, [])
        self.assertEqual(self.connector.calls, [])

    def make_pilot(self, store):
        return Pilot(
            store,
            reasoner=self.model,
            sms_adapter=lambda _: self.adapter,
            connector=lambda _: self.connector,
            capabilities=CAPABILITIES,
            daily_model_calls=50,
        )

    def post(self, text, event, *, sender=OWNER, signature=True, path="/sms/owner/inbound", extra=None):
        fields = {
            "AccountSid": SID,
            "From": sender,
            "To": NUMBER,
            "MessageSid": "SM" + f"{event:032x}",
            "Body": text,
            "NumMedia": "0",
        } | (extra or {})
        raw = urlencode(fields).encode()
        url = BASE + path
        split = path.split("?", 1)
        environ = {
            "PATH_INFO": split[0],
            "QUERY_STRING": split[1] if len(split) == 2 else "",
            "REQUEST_METHOD": "POST",
            "CONTENT_TYPE": "application/x-www-form-urlencoded",
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": BytesIO(raw),
            "HTTP_X_TWILIO_SIGNATURE": self.validator.compute_signature(url, fields) if signature else "bad",
        }
        status = []
        list(self.app(environ, lambda code, headers: status.append(code)))
        return status[0]

    def drain(self, maximum=20):
        for _ in range(maximum):
            if not self.pilot.run_once():
                return
        self.fail("worker failed to quiesce")

    def action(self):
        return next(t for t in self.store.status("owner")["tasks"] if t["kind"] == "action")

    def test_phone_number_is_unique_and_link_is_required(self):
        with self.assertRaises(Exception):
            self.store.register("other", "+13125550103", NUMBER, SID, "America/Chicago")
        self.store.register("other", "+13125550103", "+13125550104", SID, "America/Chicago")
        self.assertEqual(self.store.receive("other", "test", "hello"), "disabled")

    def test_delayed_signed_sms_status_reads_verified_receipt_after_reopen(self):
        args = {"to": "recipient@example.test", "subject": "Fixture check", "body": "Exact approved note"}
        target = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": args}, "delayed-status", state="proposed"
        )
        self.store.set_preferences("owner", {"quiet_start": "00:00", "quiet_end": "00:00"})
        text = "STATUS " + target
        self.assertEqual(self.post(text, 2), "200 OK")
        self.assertTrue(self.pilot.run_once())
        event = "SM" + f"{2:032x}"
        conversation = identity("owner", "conversation", event)
        old = self.store.task(identity("owner", "sms", conversation + ":reply:0"))
        self.assertIn("waiting for exact approval", old["args"]["body"])
        self.assertGreater(old["due"], self.now)
        record = {
            "provider": "google",
            "operation": "gmail.send",
            "external_id": "fixture-sent",
            "verified": True,
            "retrieved_at": utc(self.now),
            "data": {
                "status": "verified-in-sent-mailbox",
                "to": args["to"],
                "subject": args["subject"],
                "message_id": "<fixture-sent@example.test>",
                "thread_id": "fixture-thread",
                "recipient_delivery": "unknown",
            },
        }
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(record), target))
            db.execute(
                "UPDATE tasks SET args=json_remove(args,'$.status_reply_digest') WHERE id=?", (old["id"],)
            )  # Exercise an existing queued reply that predates the digest field.
        self.store.set_preferences("owner", {"quiet_start": None, "quiet_end": None})
        self.now = old["due"]
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.app = Application(self.pilot)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.sends, [])
        self.assertEqual(self.store.task(old["id"])["error"], "status-replaced")
        self.drain()
        (send,) = self.sends
        self.assertIn("recipient@example.test", send["body"])
        self.assertIn("Confirmed in Gmail's Sent folder", send["body"])
        self.assertNotIn("waiting for exact approval", send["body"])
        path = send["status_callback"].removeprefix(BASE)
        status_args = {"sender": NUMBER, "extra": {"To": OWNER, "MessageStatus": "delivered"}}
        self.assertEqual(
            self.post("", 1, path="/sms/owner/delivery?operation=" + old["id"], **status_args),
            "403 Forbidden",
        )
        self.assertEqual(self.post("", 1, path=path, **status_args), "204 No Content")
        operation = path.rsplit("=", 1)[1]
        saved = self.store.task(operation)
        self.assertEqual((saved["state"], saved["expires"]), ("delivered", old["expires"]))
        self.assertEqual(self.post(text, 2), "200 OK")
        self.drain()
        self.assertEqual(len(self.sends), 1)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.connector.calls, [])

    def test_status_keeps_expired_before_dispatch_distinct_from_uncertain_issuing(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        saved_args = {"name": "gmail.send", "arguments": {"to": "recipient@example.test", "body": "Draft"}}
        expires = self.now + 20
        proposed = self.store.enqueue(
            "owner", "action", saved_args, "expires-proposal", state="proposed", expires=expires
        )
        waiting = self.store.enqueue(
            "owner", "action", saved_args, "expires-queued", due=expires, expires=expires
        )
        issued = self.store.enqueue("owner", "action", saved_args, "expires-issuing", expires=expires)
        lease = self.store.claim(lease_seconds=5)
        self.assertEqual(lease["id"], issued)
        self.assertTrue(self.store.mark_issuing(lease))
        self.now = expires
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)

        def speak(task_id):
            text = "STATUS " + task_id
            return voice.generate(text, *voice.begin(text))

        for task_id in (proposed, waiting):
            result = speak(task_id)
            self.assertIn("expired before it was dispatched", result["text"])
            self.assertEqual(result["timing"]["work_status"]["resolution"], "expired-before-dispatch")
        self.assertEqual(self.store.task(proposed)["state"], "proposed")
        self.assertEqual(self.store.task(waiting)["state"], "waiting")
        self.assertIn("may have reached the provider", speak(issued)["text"])
        for seq, task_id in enumerate((proposed, waiting, issued), 10):
            self.assertEqual(self.post("STATUS " + task_id, seq), "200 OK")
            self.drain()
        self.assertIn("expired before it was dispatched", self.sends[0]["body"])
        self.assertIn("expired before it was dispatched", self.sends[1]["body"])
        self.assertIn("may have reached the provider", self.sends[2]["body"])
        self.assertEqual(self.store.task(proposed)["error"], "expired")
        self.assertEqual(self.store.task(waiting)["error"], "expired")
        self.assertEqual(self.store.task(issued)["state"], "uncertain")
        self.assertEqual(self.connector.calls, [])
        self.assertEqual(self.model.contexts, [])

    def test_signed_sms_replay_and_followup_context_survive_restart(self):
        self.assertEqual(self.post("Hello", 2), "200 OK")
        self.drain()
        self.assertEqual(len(self.sends), 1)
        self.assertEqual(self.post("Hello", 2), "200 OK")
        self.drain()
        self.assertEqual(len(self.sends), 1)
        self.assertEqual(len(self.model.contexts), 1)
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.app = Application(self.pilot)
        self.post("What did I just ask?", 3)
        self.drain()
        history = self.model.contexts[-1]["history"]
        self.assertIn("Hello", [r["content"] for r in history])
        self.assertIn("I'm Vance. How can I help?", [r["content"] for r in history])
        self.assertEqual(len(self.model.contexts), 2)

    def test_invalid_signature_sender_and_changed_replay_are_refused(self):
        self.assertEqual(self.post("secret", 2, signature=False), "403 Forbidden")
        self.assertEqual(self.post("secret", 2, sender="+13125550999"), "403 Forbidden")
        self.assertEqual(self.post("valid", 2), "200 OK")
        self.assertEqual(self.post("changed", 2), "403 Forbidden")
        self.drain()
        self.assertEqual(len(self.model.contexts), 1)

    def test_exact_sms_approval_then_provider_evidence(self):
        self.model.plan = {
            "reply": "Arrange a test",
            "action": {"name": "calendar.create", "arguments": {"summary": "test"}},
        }
        self.post("Schedule a test meeting", 2)
        self.drain()
        action = self.action()
        self.assertEqual(action["state"], "proposed")
        self.assertFalse(self.connector.calls)
        self.post("APPROVE " + action["id"], 3)
        self.drain()
        self.assertEqual(len(self.connector.calls), 1)
        self.assertEqual(self.store.task(action["id"])["state"], "verified")
        # This deliberately minimal synthetic receipt has no Google event readback.
        # Its presentation must disclose that limitation, not invent a calendar success.
        self.assertTrue(any("couldn't verify" in m["body"] for m in self.sends))
        self.assertFalse(any("Verified calendar.create" in m["body"] for m in self.sends))
        self.post("APPROVE " + action["id"], 4)
        self.drain()
        self.assertEqual(len(self.connector.calls), 1)

    def test_revocation_blocks_pending_standing_permission(self):
        self.store.grant("owner", "calendar.create", {"summary": "test"}, self.now + 3600)
        action = self.store.enqueue(
            "owner", "action", {"name": "calendar.create", "arguments": {"summary": "test"}}, "once"
        )
        self.store.revoke("owner", "calendar.create")
        self.drain()
        self.assertFalse(self.connector.calls)
        self.assertEqual(self.store.task(action)["state"], "failed")

    def test_restart_after_claim_recovers_read_but_not_issuing_write(self):
        job = self.store.enqueue("owner", "conversation", {"text": "hello", "event_id": "manual"}, "read")
        claimed = self.store.claim()
        self.assertEqual(job, claimed["id"])
        self.now += 121
        self.pilot = self.make_pilot(Store(self.path, clock=self.clock))
        self.drain()
        self.assertEqual(self.store.task(job)["state"], "verified")
        outbound = self.store.enqueue("owner", "sms", {"body": "uncertain test"}, "write")
        claimed = self.store.claim()
        self.store.mark_issuing(claimed)
        self.now += 121
        self.drain()
        self.assertEqual(self.store.task(outbound)["state"], "uncertain")
        self.assertFalse(any(m["body"] == "uncertain test" for m in self.sends))

    def test_uncertain_email_not_retried_and_no_success_reply(self):
        self.store.grant("owner", "gmail.send", {"to": "test@example.invalid"}, self.now + 3600)
        self.connector.error = ProviderError("transport-timeout", uncertain=True)
        job = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": {"to": "test@example.invalid", "body": "test"}},
            "write",
        )
        self.drain()
        self.now += 120
        self.drain()
        self.assertEqual(len(self.connector.calls), 1)
        self.assertEqual(self.store.task(job)["state"], "uncertain")
        self.assertFalse(any("Verified gmail.send" in m["body"] for m in self.sends))

    def test_transient_model_failure_retries_without_duplicate_send(self):
        self.model.errors = 1
        self.post("What is a coral reef?", 2)
        self.drain()
        self.assertFalse(self.sends)
        self.now += 3
        self.drain()
        self.assertEqual(len(self.sends), 1)
        self.assertEqual(len(self.model.contexts), 2)

    def deadline_then_reply(self):
        return Mock(
            side_effect=[
                ProviderError("reasoning-deadline-exceeded", retryable=True),
                ({"reply": "A reef provides habitat for marine life.", "action": None}, {}),
            ]
        )

    def test_model_deadline_queues_one_notice_and_waits_for_idle_without_extra_requests(self):
        self.model.respond = self.deadline_then_reply()
        self.assertEqual(self.post("Tell me about reefs", 2), "200 OK")
        task_id = identity("owner", "conversation", "SM" + f"{2:032x}")
        self.drain()
        self.assertEqual(self.store.task(task_id)["error"], "reasoning-deadline-exceeded")
        self.assertEqual(len(self.sends), 1)
        self.assertIn("queued another try", self.sends[0]["body"])
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.pilot.model_slot_idle = Mock(side_effect=[False, False, True])
        for delta in (3, 5):
            self.now += delta
            self.drain()
            self.assertEqual(self.store.task(task_id)["state"], "waiting")
            self.assertEqual(self.store.task(task_id)["attempts"], 1)
            self.assertEqual(self.model.respond.call_count, 1)
            self.assertEqual(len(self.sends), 1)
        self.now += 5
        self.drain()
        self.assertEqual(self.model.respond.call_count, 2)
        self.assertEqual(self.store.task(task_id)["state"], "verified")
        self.assertEqual(self.store.task(task_id)["attempts"], 2)
        self.assertEqual(self.sends[-1]["body"], "A reef provides habitat for marine life.")
        self.assertEqual(len(self.sends), 2)
        self.assertEqual(self.connector.calls, [])
        with self.store.db() as db:
            charged = db.execute("SELECT COUNT(*) FROM usage WHERE provider='reasoning'").fetchone()[0]
        self.assertEqual(charged, 2)

    def test_managed_model_deadline_expires_without_one_more_attempt(self):
        self.model.respond = self.deadline_then_reply()
        self.pilot.model_slot_idle = Mock(return_value=True)
        self.assertEqual(self.post("Tell me about reefs", 2), "200 OK")
        self.drain()
        self.now += 76
        self.drain()
        task_id = identity("owner", "conversation", "SM" + f"{2:032x}")
        self.assertEqual(self.store.task(task_id)["state"], "failed")
        self.pilot.model_slot_idle.assert_not_called()
        self.assertEqual(self.model.respond.call_count, 1)
        self.assertIn("ran out of time", self.sends[-1]["body"])
        self.assertEqual(self.connector.calls, [])

    def test_model_retry_notice_is_suppressed_if_the_reply_finishes_during_quiet_time(self):
        self.model.respond = self.deadline_then_reply()
        self.pilot.model_slot_idle = Mock(return_value=True)
        self.store.set_preferences(
            "owner",
            {"temporary_restriction": {"until": self.now + 20, "channels": ["sms"], "allow_urgent": False}},
        )
        self.assertEqual(self.post("Tell me about reefs", 2), "200 OK")
        self.drain()
        self.now += 3
        self.drain()
        self.assertEqual(self.model.respond.call_count, 2)
        self.assertEqual(self.sends, [])
        self.now += 20
        self.drain()
        self.assertEqual([item["body"] for item in self.sends], ["A reef provides habitat for marine life."])

    def test_dispatch_policy_suppresses_until_temporary_preference_expires(self):
        self.store.set_preferences(
            "owner",
            {
                "temporary_restriction": {
                    "until": self.now + 300,
                    "channels": ["sms", "voice"],
                    "allow_urgent": True,
                },
                "urgent_categories": ["important"],
            },
        )
        normal = self.store.enqueue("owner", "sms", {"body": "routine"}, "normal")
        self.store.enqueue(
            "owner", "sms", {"body": "urgent"}, "urgent", urgency="urgent", category="important"
        )
        self.drain()
        self.assertEqual([m["body"] for m in self.sends], ["urgent"])
        self.assertEqual(self.store.task(normal)["state"], "waiting")
        self.now += 301
        self.drain()
        self.assertEqual([m["body"] for m in self.sends], ["urgent", "routine"])

    def test_stop_cancels_work_and_old_approval_cannot_resume(self):
        self.post("hello", 2)
        self.post("STOP", 3)
        self.drain()
        self.assertFalse(self.sends)
        self.assertFalse(self.store.account("owner")["enabled"])
        self.assertEqual(self.post("APPROVE " + "a" * 32, 4), "200 OK")
        self.assertFalse(self.store.account("owner")["enabled"])

    def test_delivery_separate_from_submission(self):
        self.post("hello", 2)
        self.drain()
        out = next(t for t in self.store.status("owner")["tasks"] if t["kind"] == "sms")
        self.assertEqual(out["state"], "submitted")
        callback = self.sends[-1]["status_callback"].removeprefix(BASE)
        status = self.post(
            "", 1, path=callback, sender=NUMBER, extra={"To": OWNER, "MessageStatus": "delivered"}
        )
        self.assertEqual(status, "204 No Content")
        self.assertEqual(self.store.task(out["id"])["state"], "delivered")

    def test_voice_handoff_survives_restart_and_continues_in_signed_owner_thread(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        self.model.plan = {"reply": "I heard you. The rest of this reply was unplayed.", "action": None}
        original = "I'd like to talk about my workshop plans."
        heard = session.generate(original, *session.begin(original))
        self.assertTrue(session.acknowledge(heard["generation"], len("I heard you.")))
        pending = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": {"summary": "Plan"}},
            "separate-review",
            state="proposed",
        )
        command = "Actually, text me instead."
        turn = session.begin(command)
        self.assertIn("queued a text", session.generate(command, *turn)["text"])
        self.assertEqual(len(self.model.contexts), 1)
        self.assertEqual(self.sends, [])
        task = next(t for t in self.store.status("owner")["tasks"] if t["state"] == "waiting")
        self.assertEqual(
            self.pilot.queue_voice_handoff(
                self.store.account("owner"), turn[1], lambda: session.current(turn[0])
            ),
            "waiting",
        )
        session.interrupt()
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.app = Application(self.pilot)
        self.drain()
        self.assertEqual(len(self.sends), 1)
        send = self.sends[0]
        self.assertEqual(
            (send["to"], send["from_"], send["body"]), (OWNER, NUMBER, "We can pick up here by text.")
        )
        self.assertEqual(self.store.task(task["id"])["state"], "submitted")
        callback = send["status_callback"].removeprefix(BASE)
        args = {"path": callback, "sender": NUMBER, "extra": {"To": OWNER, "MessageStatus": "delivered"}}
        self.assertEqual(self.post("", 1, signature=False, **args), "403 Forbidden")
        self.assertEqual(self.store.task(task["id"])["state"], "submitted")
        self.assertEqual(self.post("", 1, **args), "204 No Content")
        self.assertEqual(self.post("", 1, **args), "204 No Content")
        self.assertEqual(self.store.task(task["id"])["state"], "delivered")
        self.assertEqual(self.post("Can we continue with that plan?", 2), "200 OK")
        self.drain()
        history = [item["content"] for item in self.model.contexts[-1]["history"]]
        self.assertIn(original, history)
        self.assertIn("I heard you.", history)
        self.assertFalse(any("unplayed" in item for item in history))
        self.assertEqual(len(self.sends), 2)
        self.assertEqual(self.store.task(pending)["state"], "proposed")

    def test_repeated_voice_handoff_uses_one_text_until_its_original_receipt_arrives(self):
        from imperium.pilot.local_voice import LocalVoiceSession
        from imperium.pilot.store import VOICE_HANDOFF_TTL

        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        command = "Text me instead."
        first = session.begin(command)
        self.assertIn("queued a text", session.generate(command, *first)["text"])
        second = session.begin(command)
        self.assertIn("queued a text", session.generate(command, *second)["text"])
        self.drain()
        self.assertEqual(len(self.sends), 1)
        for turn in (first, second):
            self.assertEqual(self.pilot.voice_handoff_state("owner", turn[1]), "submitted")

        self.now += VOICE_HANDOFF_TTL + 1
        third = session.begin(command)
        self.assertIn("couldn't confirm", session.generate(command, *third)["text"])
        self.drain()
        self.assertEqual(len(self.sends), 1)
        self.store = Store(self.path, clock=self.clock)
        self.pilot = self.make_pilot(self.store)
        self.app = Application(self.pilot)
        callback = self.sends[0]["status_callback"].removeprefix(BASE)
        args = {"path": callback, "sender": NUMBER, "extra": {"To": OWNER, "MessageStatus": "delivered"}}
        self.assertEqual(self.post("", 1, **args), "204 No Content")
        self.assertEqual(self.post("", 1, **args), "204 No Content")
        for turn in (first, second, third):
            self.assertEqual(self.pilot.voice_handoff_state("owner", turn[1]), "delivered")
        self.assertEqual(self.model.contexts, [])

        other = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(other.close)
        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        self.assertIn("queued a text", other.generate(command, *other.begin(command))["text"])
        self.drain()
        self.assertEqual(len(self.sends), 2)

    def test_voice_handoff_can_retry_after_a_definite_failure(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        command = "Text me instead."
        first = session.begin(command)
        self.assertIn("queued a text", session.generate(command, *first)["text"])
        submit = self.adapter.submit
        self.adapter.submit = Mock(side_effect=ProviderError("fixture-definite-rejection"))
        self.drain()
        self.assertEqual(self.pilot.voice_handoff_state("owner", first[1]), "failed")
        self.assertEqual(self.sends, [])

        self.adapter.submit = submit
        second = session.begin(command)
        self.assertIn("queued a text", session.generate(command, *second)["text"])
        self.drain()
        self.assertEqual(len(self.sends), 1)
        self.assertEqual(self.pilot.voice_handoff_state("owner", first[1]), "failed")
        self.assertEqual(self.pilot.voice_handoff_state("owner", second[1]), "submitted")

    def test_voice_handoff_applies_policy_and_does_not_send_after_expiry_or_scope_change(self):
        from imperium.pilot.local_voice import LocalVoiceSession
        from imperium.pilot.store import VOICE_HANDOFF_TTL

        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        command = "Text me instead."

        def handoff():
            return session.generate(command, *session.begin(command))["text"]

        def last_task():
            return next(t["id"] for t in self.store.status("owner")["tasks"] if t["state"] == "waiting")

        self.store.set_preferences("owner", {"preferred_channels": ["voice"]})
        self.assertIn("couldn't start", handoff())
        self.assertFalse(any(t["state"] == "waiting" for t in self.store.status("owner")["tasks"]))
        self.store.set_preferences("owner", {"preferred_channels": ["sms", "voice"]})
        self.assertIn("queued a text", handoff())
        lease = self.store.claim(lease_seconds=300)
        self.now += VOICE_HANDOFF_TTL
        self.assertFalse(self.store.prepare_sms(lease)["allowed"])
        self.store.finish(lease, "failed", error="fixture-expired")
        self.assertIn("queued a text", handoff())
        restricted = last_task()
        self.store.set_preferences("owner", {"quiet_start": "00:00", "quiet_end": "00:00"})
        self.drain()
        self.assertEqual(self.store.task(restricted)["state"], "failed")
        self.store.set_preferences("owner", {"quiet_start": None, "quiet_end": None})
        self.assertIn("queued a text", handoff())
        stale = last_task()
        self.assertEqual(self.post("Company on private-crew", 2), "200 OK")
        self.assertIn("private session stays here", handoff())
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(stale)["state"], "failed")
        self.assertEqual(self.sends, [])
        self.assertEqual(self.model.contexts, [])

    def test_schedule_runs_without_new_chat_and_deduplicates_occurrence(self):
        from imperium.pilot.store import encode

        with self.store.db() as db:
            db.execute(
                "INSERT INTO schedules(id,account_id,kind,args,next_at) VALUES(?,?,?,?,?)",
                ("schedule1", "owner", "reminder", encode({"text": "drink water"}), self.now + 30),
            )
        self.now += 31
        self.drain()
        self.drain()
        self.assertEqual([m["body"] for m in self.sends], ["Reminder: drink water"])

    def test_briefing_status_refreshes_if_the_schedule_is_cancelled_before_send(self):
        self.model.plan = {
            "reply": "",
            "action": {"name": "briefing.schedule", "arguments": {"local_time": "08:30"}},
        }
        self.assertEqual(self.post("Set a daily briefing for 8:30 AM.", 90), "200 OK")
        self.drain()
        action = self.action()["id"]
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(self.post("APPROVE " + action, 91), "200 OK")
        self.drain()
        schedule = self.store.task(action)
        self.assertEqual(schedule["state"], "verified")
        with self.subTest("confirmation uses owner time"):
            self.assertIn("8:30 AM CST", self.sends[-1]["body"])
        self.sends.clear()

        status_turn = identity("owner", "conversation", "SM" + f"{92:032x}")
        self.assertEqual(self.post("STATUS " + action, 92), "200 OK")
        self.assertTrue(self.pilot.run_once())
        with self.subTest("status reads the active schedule"):
            self.assertIn("8:30 AM CST", self.store.task(status_turn)["result"]["reply"])
        self.assertEqual(self.post("CANCEL " + action, 93), "200 OK")
        self.drain()
        self.assertIn("The daily briefing is off.", [item["body"] for item in self.sends])
        self.assertFalse(any("8:30 AM CST" in item["body"] for item in self.sends))
        self.now += 86400
        self.drain()
        self.assertEqual(self.connector.calls, [])
        self.assertEqual(len(self.model.contexts), 1)

    def saved_briefing(self, key, summary):
        from imperium.pilot.google import CAPABILITIES as GOOGLE_CAPABILITIES

        owner = self

        class Calendar:
            def execute(self, operation, args, operation_id, authorized):
                owner.assertTrue(authorized())
                owner.connector.calls.append(operation)
                return Evidence(
                    "google",
                    operation,
                    "primary",
                    utc(owner.now),
                    {
                        "events": [{"summary": summary, "start": {"dateTime": utc(owner.now + 3600)}}],
                        "complete": True,
                    },
                )

        self.pilot.connector = lambda _: Calendar()
        self.pilot.capabilities["calendar.list"] = GOOGLE_CAPABILITIES["calendar.list"]
        self.store.set_preferences("owner", {"briefing_categories": ["meetings"]})
        self.store.grant("owner", "calendar.list", {"calendar_id": "primary"}, self.now + 3600)
        briefing = self.store.enqueue("owner", "briefing", {}, key)
        self.assertTrue(self.pilot.run_once())
        self.drain()
        self.sends.clear()
        return briefing

    def test_latest_briefing_uses_authentication_and_saved_source_without_refetch(self):
        saved = self.saved_briefing("private-brief", "Private fixture meeting")
        self.assertEqual(self.post("LATEST BRIEFING", 76, signature=False), "403 Forbidden")
        self.assertEqual(self.post("LATEST BRIEFING", 77), "200 OK")
        self.drain()
        self.assertEqual(len(self.model.contexts), 0)
        self.assertEqual(len(self.sends), 1)
        self.assertIn("Private fixture meeting", self.sends[-1]["body"])
        self.model.plan = {
            "action": {"name": "briefing.latest", "arguments": {}},
            "reply": "unverified model text",
        }
        self.assertEqual(self.post("Can you pull up the morning rundown I missed?", 78), "200 OK")
        self.drain()
        event = identity("owner", "conversation", "SM" + f"{78:032x}")
        status = self.store.task(event)["result"]["presentation"]["work_status"]
        self.assertEqual((status["task_id"], status["resolution"]), (saved, "saved-briefing"))
        self.assertIn("Private fixture meeting", self.sends[-1]["body"])
        self.assertNotIn("unverified model text", self.sends[-1]["body"])
        self.assertEqual(len(self.model.contexts), 1)
        self.assertNotIn("Private fixture meeting", str(self.model.contexts[0]["history"]))
        self.assertEqual(self.connector.calls, ["calendar.list"])
        self.assertFalse(any(row["kind"] == "action" for row in self.store.status("owner")["tasks"]))

    def test_latest_briefing_rechecks_selected_snapshot_after_sms_reservation(self):
        self.saved_briefing("before-opt-out", "Withheld fixture topic")
        self.assertEqual(self.post("LATEST BRIEFING", 79), "200 OK")
        self.assertTrue(self.pilot.run_once())

        def disable_meetings(_):
            self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
            return self.adapter

        self.pilot.sms_adapter = disable_meetings
        self.drain()
        self.assertEqual(
            [item["body"] for item in self.sends], ["I couldn't verify a current saved briefing."]
        )
        self.assertEqual(self.connector.calls, ["calendar.list"])
        self.assertEqual(self.model.contexts, [])

    def test_latest_briefing_does_not_rebind_to_a_snapshot_generated_after_intake(self):
        saved = self.saved_briefing("first-snapshot", "Earlier fixture meeting")
        self.assertEqual(self.post("LATEST BRIEFING", 80), "200 OK")
        turn = self.store.claim()
        newer = self.store.enqueue("owner", "briefing", {}, "late-snapshot")
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='fixture-lease',lease_until=? WHERE id=?",
                (self.now + 60, newer),
            )
        self.assertTrue(
            self.store.finish(
                self.store.task(newer),
                "verified",
                result=self.store.task(saved)["result"],
                reply="Newer fixture meeting",
            )
        )
        self.pilot._run_task(turn)
        self.assertIn("Earlier fixture meeting", self.store.task(turn["id"])["result"]["reply"])
        self.assertEqual(
            self.store.task(turn["id"])["result"]["presentation"]["work_status"]["task_id"], saved
        )

    def test_latest_briefing_refuses_private_context_and_revoked_calendar_sources(self):
        from imperium.pilot.work_status import resolve_briefing

        saved = self.saved_briefing("scope-check", "Restricted fixture meeting")
        self.assertEqual(self.post("Company on habitat", 81), "200 OK")
        self.drain()
        self.assertEqual(self.post("LATEST BRIEFING", 82), "200 OK")
        event_id = "SM" + f"{82:032x}"
        with self.assertRaisesRegex(ProviderError, "work-status-context-changed"):
            resolve_briefing(self.store, self.store.account("owner"), {}, event_id)
        self.assertEqual(self.post("Company off", 83), "200 OK")
        self.drain()
        self.sends.clear()

        self.store.revoke("owner", "google")
        self.assertIsNone(self.store.task(saved)["result"])
        self.assertEqual(self.post("LATEST BRIEFING", 84), "200 OK")
        self.drain()
        self.assertEqual(
            [item["body"] for item in self.sends], ["I couldn't verify a current saved briefing."]
        )
        self.assertEqual(self.connector.calls, ["calendar.list"])

    def completed_fixture(self, name):
        action = self.store.enqueue("owner", "action", {"name": name, "arguments": {}}, name)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='verified' WHERE id=?", (action,))
            event = db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'verified','{}',?)",
                ("owner", action, self.now),
            ).lastrowid
        return action, event

    def test_completed_briefing_excludes_private_lineage_and_previous_epoch(self):
        self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
        _, visible = self.completed_fixture("calendar.list")
        older, _ = self.completed_fixture("gmail.search")
        company, _ = self.completed_fixture("gmail.send")
        replacement, _ = self.completed_fixture("gmail.reply")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET epoch=epoch-1 WHERE id=?", (older,))
            db.execute(
                "INSERT INTO company_turns(account_id,event_id,context,generation) VALUES(?,?,'habitat',1)",
                ("owner", "crew-fixture"),
            )
            db.execute("INSERT INTO owner_action_links VALUES(?,?,?)", ("owner", "crew-fixture", company))
            db.execute(
                "INSERT INTO action_revisions(id,account_id,event_id,fingerprint,epoch,target_id,state,"
                "created,replacement_id) SELECT 'crew-repair',account_id,'repair','fixture',epoch,?,"
                "'replaced',?,id FROM tasks WHERE id=?",
                (company, self.now, replacement),
            )
        briefing = self.store.enqueue("owner", "briefing", {}, "scoped-completed-briefing")
        self.drain()
        [message] = self.sends
        self.assertIn("calendar.list", message["body"])
        self.assertNotIn("gmail.", message["body"])
        self.assertEqual(self.store.task(briefing)["result"]["completed_event_ids"], [visible])
        self.assertEqual(self.post("LATEST BRIEFING", 85), "200 OK")
        self.drain()
        self.assertEqual(self.sends[-1]["body"], message["body"])

    def test_completed_briefing_keeps_its_records_but_rechecks_scope_before_send(self):
        self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
        original, visible = self.completed_fixture("calendar.create")
        briefing = self.store.enqueue("owner", "briefing", {}, "bound-completions")
        self.assertTrue(self.pilot.run_once())
        self.now += 1
        self.completed_fixture("calendar.update")
        self.drain()
        [message] = self.sends
        self.assertIn("calendar.create", message["body"])
        self.assertNotIn("calendar.update", message["body"])
        self.assertEqual(self.post("LATEST BRIEFING", 86), "200 OK")
        self.assertTrue(self.pilot.run_once())
        self.sends.clear()

        def erase_during_setup(_):
            with self.store.db() as db:
                db.execute("UPDATE tasks SET stage='erased' WHERE id=?", (original,))
            return self.adapter

        self.pilot.sms_adapter = erase_during_setup
        self.drain()
        self.assertEqual(
            [item["body"] for item in self.sends], ["I couldn't verify a current saved briefing."]
        )
        self.assertEqual(self.store.task(briefing)["result"]["completed_event_ids"], [visible])

    def test_completed_briefing_revalidates_preupgrade_receipts_without_event_ids(self):
        self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
        original, _ = self.completed_fixture("calendar.create")
        old = self.store.enqueue("owner", "briefing", {}, "legacy-completed-briefing")
        self.assertTrue(self.pilot.run_once())
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET result=json_remove(result,'$.completed_event_ids') WHERE id=?", (old,)
            )
        self.drain()
        self.assertIn("calendar.create", self.sends[-1]["body"])
        self.assertEqual(self.post("LATEST BRIEFING", 87), "200 OK")
        self.drain()
        self.assertIn("calendar.create", self.sends[-1]["body"])

        self.now += 1
        blocked = self.store.enqueue("owner", "briefing", {}, "legacy-removed-completion")
        self.assertTrue(self.pilot.run_once())
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET result=json_remove(result,'$.completed_event_ids') WHERE id=?", (blocked,)
            )
        self.sends.clear()

        def erase_during_setup(_):
            with self.store.db() as db:
                db.execute("UPDATE tasks SET stage='erased' WHERE id=?", (original,))
            return self.adapter

        self.pilot.sms_adapter = erase_during_setup
        self.drain()
        self.assertEqual(self.sends, [])
        self.assertEqual(self.post("LATEST BRIEFING", 88), "200 OK")
        self.drain()
        self.assertEqual(
            [item["body"] for item in self.sends], ["I couldn't verify a current saved briefing."]
        )

    def test_memory_corrected_and_deleted_with_account_isolation(self):
        self.post("Remember food: vegetarian", 2)
        self.drain()
        self.post("Remember food: vegan", 3)
        self.drain()
        self.assertEqual(self.store.memories("owner")[0]["content"], "vegan")
        self.assertEqual(self.store.memories("other"), [])
        self.post("Forget food", 4)
        self.drain()
        self.assertEqual(self.store.memories("owner"), [])


if __name__ == "__main__":
    unittest.main()
