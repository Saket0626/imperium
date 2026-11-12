"""Sub-minute offset agreement. The half-hour transition does not cover this."""

from datetime import timedelta
import unittest

from imperium.planning_time import TimeFault, parse_instant, resolve_local


class PlanningTimeReviewTests(unittest.TestCase):
    def test_railroad_overlap_keeps_seconds_and_refuses_a_truncated_offset(self):
        with self.assertRaisesRegex(TimeFault, "ambiguous-local-time"):
            resolve_local("1883-11-18", "12:00:00", "America/Chicago")
        earlier = resolve_local("1883-11-18", "12:00:00", "America/Chicago", 0)
        later = resolve_local("1883-11-18", "12:00:00", "America/Chicago", 1)
        self.assertEqual(earlier.isoformat(), "1883-11-18T17:50:36+00:00")
        self.assertEqual(later.isoformat(), "1883-11-18T18:00:00+00:00")
        self.assertEqual(later - earlier, timedelta(minutes=9, seconds=24))
        self.assertEqual(
            resolve_local("1883-11-18", "11:40:00", "America/Chicago").isoformat(),
            "1883-11-18T17:30:36+00:00",
        )
        with self.assertRaisesRegex(TimeFault, "offset-zone-mismatch"):
            parse_instant("1883-11-18T12:00:00-05:50", "America/Chicago")
        self.assertEqual(
            parse_instant("1883-11-18T12:00:00-06:00", "America/Chicago").isoformat(),
            "1883-11-18T18:00:00+00:00",
        )


if __name__ == "__main__":
    unittest.main()
