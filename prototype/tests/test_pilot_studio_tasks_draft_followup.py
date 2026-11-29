"""Actual owner turn and presentation binding for inert task-date clarification."""

from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from imperium.pilot.reasoning import ChatReasoner
from imperium.pilot import studio_tasks_draft
from test_pilot_reasoning import Response
import test_pilot_tasks_create_workflow as workflow
from test_pilot_google_tasks_create import ACCOUNT

QUESTION = "Create a Google task to review the sensor layout next Friday."


class TaskDateFollowupWorkflow(unittest.TestCase):
    def setUp(self):
        self.f = workflow.TasksCreateWorkflow()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.session = self.f.session
        self.f.pilot.reasoner = ChatReasoner("http://127.0.0.1:8199/v1/chat/completions", "vance-local")
        self.f.pilot.daily_model_calls = 20
        self.addCleanup(self.f.pilot.reasoner.close)
        self.req = 0

    def turn(self, text, display=False):
        self.req += 1
        request = f"{self.req:024x}"
        g, e, t = self.session.begin(text, browser_request=request)
        reply = self.session.generate(text, g, e, t)
        if display:
            self.assertTrue(self.session.acknowledge_displayed(g, request, len(reply["text"])))
        return reply

    def test_presented_question_direct_next_answer_one_model_no_action(self):
        with patch("imperium.pilot.reasoning._stream_local", side_effect=AssertionError("clarify no model")):
            first = self.turn(QUESTION, display=True)
        self.assertEqual(first["text"], studio_tasks_draft.DATE_QUESTION)
        self.assertEqual(first["tasks_create_date_question"], {"scope": 0, "generation": first["generation"]})
        self.assertIsNotNone(self.session._tasks_draft_question)
        self.f.now += 1
        date = (datetime.fromtimestamp(self.f.now, timezone.utc).date() + timedelta(days=1)).isoformat()
        with patch(
            "imperium.pilot.reasoning._stream_local", return_value=Response({"title": "Review sensor layout"})
        ) as llm:
            reply = self.turn("Actually, use tomorrow.")
        self.assertEqual(llm.call_count, 1)
        self.assertEqual(
            reply["tasks_create_draft"],
            {
                "title": "Review sensor layout",
                "due_date": date,
                "scope": 0,
                "generation": reply["generation"],
            },
        )
        sent = llm.call_args.args[1]
        self.assertEqual(
            [m["content"] for m in sent["messages"] if m["role"] == "user"],
            [QUESTION, "Actually, use tomorrow."],
        )
        self.assertEqual(set(sent["response_format"]["json_schema"]["schema"]["properties"]), {"title"})
        self.assertIsNone(reply["action_id"])
        self.assertNotIn("tasks_create_date_question", reply)
        self.assertIsNone(self.session._tasks_draft_question)
        self.assertIsNone(self.session._tasks_draft_answer)
        with self.f.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM revision_holds").fetchone()[0], 0)
        self.assertEqual(self.f.provider.calls, [])

    def test_exact_pending_work_not_held_by_corrected_date_answer(self):
        due = (
            (datetime.fromtimestamp(self.f.now, timezone.utc) + timedelta(days=1))
            .replace(second=0, microsecond=0)
            .isoformat()
        )
        reminder = self.turn(
            "Create local reminder at " + due + ' in UTC with exact text "Earlier pending reminder"'
        )
        action = reminder["action_id"]
        self.assertIsNotNone(action)
        prior = self.f.store.task(action)
        self.f.now = int(self.f.now) + 1.1234568  # exact source float, not ISO round-trip
        self.turn(QUESTION, display=True)
        self.assertIsNotNone(self.session._tasks_draft_question)
        with patch(
            "imperium.pilot.reasoning._stream_local", return_value=Response({"title": "Review sensor layout"})
        ):
            followup = self.turn("Actually, use tomorrow.")
        self.assertIsNotNone(followup.get("tasks_create_draft"))
        self.assertEqual(self.f.store.task(action), prior)
        with self.f.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM revision_holds WHERE target_id=?", (action,)).fetchone()[0],
                0,
            )

    def test_prior_date_question_does_not_follow_fresh_conversation_focus(self):
        self.turn(QUESTION, display=True)
        pending = self.session._tasks_draft_question
        self.assertIsNotNone(pending)
        # Synthetic focus marker isolates this narrow intake helper; full
        # explicit owner confirmation is exercised by the Studio browser.
        with self.f.store.db() as db:
            db.execute(
                "INSERT INTO normal_conversation_focus VALUES(?,?,?,?)",
                (ACCOUNT, 1, self.session.epoch, self.f.now),
            )
        generation, event, token = self.session.begin("Actually, use tomorrow.", browser_request="f" * 24)
        self.assertIsNone(self.session._tasks_draft_lane_generation)
        self.assertIsNone(self.session._tasks_draft_answer)
        with self.f.store.read_db() as db:
            self.assertFalse(
                studio_tasks_draft.date_answer_lane(self.session, db, pending, "Actually, use tomorrow.")
            )
            self.assertFalse(
                studio_tasks_draft.date_answer_lane(self.session, db, None, "Actually, use tomorrow.")
            )
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        self.assertEqual(self.f.provider.calls, [])
        self.session.interrupt()

    def test_explicit_no_due_date(self):
        self.turn(QUESTION, display=True)
        with patch(
            "imperium.pilot.reasoning._stream_local", return_value=Response({"title": "Review sensor layout"})
        ):
            reply = self.turn("No due date.")
        self.assertIsNone(reply["tasks_create_draft"]["due_date"])

    def test_stale_date_answer_never_cancels_unrelated_reminder(self):
        for condition in ("expired", "unpresented", "stop", "hidden", "invalid-date"):
            with self.subTest(condition=condition):
                due = (
                    (datetime.fromtimestamp(self.f.now, timezone.utc) + timedelta(days=1))
                    .replace(second=0, microsecond=0)
                    .isoformat()
                )
                reminder = self.turn(
                    "Create local reminder at " + due + ' in UTC with exact text "Earlier reminder"'
                )
                action = reminder["action_id"]
                self.assertIsNotNone(action)
                prior = self.f.store.task(action)
                self.turn(QUESTION, display=condition != "unpresented")
                if condition == "expired":
                    self.f.now += 121
                elif condition == "stop":
                    self.session.interrupt()
                elif condition == "hidden":
                    self.session._tasks_draft_question = None
                    self.session._tasks_draft_retired_generation = self.session.generation
                answer = (
                    "Actually, use 2027-02-30." if condition == "invalid-date" else "Actually, use tomorrow."
                )
                with patch("imperium.pilot.reasoning._stream_local", side_effect=AssertionError("no model")):
                    reply = self.turn(answer)
                self.assertEqual(reply["text"], studio_tasks_draft.STALE_DATE_QUESTION)
                self.assertIsNone(reply["action_id"])
                self.assertEqual(self.f.store.task(action), prior)
                with self.f.store.read_db() as db:
                    self.assertEqual(
                        db.execute(
                            "SELECT count(*) FROM revision_holds WHERE target_id=?", (action,)
                        ).fetchone()[0],
                        0,
                    )
        self.assertEqual(self.f.provider.calls, [])

    def test_unpresented_stop_unrelated_or_expired_answer_cannot_reuse(self):
        for condition in ("not-presented", "stop", "unrelated", "expired"):
            with self.subTest(condition=condition):
                self.turn(QUESTION, display=condition != "not-presented")
                if condition == "stop":
                    self.session.interrupt()
                if condition == "unrelated":
                    with patch(
                        "imperium.pilot.reasoning._stream_local",
                        return_value=Response({"reply": "Ordinary reply.", "action": None}),
                    ):
                        self.turn("What is a sensor?")
                if condition == "expired":
                    self.f.now += 121
                with patch(
                    "imperium.pilot.reasoning._stream_local",
                    return_value=Response({"reply": "Ordinary reply.", "action": None}),
                ) as llm:
                    reply = self.turn("Tomorrow.")
                self.assertNotIn("tasks_create_draft", reply)
                self.assertIsNone(self.session._tasks_draft_answer)
                self.assertIsNone(self.session._tasks_draft_question)
                if llm.called:
                    self.assertEqual(
                        llm.call_args.args[1]["response_format"]["json_schema"]["name"], "vance_plan"
                    )
        self.assertEqual(self.f.provider.calls, [])

    def test_original_exact_question_tampered_no_followup(self):
        first = self.turn(QUESTION, display=True)
        original = self.session.event_id
        self.assertIsNotNone(self.session._tasks_draft_question)
        with self.f.store.db() as db:
            db.execute(
                "UPDATE messages SET content='Partial question only' WHERE account_id=? AND event_id=? AND role='assistant'",
                (ACCOUNT, original),
            )
        with patch(
            "imperium.pilot.reasoning._stream_local",
            return_value=Response({"reply": "Ordinary reply.", "action": None}),
        ):
            reply = self.turn("Tomorrow.")
        self.assertNotIn("tasks_create_draft", reply)
        self.assertIsNone(reply["action_id"])
        self.assertEqual(first["text"], studio_tasks_draft.DATE_QUESTION)

    def test_hidden_after_answer_intake_still_does_not_enter_generic_model(self):
        self.turn(QUESTION, display=True)
        text = "Actually, use tomorrow."
        g, e, t = self.session.begin(text, browser_request="f" * 24)
        self.assertIsNotNone(self.session._tasks_draft_answer)
        self.session._tasks_draft_answer = None
        self.session._tasks_draft_retired_generation = g
        with patch(
            "imperium.pilot.reasoning._stream_local", side_effect=AssertionError("generic model invoked")
        ):
            reply = self.session.generate(text, g, e, t)
        self.assertEqual(reply["text"], studio_tasks_draft.STALE_DATE_QUESTION)
        self.assertIsNone(reply["action_id"])


if __name__ == "__main__":
    unittest.main()
