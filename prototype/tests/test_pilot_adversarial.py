"""Recovery and authorization regressions through the actual portable worker.

All transport/reasoning operations here are deliberately synthetic. These tests
exercise the persistent journal and worker, not live provider acceptance.
"""

import copy
from datetime import datetime
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from imperium.pilot.contracts import Evidence, ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.policy import contact_decision
from imperium.pilot.store import Store, encode, utc


class Clock:
    def __init__(self):
        self.now = 1794772800.0

    def __call__(self):
        return self.now


class Reasoner:
    def __init__(self, plans=None):
        self.plans = list(plans or [])
        self.histories = []

    def respond(self, **kwargs):
        self.histories.append(copy.deepcopy(kwargs["history"]))
        if self.plans:
            return self.plans.pop(0), {}
        return {"reply": "Answer to " + kwargs["history"][-1]["content"], "action": None}, {}


class SMS:
    def __init__(self):
        self.sent = []
        self.failures = []

    def submit(self, **kwargs):
        if self.failures:
            raise self.failures.pop(0)
        self.sent.append(kwargs)
        return "SM" + f"{len(self.sent):032x}"


class WorkerAdversarialTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.clock = Clock()
        self.store = Store(Path(self.directory.name) / "pilot.sqlite3", clock=self.clock)
        self.store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "UTC")
        self.store.set_provisioned("owner", verified=True)
        link = self.store.begin_link("owner")
        self.assertEqual(self.store.receive("owner", "link-event", link), "link-proved")
        self.sms = SMS()
        self.reasoner = Reasoner()
        self.pilot = Pilot(
            self.store, reasoner=self.reasoner, sms_adapter=lambda _: self.sms, daily_model_calls=100
        )
        self.pilot.run_once()  # Synthetic welcome submission, leaving the account ready.
        self.sms.sent.clear()

    def test_each_queued_sms_sees_its_own_request_as_latest_turn(self):
        self.store.receive("owner", "first", "First request")
        self.store.receive("owner", "second", "Second request")
        self.pilot.run_once()
        self.pilot.run_once()
        first, second = self.reasoner.histories
        self.assertEqual(first[-1]["content"], "First request")
        self.assertFalse(any(row["content"] == "Second request" for row in first))
        self.assertEqual(second[-1]["role"], "user")
        self.assertEqual(second[-1]["content"], "Second request")
        self.assertTrue(any(row["content"] == "Answer to First request" for row in second))

    def test_crash_inside_proposal_rolls_back_action_and_exact_approval_together(self):
        original = {"name": "calendar.create", "arguments": {"summary": "Original exact meeting"}}
        replacement = {"name": "calendar.create", "arguments": {"summary": "Different later proposal"}}
        self.reasoner.plans = [
            {"reply": "Proposed meeting", "action": original},
            {"reply": "Changed meeting", "action": replacement},
        ]
        self.pilot.capabilities["calendar.create"] = {
            "mutation": True,
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
            },
        }
        self.store.receive("owner", "meeting-request", "Create the test meeting")
        enqueue = self.store._enqueue

        def interrupted_enqueue(db, account_id, kind, *args, **kwargs):
            result = enqueue(db, account_id, kind, *args, **kwargs)
            # Death after action/review/outbox insertion, before the transaction commits.
            if kind == "sms":
                raise SystemExit("synthetic worker death")
            return result

        with patch.object(self.store, "_enqueue", side_effect=interrupted_enqueue):
            with self.assertRaises(SystemExit):
                self.pilot.run_once()
        self.assertFalse(any(row["kind"] == "action" for row in self.store.status("owner")["tasks"]))
        self.clock.now += 121
        restarted = Pilot(
            Store(self.store.path, clock=self.clock),
            reasoner=self.reasoner,
            sms_adapter=lambda _: self.sms,
            capabilities=self.pilot.capabilities,
            daily_model_calls=100,
        )
        restarted.run_once()
        tasks = self.store.status("owner")["tasks"]
        action = self.store.task(next(row["id"] for row in tasks if row["kind"] == "action"))
        conversation = self.store.task(next(row["id"] for row in tasks if row["kind"] == "conversation"))
        stored_summary = action["args"]["arguments"]["summary"]
        self.assertIn(stored_summary, conversation["result"]["reply"])
        self.assertEqual(stored_summary, "Different later proposal")
        self.assertNotIn("Original exact meeting", conversation["result"]["reply"])

    def test_recovered_action_review_uses_persisted_arguments(self):
        self.pilot.capabilities["calendar.create"] = {
            "mutation": True,
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
            },
        }
        self.reasoner.plans = [
            {
                "reply": "Changed proposal",
                "action": {"name": "calendar.create", "arguments": {"summary": "Different later proposal"}},
            }
        ]
        self.store.receive("owner", "meeting-request", "Create the test meeting")
        conversation_id = next(
            row["id"] for row in self.store.status("owner")["tasks"] if row["kind"] == "conversation"
        )
        # A journal may contain an older, partially recorded action from a prior build.
        action_id = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": {"summary": "Original exact meeting"}},
            conversation_id,
            state="proposed",
            parent=conversation_id,
        )
        self.pilot.run_once()
        reply = self.store.task(conversation_id)["result"]["reply"]
        self.assertIn(action_id, reply)
        self.assertIn("Original exact meeting", reply)
        self.assertNotIn("Different later proposal", reply)

    def test_known_rate_limit_retries_but_unknown_transport_does_not(self):
        sms_task = self.store.enqueue("owner", "sms", {"body": "Test reply"}, "rate-limited")
        self.sms.failures = [ProviderError("sms-rate-limited", retryable=True)]
        self.pilot.run_once()
        failed_attempt = self.store.task(sms_task)
        self.assertEqual(failed_attempt["state"], "waiting")
        self.clock.now = failed_attempt["due"]
        self.pilot.run_once()
        self.assertEqual(self.store.task(sms_task)["state"], "submitted")
        self.assertEqual(len(self.sms.sent), 1)
        uncertain = self.store.enqueue("owner", "sms", {"body": "Uncertain reply"}, "unknown-outcome")
        self.sms.failures = [TimeoutError("synthetic transport timeout")]
        self.pilot.run_once()
        self.assertEqual(self.store.task(uncertain)["state"], "uncertain")
        self.clock.now += 300
        self.pilot.run_once()
        self.assertEqual(len(self.sms.sent), 1)

    def test_cancel_schedule_reports_success_and_cancels_waiting_occurrence(self):
        schedule = self.store.enqueue(
            "owner", "action", {"name": "reminder.create", "arguments": {}}, "schedule"
        )
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='verified' WHERE id=?", (schedule,))
            db.execute(
                "INSERT INTO schedules(id,account_id,kind,args,local_time,next_at) VALUES(?,?,?,?,?,?)",
                (schedule, "owner", "reminder", encode({"text": "Cancelled reminder"}), None, self.clock()),
            )
        self.pilot.tick_schedules()
        occurrence = next(
            row["id"] for row in self.store.status("owner")["tasks"] if row["kind"] == "reminder"
        )
        self.assertTrue(self.store.cancel("owner", schedule))
        self.assertEqual(self.store.task(occurrence)["state"], "cancelled")
        self.pilot.run_once()
        self.assertEqual(self.sms.sent, [])

    def test_abrupt_schedule_worker_exit_rolls_back_schedule_and_receipt_together(self):
        self.store.grant("owner", "reminder.create", {}, self.clock() + 3600)
        due = self.clock() + 900
        note = "Send the fixture radio log"
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "reminder.create", "arguments": {"at": utc(due), "text": note}},
            "crash-reminder",
        )
        crash = """
import os
import sys
from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store

store = Store(sys.argv[1], clock=lambda: float(sys.argv[2]))
enqueue = store._enqueue

def interrupted(db, account_id, kind, *args, **kwargs):
    result = enqueue(db, account_id, kind, *args, **kwargs)
    if kind == "sms":
        os._exit(23)
    return result

store._enqueue = interrupted
pilot = Pilot(store, reasoner=None, sms_adapter=None)
assert pilot.run_once()
"""
        completed = subprocess.run(
            [sys.executable, "-c", crash, self.store.path, str(self.clock())],
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(completed.returncode, 23, completed.stderr.decode("utf-8", errors="replace"))
        self.store = self.pilot.store = Store(self.store.path, clock=self.clock)
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT id FROM schedules WHERE id=?", (action,)).fetchone())
            self.assertIsNone(db.execute("SELECT id FROM tasks WHERE parent=?", (action,)).fetchone())
        self.assertEqual(self.store.task(action)["state"], "running")
        self.clock.now += 121
        self.assertTrue(self.pilot.run_once())
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "verified")
        self.assertEqual(saved["result"]["next_at"], utc(due))
        self.assertTrue(self.pilot.run_once())
        self.assertIn("reminder", self.sms.sent[-1]["body"].lower())
        self.clock.now = due
        for _ in range(4):
            self.pilot.run_once()
        self.assertEqual(
            [send["body"] for send in self.sms.sent if send["body"].startswith("Reminder:")],
            ["Reminder: " + note],
        )

    def test_legacy_saved_reminder_recovers_when_its_due_time_has_passed(self):
        self.store.grant("owner", "reminder.create", {}, self.clock() + 3600)
        due = self.clock() + 60
        note = "Old saved reminder"
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "reminder.create", "arguments": {"at": utc(due), "text": note}},
            "legacy-reminder",
        )
        with self.store.db() as db:
            db.execute(
                "INSERT INTO schedules(id,account_id,kind,args,next_at) VALUES(?,?,'reminder',?,?)",
                (action, "owner", encode({"text": note}), due),
            )
        self.clock.now += 121
        self.store = self.pilot.store = Store(self.store.path, clock=self.clock)
        for _ in range(6):
            self.pilot.run_once()
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "verified")
        self.assertEqual(saved["result"]["next_at"], utc(due))
        self.assertEqual(
            [send["body"] for send in self.sms.sent if send["body"].startswith("Reminder:")],
            ["Reminder: " + note],
        )

    def test_replayed_receipt_and_revoked_grant_do_not_execute_action(self):
        self.reasoner.plans = [
            {
                "reply": "Read mail",
                "action": {"name": "gmail.read", "arguments": {"message_id": "test-message"}},
            }
        ]
        self.pilot.capabilities["gmail.read"] = {
            "mutation": False,
            "parameters": {
                "type": "object",
                "properties": {"message_id": {"type": "string"}},
                "required": ["message_id"],
            },
        }
        self.store.grant("owner", "gmail.read", {}, self.clock() + 1000)
        self.assertEqual(self.store.receive("owner", "read", "Read test message"), "accepted")
        self.assertEqual(self.store.receive("owner", "read", "Read test message"), "duplicate")
        self.assertEqual(self.store.receive("owner", "read", "Changed message"), "refused")
        self.pilot.run_once()
        action = next(row["id"] for row in self.store.status("owner")["tasks"] if row["kind"] == "action")
        self.store.revoke("owner", "gmail.read")
        self.pilot.run_once()
        self.assertEqual(self.store.task(action)["state"], "failed")
        self.assertEqual(self.store.task(action)["error"], "permission-revision-changed")
        self.assertEqual(len(self.reasoner.histories), 1)

    def test_revocation_before_local_schedule_write_prevents_creation(self):
        self.store.grant("owner", "reminder.create", {}, self.clock() + 1000)
        target = self.store.enqueue(
            "owner",
            "action",
            {
                "name": "reminder.create",
                "arguments": {"at": utc(self.clock() + 3600), "text": "Must not be scheduled"},
            },
            "revoked-schedule",
        )
        authorized = self.pilot._action_authorized

        def revoke_after_initial_permission(task):
            allowed = authorized(task)
            if allowed:
                self.store.revoke(task["account_id"], "reminder.create")
            return allowed

        with patch.object(self.pilot, "_action_authorized", side_effect=revoke_after_initial_permission):
            self.pilot.run_once()
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM schedules WHERE id=?", (target,)).fetchone()[0], 0
            )
        self.assertEqual(self.store.task(target)["state"], "failed")

    def test_cancel_received_before_dispatch_preempts_waiting_external_action(self):
        writes = []
        clock = self.clock

        class Connector:
            def execute(self, name, args, operation, authorized):
                if not authorized():
                    raise ProviderError("permission-revoked")
                writes.append(operation)
                return Evidence("synthetic", name, "synthetic-receipt", utc(clock()), {})

        self.pilot.connector = lambda _: Connector()
        self.pilot.capabilities["gmail.send"] = {
            "mutation": True,
            "parameters": {"type": "object", "properties": {"to": {"type": "string"}}, "required": ["to"]},
        }
        self.store.grant("owner", "gmail.send", {"to": "test@example.invalid"}, self.clock() + 1000)
        target = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": {"to": "test@example.invalid"}},
            "cancel-before-dispatch",
        )
        self.assertEqual(self.store.receive("owner", "cancel-request", "CANCEL " + target), "accepted")
        self.pilot.run_once()
        self.assertEqual(writes, [])
        self.assertEqual(self.store.task(target)["state"], "cancelled")

    def test_delayed_today_preference_expires_on_the_received_local_date(self):
        self.clock.now = datetime.fromisoformat("2026-11-15T23:59:50+00:00").timestamp()
        self.store.receive("owner", "late-policy", "Don't text or call today")
        expires = self.clock() + 10
        before = self.store.account("owner")["preferences"]
        for channel in ("sms", "voice"):
            self.assertEqual(contact_decision(before, self.clock(), channel=channel)["next_at"], expires)
        self.clock.now += 20
        self.assertTrue(self.pilot.run_once())
        after = self.store.account("owner")["preferences"]
        for channel in ("sms", "voice"):
            self.assertTrue(contact_decision(after, self.clock(), channel=channel)["allowed"])
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.sms.sent, [])

    def test_received_contact_restriction_preempts_waiting_routine_sms(self):
        target = self.store.enqueue(
            "owner", "sms", {"body": "Queued routine contact"}, "routine-before-control"
        )
        self.store.receive("owner", "policy-before-dispatch", "Don't text me today")
        self.pilot.run_once()
        self.assertEqual(self.sms.sent, [])
        self.assertEqual(self.store.task(target)["state"], "waiting")
        self.assertIn("temporary_restriction", self.store.account("owner")["preferences"])

    def test_forget_does_not_remove_a_queued_current_request_from_reasoning(self):
        self.store.remember("owner", "test-context", "Old test context", "earlier-owner-message")
        self.store.receive("owner", "forget", "Forget test-context")
        self.store.receive("owner", "new-question", "Answer this new request")
        self.pilot.run_once()
        self.pilot.run_once()
        self.assertEqual(self.reasoner.histories[0][-1]["content"], "Answer this new request")
        self.assertEqual(self.reasoner.histories[0][-1]["role"], "user")
        self.assertEqual(self.store.memories("owner"), [])

    def test_calendar_briefing_preserves_provider_times_and_partial_coverage(self):
        clock = self.clock
        start = utc(clock() + 3600)

        class Calendar:
            def execute(self, name, args, operation, authorized):
                if not authorized():
                    raise ProviderError("permission-revoked")
                return Evidence(
                    "google",
                    name,
                    "primary",
                    utc(clock()),
                    {
                        "events": [{"id": "event", "summary": "Test meeting", "start": {"dateTime": start}}],
                        "complete": False,
                        "coverage": "selected-owned-calendar-only",
                    },
                )

        self.pilot.connector = lambda _: Calendar()
        self.pilot.capabilities["calendar.list"] = {
            "mutation": False,
            "parameters": {
                "type": "object",
                "properties": {"time_min": {"type": "string"}, "time_max": {"type": "string"}},
                "required": ["time_min", "time_max"],
            },
        }
        self.store.grant("owner", "calendar.list", {}, clock() + 1000)
        self.store.enqueue("owner", "briefing", {}, "calendar-briefing")
        self.pilot.run_once()
        reply = self.store.history("owner")[-1]["content"]
        self.assertIn(start, reply)
        self.assertIn("selected-owned-calendar-only", reply)
        self.assertTrue(any(word in reply.lower() for word in ("partial", "incomplete", "limited")))
        self.assertTrue(self.pilot.run_once())
        self.assertIn(start, self.sms.sent[0]["body"])

    def test_briefing_drops_unverified_calendar_evidence_or_a_grant_that_expires_during_read(self):
        self.pilot.capabilities["calendar.list"] = CAPABILITIES["calendar.list"]
        for fault in (
            "unverified",
            "wrong-operation",
            "expired-grant",
            "stale-receipt",
            "category-during-read",
        ):
            with self.subTest(fault=fault):
                clock = self.clock
                at = utc(clock() - 13 * 3600 if fault == "stale-receipt" else clock())
                start = utc(clock() + 3600)
                marker = "Private fixture event for " + fault
                store = self.store
                reads_after_change = []

                class Calendar:
                    def execute(self, name, args, operation, authorized):
                        if not authorized():
                            raise ProviderError("permission-revoked")
                        if fault == "expired-grant":
                            clock.now += 10
                        if fault == "category-during-read":
                            store.set_preferences("owner", {"briefing_categories": ["completed"]})
                            reads_after_change.append(authorized())
                        return Evidence(
                            "google",
                            "calendar.availability" if fault == "wrong-operation" else name,
                            "primary",
                            at,
                            {"events": [{"summary": marker, "start": {"dateTime": start}}], "complete": True},
                            verified=fault != "unverified",
                        )

                self.pilot.connector = lambda _: Calendar()
                self.store.grant("owner", "calendar.list", {}, clock() + 5)
                target = self.store.enqueue("owner", "briefing", {}, "briefing:" + fault)
                while self.pilot.run_once():
                    pass
                self.assertEqual(self.store.task(target)["result"]["sources"], [])
                self.assertNotIn(marker, self.sms.sent[-1]["body"])
                if fault == "category-during-read":
                    self.assertEqual(reads_after_change, [False])
                    self.assertNotIn("Meetings", self.sms.sent[-1]["body"])
                else:
                    self.assertIn("Meetings: unavailable", self.sms.sent[-1]["body"])

    def test_briefing_uses_only_the_categories_selected_at_each_occurrence(self):
        reads = []
        clock = self.clock

        class Calendar:
            def execute(self, name, args, operation, authorized):
                reads.append(authorized())
                return Evidence(
                    "google",
                    name,
                    "primary",
                    utc(clock()),
                    {
                        "events": [
                            {"summary": "Private appointment", "start": {"dateTime": utc(clock() + 3600)}}
                        ]
                    },
                )

        self.pilot.connector = lambda _: Calendar()
        self.pilot.capabilities["calendar.list"] = CAPABILITIES["calendar.list"]
        self.store.grant("owner", "calendar.list", {}, clock() + 3 * 86400)
        self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
        with self.store.db() as db:
            db.execute(
                "INSERT INTO schedules(id,account_id,kind,args,next_at,local_time) VALUES(?,?,?,?,?,?)",
                ("daily-brief", "owner", "briefing", "{}", clock(), "08:30"),
            )
        while self.pilot.run_once():
            pass
        self.assertEqual(reads, [])
        self.assertEqual(len(self.sms.sent), 1)
        self.assertIn("Completed work", self.sms.sent[0]["body"])
        self.assertNotIn("Private appointment", self.sms.sent[0]["body"])

        with self.store.db() as db:
            clock.now = db.execute("SELECT next_at FROM schedules WHERE id='daily-brief'").fetchone()[0]
        self.store.set_preferences("owner", {"briefing_categories": ["meetings", "meetings"]})
        self.assertTrue(self.pilot.run_once())
        self.store.set_preferences("owner", {"briefing_categories": ["meetings"]})
        while self.pilot.run_once():
            pass
        self.assertEqual(reads, [True])
        self.assertEqual(len(self.sms.sent), 2)
        self.assertIn("Private appointment", self.sms.sent[1]["body"])
        self.assertNotIn("Completed work", self.sms.sent[1]["body"])
        with self.assertRaisesRegex(ValueError, "invalid briefing categories"):
            self.store.set_preferences("owner", {"briefing_categories": ["completed", "unlisted"]})

    def test_queued_briefing_is_retired_after_clock_or_calendar_authority_changes(self):
        self.pilot.capabilities["calendar.list"] = CAPABILITIES["calendar.list"]
        for fault in (
            "expired-grant",
            "narrower-grant",
            "old-result",
            "pre-upgrade-proof",
            "categories-changed",
            "legacy-categories",
        ):
            with self.subTest(fault=fault):
                self.sms.sent.clear()
                self.store.set_preferences("owner", {"briefing_categories": None})
                clock = self.clock
                start = utc(clock() + 3600)

                class Calendar:
                    def execute(self, name, args, operation, authorized):
                        if not authorized():
                            raise ProviderError("permission-revoked")
                        return Evidence(
                            "google",
                            name,
                            "primary",
                            utc(clock()),
                            {
                                "events": [{"summary": "Private appointment", "start": {"dateTime": start}}],
                                "complete": True,
                            },
                        )

                self.pilot.connector = lambda _: Calendar()
                self.store.grant(
                    "owner", "calendar.list", {}, clock() + (45 if fault == "expired-grant" else 86400)
                )
                self.store.set_preferences(
                    "owner",
                    {
                        "temporary_restriction": {
                            "until": clock() + 90,
                            "channels": ["sms"],
                            "allow_urgent": False,
                        }
                    },
                )
                target = self.store.enqueue("owner", "briefing", {}, "queued-briefing:" + fault)
                self.assertTrue(self.pilot.run_once())
                result = self.store.task(target)["result"]
                self.assertEqual(result["sources"][0]["records"][0]["summary"], "Private appointment")
                if fault == "narrower-grant":
                    self.store.grant(
                        "owner", "calendar.list", {"time_min": utc(clock() + 1800)}, clock() + 1000
                    )
                if fault == "pre-upgrade-proof":
                    with self.store.db() as db:
                        db.execute(
                            "UPDATE tasks SET result=json_remove(result,'$.calendar_query') WHERE id=?",
                            (target,),
                        )
                        db.execute("UPDATE messages SET journal_reply=0 WHERE event_id=?", (target,))
                if fault == "categories-changed":
                    self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
                if fault == "legacy-categories":
                    with self.store.db() as db:
                        db.execute(
                            "UPDATE tasks SET result=json_remove(result,'$.categories') WHERE id=?", (target,)
                        )
                clock.now += 13 * 3600 if fault == "old-result" else 91
                reopened = Store(self.store.path, clock=clock)
                with patch.object(self.pilot, "store", reopened):
                    while self.pilot.run_once():
                        pass
                self.assertEqual(self.sms.sent, [])
                self.assertFalse(
                    any(
                        "Private appointment" in turn["content"]
                        for turn in reopened.history("owner", for_reasoning=True)
                    )
                )

    def test_lead_briefing_counts_scoped_recent_records_and_keeps_private_fields_local(self):
        now = self.clock()
        workflow = LeadWorkflow(
            self.store,
            "owner",
            {"allowed_sources": ["owner", "gmail"], "service_categories": ["design"]},
            None,
        )
        self.store.grant("owner", "gmail.read", {}, now + 86400)
        facts = {
            "email": "private@example.test",
            "need": "sensitive inquiry",
            "service": "design",
            "estimated_value": "95000",
            "currency": "USD",
        }

        def intake(target, event, *, source="owner", values=None):
            provider, operation = ("owner", "lead.intake") if source == "owner" else ("google", "gmail.read")
            return target.intake(
                source,
                event,
                facts if values is None else values,
                Evidence(provider, operation, event, utc(self.clock()), {"coverage": "complete"}),
            )

        self.clock.now = now - 86401
        intake(workflow, "outside-window")
        self.clock.now = now
        intake(workflow, "one")
        intake(workflow, "one")  # Repeating the same event keeps a single journal record.
        intake(workflow, "needs-details", values={"service": "design"})
        intake(workflow, "not-matching", values={**facts, "service": "repair"})
        intake(workflow, "mail-allowed", source="gmail")
        intake(workflow, "mail-excluded", source="gmail")
        self.store.grant("owner", "gmail.read", {"message_id": "mail-allowed"}, now + 86400)
        expired = LeadWorkflow(self.store, "owner", {"workflow_id": "expired", "expires_at": now + 1}, None)
        intake(expired, "expired-workflow")
        self.store.register("other", "+15555550103", "+15555550204", "AC" + "a" * 32, "UTC")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='other'")
        intake(LeadWorkflow(self.store, "other", {}, None), "other-account")

        self.clock.now += 2
        clock = self.clock

        class Calendar:
            def execute(self, name, args, operation, authorized):
                if not authorized():
                    raise ProviderError("revoked")
                return Evidence(
                    "google",
                    name,
                    "primary",
                    utc(clock()),
                    {"events": [{"summary": "Fixture review", "start": {"dateTime": utc(clock() + 3600)}}]},
                )

        self.pilot.connector = lambda _: Calendar()
        self.pilot.capabilities["calendar.list"] = CAPABILITIES["calendar.list"]
        self.store.grant("owner", "calendar.list", {"calendar_id": "primary"}, now + 60)
        self.store.set_preferences("owner", {"briefing_categories": ["meetings", "business"]})
        target = self.store.enqueue("owner", "briefing", {}, "lead-briefing")
        self.assertTrue(self.pilot.run_once())
        result = self.store.task(target)["result"]
        self.assertEqual([item["category"] for item in result["sources"]], ["meetings", "business"])
        source = result["sources"][1]
        self.assertEqual(source["retrieved_at"], utc(self.clock()))
        self.assertEqual(source["window_start"], utc(self.clock() - 86400))
        self.assertTrue(source["uses_google"])
        self.assertEqual(
            source["records"],
            [
                {
                    "kind": "lead_intake_counts",
                    "total": 4,
                    "qualified": 2,
                    "needs_information": 1,
                    "disqualified": 1,
                }
            ],
        )
        self.clock.now += 15
        with patch.object(self.pilot, "store", Store(self.store.path, clock=self.clock)):
            while self.pilot.run_once():
                pass
        [sent] = self.sms.sent
        self.assertIn("Fixture review", sent["body"])
        self.assertIn(
            "4 new lead records in the last 24 hours (2 qualified, 1 needing details, 1 disqualified)",
            sent["body"],
        )
        for private in (
            "private@example.test",
            "sensitive inquiry",
            "95000",
            "mail-allowed",
            "mail-excluded",
        ):
            self.assertNotIn(private, sent["body"] + encode(source))

    def test_lead_briefing_distinguishes_available_but_empty_from_no_scope(self):
        self.store.set_preferences("owner", {"briefing_categories": ["business"]})
        LeadWorkflow(self.store, "owner", {"allowed_sources": ["gmail"]}, None)
        self.store.enqueue("owner", "briefing", {}, "business-no-scope")
        while self.pilot.run_once():
            pass
        self.assertIn("Business: unavailable", self.sms.sent[-1]["body"])
        LeadWorkflow(self.store, "owner", {}, None)
        self.store.enqueue("owner", "briefing", {}, "business-empty")
        while self.pilot.run_once():
            pass
        self.assertIn("0 new lead records", self.sms.sent[-1]["body"])

    def test_lead_briefing_waiting_for_quiet_hours_retires_expired_workflow(self):
        now = self.clock()
        workflow = LeadWorkflow(self.store, "owner", {"expires_at": now + 7}, None)
        workflow.intake(
            "owner",
            "recent-lead",
            {"email": "fixture@example.test", "need": "fixture request"},
            Evidence("owner", "lead.intake", "recent-lead", utc(now), {}),
        )
        self.store.set_preferences(
            "owner",
            {
                "briefing_categories": ["business"],
                "temporary_restriction": {"until": now + 10, "channels": ["sms"], "allow_urgent": False},
            },
        )
        target = self.store.enqueue("owner", "briefing", {}, "lead-before-expiry")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(target)["result"]["sources"][0]["records"][0]["total"], 1)
        self.clock.now += 11
        while self.pilot.run_once():
            pass
        self.assertEqual(self.sms.sent, [])
        with self.store.read_db() as db:
            task = db.execute("SELECT state,error FROM tasks WHERE parent=?", (target,)).fetchone()
        self.assertEqual(tuple(task), ("cancelled", "briefing-no-longer-current"))

    def test_policy_change_before_dispatch_marker_prevents_send(self):
        target = self.store.enqueue("owner", "sms", {"body": "Routine reply"}, "policy-dispatch-race")
        marker = self.store.prepare_sms

        def new_policy_before_marker(*args, **kwargs):
            self.store.set_preferences(
                "owner",
                {
                    "temporary_restriction": {
                        "until": self.clock() + 3600,
                        "channels": ["sms"],
                        "allow_urgent": False,
                    }
                },
            )
            return marker(*args, **kwargs)

        with patch.object(self.store, "prepare_sms", side_effect=new_policy_before_marker):
            self.pilot.run_once()
        self.assertEqual(self.sms.sent, [])
        self.assertNotEqual(self.store.task(target)["state"], "submitted")


if __name__ == "__main__":
    unittest.main()
