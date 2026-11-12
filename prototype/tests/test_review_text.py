"""Pure review-answer phrases. No store, model, or network."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.review_text import ReviewTextFault, parse


class _Str(str):
    pass


class ReviewTextTests(unittest.TestCase):
    def test_text_shape_utf8_and_json_blobs_are_refused(self):
        self._refuses(None, "title", "text")
        self._refuses(_Str("Essay"), "title", "text")
        self._refuses("  ", "title", "text")
        self._refuses("bad\x00title", "title", "text", hidden="bad")
        self._refuses("bad\ud800", "title", "text", hidden="bad")
        self._refuses("a" * 1025, "confirmation", "bounds")
        self.assertEqual(len(("é" * 512).encode("utf-8")), 1024)
        self._refuses("é" * 512, "confirmation", "phrase")
        self._refuses("é" * 513, "confirmation", "bounds")
        self._refuses("Essay", "priority", "field")
        self._refuses("cancel review", "nope", "field")
        blob = '{"human":{"signup":"confirmed"}}'
        self._refuses(blob, "signup", "json", hidden="confirmed")
        self._refuses("[" + "x" * 8 + "]", "title", "json")

    def test_roles_and_unknown_stay_closed(self):
        expected = {
            "assignment": "assignment-due",
            "assignment due": "assignment-due",
            "exam": "exam-sitting",
            "registration": "registration-deadline",
            "reply": "reply-needed",
            "action": "action-request",
            "action-request": "action-request",
        }
        for phrase, role in expected.items():
            self.assertEqual(parse(phrase, "role"), {"action": "patch", "human": {"role": role}})
        self._refuses("yes", "role", "phrase")
        self._refuses("unknown", "role", "phrase")
        self._refuses("Assignment and exam", "role", "phrase")

    def test_applicability_signup_and_bare_yes(self):
        self.assertEqual(parse("yes", "applicability")["human"], {"applicability": "applicable"})
        self.assertEqual(parse("applies", "applicability")["human"]["applicability"], "applicable")
        self.assertEqual(parse("conditional", "applicability")["human"]["applicability"], "contingent")
        self.assertEqual(parse("unknown", "applicability")["human"]["applicability"], "unknown")
        self.assertEqual(parse("not required", "signup")["human"]["signup"], "not-required")
        self.assertEqual(parse("pending", "signup")["human"]["signup"], "pending")
        self.assertEqual(parse("unknown", "signup")["human"]["signup"], "unknown")
        for phrase in ("confirmed", "already registered", "alreadyregistered", "signup confirmed"):
            self._refuses(phrase, "signup", "signup", hidden=phrase)
            self._refuses(phrase, "title", "signup", hidden=phrase)
        self._refuses("yes", "signup", "phrase")
        self._refuses("yes", "minutes", "phrase")
        self._refuses("yes please", "applicability", "phrase")

    def test_dates_instants_and_minutes_are_explicit(self):
        self.assertEqual(parse("instant", "time_form")["human"]["time_form"], "instant")
        self.assertEqual(parse("date", "time_form")["human"]["time_form"], "date")
        self.assertEqual(parse("unresolved", "time_form")["human"]["time_form"], "unresolved")
        self.assertEqual(parse("2030-12-08", "date")["human"]["date"], "2030-12-08")
        instant = "2030-12-08T15:00:00Z"
        offset = "2030-12-08T09:00:00-06:00"
        self.assertEqual(parse(instant, "earliest")["human"]["earliest"], instant)
        self.assertEqual(parse(offset, "deadline")["human"]["deadline"], offset)
        self._refuses("December 8", "date", "time")
        self._refuses("2030-02-31", "date", "time")
        self._refuses("2030-12-08T15:00:00", "start", "time")
        self._refuses("2030-12-08T15:00:00-00:00", "end", "time")
        self._refuses("unknown", "date", "time")
        self.assertIsNone(parse("unknown", "deadline")["human"]["deadline"])
        self._refuses("unknown", "earliest", "time")
        self.assertIsNone(parse("unknown", "minutes")["human"]["minutes"])
        self.assertEqual(parse("15", "minutes")["human"]["minutes"], 15)
        self.assertEqual(parse("2880", "minutes")["human"]["minutes"], 2880)
        self._refuses("0", "minutes", "bounds")
        self._refuses("2881", "minutes", "bounds")
        self._refuses("015", "minutes", "phrase")
        self.assertEqual(parse("15 minutes", "minutes")["human"]["minutes"],15)
        self._refuses("15 minutes confirm review", "minutes", "phrase")
        self.assertEqual(parse("exact time", "time_form")["human"]["time_form"],"instant")
        self.assertEqual(parse("date only", "time_form")["human"]["time_form"],"date")
        self.assertEqual(parse("no", "applicability"),{"action":"cancel"})
        self.assertEqual(parse("no", "signup")["human"]["signup"],"not-required")
        self.assertEqual(parse("other action", "role")["human"]["role"],"action-request")

    def test_title_bounds_and_whole_message_commands(self):
        self.assertEqual(parse("  Essay Draft  ", "title")["human"]["title"], "Essay Draft")
        self.assertEqual(parse("a" * 256, "title")["human"]["title"], "a" * 256)
        self._refuses("a" * 257, "title", "bounds")
        self._refuses("yes", "title", "phrase")
        self.assertEqual(parse(" cancel review ", "title"), {"action": "cancel"})
        self.assertEqual(parse("preview review", "role"), {"action": "preview"})
        self.assertEqual(parse("use suggested title and role", "signup"), {"action": "accept-labels"})
        self.assertEqual(parse("keep unresolved", "time_form"), {"action": "unresolved"})
        for phrase in ("confirm review", "save reviewed plan", "yes"):
            self.assertEqual(parse(phrase, "confirmation"), {"action": "confirm"})
            if phrase != "yes":
                self._refuses(phrase, "title", "phrase")
        self._refuses("confirm review now", "confirmation", "phrase")
        self._refuses("save reviewed plan and assignment", "confirmation", "phrase")
        self.assertNotIn("human", parse("yes", "confirmation"))

    def test_explicit_relation_commands_do_not_accept_labels_or_confirm(self):
        for field in ('title','applicability','confirmation'):
            self.assertEqual(parse('relate as BIO-exam',field),{'action':'patch','human':{'work_key':'BIO-exam'}})
            self.assertEqual(parse('clear relation',field),{'action':'patch','human':{'work_key':None}})
        self._refuses('relate as','title','phrase')
        self._refuses('relate as '+('a'*81),'confirmation','bounds')
        self._refuses('relate as x\ny','title','phrase')
        self.assertNotIn('confirm',parse('relate as confirm review','confirmation').values())

    def _refuses(self, text, field, reason, hidden=None):
        with self.assertRaises(ReviewTextFault) as caught:
            parse(text, field)
        self.assertEqual(caught.exception.reason, reason)
        self.assertEqual(str(caught.exception), reason)
        if hidden is not None:
            self.assertNotIn(hidden, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
