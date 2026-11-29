"""Pure one-use owner-bound date clarification contract; no provider/model."""

from dataclasses import FrozenInstanceError, replace
from datetime import datetime
import unittest

from imperium.pilot import tasks_draft as draft, tasks_draft_followup as follow


ORIGINAL = "Create a Google task to review the workshop report next Friday."
SESSION = "a" * 32
EVENT = "local-voice:" + SESSION + ":7"
ANSWER_EVENT = "local-voice:" + SESSION + ":8"
REQUEST = "b" * 24
ANSWER_REQUEST = "c" * 24
ZONE = "America/Chicago"
NOW = datetime.fromisoformat("2026-11-29T06:00:10+00:00").timestamp()
ARRIVAL = NOW - 20  # 23:59:50 in Chicago, just before local midnight
ANSWER_TIME = NOW + 5
PINS = dict(
    account_id="fixture-owner",
    session_id=SESSION,
    account_epoch=4,
    scope=3,
    generation=7,
    event_id=EVENT,
    request_id=REQUEST,
    original_text=ORIGINAL,
    original_created_at=ARRIVAL,
    timezone=ZONE,
    grant_revision=2,
    admission_epoch=4,
    now=NOW,
)


def pending(**overrides):
    return follow.capture(**(PINS | overrides))


def resolve(value, answer="Tomorrow", **overrides):
    return follow.resolve(
        value,
        answer,
        **(
            dict(
                account_id="fixture-owner",
                session_id=SESSION,
                account_epoch=4,
                scope=3,
                generation=8,
                previous_event_id=EVENT,
                previous_request_id=REQUEST,
                event_id=ANSWER_EVENT,
                request_id=ANSWER_REQUEST,
                original_text=ORIGINAL,
                timezone=ZONE,
                grant_revision=2,
                admission_epoch=4,
                answer_created_at=ANSWER_TIME,
                now=ANSWER_TIME + 1,
                question_presented=True,
            )
            | overrides
        ),
    )


