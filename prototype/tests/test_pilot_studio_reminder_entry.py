"""Exact form wall-time and owner-turn reminder proposal, no model/provider."""

from datetime import datetime
import json
import unittest

from imperium.pilot import local_review, studio_reminder_entry as entry, studio_reminders
from imperium.pilot.contracts import ProviderError
import test_pilot_local_review as fixture


def epoch(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


class WallTimeTests(unittest.TestCase):
    def test_ambiguous_both_explicit_offsets_and_nonexistent(self):
        now = epoch("2026-10-31T12:00:00Z")
        answer = entry.wall_time("2026-11-01", "01:30", "America/Chicago", now)
        self.assertEqual(answer["status"], "ambiguous")
        self.assertIsNone(answer["selected"])
        self.assertEqual(
            answer["choices"],
            [
                {
                    "choice": "first",
                    "instant": "2026-11-01T01:30:00-05:00",
                    "utc": "2026-11-01T06:30:00+00:00",
                    "available": True,
                },
                {
                    "choice": "second",
                    "instant": "2026-11-01T01:30:00-06:00",
                    "utc": "2026-11-01T07:30:00+00:00",
                    "available": True,
                },
            ],
        )
        for label, expected in zip(("first", "second"), answer["choices"]):
            selected = entry.wall_time("2026-11-01", "01:30", "America/Chicago", now, label)
            self.assertEqual(selected["status"], "ready")
            self.assertEqual(selected["selected"], expected)
        gap = entry.wall_time("2027-03-14", "02:30", "America/Chicago", now)
        self.assertEqual(gap["status"], "nonexistent")
        self.assertEqual(gap["choices"], [])
        self.assertIsNone(gap["selected"])
        after = entry.wall_time("2027-03-14", "03:30", "America/Chicago", now)
        self.assertEqual(after["selected"]["instant"], "2027-03-14T03:30:00-05:00")

    def test_past_future_and_invalid_time_zone_choice(self):
        now = epoch("2026-11-28T12:00:00Z")
        self.assertEqual(
            entry.wall_time("2026-11-28", "01:00", "America/Chicago", now)["status"], "outside-window"
        )
        self.assertEqual(
            entry.wall_time("2028-01-01", "12:00", "America/Chicago", now)["status"], "outside-window"
        )
        self.assertEqual(
            entry.wall_time("2026-11-29", "12:00", "Asia/Kolkata", now)["selected"]["instant"],
            "2026-11-29T12:00:00+05:30",
        )
        for date, clock, zone, choice in [
            ("2026-02-30", "12:00", "America/Chicago", None),
            ("2026-11-29", "24:00", "America/Chicago", None),
            ("2026-11-29", "09:00", "invalid-zone", None),
            ("2026-11-29", "09:00", "America/Chicago", "first"),
        ]:
            self.assertIsNone(entry.wall_time(date, clock, zone, now, choice))

    def test_canonical_literal_and_offset_revalidation(self):
        now = epoch("2026-10-31T12:00:00Z")
        body = 'Use the text "tomorrow at 9" literally.\nPath C:\\fixture — ñ. Send nothing.'
        prefix = "Create local reminder at "
        for offset in ("-05:00", "-06:00"):
            at = "2026-11-01T01:30:00" + offset
            command = (
                prefix + at + " in America/Chicago with exact text " + json.dumps(body, ensure_ascii=False)
            )
            self.assertEqual(
                entry.arguments(command, "America/Chicago", arrival=now, now=now), {"at": at, "text": body}
            )
        self.assertFalse(entry.recognizes("Create local reminder at nine tomorrow"))
        self.assertFalse(
            entry.recognizes(
                'Draft a sentence: "Create local reminder at 2026-11-01T01:30:00-05:00 in America/Chicago with exact text hello"'
            )
        )
        for command in [
            prefix + '2026-11-01T01:30:00-07:00 in America/Chicago with exact text "wrong offset"',
            prefix + '2027-03-14T02:30:00-06:00 in America/Chicago with exact text "nonexistent"',
            prefix + '2026-11-01T01:30:00-05:00 in America/New_York with exact text "wrong zone"',
            prefix
            + '2026-11-01T01:30:00-05:00 in America/Chicago with exact text "literal" then send a message',
            prefix + '2026-11-01T01:30:00-05:00 in America/Chicago with exact text {"text":"not a literal"}',
            prefix + '2026-11-01T01:30:00-05:00 in America/Chicago with exact text "\\ud800"',
        ]:
            with self.assertRaises(ProviderError):
                entry.arguments(command, "America/Chicago", arrival=now, now=now)


class OwnerEntryTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.LocalReviewTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.store, self.session, self.pilot = self.f.store, self.f.session, self.f.pilot
        self.pilot.local_reminders_enabled = True
        self.session.local_reminders_enabled = True
        studio_reminders.initialize(self.store)

    def scope(self):
        return self.session.context_generation()

    def dump(self):
        with self.store.read_db() as db:
            return "\n".join(db.iterdump())

    def selection(self, **override):
        args = dict(
            session=self.session,
            scope=self.scope(),
            generation=self.session.generation,
            date="2026-11-29",
            clock="09:30",
            choice=None,
        )
        return entry.check(**(args | override))

    def test_exact_readonly_owner_time_check_and_stale_scope(self):
        baseline = self.dump()
        preview = self.selection()
        self.assertEqual(preview["selected"]["instant"], "2026-11-29T09:30:00-06:00")
        self.assertEqual(self.dump(), baseline)
        self.assertIsNone(self.selection(scope=999))
        self.assertIsNone(self.selection(generation=999))
        self.session.busy = True
        self.assertIsNone(self.selection())
        self.session.busy = False
        self.session.local_review_enabled = False
        self.assertIsNone(self.selection())
        self.session.local_review_enabled = True
        self.session._carrier_live = lambda: True
        self.assertIsNone(self.selection())
        self.session._carrier_live = None
        self.session.local_reminders_enabled = False
        self.assertIsNone(self.selection())
        self.session.local_reminders_enabled = True
        self.assertEqual(self.dump(), baseline)

    def test_real_owner_turn_prepares_exact_proposal_no_model_no_commit(self):
        preview = self.selection()
        at = preview["selected"]["instant"]
        text = 'Fixture "literal"\nSecond line — ñ.'
        command = f"Create local reminder at {at} in {preview['timezone']} with exact text " + json.dumps(
            text, ensure_ascii=False
        )
        result = self.f.turn(command)
        action = result["action_id"]
        event = self.session.event_id
        self.assertIn("has not been scheduled", result["text"])
        self.assertEqual(result["timing"]["model_ms"], 0)
        self.assertEqual(result["timing"]["planning_path"], "exact-owner-local-reminder-form")
        self.assertIsNotNone(action)
        task = self.store.task(action)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"], {"at": at, "text": text})
        self.assertEqual(task["args"]["local_review"]["event_id"], event)
        self.assertFalse(self.f.model.contexts)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM studio_reminders").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0], 0)
            self.assertEqual(
                db.execute(
                    "SELECT content FROM messages WHERE event_id=? AND role='user'", (event,)
                ).fetchone()[0],
                command,
            )
        self.assertFalse(local_review.run_approved(self.pilot, "owner", action))
        review = local_review.prepare(self.session, action)
        self.assertEqual(review["arguments"], {"at": at, "text": text})
        self.assertEqual(local_review.approve(self.session, action, "0" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, "owner", action))
        self.assertFalse(local_review.run_approved(self.pilot, "owner", action))
        receipt = self.store.task(action)["result"]
        self.assertTrue(receipt["verified"])
        self.assertEqual(receipt["notification"], "local-visual-only")
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM studio_reminders WHERE action_id=?", (action,)).fetchone()[
                    0
                ],
                1,
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0], 0)

    def test_timezone_change_between_preview_and_owner_request_refuses(self):
        preview = self.selection()
        at = preview["selected"]["instant"]
        command = f'Create local reminder at {at} in America/Chicago with exact text "literal"'
        with self.store.db() as db:
            db.execute("UPDATE accounts SET timezone='America/New_York' WHERE id='owner'")
        result = self.f.turn(command)
        self.assertIn("time zone changed", result["text"])
        self.assertIsNone(result["action_id"])
        self.assertFalse(self.f.model.contexts)

    def test_private_company_exact_form_cannot_use_model_or_create_action(self):
        preview = self.selection()
        command = f'Create local reminder at {preview["selected"]["instant"]} in America/Chicago with exact text "private test"'
        self.f.turn("Company on habitat")
        self.assertIsNone(self.selection())
        result = self.f.turn(command)
        self.assertIn("private Company", result["text"])
        self.assertIsNone(result["action_id"])
        self.assertFalse(self.f.model.contexts)


