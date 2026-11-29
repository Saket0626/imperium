"""Closed, inert model Tasks draft selection/date/output contract."""

import unittest

from imperium.pilot import tasks_draft as draft
from imperium.pilot.contracts import ProviderError


NOW = "2026-11-29T03:30:00+00:00"  # previous evening in Chicago
ZONE = "America/Chicago"


def select(text, *, now=NOW, timezone=ZONE):
    return draft.select(text, now=now, timezone=timezone)


class TasksDraftTests(unittest.TestCase):
    def test_independent_natural_creation_phrasings(self):
        for text in (
            "Create a Google task to review the report",
            "Could you add a task to Google Tasks called Review slides?",
            "Please draft a Google Tasks task to call Mira",
            "I need you to prepare a task in Google Tasks for the lab",
            "Add to Google Tasks: compare microphone recordings",
            "Make me a Google task to finish the presentation",
            "Create a Google task to call the second reviewer",
            "Add to Google Tasks: read the notes",
            "Create a Google task to wash and dry the dishes",
        ):
            with self.subTest(text=text):
                self.assertEqual(select(text), draft.Intent("none", None))

    def test_narrow_rejects_quotes_read_ordinary_mixed_and_exact_form(self):
        for text in (
            '"Create a Google task to review the report"',
            "Quote the phrase 'add a Google task'",
            "How do I add a task to Google Tasks?",
            "Read my Google Tasks",
            "Draft a message about Google Tasks",
            "I could add a Google task myself",
            "Do not create a Google task",
            "Add a Google task and send Joe email",
            "Add a Google task to review slides; send it to Maya",
            "Create a Google task to study. Send Joe an email.",
            "Create a Google task to study, send Joe an email.",
            "Create a Google task to study. Please read my Outlook inbox.",
            "Add a Google task and share my calendar",
            "Create a Google task and then add a second one",
            "Create a Google task hypothetically",
            'Create Google task from exact form {"title":"test"}',
            "Make two Google tasks",
            "Create a Google task\nSend an email",
            "Create a Google task\x00",
            "Create a Google task" + "X" * 1000,
        ):
            with self.subTest(text=text):
                self.assertIsNone(select(text))

    def test_exact_host_date_and_saved_timezone_not_utc_day(self):
        cases = {
            "Add a Google task to review slides today": "2026-11-28",
            "Add a Google task to review slides tomorrow": "2026-11-29",
            "Could you create a task in Google Tasks to study, due tomorrow?": "2026-11-29",
            "Draft a Google task to check equipment due on 2028-02-29.": "2028-02-29",
            "Add a Google task to study by 2026-12-02": "2026-12-02",
        }
        for text, day in cases.items():
            with self.subTest(text=text):
                self.assertEqual(select(text), draft.Intent("resolved", day))
        self.assertEqual(
            select("Add a Google task to study tomorrow", timezone="Asia/Tokyo"),
            draft.Intent("resolved", "2026-11-30"),
        )
        self.assertEqual(
            select("Add a Google task to study tomorrow", now="2026-12-31T23:30:00+00:00", timezone="UTC"),
            draft.Intent("resolved", "2027-01-01"),
        )

    def test_ambiguous_date_is_not_silently_omitted(self):
        for phrase in (
            "next Friday",
            "Friday",
            "12/01",
            "2026-02-30",
            "2026-1-2",
            "today or tomorrow",
            "tomorrow at 3 PM",
            "3 PM tomorrow",
            "tomorrow's agenda",
            "after tomorrow",
            "day after tomorrow",
            "before 2026-12-02",
            "not tomorrow",
            "a week from tomorrow",
            "later",
            "on 12",
            "at 5",
            "tonight",
            "due soon",
            "in two days",
            "next week",
            "December 2",
            "this week",
            "by EOD",
            "by COB",
            "by end of day",
            "by the close of business",
            "close of business",
            "ASAP",
            "in 3 hrs",
            "within 48h",
            "within 48 h",
            "in five minutes",
            "in 10mins",
            "next week by EOD",
            "on the second",
            "by the thirty-first",
            "before the twenty third",
            "by lunchtime",
            "after dinner",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    select("Add a Google task to review " + phrase), draft.Intent("clarify", None)
                )
        self.assertEqual(
            select("Add a Google task to study tomorrow", timezone="Not/AZone"), draft.Intent("clarify", None)
        )
        self.assertEqual(
            select("Add a Google task to study tomorrow", now="2026-11-29T03:30:00"),
            draft.Intent("clarify", None),
        )

    def test_schema_is_closed_title_only_string_first(self):
        intent = select("Add a Google task to review slides tomorrow")
        schema = draft.response_schema(intent)
        self.assertEqual(set(schema["properties"]), {"title"})
        self.assertEqual(schema["required"], ["title"])
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(
            schema["properties"]["title"]["anyOf"],
            [{"type": "string", "minLength": 1, "maxLength": draft.MAX_TITLE}, {"type": "null"}],
        )
        self.assertEqual(
            draft.response_schema(draft.Intent("clarify", None))["properties"]["title"]["anyOf"],
            [{"type": "null"}],
        )
        self.assertEqual(draft.response_schema(draft.Intent("none", None)), schema)
        self.assertIn("owner will select", draft.instruction(intent))
        self.assertIn("2026-11-29", draft.instruction(intent))
        self.assertIn("Return title:null", draft.instruction(draft.Intent("clarify", None)))
        self.assertIn('Return only JSON containing the single key "title"', draft.instruction(intent))

    def test_validation_preserves_exact_literal_attaches_host_date(self):
        intent = select("Add a Google task to review slides tomorrow")
        raw = {"title": "  Review slides — 資料  "}
        normalized = {"title": raw["title"], "due_date": "2026-11-29"}
        self.assertEqual(draft.validate(intent, raw), normalized)
        self.assertEqual(draft.validate_draft(intent, normalized), normalized)
        self.assertIsNot(draft.validate_draft(intent, normalized), normalized)
        self.assertEqual(
            draft.validate(draft.Intent("none", None), {"title": "Review slides"}),
            {"title": "Review slides", "due_date": None},
        )
        for candidate in (intent, draft.Intent("none", None), draft.Intent("clarify", None)):
            self.assertIsNone(draft.validate(candidate, {"title": None}))
            self.assertIsNone(draft.validate_draft(candidate, None))

    def test_reject_model_reply_action_list_date_or_malformed_literal(self):
        intent = draft.Intent("resolved", "2026-11-29")
        base = {"title": "Review slides"}
        invalid = [
            {**base, "action": None},
            {**base, "tasklist_id": "list123"},
            {**base, "due_date": "2026-11-29"},
            {**base, "reply": "Your task was created."},
            {"reply": "Return the library books", "draft": None},
            {"title": "  "},
            {"title": "X" * (draft.MAX_TITLE + 1)},
            {"title": "x\ny"},
            {"title": "x\u202ey"},
            {"title": True},
            {"title": []},
            {},
        ]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaisesRegex(ProviderError, "tasks-draft-invalid"):
                    draft.validate(intent, value)
        with self.assertRaisesRegex(ProviderError, "tasks-draft-invalid"):
            draft.validate(draft.Intent("clarify", None), base)
        normalized = {"title": base["title"], "due_date": "2026-11-29"}
        for value in (
            base,
            normalized | {"action": None},
            normalized | {"tasklist_id": "list123"},
            normalized | {"due_date": "2026-11-30"},
            normalized | {"due_date": None},
            normalized | {"due_date": True},
            normalized | {"title": None},
        ):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ProviderError, "tasks-draft-invalid"):
                    draft.validate_draft(intent, value)
        for candidate in (draft.Intent("none", None), draft.Intent("clarify", None)):
            with self.assertRaisesRegex(ProviderError, "tasks-draft-invalid"):
                draft.validate_draft(candidate, normalized)


if __name__ == "__main__":
    unittest.main()
