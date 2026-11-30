"""Exact offline owner route, no model/tool, with real session and scopes."""

import unittest

from imperium.pilot import offline_units as units
from imperium.pilot.quick_replies import answer as original_quick
import test_pilot_offline_owner as fixture


class OfflineUnitRuntimeTests(unittest.TestCase):
    def test_real_offline_owner_habitat_no_model_then_open_conversation(self):
        case = fixture.OfflineOwnerTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.build_offline()
        for text, route, expected in (
            ("Convert 12 inches to centimeters", units.ROUTE, "30.48 centimeters"),
            ("convert 1 gallon to liters", units.CLARIFY, "U.S. liquid gallons or imperial gallons"),
            (
                "convert 5 mg to grams for my medication",
                units.UNSUPPORTED,
                "I can convert one ordinary quantity",
            ),
            ("convert 10 USD to EUR", units.UNSUPPORTED, "I can convert one ordinary quantity"),
        ):
            reply = case.turn(text)
            self.assertEqual(reply["timing"]["reply_route"], units.VERSION + ":" + route, reply)
            self.assertIn(expected, reply["text"])
            self.assertEqual(reply["timing"]["model_ms"], 0)
            self.assertIsNone(reply["action_id"])
        case.turn("Company on habitat")
        for text, route, expected in (
            ("32 °F in Celsius", units.ROUTE, "0 degrees Celsius"),
            ("1 imperial fluid ounce to ml", units.ROUTE, "28.4130625 milliliters"),
            (
                "convert 10 liters to gallons for oxygen supply",
                units.UNSUPPORTED,
                "I can convert one ordinary quantity",
            ),
            ("1 kg to liters", units.CLARIFY, "different kinds of quantities"),
        ):
            reply = case.turn(text)
            self.assertEqual(reply["timing"]["reply_route"], units.VERSION + ":" + route, reply)
            self.assertIn(expected, reply["text"])
            self.assertEqual(reply["timing"]["model_ms"], 0)
            self.assertIsNone(reply["action_id"])
        self.assertEqual(case.model.calls, [])
        with case.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)
        case.turn("Company off")
        ordinary = case.turn("Tell me a story about a blue piano.")
        self.assertEqual(ordinary["text"], "A local model reply.")
        self.assertEqual(len(case.model.calls), 1)
        # No change to the normal connected quick-reply entry point.
        self.assertIsNone(
            original_quick(
                "convert 12 inches to centimeters",
                {},
                channel="voice",
                now=case.store.clock(),
                timezone_name="America/Chicago",
            )
        )


if __name__ == "__main__":
    unittest.main()
