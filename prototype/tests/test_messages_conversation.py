import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute


class MessagesConversationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name).resolve() / "receipts.sqlite"
        self.route = MessagesRoute("imperium", "thread-a", "person-a")
        self.allowed = self.accepted = True
        self.authorization_error = False
        self.grant = "grant-1"
        self.prompts = []
        self.submissions = []
        self.complete_hook = lambda: None
        self.runtime = SimpleNamespace(complete=self.complete)
        self.worker = self.make_worker()

    def complete(self, prompt):
        self.prompts.append(json.loads(prompt.split("\n", 1)[1]))
        self.complete_hook()
        return SimpleNamespace(content='{"reply":"A local answer"}', elapsed_seconds=0.01)

    def submit(self, route, grant, event, text):
        self.assertEqual(grant, self.grant)
        self.submissions.append((route, event, text))
        return self.accepted

    def make_worker(self):
        return MessagesConversation(self.db, self.route, self.runtime,
                                    authorized=self.authorized,
                                    submit=self.submit)

    def authorized(self, route):
        if self.authorization_error:
            raise OSError("synthetic authorization unavailable")
        return self.grant if self.allowed and route == self.route else None

    def test_same_thread_followup_and_restart_deduplication(self):
        first = MessagesEvent(self.route, "a", "What is twelve?")
        second = MessagesEvent(self.route, "b", "What did I just ask?")
        self.assertEqual(self.worker.receive(first), "accepted")
        self.assertEqual(self.worker.receive(second), "accepted")
        self.assertEqual(self.prompts[1]["history"][0]["content"], first.text)
        self.assertEqual(self.submissions, [
            (self.route, "a", "A local answer"), (self.route, "b", "A local answer"),
        ])
        restarted = self.make_worker()
        self.assertEqual(restarted.receive(first), "duplicate")
        self.assertEqual(restarted.receive(MessagesEvent(self.route, "a", "Changed")), "event-conflict")
        self.assertEqual(len(self.prompts), 2)

    def test_wrong_route_and_revoked_consent_have_no_submission(self):
        foreign = MessagesRoute("imperium", "thread-a", "person-b")
        self.assertEqual(self.worker.receive(MessagesEvent(foreign, "a", "Hello")), "refused")
        self.assertEqual(self.prompts, [])
        self.complete_hook = lambda: setattr(self, "allowed", False)
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "a", "Hello")), "refused")
        self.assertEqual(self.submissions, [])
        self.allowed = True
        self.complete_hook = lambda: None
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", "Next")), "accepted")
        self.assertEqual(self.prompts[-1]["history"], [])

    def test_uncertain_submission_never_replays(self):
        self.accepted = False
        event = MessagesEvent(self.route, "a", "Hello")
        self.assertEqual(self.worker.receive(event), "outcome-unknown")
        self.assertEqual(self.make_worker().receive(event), "duplicate")
        self.assertEqual(len(self.submissions), 1)
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", "Next")), "outcome-unknown")
        self.assertEqual(self.prompts[-1]["history"], [])

    def test_replaced_grant_retires_in_flight_answer_and_context(self):
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "a", "First")), "accepted")
        self.complete_hook = lambda: setattr(self, "grant", "grant-2")
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", "Old grant")), "refused")
        self.assertEqual(len(self.submissions), 1)
        self.complete_hook = lambda: None
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "c", "New grant")), "accepted")
        self.assertEqual(self.prompts[-1]["history"], [])

    def test_public_database_refused(self):
        self.db.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "must be private"):
            self.make_worker()

    def test_authorization_error_retires_generated_but_unsent_context(self):
        self.complete_hook = lambda: setattr(self, "authorization_error", True)
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "a", "Unsent")), "refused")
        self.assertEqual(self.submissions, [])
        self.authorization_error = False
        self.complete_hook = lambda: None
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", "Next")), "accepted")
        self.assertEqual(self.prompts[-1]["history"], [])
