import hashlib
import json
import tempfile
import unittest
from unittest import mock

from imperium.broker import Broker, Rejected, database
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.source_answers import SourceAnswers


class SourceAnswerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.broker = Broker(self.temporary.name)
        self.broker.grant("selected", "source-fixture")
        self.source = "⭐ Notes\nThe café closes on Friday.\n".encode("utf-8")
        self.broker.register_source("selected:notes", self.source, "caller-v1", "selected")
        self.runtime = mock.Mock()
        self.runtime.complete.return_value = FixtureCompletion(json.dumps(
            {"answer": "Friday.", "quote": "café closes on Friday"}, ensure_ascii=False), 0.1)
        self.answers = SourceAnswers(self.broker, self.runtime)

    def test_complete_source_and_exact_utf8_quote_citation(self):
        answer = self.answers.answer("selected:notes", "When does the café close?")
        citation = answer["citation"]
        self.assertEqual(self.source[citation["start"]:citation["end"]].decode(), answer["quote"])
        self.assertEqual(citation["sha256"], hashlib.sha256(self.source).hexdigest())
        self.assertEqual(citation["revision"], "caller-v1")
        supplied = json.loads(self.runtime.complete.call_args.args[0].split("\n", 1)[1])
        self.assertEqual(supplied["source"], self.source.decode())
        self.assertNotIn("history", supplied)
        self.assertEqual(self.broker.effects(), [])

    def test_denied_source_never_reaches_predictor(self):
        self.broker.revoke("selected")
        with self.assertRaisesRegex(Rejected, "denied or stale"):
            self.answers.answer("selected:notes", "When?")
        self.runtime.complete.assert_not_called()
        self.broker.grant("selected", "source-fixture")
        with self.assertRaises(Rejected):
            self.answers.answer("selected:notes", "When?")
        self.runtime.complete.assert_not_called()

    def test_intervening_revoke_or_replacement_discards_model_answer(self):
        def revoke(_):
            self.broker.revoke("selected")
            return FixtureCompletion('{"answer":"Friday","quote":"Friday"}', 0.1)
        self.runtime.complete.side_effect = revoke
        with self.assertRaises(Rejected):
            self.answers.answer("selected:notes", "When?")
        self.broker.grant("selected", "source-fixture")
        self.broker.register_source("selected:notes", self.source, "caller-v2", "selected")
        def replace(_):
            self.broker.register_source("selected:notes", b"Now Tuesday.", "caller-v3", "selected")
            return FixtureCompletion('{"answer":"Friday","quote":"Friday"}', 0.1)
        self.runtime.complete.side_effect = replace
        with self.assertRaisesRegex(Rejected, "source changed"):
            self.answers.answer("selected:notes", "When?")

    def test_whole_context_limit_and_corrupt_source_refuse_before_inference(self):
        self.broker.register_source("selected:notes", b"x" * 5001, "large", "selected")
        with self.assertRaisesRegex(RuntimeFault, "complete-context"):
            self.answers.answer("selected:notes", "When?")
        self.runtime.complete.assert_not_called()
        with self.broker.ownership(), database(self.broker.task_path) as db:
            db.execute("UPDATE sources SET content=? WHERE id=?", (b"corrupt", "selected:notes"))
        with self.assertRaisesRegex(Rejected, "digest mismatch"):
            self.answers.answer("selected:notes", "When?")
        self.runtime.complete.assert_not_called()

    def test_unsupported_and_invented_quotes_do_not_publish_specific_claims(self):
        self.runtime.complete.return_value = FixtureCompletion(
            '{"answer":"The secret answer is Sunday","quote":null}', 0.1)
        answer = self.answers.answer("selected:notes", "When?")
        self.assertEqual(answer["status"], "insufficient-evidence")
        self.assertNotIn("Sunday", answer["answer"])
        self.runtime.complete.return_value = FixtureCompletion('{"answer":null,"quote":null}', 0.1)
        self.assertEqual(self.answers.answer("selected:notes", "When?")["status"], "insufficient-evidence")
        for quote in ("Sunday", ["Friday"], 42):
            self.runtime.complete.return_value = FixtureCompletion(json.dumps(
                {"answer": "invented", "quote": quote}), 0.1)
            with self.assertRaisesRegex(RuntimeFault, "quote-not-present"):
                self.answers.answer("selected:notes", "When?")

    def test_failed_model_call_rechecks_authority_before_publishing_reason(self):
        def revoke(_):
            self.broker.revoke("selected")
            raise RuntimeFault("model-unavailable")
        self.runtime.complete.side_effect = revoke
        with self.assertRaisesRegex(Rejected, "denied or stale"):
            self.answers.answer("selected:notes", "When?")
        self.broker.grant("selected", "source-fixture")
        self.broker.register_source("selected:notes", self.source, "v2", "selected")
        self.runtime.complete.side_effect = RuntimeFault("model-unavailable")
        with self.assertRaisesRegex(RuntimeFault, "model-unavailable"):
            self.answers.answer("selected:notes", "When?")

    def test_store_epoch_change_or_quarantine_invalidates_snapshot(self):
        snapshot = self.broker.source_snapshot("selected:notes")
        with self.broker.ownership(), database(self.broker.task_path) as db:
            db.execute("UPDATE meta SET value='different-test-epoch' WHERE key='epoch'")
        with self.assertRaisesRegex(Rejected, "source changed"):
            self.broker.validate_source_snapshot(snapshot)
        self.broker.quarantine_restore()
        self.runtime.complete.reset_mock()
        with self.assertRaisesRegex(Rejected, "restore-unconfirmed"):
            self.answers.answer("selected:notes", "When?")
        self.runtime.complete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
