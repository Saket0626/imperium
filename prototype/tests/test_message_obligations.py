"""Mock completion against one disposable selected-message snapshot."""

from __future__ import annotations

import base64
import json
import tempfile
import unittest
import uuid
from unittest.mock import Mock

from imperium.broker import Broker, Rejected
from imperium.gmail_citation import validate_gmail_citation
from imperium.local_model import FixtureCompletion
from imperium.message_obligations import MessageObligations
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import SelectedUploads


_WITHHELD = ("SECRET-SNIPPET", "secret@school.test", "SECRET-SUBJECT", "SECRET-HTML", "SECRET-PDF")
_CANDIDATE = {
    "title", "role", "role_status", "human_role", "time_text", "quote",
    "part_path", "state", "schedule_eligible", "citation",
}
_RESULT = {
    "status", "candidates", "citations", "body_evidence", "coverage",
    "evidence_status", "elapsed_seconds", "authority", "source_evidence",
    "history_scope",
}
_ABSENT = {
    "signup", "deadline", "enrollment", "authenticity", "parsed_time",
    "date_relation", "applicability", "schedule",
}


def _b64(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _plain(text, part_id="0"):
    raw = text.encode("utf-8")
    return {
        "partId": part_id,
        "mimeType": "text/plain",
        "filename": "",
        "body": {"data": _b64(raw), "size": len(raw)},
        "headers": [
            {"name": "Content-Type", "value": "text/plain; charset=UTF-8"},
            {"name": "Subject", "value": "SECRET-SUBJECT"},
            {"name": "From", "value": "Teacher <secret@school.test>"},
            {"name": "Date", "value": "Mon, 1 Jan 2024 00:00:00 +0000"},
        ],
    }


def _resource(payload, **extra):
    message = {
        "id": "msg-1",
        "threadId": "thread-1",
        "internalDate": "1710000000000",
        "snippet": "SECRET-SNIPPET",
        "payload": payload,
    }
    message.update(extra)
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _chunks(content):
    chunks = []
    start = 0
    while start < len(content):
        end = min(start + 1024, len(content))
        piece = content[start:end]
        while piece:
            try:
                text = piece.decode("utf-8")
                break
            except UnicodeDecodeError:
                piece = piece[:-1]
        chunks.append(text)
        start += len(piece)
    return chunks


class MessageObligationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name)
        self.runtime = Mock()
        self.extractor = MessageObligations(self.broker, self.runtime)
        self.body = "Reply café by Friday."
        self.source_id, self.grant_id = self._admit(_resource(_plain(self.body)))
        self.reply([self._row("Reply", "reply-needed", "Friday", "Reply café by Friday.", "payload")])

    def _admit(self, content):
        identity = str(uuid.uuid4())
        receipt = SelectedUploads(self.broker, "message").admit(
            identity, "note.json", _chunks(content), True, True)
        return receipt["source_id"], receipt["grant_id"]

    def _row(self, title, role, time_text, quote, part_path):
        return {
            "title": title, "role": role, "time_text": time_text,
            "quote": quote, "part_path": part_path,
        }

    def reply(self, rows):
        self.runtime.complete.return_value = FixtureCompletion(
            json.dumps({"candidates": rows}), 0.1)
        self.runtime.complete.side_effect = None

    def test_unicode_quote_uses_part_bytes_and_leaves_human_role_unset(self):
        before = self.broker.source_snapshot(self.source_id)
        result = self.extractor.extract(self.source_id)
        after = self.broker.source_snapshot(self.source_id)
        self.assertEqual(before, after)
        self.assertEqual(self.broker.effects(), [])
        self.assertEqual(self.broker.recall(), [])
        self.assertEqual(set(result), _RESULT)
        self.assertEqual(result["status"], "candidates-only")
        self.assertEqual(result["authority"], "candidates-only")
        self.assertEqual(result["elapsed_seconds"], 0.1)
        self.assertEqual(result["body_evidence"], [{"part_path": "payload", "text": self.body}])
        self.assertIn("may omit", result["coverage"])
        row = result["candidates"][0]
        self.assertEqual(set(row), _CANDIDATE)
        self.assertEqual(row["quote"], "Reply café by Friday.")
        self.assertEqual(row["time_text"], "Friday")
        self.assertEqual(row["role_status"], "unverified")
        self.assertIsNone(row["human_role"])
        self.assertFalse(row["schedule_eligible"])
        self.assertEqual(row["state"], "candidate")
        self.assertTrue(_ABSENT.isdisjoint(row))
        self.assertTrue(_ABSENT.isdisjoint(result))
        citation = row["citation"]
        self.assertEqual(citation["quote_end"] - citation["quote_start"], len(row["quote"].encode("utf-8")))
        self.assertEqual(citation["part_path"], "payload")
        self.assertNotEqual(citation["part_path"], "0")
        verified = validate_gmail_citation(after, citation, row["quote"])
        self.assertEqual(verified["status"], "gmail-citation")
        self.assertEqual(result["citations"], [citation])
        prompt = self.runtime.complete.call_args.args[0]
        supplied = json.loads(prompt.split("\n", 1)[1])
        self.assertEqual(supplied, {"parts": result["body_evidence"]})
        for secret in _WITHHELD + ("1710000000000", "Mon, 1 Jan 2024 00:00:00 +0000"):
            self.assertNotIn(secret, prompt)
            self.assertNotIn(secret, json.dumps(result))
        self.assertLess(len(json.dumps(result)), 4000)

    def test_quoted_condition_keeps_marker_without_signup_or_parsed_time(self):
        text = "Earlier note\n> If you are enrolled, reply by Friday\n"
        source_id, _grant = self._admit(_resource(_plain(text)))
        quote = "> If you are enrolled, reply by Friday"
        self.reply([self._row("Reply", "reply-needed", "Friday", quote, "payload")])
        result = self.extractor.extract(source_id)
        row = result["candidates"][0]
        self.assertEqual(row["quote"], quote)
        self.assertTrue(row["quote"].startswith(">"))
        self.assertEqual(row["time_text"], "Friday")
        self.assertIsNone(row["human_role"])
        self.assertFalse(row["schedule_eligible"])
        self.assertIsNone(row.get("parsed_time"))
        self.assertNotIn("signup", row)
        verified = validate_gmail_citation(
            self.broker.source_snapshot(source_id), row["citation"], quote)
        self.assertEqual(verified["quote"], quote)

    def test_snippet_missing_path_and_api_part_id_refuse(self):
        self.reply([self._row("Snippet", "action-request", None, "SECRET-SNIPPET", "payload")])
        with self.assertRaisesRegex(RuntimeFault, "quote-not-present"):
            self.extractor.extract(self.source_id)
        self.reply([self._row("Missing", "action-request", None, "Friday", "payload/9")])
        with self.assertRaisesRegex(RuntimeFault, "part-path"):
            self.extractor.extract(self.source_id)
        self.reply([self._row("Part id", "action-request", None, "Friday", "0")])
        with self.assertRaisesRegex(RuntimeFault, "part-path"):
            self.extractor.extract(self.source_id)

    def test_partial_html_and_attachment_do_not_call_the_model(self):
        html = {
            "partId": "1",
            "mimeType": "text/html",
            "filename": "",
            "body": {"data": _b64(b"<p>SECRET-HTML</p>"), "size": len(b"<p>SECRET-HTML</p>")},
        }
        mixed = {
            "mimeType": "multipart/mixed", "filename": "", "body": {},
            "parts": [_plain(self.body, "0"), html],
        }
        source_id, _grant = self._admit(_resource(mixed))
        self.runtime.complete.reset_mock()
        with self.assertRaisesRegex(RuntimeFault, "message-coverage"):
            self.extractor.extract(source_id)
        attached = {
            "mimeType": "multipart/mixed", "filename": "", "body": {},
            "parts": [
                _plain(self.body, "0"),
                {"partId": "1", "mimeType": "application/pdf", "filename": "sheet.pdf",
                 "body": {"attachmentId": "SECRET-PDF", "size": 4}},
            ],
        }
        attached_id, _grant = self._admit(_resource(attached))
        with self.assertRaisesRegex(RuntimeFault, "message-coverage"):
            self.extractor.extract(attached_id)
        self.runtime.complete.assert_not_called()

    def test_revoke_during_completion_discards_the_reply(self):
        def busy(_prompt, **_kwargs):
            raise RuntimeFault("model-busy")

        current = self.broker.source_snapshot(self.source_id)
        self.runtime.complete.side_effect = busy
        with self.assertRaisesRegex(RuntimeFault, "model-busy"):
            self.extractor.extract(self.source_id)
        self.assertEqual(self.broker.source_snapshot(self.source_id), current)

        def revoke(_prompt, **_kwargs):
            self.broker.revoke(self.grant_id)
            return FixtureCompletion(json.dumps({"candidates": []}), 0.1)

        self.runtime.complete.side_effect = revoke
        with self.assertRaises(Rejected):
            self.extractor.extract(self.source_id)
        self.assertEqual(self.broker.effects(), [])

        source_id, grant_id = self._admit(_resource(_plain(self.body)))

        def fail_after_revoke(_prompt, **_kwargs):
            self.broker.revoke(grant_id)
            raise RuntimeFault("model-busy")

        self.runtime.complete.side_effect = fail_after_revoke
        with self.assertRaises(Rejected):
            self.extractor.extract(source_id)

    def test_bounds_schema_and_duplicate_quotes(self):
        allowed = "A" * 4990 + "UNIQUE-END"
        allowed_id, _grant = self._admit(_resource(_plain(allowed)))
        self.reply([self._row("End", "action-request", None, "UNIQUE-END", "payload")])
        allowed_result = self.extractor.extract(allowed_id)
        self.assertEqual(allowed_result["candidates"][0]["quote"], "UNIQUE-END")
        self.assertEqual(len(allowed_result["body_evidence"][0]["text"].encode("utf-8")), 5000)

        self.runtime.complete.reset_mock()
        oversized_id, _grant = self._admit(_resource(_plain("B" * 5001)))
        with self.assertRaisesRegex(RuntimeFault, "too-large"):
            self.extractor.extract(oversized_id)
        escaped_id, _grant = self._admit(_resource(_plain('"' * 4200)))
        with self.assertRaisesRegex(RuntimeFault, "too-large"):
            self.extractor.extract(escaped_id)
        self.runtime.complete.assert_not_called()

        self.reply([])
        empty = self.extractor.extract(self.source_id)
        self.assertEqual(empty["candidates"], [])
        self.assertEqual(empty["status"], "candidates-only")
        self.assertIn("may omit", empty["coverage"])

        for change in (
            {"quote": "not in the part"},
            {"time_text": "Monday"},
            {"role": "confirmed-signup"},
            {"title": "\ud800"},
            {"part_path": "payload", "extra": True},
        ):
            self.reply([dict(self._row("Reply", "reply-needed", "Friday", self.body, "payload"), **change)])
            with self.assertRaises(RuntimeFault):
                self.extractor.extract(self.source_id)
        self.reply([self._row("Reply", "reply-needed", "Friday", self.body, "payload")] * 2)
        with self.assertRaisesRegex(RuntimeFault, "duplicate"):
            self.extractor.extract(self.source_id)
        self.reply([self._row("Reply", "reply-needed", "Friday", self.body, "payload")] * 7)
        with self.assertRaisesRegex(RuntimeFault, "obligation-reply-format"):
            self.extractor.extract(self.source_id)

        repeated = "Reply by Friday. Reply by Friday."
        repeated_id, _grant = self._admit(_resource(_plain(repeated)))
        self.reply([self._row("Reply", "reply-needed", "Friday", "Reply by Friday.", "payload")])
        with self.assertRaisesRegex(RuntimeFault, "quote-ambiguous"):
            self.extractor.extract(repeated_id)

        sentence = "Same sentence here."
        paired = {
            "mimeType": "multipart/mixed", "filename": "", "body": {},
            "parts": [_plain(sentence, "0"), _plain(sentence, "1")],
        }
        paired_id, _grant = self._admit(_resource(paired))
        self.reply([
            self._row("Left", "reply-needed", None, sentence, "payload/0"),
            self._row("Right", "action-request", None, sentence, "payload/1"),
        ])
        paired_result = self.extractor.extract(paired_id)
        self.assertEqual(
            [row["part_path"] for row in paired_result["candidates"]],
            ["payload/0", "payload/1"])
        snapshot = self.broker.source_snapshot(paired_id)
        for row in paired_result["candidates"]:
            self.assertIsNone(row["human_role"])
            self.assertEqual(
                validate_gmail_citation(snapshot, row["citation"], sentence)["status"],
                "gmail-citation")

        self.broker.grant("note", "source-fixture")
        self.broker.register_source("fixture:note", b"hello", "v1", "note")
        self.runtime.complete.reset_mock()
        with self.assertRaisesRegex(RuntimeFault, "message-revision"):
            self.extractor.extract("fixture:note")
        self.runtime.complete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
