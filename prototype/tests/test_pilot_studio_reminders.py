"""Local reminders are exact reviewed actions; never carrier work."""

from datetime import datetime, timezone
import threading
import unittest
from unittest.mock import patch

from imperium.pilot import local_review, studio_reminders as reminders
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, encode
import test_pilot_local_review as review_fixture


class StudioReminderTests(unittest.TestCase):
    def setUp(self):
        self.fixture = review_fixture.LocalReviewTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.store = self.fixture.store
        self.pilot = self.fixture.pilot
        self.session = self.fixture.session
        self.pilot.local_reminders_enabled = True
        self.session.local_reminders_enabled = True
        reminders.initialize(self.store)
        self.assertIn(reminders.KIND, local_review.REVIEW_OPERATIONS)

    def now(self):
        return self.fixture.now

    def advance(self, seconds):
        self.fixture.now += seconds

    def propose(self, due=None, text="Take the practice notebook."):
        if due is None:
            due = self.now() + 60
        at = datetime.fromtimestamp(due, timezone.utc).isoformat()
        self.fixture.model.plan = {
            "reply": "",
            "action": {"name": reminders.KIND, "arguments": {"at": at, "text": text}},
        }
        response = self.fixture.turn(f'Remind me at {at} with exact reminder text "{text}".')
        action = response.get("action_id")
        self.assertIsNotNone(action, response)
        review = local_review.prepare(self.session, action)
        self.assertIsNotNone(review, response)
        self.assertEqual(review["arguments"], {"at": at, "text": text})
        return action, review["digest"], due

    def schedule(self, due=None, text="Take the practice notebook."):
        action, digest, due = self.propose(due, text)
        self.assertEqual(local_review.approve(self.session, action, digest), "approved")
        task = local_review._claim(self.pilot, "owner", action)
        self.assertIsNotNone(task)
        receipt = reminders.commit_approved(self.pilot, task)
        self.assertEqual(receipt["provider"], reminders.PROVIDER)
        self.assertEqual(receipt["notification"], "local-visual-only")
        self.assertTrue(receipt["verified"])
        self.assertEqual(self.store.task(action)["state"], "verified")
        return action, digest, due, task

    def scope(self):
        return self.session.context_generation()

    def preferences(self, **prefs):
        existing = self.store.account("owner")["preferences"]
        with self.store.db() as db:
            db.execute("UPDATE accounts SET preferences=? WHERE id='owner'", (encode(existing | prefs),))

    def events(self, action, name):
        with self.store.read_db() as db:
            return db.execute(
                "SELECT COUNT(*) FROM activity WHERE task_id=? AND event=?",
                (action, "studio-reminder-" + name),
            ).fetchone()[0]

    def no_external(self):
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM tasks WHERE kind IN ('sms','reminder','briefing')"
                ).fetchone()[0],
                0,
            )
        self.assertEqual(self.fixture.http.calls, [])

    def test_review_required_atomic_one_shot_and_restart(self):
        action, digest, due = self.propose()
        self.assertIsNone(local_review._claim(self.pilot, "owner", action))
        with self.assertRaises(ProviderError):
            reminders.commit_approved(self.pilot, self.store.task(action))
        self.assertEqual(reminders.read(self.session, self.scope()), [])
        self.assertEqual(local_review.approve(self.session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.session, action, digest), "approved")
        task = local_review._claim(self.pilot, "owner", action)
        reminders.commit_approved(self.pilot, task)
        with self.assertRaises(ProviderError):
            reminders.commit_approved(self.pilot, task)
        self.assertEqual(self.events(action, "scheduled"), 1)
        self.assertEqual(reminders.notifications(self.session, self.scope()), [])
        self.assertEqual(reminders.acknowledge(self.session, self.scope(), action, digest), "unavailable")

        # Speech stop is independent of the scheduled work. A new session
        # must observe the same due occurrence, never a duplicate.
        self.session.interrupt()
        self.advance(61)
        self.assertEqual(reminders.tick(self.session)["due"], 1)
        row = reminders.notifications(self.session, self.scope())[0]
        self.assertEqual(
            (row["action_id"], row["due_at"], row["text"]), (action, due, "Take the practice notebook.")
        )
        self.assertEqual(reminders.tick(self.session)["due"], 0)
        self.session.close()
        # Reopen the durable SQLite store as a process restart would.
        reopened = Store(self.store.path, clock=self.fixture.store.clock)
        self.pilot.store = reopened
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.session.local_reminders_enabled = True
        self.addCleanup(self.session.close)
        reminders.initialize(reopened)
        self.assertEqual(reminders.tick(self.session)["due"], 0)
        self.assertEqual(reminders.notifications(self.session, self.scope()), [row])
        self.assertEqual(reminders.acknowledge(self.session, self.scope(), action, "e" * 64), "unavailable")
        self.assertEqual(reminders.acknowledge(self.session, self.scope(), action, digest), "acknowledged")
        self.assertEqual(reminders.acknowledge(self.session, self.scope(), action, digest), "acknowledged")
        self.assertEqual(self.events(action, "acknowledged"), 1)
        self.assertEqual(self.events(action, "due"), 1)
        self.assertEqual(reminders.notifications(self.session, self.scope()), [])
        self.assertEqual(reminders.read(self.session, self.scope())[0]["state"], "acknowledged")
        self.no_external()

    def test_quiet_temporary_and_expiration_without_catchup(self):
        action, digest, _, _ = self.schedule()
        self.preferences(quiet_start="00:00", quiet_end="00:00")  # all-day quiet
        self.advance(61)
        self.assertEqual(reminders.tick(self.session)["due"], 0)
        self.assertEqual(reminders.notifications(self.session, self.scope()), [])
        self.assertEqual(reminders.read(self.session, self.scope())[0]["state"], "scheduled")
        self.preferences(
            quiet_start=None,
            quiet_end=None,
            temporary_restriction={
                "by_channel": {
                    "sms": {"until": self.now() + 60, "allow_urgent": False, "urgent_categories": []}
                }
            },
        )
        self.assertEqual(reminders.tick(self.session)["due"], 0)
        self.advance(61)
        self.assertEqual(reminders.tick(self.session)["due"], 1)
        self.assertEqual(reminders.notifications(self.session, self.scope())[0]["action_id"], action)
        self.preferences(preferred_channels=["voice"])
        self.assertEqual(reminders.notifications(self.session, self.scope()), [])
        self.assertEqual(reminders.read(self.session, self.scope())[0]["state"], "due")
        # Explicit read/cancel is user-initiated, not unsolicited outreach.
        self.assertEqual(reminders.cancel(self.session, self.scope(), action, digest), "cancelled")
        self.assertEqual(reminders.cancel(self.session, self.scope(), action, digest), "cancelled")
        self.assertEqual(self.events(action, "cancelled"), 1)
        self.preferences(preferred_channels=["sms", "voice"], temporary_restriction=None)
        late, late_digest, _, _ = self.schedule()
        self.session.close()
        self.advance(reminders.MAX_LATE_SECONDS + 61)
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.session.local_reminders_enabled = True
        self.addCleanup(self.session.close)
        self.assertEqual(reminders.tick(self.session)["expired"], 1)
        self.assertEqual(reminders.notifications(self.session, self.scope()), [])
        expired = next(
            item for item in reminders.read(self.session, self.scope()) if item["action_id"] == late
        )
        self.assertEqual(expired["state"], "expired")
        self.assertEqual(reminders.acknowledge(self.session, self.scope(), late, late_digest), "unavailable")
        self.assertEqual(self.events(late, "due"), 0)
        self.no_external()

    def test_private_scope_and_priority_mute_never_leak_then_resume(self):
        action, digest, _, _ = self.schedule(text="PRIVATE WORK REMINDER")
        before = self.scope()
        self.assertEqual(self.store.receive("owner", "fixture-habitat", "Company on habitat"), "accepted")
        self.advance(61)
        current = self.scope()
        self.assertNotEqual(before, current)
        self.assertEqual(reminders.tick(self.session)["due"], 0)
        self.assertIsNone(reminders.read(self.session, current))
        self.assertIsNone(reminders.notifications(self.session, current))
        self.assertIsNone(reminders.read(self.session, before))
        self.assertEqual(reminders.cancel(self.session, current, action, digest), "unavailable")
        self.assertEqual(self.store.receive("owner", "fixture-normal", "Company off"), "accepted")
        # A locally persisted priority mute remains a separate gate.
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=1 WHERE account_id='owner'")
        self.assertEqual(reminders.tick(self.session)["due"], 0)
        self.assertIsNone(reminders.notifications(self.session, self.scope()))
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=0 WHERE account_id='owner'")
        self.assertEqual(reminders.tick(self.session)["due"], 1)
        self.assertEqual(
            reminders.notifications(self.session, self.scope())[0]["text"], "PRIVATE WORK REMINDER"
        )
        self.no_external()

    def test_concurrent_ticks_and_erased_payload_fail_closed(self):
        action, _, _, _ = self.schedule()
        self.advance(61)
        outcomes = []
        threads = [
            threading.Thread(target=lambda: outcomes.append(reminders.tick(self.session))) for _ in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(3)
        self.assertEqual(sum(item["due"] for item in outcomes if item), 1)
        self.assertEqual(self.events(action, "due"), 1)
        # Erasure or payload revision invalidates the original digest; the
        # schedule table has no duplicate text to leak even before tick.
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (encode({"content_erased": True}), action))
        self.assertEqual(reminders.notifications(self.session, self.scope()), [])
        self.assertEqual(reminders.tick(self.session)["invalidated"], 1)
        self.assertEqual(reminders.read(self.session, self.scope()), [])
        with self.store.read_db() as db:
            columns = [row[1] for row in db.execute("PRAGMA table_info(studio_reminders)")]
            self.assertNotIn("text", columns)
            self.assertEqual(
                db.execute("SELECT state FROM studio_reminders WHERE action_id=?", (action,)).fetchone()[0],
                "invalidated",
            )
        self.no_external()

    def test_atomic_failure_stale_authority_and_missed_due_reconnect(self):
        action, digest, _, _ = self.schedule()
        self.session.close()
        self.advance(120)  # Missed the due time, still inside late window.
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.session.local_reminders_enabled = True
        self.addCleanup(self.session.close)
        self.assertEqual(reminders.tick(self.session)["due"], 1)
        self.assertEqual(reminders.notifications(self.session, self.scope())[0]["action_id"], action)
        self.assertEqual(reminders.acknowledge(self.session, self.scope(), action, digest), "acknowledged")

        # A failed final task update rolls the schedule insertion back; it
        # cannot leave an unverified reminder to be delivered on reconnect.
        self.fixture.session = self.session
        self.session.local_review_enabled = True
        pending, digest, _ = self.propose()
        self.assertEqual(local_review.approve(self.session, pending, digest), "approved")
        task = local_review._claim(self.pilot, "owner", pending)
        with patch.object(self.store, "finish", return_value=False), self.assertRaises(ProviderError):
            reminders.commit_approved(self.pilot, task)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM studio_reminders WHERE action_id=?", (pending,)).fetchone()[
                    0
                ],
                0,
            )
        self.assertEqual(self.events(pending, "scheduled"), 0)

        # A context transition invalidates the original review before retry.
        self.assertEqual(
            self.store.receive("owner", "fixture-private-before-commit", "Company on habitat"), "accepted"
        )
        with self.assertRaises(ProviderError):
            reminders.commit_approved(self.pilot, task)
        self.assertEqual(self.events(pending, "scheduled"), 0)
        self.no_external()

    def test_account_epoch_and_other_owner_are_fenced(self):
        action, digest, _, _ = self.schedule()
        self.advance(61)
        self.assertEqual(reminders.tick(self.session)["due"], 1)
        self.store.register(
            "other", "+13125550103", "+13125550104", "123457", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("other", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='other'")
        other = LocalVoiceSession(self.pilot, "other")
        other.local_reminders_enabled = True
        self.addCleanup(other.close)
        self.assertEqual(reminders.notifications(other, other.context_generation()), [])
        self.assertEqual(reminders.cancel(other, other.context_generation(), action, digest), "unavailable")
        # Revoked account epoch never makes earlier reminder content visible.
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        self.assertIsNone(reminders.notifications(self.session, self.scope()))
        self.session.close()
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.session.local_reminders_enabled = True
        self.addCleanup(self.session.close)
        self.assertEqual(reminders.tick(self.session)["invalidated"], 1)
        self.assertEqual(reminders.read(self.session, self.scope()), [])
        self.no_external()

    def test_natural_status_read_is_scoped_bounded_and_not_mutating(self):
        self.assertEqual(reminders.reminder_request("What reminders do I have?"), "active")
        self.assertEqual(
            reminders.reminder_request("Could you show me my upcoming reminders, please?"), "upcoming"
        )
        self.assertEqual(reminders.reminder_request("Which reminders are due?"), "due")
        self.assertEqual(reminders.reminder_request("When is my next reminder?"), "next")
        self.assertEqual(reminders.reminder_request("Show my missed reminders"), "expired")
        self.assertEqual(reminders.reminder_request("Cancel my reminder for practice"), "manage")
        self.assertEqual(reminders.reminder_request("Mark my reminder as read"), "manage")
        for unrelated in (
            "Remind me tomorrow at noon",
            "What are good reminders to stay healthy?",
            'Send an email saying "Which reminders are due?"',
            "Show my reminders and then email Joe",
            "Which reminders are on my Google calendar?",
        ):
            self.assertIsNone(reminders.reminder_request(unrelated), unrelated)
        empty = reminders.status_reply(self.session, self.scope(), "What reminders do I have?")
        self.assertIn("don't have any active reminders", empty)
        due_action, due_digest, _, _ = self.schedule(text="Take the blue notebook.")
        later_action, _, _, _ = self.schedule(due=self.now() + 2 * 86400, text="Bring the practice guitar.")
        self.preferences(quiet_start="00:00", quiet_end="00:00")
        self.advance(61)
        due_reply = reminders.status_reply(self.session, self.scope(), "Which reminders are due?")
        self.assertIn("Take the blue notebook.", due_reply)
        self.assertIn("Due; no notice has been posted yet", due_reply)
        self.assertIn("held by your contact settings", due_reply)
        self.assertNotIn("guitar", due_reply)
        self.assertRegex(due_reply, r"at \d{1,2}:\d{2} (?:AM|PM) C[DS]T")
        model_calls = len(self.fixture.model.contexts)
        voice_reply = self.fixture.turn("Which reminders are due?")
        self.assertEqual(voice_reply["text"], due_reply)
        self.assertEqual(len(self.fixture.model.contexts), model_calls)
        self.assertIsNone(voice_reply.get("action_id"))
        self.assertEqual(voice_reply["timing"]["tool_state"], "saved-local-reminder-status")
        self.assertEqual(self.events(due_action, "acknowledged"), 0)
        self.assertEqual(self.events(due_action, "due"), 0)
        self.assertEqual(reminders.read(self.session, self.scope())[-1]["state"], "scheduled")
        upcoming = reminders.status_reply(self.session, self.scope(), "When is my next reminder?")
        self.assertIn("Bring the practice guitar.", upcoming)
        self.assertNotIn("blue notebook", upcoming)
        self.assertIn(
            "haven't changed anything",
            reminders.status_reply(self.session, self.scope(), "Cancel my reminder for practice"),
        )
        self.assertEqual(self.events(later_action, "cancelled"), 0)

        # A read-only query can identify an ended window even before any
        # scheduler poll writes its expiration. It cannot pretend delivery.
        self.session.close()
        self.advance(reminders.MAX_LATE_SECONDS)
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.session.local_reminders_enabled = True
        self.addCleanup(self.session.close)
        expired = reminders.status_reply(self.session, self.scope(), "Show my expired reminders")
        self.assertIn("Take the blue notebook.", expired)
        self.assertIn("notice window ended", expired)
        self.assertEqual(self.events(due_action, "expired"), 0)
        self.assertNotIn(
            "blue notebook", reminders.status_reply(self.session, self.scope(), "What reminders do I have?")
        )
        self.assertEqual(reminders.acknowledge(self.session, self.scope(), due_action, due_digest), "expired")

        self.preferences(communication={"version": 1, "wording_profile": "robotic"})
        robotic = reminders.status_reply(self.session, self.scope(), "Show my upcoming reminders")
        self.assertTrue(robotic.startswith("Upcoming local reminders: 1."), robotic)
        self.assertIn("Bring the practice guitar.", robotic)
        self.preferences(communication={"version": 1, "wording_profile": "butler"})
        butler = reminders.status_reply(self.session, self.scope(), "Show my upcoming reminders")
        self.assertTrue(butler.startswith("You have 1 upcoming local reminder."), butler)
        self.assertEqual(robotic.split("\n", 1)[1], butler.split("\n", 1)[1])
        old_scope = self.scope()
        self.store.receive("owner", "private-status-scope", "Company on habitat")
        for scope in (old_scope, self.scope()):
            hidden = reminders.status_reply(self.session, scope, "What reminders do I have?")
            self.assertIn("can't access", hidden)
            self.assertNotIn("guitar", hidden)
        self.no_external()


if __name__ == "__main__":
    unittest.main()
