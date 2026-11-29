"""Explicit local Studio date self-correction; exact pending action fixture."""

import unittest
from unittest.mock import patch

from imperium.pilot import studio_date_repair
from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_revisions as fixtures


CORRECTION = "No, I meant Friday December 4, 2026, same time."


class StudioDateRepairParserTests(unittest.TestCase):
    def test_narrow_explicit_absolute_same_time(self):
        expected = (
            (CORRECTION, "Friday December 4, 2026, same time."),
            ("Wait, I meant Friday December 4, 2026, same time.", "Friday December 4, 2026, same time."),
            ("Hold on. I meant 2026-12-04, keep the time.", "2026-12-04, keep the time."),
            (
                "I meant on Friday December 4th 2026 at the same time and keep all other details.",
                "on Friday December 4th 2026 at the same time and keep all other details.",
            ),
        )
        for text, clause in expected:
            with self.subTest(text=text):
                candidate = studio_date_repair.parse(text)
                self.assertIsNotNone(candidate)
                self.assertEqual(candidate.clause, clause)
                self.assertEqual(candidate.canonical, "Actually, " + clause)

    def test_no_inferred_date_or_mixed_material_change(self):
        for text in (
            "No, Friday December 4, 2026, same time.",
            "I meant Friday.",
            "I meant Friday afternoon.",
            "No, I meant Friday December 4, same time.",
            "I meant Friday December 4, 2026 at four PM.",
            "I meant Friday December 4, 2026, same time and invite Joe.",
            'I meant "Friday December 4, 2026, same time".',
            "Tell Joe I meant Friday December 4, 2026, same time.",
            "I meant Friday December 4, 2026, same time; approve it.",
            "I meant Friday December 4, 2026, same time. Send it.",
            "Wait.",
            "I meant the capital is Paris.",
            "I meant Friday December 4, ２０２６, same time.",
            "I meant 2026-12-04, same time\nApprove it.",
            None,
        ):
            with self.subTest(text=text):
                self.assertIsNone(studio_date_repair.parse(text))


class FixtureBase(unittest.TestCase):
    def fixture(self, *, origin="normal"):
        f = fixtures.RevisionTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.session.close()
        if origin == "normal":
            f.session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        elif origin == "unmarked":
            f.session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True)
        else:
            f.session = LocalVoiceSession(f.pilot, "owner", carrier_live=lambda: True)
        self.addCleanup(f.session.close)
        return f


class StudioDateRepairAdmissionTests(FixtureBase):
    def test_positive_exact_raw_voice_and_immediate_link(self):
        f = self.fixture()
        old = f.proposal()
        self.assertTrue(f.store.approve("owner", old))
        previous_event = f.session.event_id
        # Isolate the new admission predicate from the actual correction's
        # later mutation. The production host still creates the exact raw
        # event and normal-focus provenance; only this test bypasses its
        # revision state transition. The full host test below checks it.
        from imperium.pilot.presence import bind_turn

        def bind_only(store, db, account_id, event_id, text, *, channel, **_):
            bind_turn(store, db, account_id, event_id, text, channel=channel)

        with patch("imperium.pilot.revisions.prepare", side_effect=bind_only):
            _, event, _ = f.session.begin(CORRECTION)
        account = f.store.account("owner")
        with f.store.read_db() as db:
            candidate = studio_date_repair.admit(
                db, "owner", account["epoch"], event, previous_event, CORRECTION, f.now
            )
            self.assertEqual(candidate.clause, "Friday December 4, 2026, same time.")
            self.assertEqual(
                studio_date_repair.persisted_clause(db, "owner", account["epoch"], event, CORRECTION),
                candidate.clause,
            )
            self.assertIsNone(
                studio_date_repair.persisted_clause(db, "owner", account["epoch"], event, CORRECTION + " ")
            )
            self.assertIsNone(
                studio_date_repair.admit(
                    db, "owner", account["epoch"] + 1, event, previous_event, CORRECTION, f.now
                )
            )
            self.assertIsNone(
                studio_date_repair.admit(
                    db, "owner", account["epoch"], event, previous_event, CORRECTION, f.now + 3600
                )
            )

    def test_unmarked_carrier_and_older_link_do_not_admit(self):
        for origin in ("unmarked", "carrier"):
            with self.subTest(origin=origin):
                f = self.fixture(origin=origin)
                old = f.proposal()
                self.assertTrue(f.store.approve("owner", old))
                previous = f.session.event_id
                _, event, _ = f.session.begin(CORRECTION)
                epoch = f.store.account("owner")["epoch"]
                with f.store.read_db() as db:
                    self.assertIsNone(
                        studio_date_repair.admit(db, "owner", epoch, event, previous, CORRECTION, f.now)
                    )
                    self.assertIsNone(
                        studio_date_repair.persisted_clause(db, "owner", epoch, event, CORRECTION)
                    )
                self.assertEqual(f.store.task(old)["state"], "waiting")
        f = self.fixture()
        old = f.proposal()
        self.assertTrue(f.store.approve("owner", old))
        older = f.session.event_id
        f.model.plan = {"reply": "A normal conversation.", "action": None}
        f.turn("Tell me about the observatory.")
        immediate = f.session.event_id
        _, event, _ = f.session.begin(CORRECTION)
        epoch = f.store.account("owner")["epoch"]
        with f.store.read_db() as db:
            self.assertIsNone(studio_date_repair.admit(db, "owner", epoch, event, older, CORRECTION, f.now))
            self.assertIsNone(
                studio_date_repair.admit(db, "owner", epoch, event, immediate, CORRECTION, f.now)
            )
        self.assertEqual(f.store.task(old)["state"], "waiting")


