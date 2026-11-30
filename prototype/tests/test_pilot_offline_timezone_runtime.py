"""Local authenticated Offline route preserves other quick and model paths."""

import unittest

from imperium.pilot import offline_timezone as zones, offline_units as units
from imperium.pilot.quick_replies import answer as quick
import test_pilot_offline_owner as fixture


class OfflineTimezoneRuntimeTests(unittest.TestCase):
    def test_normal_and_habitat_without_model_then_ordinary_model(self):
        case = fixture.OfflineOwnerTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.build_offline()
        examples = (
            (
                "Convert 2026-12-01 15:30 America/Chicago to Europe/London",
                zones.ROUTE,
                "December 1, 2026 at 9:30 PM in Europe/London",
            ),
            ("Convert 2026-12-01 3:30 America/Chicago to Europe/London", zones.CLARIFY, "24-hour HH:MM"),
            ("Convert 2027-11-07 01:30 America/Chicago to UTC", zones.CLARIFY, "occurs twice"),
            (
                "Convert 2027-11-07 01:30 America/Chicago second occurrence to UTC",
                zones.ROUTE,
                "2027-11-07 07:30 UTC",
            ),
            ("Convert 2027-03-14 02:30 America/Chicago to UTC", zones.CLARIFY, "does not exist"),
            (
                "Convert 2026-12-01 15:30 UTC to Europe/London for dive timing",
                zones.UNSUPPORTED,
                "I only convert one ordinary",
            ),
        )
        for text, route, expected in examples:
            r = case.turn(text)
            self.assertEqual(r["timing"]["reply_route"], zones.VERSION + ":" + route, r)
            self.assertIn(expected, r["text"])
            self.assertEqual(r["timing"]["model_ms"], 0)
            self.assertIsNone(r["action_id"])
        r = case.turn("Convert 12 inches to centimeters")
        self.assertEqual(r["timing"]["reply_route"], units.VERSION + ":" + units.ROUTE)
        case.turn("Company on habitat")
        r = case.turn("Convert 2026-12-01 23:45 UTC to Asia/Kathmandu")
        self.assertEqual(r["timing"]["reply_route"], zones.VERSION + ":" + zones.ROUTE)
        self.assertIn("December 2, 2026 at 5:30 AM", r["text"])
        self.assertEqual(case.model.calls, [])
        with case.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)
        case.turn("Company off")
        r = case.turn("Tell me a story about a blue piano.")
        self.assertEqual(r["text"], "A local model reply.")
        self.assertEqual(len(case.model.calls), 1)
        self.assertIsNone(
            quick(
                examples[0][0], {}, channel="voice", now=case.store.clock(), timezone_name="America/Chicago"
            )
        )


if __name__ == "__main__":
    unittest.main()
