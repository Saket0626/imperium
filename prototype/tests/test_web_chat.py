"""Real HTTP dispatch with a synthetic predictor, independent of model quality."""
import http.client
import json
import tempfile
import threading
import unittest
from unittest import mock

from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.web import create_server


class Predictor:
    def __init__(self):
        self.state = "stopped"
        self.requests = []
        self.starts = 0

    def status(self):
        return {"state": self.state}

    def start(self):
        self.starts += 1
        self.state = "ready"
        return self.status()

    def stop(self):
        self.state = "stopped"
        return self.status()

    def close(self):
        self.stop()

    def complete(self, prompt):
        if self.state != "ready":
            raise RuntimeFault("model-not-ready")
        self.requests.append(prompt)
        return FixtureCompletion('{"reply":"Synthetic response."}', 0.1)


class ChatHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.predictor = Predictor()
        with mock.patch("imperium.web.LocalRuntime", return_value=self.predictor):
            self.server = create_server(self.temporary.name, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()
        self.temporary.cleanup()
        self.assertFalse(self.thread.is_alive())

    def post(self, payload, token=None):
        port = self.server.bound_port
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            connection.request("POST", "/api", json.dumps(payload), {
                "Content-Type": "application/json",
                "Origin": "http://127.0.0.1:" + str(port),
                "Sec-Fetch-Site": "same-origin",
                "X-Imperium-Session": self.server.token if token is None else token,
            })
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode())
        finally:
            connection.close()

    def test_obligation_route_is_grant_checked_and_has_no_action_authority(self):
        complete = mock.Mock(return_value=FixtureCompletion(json.dumps({"candidates": [{
            "title": "Synthetic exam", "role": "exam-sitting", "time_text": "December 10 at 9 AM",
            "quote": "The accounting exam sits December 10 at 9 AM."}]}), .1))
        self.predictor.complete = complete
        self.assertEqual(self.post({"cmd": "load-obligation-fixture"})[1]["status"], "rejected")
        self.assertEqual(self.post({"cmd": "extract-obligations", "id": "fixture:obligations"})[1]["status"], "rejected")
        complete.assert_not_called()
        self.post({"cmd": "grant", "id": "obligations", "capability": "source-fixture"})
        self.post({"cmd": "load-obligation-fixture"})
        result = self.post({"cmd": "extract-obligations", "id": "fixture:obligations"})[1]
        self.assertEqual(result["status"], "candidates-only")
        self.assertFalse(result["candidates"][0]["schedule_eligible"])
        self.assertEqual(complete.call_args.kwargs, {"max_tokens": 512})
        self.assertEqual(self.server.companion._history, [])
        self.assertEqual(self.server.broker.effects(), [])
        self.assertEqual(self.predictor.starts, 0)
        self.post({"cmd": "revoke", "id": "obligations"})
        complete.reset_mock()
        self.assertEqual(self.post({"cmd": "extract-obligations", "id": "fixture:obligations"})[1]["status"], "rejected")
        complete.assert_not_called()
        self.assertEqual(self.post({"cmd": "extract-obligations", "id": "fixture:obligations", "url": "https://example.com"})[0], 400)

    def test_profile_http_lifecycle_does_not_regrant_on_open_or_use_model(self):
        body = {"cmd": "profile-author", "kind": "preference", "subject": "Study place",
                "text": "Synthetic quiet library", "valid_from": "2030-12-03",
                "valid_until": "2030-12-04", "supersedes": ""}
        self.assertEqual(self.post(body)[1]["status"], "rejected")
        first_grant = self.post({"cmd": "profile-open"})[1]
        first = self.post(body)[1]
        reopened = self.post({"cmd": "profile-open"})[1]
        self.assertEqual(first_grant["generation"], reopened["generation"])
        rows = self.post({"cmd": "profile-list", "as_of": "2030-12-03"})[1]["rows"]
        self.assertEqual(rows[0]["id"], first["id"])
        self.assertEqual(self.post({"cmd": "profile-list", "as_of": "2030-12-05"})[1]["rows"], [])
        second = self.post(dict(body, text="Synthetic updated preference", supersedes=first["id"]))[1]
        self.assertEqual(self.post({"cmd": "profile-list", "as_of": "2030-12-03"})[1]["rows"][0]["id"], second["id"])
        self.post({"cmd": "profile-forget", "id": second["id"]})
        self.assertEqual(self.post({"cmd": "profile-list", "as_of": "2030-12-03"})[1]["rows"], [])
        self.post(body)
        self.post({"cmd": "revoke", "id": "synthetic-profile"})
        self.post({"cmd": "profile-open"})
        self.assertEqual(self.post({"cmd": "profile-list", "as_of": "2030-12-03"})[1]["rows"], [])
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.predictor.requests, [])
        self.assertEqual(self.server.broker.recall(), [])
        self.assertEqual(self.server.broker.effects(), [])
        self.assertEqual(self.post(dict(body, host="other.invalid"))[0], 400)

    def test_no_implicit_start_no_grants_or_task_effects(self):
        self.assertEqual(self.post({"cmd": "model-status"})[1]["state"], "stopped")
        result = self.post({"cmd": "chat", "text": "hello"})[1]
        self.assertEqual(result["reason"], "model-not-ready")
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.server.broker.effects(), [])
        metadata = self.server.broker.inspect_state()
        self.assertEqual(metadata["grants"], [])
        self.assertEqual(metadata["tasks"], [])

    def test_profile_lookup_quotes_goals_without_tracking_completion_or_history(self):
        lookup = {"cmd": "profile-find", "question": "How many submissions?", "as_of": "2030-12-03"}
        with mock.patch.object(self.predictor, "complete") as complete:
            self.assertEqual(self.post(lookup)[1]["status"], "insufficient-evidence")
            complete.assert_not_called()
        self.post({"cmd": "profile-open"})
        row = self.post({"cmd": "profile-author", "kind": "goal", "subject": "Applications",
                         "text": "No submissions are confirmed.", "valid_from": "", "valid_until": "", "supersedes": ""})[1]
        with mock.patch.object(self.predictor, "complete", return_value=FixtureCompletion(
                json.dumps({"used_ids": [row["id"]]}), .1)) as complete:
            result = self.post(lookup)[1]
            self.assertEqual(result["status"], "profile-records-selected")
            self.assertEqual(result["answer"], "Saved goal (completion is not tracked) — Applications: No submissions are confirmed.")
            self.assertEqual(complete.call_args.kwargs, {"max_tokens": 512})
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.server.companion._history, [])
        self.assertEqual(self.server.broker.effects(), [])
        self.assertEqual(self.post(dict(lookup, host="other.invalid"))[0], 400)
        self.assertEqual(self.post(lookup, token="wrong")[0], 403)

    def test_profile_lookup_discards_success_and_fault_after_revoke(self):
        for failure in (False, True):
            with self.subTest(failure=failure):
                self.post({"cmd": "profile-open"})
                row = self.post({"cmd": "profile-author", "kind": "preference", "subject": "Study",
                                 "text": "Synthetic library", "valid_from": "", "valid_until": "", "supersedes": ""})[1]
                def complete(*args, **kwargs):
                    self.server.broker.revoke("synthetic-profile")
                    if failure:
                        raise RuntimeFault("model-private-error")
                    return FixtureCompletion(json.dumps({"used_ids": [row["id"]]}), .1)
                with mock.patch.object(self.predictor, "complete", side_effect=complete):
                    result = self.post({"cmd": "profile-find", "question": "Where?", "as_of": "2030-12-03"})[1]
                self.assertEqual(result["status"], "rejected")
                self.assertNotIn("answer", result)
                self.assertNotIn("model-private-error", json.dumps(result))

    def test_chat_clear_and_stop_are_separate_from_broker_memory(self):
        self.post({"cmd": "model-start"})
        self.assertEqual(self.post({"cmd": "chat", "text": "synthetic one"})[1]["status"], "answered")
        self.post({"cmd": "chat", "text": "synthetic two"})
        second = json.loads(self.predictor.requests[-1].split("\n", 1)[1])
        self.assertEqual(len(second["history"]), 2)
        self.assertEqual(self.post({"cmd": "chat-clear"})[1], {"status": "cleared"})
        self.post({"cmd": "chat", "text": "synthetic three"})
        after_clear = json.loads(self.predictor.requests[-1].split("\n", 1)[1])
        self.assertEqual(after_clear["history"], [])
        self.post({"cmd": "model-stop"})
        self.assertEqual(self.server.companion._history, [])
        self.assertEqual(self.post({"cmd": "chat", "text": "stopped"})[1]["reason"], "model-not-ready")
        self.assertEqual(self.server.broker.effects(), [])

    def test_new_runtime_commands_obey_existing_session_and_closed_fields(self):
        status, _ = self.post({"cmd": "model-start"}, token="wrong")
        self.assertEqual(status, 403)
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.post({"cmd": "model-start", "url": "https://example.com"})[0], 400)
        self.assertEqual(self.post({"cmd": "chat", "text": "hello", "tool": "shell"})[0], 400)
        self.assertEqual(self.predictor.requests, [])


    def test_source_answers_require_current_grant_and_return_evidence_over_http(self):
        request = {"cmd": "ask-source", "id": "fixture:syllabus", "question": "What is due?"}
        denied = self.post(request)[1]
        self.assertEqual(denied["status"], "rejected")
        self.assertEqual(self.predictor.requests, [])
        self.post({"cmd": "grant", "id": "syllabus", "capability": "source-fixture"})
        self.post({"cmd": "load-syllabus"})
        source = self.server.broker.source_snapshot("fixture:syllabus")
        quote = source.content.decode("utf-8").splitlines()[0]
        with mock.patch.object(self.predictor, "complete", return_value=FixtureCompletion(
                json.dumps({"answer": "Synthetic source answer.", "quote": quote}), 0.1)) as complete:
            answer = self.post(request)[1]
            self.assertEqual(answer["status"], "answered-from-source")
            self.assertEqual(answer["citation"]["sha256"], source.sha256)
            self.assertEqual(answer["citation"]["offset_basis"], "utf8-bytes")
            self.post({"cmd": "revoke", "id": "syllabus"})
            self.assertEqual(self.post(request)[1]["status"], "rejected")
            self.assertEqual(complete.call_count, 1)
        self.assertEqual(self.server.companion._history, [])
        self.assertEqual(self.server.broker.effects(), [])
        self.assertEqual(self.post(dict(request, destination="https://example.com"))[0], 400)


    def test_day_fixture_is_authorized_proposal_without_model_or_actions(self):
        request = {"cmd": "plan-day", "id": "fixture:day"}
        self.assertEqual(self.post(request)[1]["status"], "rejected")
        self.post({"cmd": "grant", "id": "day", "capability": "source-fixture"})
        self.assertEqual(self.post({"cmd": "load-day-fixture"})[1]["source"], "fixture:day")
        plan = self.post(request)[1]
        self.assertEqual(plan["authority"], "proposal-only")
        self.assertFalse(plan["feasible_day"])
        unmet = {row["id"]: row["remaining_minutes"] for row in plan["unmet"]}
        self.assertEqual(unmet["synthetic-essay"], 100)
        self.assertEqual(unmet["synthetic-internship-goal"], 450)
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.predictor.requests, [])
        self.assertEqual(self.server.broker.effects(), [])
        self.post({"cmd": "revoke", "id": "day"})
        self.assertEqual(self.post(request)[1]["status"], "rejected")
        self.assertEqual(self.post(dict(request, path="/private"))[0], 400)


if __name__ == "__main__":
    unittest.main()
