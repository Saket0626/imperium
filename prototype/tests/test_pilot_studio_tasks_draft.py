"""Closed model drafting mode and authenticated inert-to-reviewed task workflow."""

import json
import unittest
from unittest.mock import patch

from imperium.pilot import local_review, tasks_create_admission as fence
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_tasks_create_provider import NAMESPACE
from imperium.pilot.reasoning import ChatReasoner
import test_pilot_tasks_create_workflow as workflow
from test_pilot_google_tasks_create import ACCOUNT, ARGS, TASK
from test_pilot_reasoning import Response, Session

TEXT = "Create a Google task to call Mia about the prototype due 2027-02-03."
DRAFT = {"title": "Call Mia about the prototype", "due_date": "2027-02-03"}


class DraftReasonerTests(unittest.TestCase):
    def setUp(self):
        self.response = Response({"title": DRAFT["title"]})
        self.http = Session(self.response)
        self.reasoner = ChatReasoner(
            "http://127.0.0.1:8080/v1/chat/completions", "vance-local", session=self.http
        )
        self.args = {
            "history": [{"role": "user", "content": TEXT}],
            "memories": [],
            "capabilities": {},
            "now": "2026-11-29T08:00:00Z",
            "timezone": "America/Chicago",
            "channel": "voice",
            "conversation_mode": "tasks-draft",
        }

    def test_exact_schema_no_tools_no_prior_context(self):
        result, usage = self.reasoner.respond(**self.args)
        self.assertEqual(result, {"reply": "Editable task wording.", "action": None, "tasks_draft": DRAFT})
        self.assertEqual(usage["total_tokens"], 17)
        self.assertEqual(len(self.http.calls), 1)
        sent = self.http.calls[0][1]["json"]
        self.assertEqual(sent["response_format"]["json_schema"]["name"], "vance_tasks_draft")
        schema = sent["response_format"]["json_schema"]["schema"]
        self.assertEqual(set(schema["properties"]), {"title"})
        self.assertEqual(sent["messages"][-1], {"role": "user", "content": TEXT})
        self.assertEqual(len(sent["messages"]), 2)
        self.assertNotIn("tasklist_id", json.dumps(sent))
        self.assertTrue(self.response.closed)

    def test_wrong_action_list_or_date_refused(self):
        for result in (
            {"title": DRAFT["title"], "tasklist_id": "bad"},
            {"title": DRAFT["title"], "due_date": "2027-02-04"},
            {"title": DRAFT["title"], "action": {"name": "tasks.task.create", "arguments": {}}},
            {"title": "\u0000"},
        ):
            with self.subTest(result=result):
                self.http.response = Response(result)
                with self.assertRaises(ProviderError):
                    self.reasoner.respond(**self.args)
        self.assertEqual(len(self.http.calls), 4)

    def test_no_remote_or_non_owner_scope_and_no_memory(self):
        for overrides in (
            {"channel": "sms"},
            {"memories": [{"name": "private", "content": "do not send"}]},
            {"capabilities": {"tasks.task.create": {}}},
            {"history": self.args["history"] * 2},
            {"history": [{"role": "user", "content": "Read my Google Tasks"}]},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(ProviderError):
                    self.reasoner.respond(**(self.args | overrides))
        self.assertFalse(self.http.calls)
        remote = ChatReasoner("https://fixture.invalid/v1/chat/completions", "remote", session=self.http)
        with self.assertRaises(ProviderError):
            remote.respond(**self.args)
        self.assertFalse(self.http.calls)


class DraftWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.f = workflow.TasksCreateWorkflow()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.store = self.f.store
        self.f.pilot.reasoner = ChatReasoner("http://127.0.0.1:8199/v1/chat/completions", "vance-local")
        self.f.pilot.daily_model_calls = 20
        self.addCleanup(self.f.pilot.reasoner.close)

    def turn(self, text):
        g, e, t = self.f.session.begin(text)
        return self.f.session.generate(text, g, e, t)

    def count(self, kind):
        with self.store.read_db() as db:
            return db.execute("SELECT count(*) FROM tasks WHERE kind=?", (kind,)).fetchone()[0]

    def test_model_draft_inert_then_user_changed_exact_review_single_post(self):
        with patch(
            "imperium.pilot.reasoning._stream_local",
            return_value=Response({"title": DRAFT["title"]}),
        ) as llm:
            reply = self.turn(TEXT)
        self.assertEqual(llm.call_count, 1)
        self.assertEqual(reply["tasks_create_draft"], DRAFT | {"scope": 0, "generation": reply["generation"]})
        self.assertIsNone(reply["action_id"])
        self.assertNotIn("I created", reply["text"])
        self.assertNotIn(DRAFT["title"], json.dumps(reply["timing"]))
        self.assertEqual(self.count("action"), 0)
        self.assertEqual(self.f.provider.calls, [])
        self.assertIsNone(self.f.session._tasks_draft_preview)
        # Literal title may be corrected; the model never supplied a list or authority.
        edited = ARGS | {"title": "Call Mia about the revised prototype"}
        action = self.f.propose(edited)
        self.f.approve(action)
        with self.f.provider.server():
            self.assertTrue(local_review.run_approved(self.f.pilot, ACCOUNT, action))
            self.assertEqual(self.f.provider.methods().count("POST"), 1)
            self.assertEqual(self.f.provider.created[TASK]["title"], edited["title"])
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.count("action"), 1)
        self.assertEqual(self.count("sms"), 0)
        self.assertNotIn(DRAFT["title"], json.dumps(self.store.history(ACCOUNT, for_reasoning=True)))

    def test_null_or_extra_model_question_cannot_claim_completion(self):
        with patch("imperium.pilot.reasoning._stream_local", return_value=Response({"title": None})):
            reply = self.turn(TEXT)
        self.assertNotIn("tasks_create_draft", reply)
        self.assertEqual(reply["text"], "What exact task wording would you like me to draft?")
        for text in ("Your task was created successfully; does that work?", "Should I use your Work list?"):
            with patch(
                "imperium.pilot.reasoning._stream_local",
                return_value=Response({"title": None, "reply": text}),
            ):
                reply = self.turn(TEXT)
            self.assertNotIn("tasks_create_draft", reply)
            self.assertNotIn(text, reply["text"])
            self.assertIn("nothing was created", reply["text"])
        self.assertEqual(self.count("action"), 0)
        self.assertEqual(self.f.provider.calls, [])

    def test_ambiguous_date_no_model_no_proposal(self):
        with patch(
            "imperium.pilot.reasoning._stream_local",
            side_effect=AssertionError("ambiguous date must not infer"),
        ) as llm:
            reply = self.turn("Create a Google task to call Mia next Friday at 2:30 PM.")
        self.assertNotIn("tasks_create_draft", reply)
        self.assertIn("calendar date", reply["text"])
        self.assertFalse(llm.called)
        self.assertEqual(self.count("action"), 0)

    def test_invalid_model_and_expired_or_revoked_draft_fail_closed(self):
        with patch(
            "imperium.pilot.reasoning._stream_local",
            return_value=Response({"title": DRAFT["title"], "due_date": "2027-02-04"}),
        ):
            reply = self.turn(TEXT)
        self.assertNotIn("tasks_create_draft", reply)
        self.assertIn("nothing was created", reply["text"])

        def revoked(*a, **k):
            state = fence.current_fence(self.store, ACCOUNT)
            fence.apply_change(
                self.store,
                NAMESPACE,
                ACCOUNT,
                state.admission_epoch,
                state.revision + 1,
                "revoked",
                expected_owner_epoch=state.owner_epoch,
            )
            return Response({"title": DRAFT["title"]})

        with patch("imperium.pilot.reasoning._stream_local", side_effect=revoked):
            try:
                reply = self.turn(TEXT)
            except ProviderError:
                pass
            else:
                self.assertNotIn("tasks_create_draft", reply)
        self.assertIsNone(self.f.session._tasks_draft_preview)
        self.assertEqual(self.count("action"), 0)
        self.assertEqual(self.f.provider.calls, [])


if __name__ == "__main__":
    unittest.main()