class OfflineEntryTests(unittest.TestCase):
    def test_offline_owner_actual_form_turn_and_verified_local_only_receipt(self):
        from zoneinfo import ZoneInfo
        import test_pilot_offline_owner as fixture_offline

        f = fixture_offline.OfflineOwnerTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.build_offline()
        session = f.session
        zone = f.store.account(f.owner)["timezone"]
        target = datetime.fromtimestamp(f.f.now + 86400, ZoneInfo(zone))
        preview = entry.check(
            session,
            session.context_generation(),
            session.generation,
            target.strftime("%Y-%m-%d"),
            target.strftime("%H:%M"),
            None,
        )
        self.assertEqual(preview["status"], "ready")
        text = "Offline exact local reminder."
        command = (
            f"Create local reminder at {preview['selected']['instant']} in {zone} with exact text "
            + json.dumps(text)
        )
        result = f.turn(command)
        self.assertEqual(result["timing"]["planning_path"], "exact-owner-local-reminder-form")
        self.assertEqual(result["timing"]["model_ms"], 0)
        action = result["action_id"]
        self.assertIsNotNone(action)
        review = local_review.prepare(session, action)
        self.assertEqual(review["arguments"]["text"], text)
        self.assertEqual(local_review.approve(session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, f.owner, action))
        self.assertEqual(f.store.task(action)["result"]["notification"], "local-visual-only")
        self.assertFalse(f.model.calls)
