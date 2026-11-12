"""Whole-part selection adversaries with a disposable broker and fake model."""
import json
import unittest
from unittest.mock import Mock

from imperium.broker import Rejected
from imperium.gmail_citation import validate_gmail_citation
from imperium.local_model import FixtureCompletion
from imperium.message_evidence_selection import MessageEvidenceSelection, PROFILE
from imperium.runtime import RuntimeFault
from tests import test_message_obligations as fixtures


class EvidenceSelectionTests(unittest.TestCase):
    setUp = fixtures.MessageObligationTests.setUp
    _admit = fixtures.MessageObligationTests._admit
    _row = fixtures.MessageObligationTests._row
    reply = fixtures.MessageObligationTests.reply

    def select(self, rows):
        self.runtime.complete.side_effect = None
        self.runtime.complete.return_value = FixtureCompletion(
            json.dumps({"candidates": rows}), .1)

    def extract(self, source_id=None):
        return MessageEvidenceSelection(self.broker, self.runtime).extract(source_id or self.source_id)

    def test_whole_condition_and_utf8_citation_owned_by_host(self):
        body = "Earlier context: café practical.\nIf enrolled,\nreply by Friday at 5 pm local time.\n"
        source, _ = self._admit(fixtures._resource(fixtures._plain(body)))
        self.select([{"title": "Reply about café practical", "role": "reply-needed", "evidence_id": "u0"}])
        result = self.extract(source)
        row = result["candidates"][0]
        self.assertEqual(result["selection_profile"], PROFILE)
        self.assertEqual(row["quote"], body)
        self.assertIsNone(row["time_text"])
        self.assertIsNone(row["human_role"])
        self.assertFalse(row["schedule_eligible"])
        self.assertEqual(row["citation"]["quote_start"], 0)
        self.assertEqual(row["citation"]["quote_end"], len(body.encode()))
        verified = validate_gmail_citation(self.broker.source_snapshot(source), row["citation"], body)
        self.assertEqual(verified["status"], "gmail-citation")
        supplied = json.loads(self.runtime.complete.call_args.args[0].split("\n", 1)[1])
        self.assertEqual(supplied, {"units": [{"evidence_id": "u0", "text": body}]})
        self.assertEqual(self.broker.effects(), [])
        self.assertEqual(self.broker.recall(), [])
        for secret in fixtures._WITHHELD:
            self.assertNotIn(secret, self.runtime.complete.call_args.args[0])

    def test_unknown_reference_and_model_copied_text_refuse(self):
        baseline = {"title": "Reply", "role": "reply-needed", "evidence_id": "u0"}
        for changed in ({"evidence_id": "u1"}, {"evidence_id": 0},
                        {"quote": "> Reply by Friday"}, {"time_text": "Friday"},
                        {"part_path": "payload"}, {"title": "\ud800"},
                        {"role": "confirmed-enrollment"}):
            self.select([dict(baseline, **changed)])
            with self.assertRaises(RuntimeFault):
                self.extract()
        self.select([baseline, baseline])
        with self.assertRaisesRegex(RuntimeFault, "duplicate"):
            self.extract()
        self.select([baseline, dict(baseline, title=" REPLY ")])
        with self.assertRaisesRegex(RuntimeFault, "duplicate"):
            self.extract()

    def test_two_same_role_tasks_keep_whole_evidence_and_separate_unverified_labels(self):
        body = "If enrolled, reply about boats by Friday.\nIf assigned, reply about lab by Monday."
        source, _ = self._admit(fixtures._resource(fixtures._plain(body)))
        self.select([{"title": "Reply about boats", "role": "reply-needed", "evidence_id": "u0"},
                     {"title": "Reply about lab", "role": "reply-needed", "evidence_id": "u0"}])
        result = self.extract(source)
        self.assertEqual(len(result['candidates']), 2)
        first, second = result['candidates']
        self.assertEqual(first['citation'], second['citation'])
        self.assertEqual(first['quote'], body)
        self.assertEqual(second['quote'], body)
        self.assertNotEqual(first['title'], second['title'])
        for row in (first, second):
            self.assertIsNone(row['human_role'])
            self.assertIsNone(row['time_text'])
            self.assertFalse(row['schedule_eligible'])
        self.assertIn('distinct-task interpretation unverified', result['evidence_status'])
        self.assertEqual(self.broker.effects(), [])

    def test_full_part_bound_refuses_before_inference_without_splitting(self):
        allowed, _ = self._admit(fixtures._resource(fixtures._plain("é" * 384)))
        self.select([{"title": "Read", "role": "action-request", "evidence_id": "u0"}])
        self.assertEqual(len(self.extract(allowed)["candidates"][0]["quote"].encode()), 768)
        self.runtime.complete.reset_mock()
        for body in ("é" * 384 + "!", "Condition\n" + "x" * 770 + "\nreply Friday"):
            source, _ = self._admit(fixtures._resource(fixtures._plain(body)))
            with self.assertRaisesRegex(RuntimeFault, "whole-part-too-large"):
                self.extract(source)
        self.runtime.complete.assert_not_called()

    def test_duplicate_part_text_is_bound_to_selected_path(self):
        body = "If enrolled, reply by Friday."
        source, _ = self._admit(fixtures._resource({"mimeType": "multipart/mixed", "filename": "",
            "body": {}, "parts": [fixtures._plain(body, "0"), fixtures._plain(body, "1")]}))
        self.select([{"title": "Right reply", "role": "reply-needed", "evidence_id": "u1"}])
        row = self.extract(source)["candidates"][0]
        self.assertEqual(row["part_path"], "payload/1")
        self.assertEqual(row["quote"], body)

    def test_same_unit_distinct_roles_and_empty_result_are_not_admission(self):
        self.select([{"title": "Practical", "role": "exam-sitting", "evidence_id": "u0"},
                     {"title": "Signup", "role": "registration-deadline", "evidence_id": "u0"}])
        rows = self.extract()["candidates"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["citation"], rows[1]["citation"])
        self.select([])
        self.assertEqual(self.extract()["candidates"], [])
        self.assertEqual(self.broker.effects(), [])

    def test_revoke_success_and_error_both_discard(self):
        def revoke(_prompt, **_kwargs):
            self.broker.revoke(self.grant_id)
            return FixtureCompletion('{"candidates":[]}', .1)
        self.runtime.complete.side_effect = revoke
        with self.assertRaises(Rejected):
            self.extract()
        source, grant = self._admit(fixtures._resource(fixtures._plain(self.body)))
        def fail(_prompt, **_kwargs):
            self.broker.revoke(grant)
            raise RuntimeFault("model-busy")
        self.runtime.complete.side_effect = fail
        with self.assertRaises(Rejected):
            self.extract(source)

    def test_incomplete_mime_refuses_before_inference(self):
        source, _ = self._admit(fixtures._resource({"mimeType": "multipart/mixed", "filename": "",
            "body": {}, "parts": [fixtures._plain(self.body), {"mimeType": "text/html", "filename": "",
            "body": {"data": fixtures._b64(b"<p>unread</p>"), "size": 13}}]}))
        self.runtime.complete.reset_mock()
        with self.assertRaisesRegex(RuntimeFault, "message-coverage"):
            self.extract(source)
        self.runtime.complete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