class TasksDraftFollowupTests(unittest.TestCase):
    def test_exact_standalone_date_no_date_polite_and_corrections(self):
        now = "2026-11-29T03:30:00+00:00"  # Chicago Nov 28
        for text, expected in (
            ("2028-02-29", "2028-02-29"),
            ("Tomorrow", "2026-11-29"),
            ("Today, please.", "2026-11-28"),
            ("Due on 2026-12-01.", "2026-12-01"),
            ("Please use tomorrow", "2026-11-29"),
            ("Set it for tomorrow", "2026-11-29"),
            ("Actually, change the due date to 2026-12-04", "2026-12-04"),
            ("No, make it today.", "2026-11-28"),
            ("Sorry, use 2027-01-01 please", "2027-01-01"),
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    follow.parse_answer(text, now=now, timezone=ZONE), draft.Intent("resolved", expected)
                )
        for text in (
            "No due date",
            "No date, please.",
            "Actually, without a due date",
            "Leave it undated",
            "Leave the due date blank",
            "Remove the due date.",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    follow.parse_answer(text, now=now, timezone=ZONE), draft.Intent("none", None)
                )

    def test_reject_unsupported_ambiguous_mixed_quoted_or_out_of_range(self):
        for text in (
            "Friday",
            "next Friday",
            "2026-02-30",
            "0000-01-01",
            "10000-01-01",
            "2026-1-1",
            "12/01",
            "tomorrow?",
            "today or tomorrow",
            "tomorrow after lunch",
            "tomorrow at 3PM",
            "the day after tomorrow",
            "in two days",
            "not tomorrow",
            "by the end of the week",
            "maybe tomorrow",
            "tomorrow and send an email",
            "No date; create the task",
            "2026-12-03. Send the report",
            '"tomorrow"',
            "'today'",
            "Say tomorrow",
            "tomorrow\ncreate another",
            "tomorrow\t",
            "tomorrow\x00",
            "tomorrow\u202e",
            "",
            "A" * 129,
        ):
            with self.subTest(text=text):
                self.assertIsNone(follow.parse_answer(text, now="2026-11-29T03:30:00Z", timezone=ZONE))
        for now, zone in (
            ("2026-11-29", ZONE),
            ("2026-11-29T03:30:00Z", "Not/AZone"),
            ("9999-12-31T23:59:59Z", "UTC"),
        ):
            self.assertIsNone(follow.parse_answer("tomorrow", now=now, timezone=zone))

    def test_capture_only_true_ambiguity_and_exact_pins(self):
        p = pending()
        self.assertIsInstance(p, follow.Pending)
        self.assertEqual(p.expires_at - p.created_at, follow.LIFETIME_SECONDS)
        self.assertEqual(p.event_id, EVENT)
        self.assertEqual(len(p.original_digest), 64)
        self.assertNotIn(ORIGINAL, str(p))
        with self.assertRaises(FrozenInstanceError):
            p.scope = 123
        for bad in (
            dict(original_text="Add a Google task to review slides tomorrow"),
            dict(original_text="Hello"),
            dict(original_text="Add a Google task to review slides"),
            dict(event_id=ANSWER_EVENT),
            dict(request_id="bad"),
            dict(session_id="bad"),
            dict(account_epoch=True),
            dict(scope=-1),
            dict(generation=0),
            dict(grant_revision=0),
            dict(admission_epoch=-1),
            dict(timezone="Not/AZone"),
            dict(original_created_at=NOW + 1),
            dict(now=float("nan")),
            dict(now=10**1000),
            dict(account_id=""),
        ):
            with self.subTest(bad=str(bad)[:120]):
                self.assertIsNone(pending(**bad))

    def test_resolution_uses_current_answer_local_midnight_not_original_intake(self):
        p = pending()
        self.assertEqual(resolve(p), draft.Intent("resolved", "2026-11-30"))
        self.assertEqual(resolve(p, "Today"), draft.Intent("resolved", "2026-11-29"))
        self.assertEqual(resolve(p, "No due date"), draft.Intent("none", None))
        self.assertEqual(resolve(p, "2027-01-01"), draft.Intent("resolved", "2027-01-01"))
        self.assertIsNone(resolve(p, "Friday"))
        self.assertIsNone(resolve(p, "Send Joe an email"))
        self.assertIsNone(resolve(p, "No, add another one tomorrow"))

    def test_exact_current_context_admission_prior_source_and_presentation(self):
        p = pending()
        for mismatch in (
            dict(account_id="other-owner"),
            dict(session_id="f" * 32),
            dict(account_epoch=5),
            dict(scope=4),
            dict(generation=9, event_id="local-voice:" + SESSION + ":9"),
            dict(generation=7, event_id=EVENT),
            dict(previous_event_id=ANSWER_EVENT),
            dict(previous_request_id=ANSWER_REQUEST),
            dict(event_id=EVENT),
            dict(request_id=REQUEST),
            dict(request_id="not-a-request"),
            dict(original_text=ORIGINAL + " "),
            dict(timezone="UTC"),
            dict(grant_revision=3),
            dict(admission_epoch=5),
            dict(question_presented=False),
            dict(question_presented=1),
            dict(answer_created_at=NOW - 1),
            dict(answer_created_at=ANSWER_TIME + 2),
            dict(now=p.expires_at),
            dict(now=p.expires_at + 1),
            dict(now=float("inf")),
            dict(account_epoch=True),
        ):
            with self.subTest(mismatch=mismatch):
                self.assertIsNone(resolve(p, **mismatch))
        self.assertIsNone(resolve(replace(p, expires_at=NOW + follow.LIFETIME_SECONDS + 1)))
        self.assertIsNone(resolve(replace(p, original_digest="x" * 64)))
        self.assertIsNone(resolve(None))

    def test_caller_can_consume_pending_before_model_without_persistence(self):
        slot = [pending()]

        def take(answer):
            selected, slot[0] = slot[0], None
            return resolve(selected, answer)

        self.assertEqual(take("Tomorrow"), draft.Intent("resolved", "2026-11-30"))
        self.assertIsNone(take("Tomorrow"))
        slot[0] = pending()
        self.assertIsNone(take("Friday"))
        self.assertIsNone(take("Tomorrow"))  # unsupported answer cannot leave stale authority


if __name__ == "__main__":
    unittest.main()
