"""Implicit prior-turn work references obey focus; exact actions stay independent."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot import (
    calendar_plan as calendar,
    revisions,
    studio_conversation_focus as focus,
    work_status,
)
from imperium.pilot.store import Store, identity


OWNER = "owner"


class ConversationFocusReferenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 1794844800.0
        self.store = Store(Path(tmp.name) / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(
            OWNER, "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned(OWNER, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (OWNER,))
            db.executescript(focus.SCHEMA)

    def turn(self, db, event, text, *, bound=True, private=False):
        self.now += 1
        prior = db.execute(
            "SELECT COALESCE(MAX(id),0) FROM messages WHERE account_id=?", (OWNER,)
        ).fetchone()[0]
        db.execute(
            "INSERT INTO messages(account_id,event_id,role,content,created,intake_timezone,prior_message_id) VALUES(?,?,'user',?,?,?,?)",
            (OWNER, event, text, self.now, "America/Chicago", prior),
        )
        if private:
            db.execute("INSERT INTO company_turns VALUES(?,?,?,0,NULL)", (OWNER, event, "private"))
        else:
            db.execute("INSERT INTO normal_turns VALUES(?,?,0)", (OWNER, event))
            if bound:
                focus.bind_new_turn(db, OWNER, event, inserted=True)
        return calendar.source_turn(db, OWNER, event)

    def boundary(self, db, serial=1):
        self.now += 1
        db.execute(
            "INSERT INTO normal_conversation_focus VALUES(?,?,0,?) ON CONFLICT(account_id) DO UPDATE SET serial=excluded.serial,updated=excluded.updated",
            (OWNER, serial, self.now),
        )

    def action(self, db, source):
        action = self.store._enqueue(
            db,
            OWNER,
            "action",
            {
                "name": "gmail.send",
                "arguments": {
                    "to": "recipient@example.test",
                    "subject": "Fixture",
                    "body": "Exact fixture body",
                },
            },
            "fixture-" + source,
            state="proposed",
        )
        revisions.link_action(db, OWNER, source, action)
        return action

    def test_legacy_and_new_prior_calendar_no_old_activity_or_intervening_boundary(self):
        with self.store.db() as db:
            self.turn(db, "legacy-question", "What times am I free tomorrow?", bound=False)
            prior = self.turn(db, "legacy-answer", "At nine", bound=False)
            self.assertEqual(calendar._prior_owner_turn(db, OWNER, prior)["event_id"], "legacy-question")
            self.boundary(db)
            first = self.turn(db, "fresh-first", "At eleven")
            self.assertIsNone(calendar._prior_owner_turn(db, OWNER, first))
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (OWNER, "legacy-question", calendar.CLOCK_QUESTION, "{}", self.now),
            )
            prev, recent = calendar._clock_sources(db, OWNER, first, calendar.CLOCK_QUESTION)
            self.assertIsNone(prev)
            self.assertIsNone(recent)
            self.assertFalse(calendar._can_retry_from(db, OWNER, first, prior))
            second = self.turn(db, "fresh-second", "What about afternoon?")
            self.assertEqual(calendar._prior_owner_turn(db, OWNER, second)["event_id"], "fresh-first")
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (OWNER, "fresh-first", calendar.CLOCK_QUESTION, "{}", self.now),
            )
            prev, recent = calendar._clock_sources(db, OWNER, second, calendar.CLOCK_QUESTION)
            self.assertEqual(prev["event_id"], "fresh-first")
            self.assertEqual(recent["task_id"], "fresh-first")
            self.turn(db, "intervening-unbound", "Unknown provenance", bound=False)
            last = self.turn(db, "fresh-last", "What time?")
            self.assertIsNone(calendar._prior_owner_turn(db, OWNER, last))
            # An older question cannot become a valid proof just because it
            # obtains a late activity record after a focus boundary.
            self.assertIsNone(
                calendar._question_proof(db, OWNER, last, prior, {"task_id": "legacy-answer"}, "old reply")
            )

    def test_old_work_not_implicitly_selected_but_explicit_id_still_inspectable(self):
        with self.store.db() as db:
            self.turn(db, "old-action", "Send an email to recipient@example.test")
            action = self.action(db, "old-action")
            self.boundary(db)
            self.turn(db, "new-status", "Did you send it?")
            account = {"id": OWNER, "epoch": 0}
            current = work_status._owner_turn(db, account, "new-status")
            self.assertIsNone(work_status._prior_work_turn(db, OWNER, current))
            self.assertEqual(work_status._recent_action_links(db, OWNER, current), [])
            self.assertEqual(work_status._linked_status_tasks(db, account, current), ([], False))
            self.assertEqual(work_status.capture_followup(self.store, db, account, "new-status"), {})
            self.assertEqual(
                work_status.capture_recheck(self.store, db, account, "new-status", channel="voice"), {}
            )
            self.turn(db, "exact-status", "Status " + action)
            self.assertEqual(work_status._visible_task(db, account, action)["id"], action)
            self.turn(db, "new-action", "Send a different email to recipient@example.test")
            fresh = self.action(db, "new-action")
            self.turn(db, "new-followup", "Did you send it?")
            current = work_status._owner_turn(db, account, "new-followup")
            self.assertEqual(work_status._prior_work_turn(db, OWNER, current)["event_id"], "new-action")
            rows = work_status._recent_action_links(db, OWNER, current)
            self.assertEqual([r["action_id"] for r in rows], [fresh])
            self.assertEqual(
                work_status.capture_followup(self.store, db, account, "new-followup")["status_target"], fresh
            )
        account = self.store.account(OWNER)
        _, evidence = work_status.resolve(
            self.store, account, {"family": "any"}, "exact-status", channel="voice"
        )
        self.assertEqual(evidence.get("task_id"), action)

    def test_implicit_repair_does_not_cancel_old_work_explicit_revision_still_can(self):
        with self.store.db() as db:
            self.turn(db, "old-action", "Send an email to recipient@example.test")
            action = self.action(db, "old-action")
            self.boundary(db)
            self.turn(db, "new-repair", "Actually, change the subject to Friday.")
            result = revisions.prepare(
                self.store,
                db,
                OWNER,
                "new-repair",
                "Actually, change the subject to Friday.",
                channel="voice",
            )
            if result:
                row = db.execute(
                    "SELECT target_id,state FROM action_revisions WHERE id=?", (result,)
                ).fetchone()
                self.assertIsNone(row["target_id"])
                self.assertIn(row["state"], ("clarification", "ambiguous"))
            self.assertEqual(
                db.execute("SELECT state FROM tasks WHERE id=?", (action,)).fetchone()[0], "proposed"
            )
            self.assertFalse(
                db.execute("SELECT 1 FROM revision_holds WHERE target_id=?", (action,)).fetchone()
            )
            wording = f"REVISE {action}: Change the subject to Friday."
            self.turn(db, "explicit-revision", wording)
            exact = revisions.prepare(self.store, db, OWNER, "explicit-revision", wording, channel="voice")
            self.assertIsNotNone(exact)
            self.assertEqual(
                db.execute("SELECT target_id FROM action_revisions WHERE id=?", (exact,)).fetchone()[0],
                action,
            )
            self.assertEqual(
                db.execute("SELECT state FROM tasks WHERE id=?", (action,)).fetchone()[0], "cancelled"
            )

    def test_old_pending_model_request_and_revision_focus_are_not_implicitly_retired(self):
        with self.store.db() as db:
            self.turn(db, "old-action", "Send an email to recipient@example.test")
            action = self.action(db, "old-action")
            self.turn(db, "old-revision", "Actually, edit the subject")
            rid = identity(OWNER, "owner-revision", "old-revision")
            db.execute(
                "INSERT INTO action_revisions VALUES(?,?,?,?,?,?,?,?,NULL,NULL)",
                (rid, OWNER, "old-revision", "fixture", 0, action, "awaiting-details", self.now),
            )
            db.execute("INSERT INTO revision_focus VALUES(?,?)", (OWNER, rid))
            self.turn(db, "old-pending", "Send another email to recipient@example.test")
            pending = self.store._enqueue(
                db,
                OWNER,
                "conversation",
                {"event_id": "old-pending", "text": "Send another email to recipient@example.test"},
                "old-pending",
            )
            self.boundary(db)
            self.turn(db, "new-drop", "Let's drop it")
            self.assertIsNone(
                revisions.prepare(self.store, db, OWNER, "new-drop", "Let's drop it", channel="voice")
            )
            self.assertEqual(
                db.execute("SELECT revision_id FROM revision_focus WHERE account_id=?", (OWNER,)).fetchone()[
                    0
                ],
                rid,
            )
            self.turn(db, "fresh-repair", "Actually, move it to Friday")
            self.assertIsNone(
                revisions._prepare_unproposed_correction(
                    self.store, db, OWNER, 0, "old-pending", "fresh-repair", "Actually, move it to Friday"
                )
            )
            self.assertEqual(
                db.execute("SELECT state FROM tasks WHERE id=?", (pending,)).fetchone()[0], "waiting"
            )
            self.assertEqual(
                db.execute("SELECT state FROM action_revisions WHERE id=?", (rid,)).fetchone()[0],
                "awaiting-details",
            )
            # A normal boundary must not change the separate private prior-turn
            # selection used for explicit Company home status follow-ups.
            self.turn(db, "private-prior", "HOME RECHECK fixture", private=True)
            self.turn(db, "private-now", "Check again", private=True)
            current = db.execute(
                "SELECT m.*,c.context AS company_context FROM messages m JOIN company_turns c ON c.account_id=m.account_id AND c.event_id=m.event_id WHERE m.event_id='private-now'"
            ).fetchone()
            self.assertEqual(work_status._prior_work_turn(db, OWNER, current)["event_id"], "private-prior")


if __name__ == "__main__":
    unittest.main()