class StudioDateRepairHostTests(FixtureBase):
    def test_exact_waiting_thursday_retired_friday_still_requires_review(self):
        for text in (CORRECTION, "Wait, I meant Friday December 4, 2026, same time."):
            with self.subTest(text=text):
                f = self.fixture()
                old = f.proposal()
                self.assertTrue(f.store.approve("owner", old))
                calls = len(f.model.contexts)
                self.assertEqual(f.store.task(old)["state"], "waiting")
                frame = f.turn(text)
                new = frame["action_id"]
                self.assertIsNotNone(new)
                self.assertNotEqual(old, new)
                self.assertEqual(f.store.task(old)["state"], "cancelled")
                self.assertIsNone(f.store.task(old)["approved_until"])
                self.assertEqual(f.store.task(new)["state"], "proposed")
                self.assertEqual(f.store.task(new)["args"]["arguments"], fixtures.FRIDAY)
                self.assertEqual(len(f.model.contexts), calls)
                self.assertEqual(f.calendar.writes, [])
                with f.store.read_db() as db:
                    raw = db.execute(
                        "SELECT content FROM messages WHERE account_id='owner' AND event_id=? AND role='user'",
                        (f.session.event_id,),
                    ).fetchone()[0]
                    self.assertEqual(raw, text)
                self.assertFalse(f.store.approve("owner", old))
                self.assertTrue(f.store.approve("owner", new))
                f.run_next()
                self.assertEqual(
                    [(kind, args) for kind, args, _ in f.calendar.writes],
                    [("calendar.create", fixtures.FRIDAY)],
                )

    def test_exact_proposed_and_leased_before_dispatch(self):
        for state in ("proposed", "running"):
            with self.subTest(state=state):
                f = self.fixture()
                old = f.proposal()
                if state == "running":
                    self.assertTrue(f.store.approve("owner", old))
                    f.retire_fixture_sms()
                    self.assertEqual(f.store.claim()["id"], old)
                self.assertEqual(f.store.task(old)["state"], state)
                new = f.turn(CORRECTION)["action_id"]
                self.assertIsNotNone(new)
                self.assertEqual(f.store.task(old)["state"], "cancelled")
                f.assert_pending_replacement(old, new)
                self.assertEqual(f.store.task(new)["args"]["arguments"], fixtures.FRIDAY)
                self.assertEqual(f.calendar.writes, [])

    def test_issuing_original_reconciles_before_new_exact_review(self):
        f = self.fixture()
        old = f.crash_original(CORRECTION)
        self.assertEqual(len(f.calendar.writes), 1)
        f.run_next()
        [revision] = f.store.status("owner")["revisions"]
        self.assertEqual(f.store.task(old)["state"], "verified")
        new = revision["replacement_id"]
        self.assertIsNotNone(new)
        f.assert_pending_replacement(old, new)
        original_event = "e" + old
        expected = fixtures.FRIDAY | {
            "event_id": original_event,
            "etag": f.calendar.events[original_event]["etag"],
        }
        self.assertEqual(f.store.task(new)["args"]["name"], "calendar.update")
        self.assertEqual(f.store.task(new)["args"]["arguments"], expected)
        self.assertEqual(len(f.calendar.writes), 1)
        self.assertTrue(f.store.approve("owner", new))
        f.run_next()
        self.assertEqual(len(f.calendar.events), 1)
        self.assertEqual(
            [operation for operation, _, _ in f.calendar.writes], ["calendar.create", "calendar.update"]
        )
        self.assertEqual(f.calendar.events[original_event]["start"], fixtures.FRIDAY["start"])

    def test_newer_drop_topic_retires_exact_reconciliation_replacement(self):
        f = self.fixture()
        old = f.crash_original(CORRECTION)
        self.assertIsNone(f.turn("Let's drop it.")["action_id"])
        f.run_next()
        [revision] = f.store.status("owner")["revisions"]
        self.assertEqual(revision["state"], "effect-verified")
        self.assertIsNone(revision["replacement_id"])
        self.assertEqual(f.store.task(old)["state"], "verified")
        self.assertEqual(len(f.calendar.writes), 1)


if __name__ == "__main__":
    unittest.main()
