"""Time component checks, not the final personal-assistant acceptance check."""
from datetime import date, timedelta
import unittest
from imperium.planning_time import TimeFault, parse_date, parse_instant, resolve_local


class PlanningTimeTests(unittest.TestCase):
    def test_date_only_retains_precision_and_never_becomes_midnight(self):
        self.assertIs(type(parse_date("2030-12-12")), date)
        for value in ("2030-12-12", "2030-12-12T09:00:00", "2030-12-12T09:00:00-00:00"):
            with self.assertRaises(TimeFault):
                parse_instant(value, None)

    def test_gap_has_no_instant_and_fold_needs_explicit_resolution(self):
        for fold in (None, 0, 1):
            with self.assertRaisesRegex(TimeFault, "missing-local-time"):
                resolve_local("2030-03-10", "02:30:00", "America/Chicago", fold)
        with self.assertRaisesRegex(TimeFault, "ambiguous-local-time"):
            resolve_local("2030-11-03", "01:30:00", "America/Chicago")
        earlier = resolve_local("2030-11-03", "01:30:00", "America/Chicago", 0)
        later = resolve_local("2030-11-03", "01:30:00", "America/Chicago", 1)
        self.assertEqual(earlier.isoformat(), "2030-11-03T06:30:00+00:00")
        self.assertEqual(later - earlier, timedelta(hours=1))

    def test_explicit_offsets_disambiguate_but_must_match_asserted_zone(self):
        first = parse_instant("2030-11-03T01:30:00-05:00", "America/Chicago")
        second = parse_instant("2030-11-03T01:30:00-06:00", "America/Chicago")
        self.assertEqual(second - first, timedelta(hours=1))
        self.assertEqual(parse_instant("2030-11-03T06:30:00Z", None), first)
        for value in ("2030-03-10T02:30:00-06:00", "2030-07-01T09:00:00-06:00"):
            with self.assertRaisesRegex(TimeFault, "offset-zone-mismatch"):
                parse_instant(value, "America/Chicago")

    def test_elapsed_capacity_differs_from_wall_day_across_dst(self):
        for day, next_day, hours in (("2030-03-10", "2030-03-11", 23),
                                     ("2030-11-03", "2030-11-04", 25)):
            beginning = resolve_local(day, "00:00:00", "America/Chicago")
            end = resolve_local(next_day, "00:00:00", "America/Chicago")
            self.assertEqual(end - beginning, timedelta(hours=hours))

    def test_nonhour_transitions_are_not_assumed_to_be_one_hour(self):
        with self.assertRaisesRegex(TimeFault, "ambiguous-local-time"):
            resolve_local("2030-04-07", "01:45:00", "Australia/Lord_Howe")
        early = resolve_local("2030-04-07", "01:45:00", "Australia/Lord_Howe", 0)
        late = resolve_local("2030-04-07", "01:45:00", "Australia/Lord_Howe", 1)
        self.assertEqual(late - early, timedelta(minutes=30))

    def test_malformed_values_and_invalid_folds_fail_without_machine_defaults(self):
        for value in (True, None, "2030-02-30", "2030-1-01", "2030-01-01\n"):
            with self.assertRaises(TimeFault):
                parse_date(value)
        for clock in ("24:00:00", "12:00", "12:00:60", "１２:00:00", None):
            with self.assertRaises(TimeFault):
                resolve_local("2030-01-01", clock, "UTC")
        for fold in (True, 2, "0", 1):
            with self.assertRaises(TimeFault):
                resolve_local("2030-01-01", "12:00:00", "UTC", fold)
        for zone in (None, "", "../UTC", "Etc/NotAZone", True):
            with self.assertRaisesRegex(TimeFault, "zone"):
                resolve_local("2030-01-01", "12:00:00", zone)
        for value in ("2030-01-01T12:00:00+00:60", "2030-01-01T12:00:00+24:00",
                      "2030-01-01T12:00:00z", "2030-01-01 12:00:00Z",
                      "2030-01-01T24:00:00Z"):
            with self.assertRaises(TimeFault):
                parse_instant(value, None)
