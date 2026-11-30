"""Exact offline named-zone conversion, fold/gap and no guessed times."""

import unittest
from unittest.mock import patch

from imperium.pilot import offline_timezone as zones
from imperium.pilot.studio_calendar_entry import wall_time


class OfflineTimezoneTests(unittest.TestCase):
    def answer(self, text, profile="friend"):
        return zones.answer(text, {"communication": {"wording_profile": profile}}, channel="voice")

    def converted(self, text, source, target, utc):
        r = self.answer(text)
        self.assertEqual(r.route, zones.ROUTE, (text, r))
        self.assertIn(source, r.text)
        self.assertIn(target, r.text)
        self.assertIn(f"UTC instant: {utc} UTC.", r.text)
        self.assertIn("Installed timezone rules; not checked live.", r.text)
        self.assertEqual(r.sources[0]["version"], zones.VERSION)
        return r

    def test_exact_zone_offsets_date_rollover_and_phrasings(self):
        for text, source, target, utc in (
            (
                "Convert 2026-12-01 at 3:30 PM in America/Chicago to Europe/London",
                "December 1, 2026 at 3:30 PM in America/Chicago (UTC-06:00)",
                "December 1, 2026 at 9:30 PM in Europe/London (UTC+00:00)",
                "2026-12-01 21:30",
            ),
            (
                "Convert 2026-07-01 15:30 America/Chicago to Europe/London",
                "July 1, 2026 at 3:30 PM in America/Chicago (UTC-05:00)",
                "July 1, 2026 at 9:30 PM in Europe/London (UTC+01:00)",
                "2026-07-01 20:30",
            ),
            (
                "What time is 2026-12-01 23:45 UTC in Asia/Kathmandu?",
                "December 1, 2026 at 11:45 PM in UTC (UTC+00:00)",
                "December 2, 2026 at 5:30 AM in Asia/Kathmandu (UTC+05:45)",
                "2026-12-01 23:45",
            ),
            (
                "2026-12-01 00:15 Pacific/Kiritimati to Pacific/Honolulu",
                "December 1, 2026 at 12:15 AM in Pacific/Kiritimati (UTC+14:00)",
                "November 30, 2026 at 12:15 AM in Pacific/Honolulu (UTC-10:00)",
                "2026-11-30 10:15",
            ),
            (
                "At 3 PM on 2026-12-01 in America/Chicago, what time is it in Asia/Tokyo?",
                "December 1, 2026 at 3:00 PM in America/Chicago (UTC-06:00)",
                "December 2, 2026 at 6:00 AM in Asia/Tokyo (UTC+09:00)",
                "2026-12-01 21:00",
            ),
            (
                "What time is 12 a.m. on 2026-12-01 UTC in Asia/Tokyo",
                "December 1, 2026 at 12:00 AM in UTC (UTC+00:00)",
                "December 1, 2026 at 9:00 AM in Asia/Tokyo (UTC+09:00)",
                "2026-12-01 00:00",
            ),
            (
                "Convert 12 PM on 2026-12-01 UTC to Asia/Tokyo",
                "December 1, 2026 at 12:00 PM in UTC (UTC+00:00)",
                "December 1, 2026 at 9:00 PM in Asia/Tokyo (UTC+09:00)",
                "2026-12-01 12:00",
            ),
            (
                "2026-12-01T00:00 Asia/Kolkata to America/St_Johns",
                "December 1, 2026 at 12:00 AM in Asia/Kolkata (UTC+05:30)",
                "November 30, 2026 at 3:00 PM in America/St_Johns (UTC-03:30)",
                "2026-11-30 18:30",
            ),
            (
                "2026-12-01 08:00 America/Argentina/Buenos_Aires to UTC",
                "December 1, 2026 at 8:00 AM in America/Argentina/Buenos_Aires (UTC-03:00)",
                "December 1, 2026 at 11:00 AM in UTC (UTC+00:00)",
                "2026-12-01 11:00",
            ),
        ):
            with self.subTest(text=text):
                self.converted(text, source, target, utc)

    def test_both_source_and_target_folds_and_nonhour_transition(self):
        text = "2027-11-07 01:30 America/Chicago to Europe/London"
        r = self.answer(text)
        self.assertEqual(r.route, zones.CLARIFY)
        self.assertIn("first occurrence: UTC-05:00 (2027-11-07 06:30 UTC)", r.text)
        self.assertIn("second occurrence: UTC-06:00 (2027-11-07 07:30 UTC)", r.text)
        self.assertEqual(r.sources, ())
        for occurrence, offset, utc in (("first", "-05:00", "06:30"), ("second", "-06:00", "07:30")):
            r = self.converted(
                f"2027-11-07 01:30 America/Chicago {occurrence} occurrence to UTC",
                f"America/Chicago (UTC{offset}, {occurrence} occurrence)",
                "UTC (UTC+00:00)",
                f"2027-11-07 {utc}",
            )
            self.assertEqual(r.sources[0]["source_occurrence"], occurrence)
            r = self.converted(
                f"2027-11-07 {utc} UTC to America/Chicago",
                "UTC (UTC+00:00)",
                f"America/Chicago (UTC{offset}, {occurrence} occurrence)",
                f"2027-11-07 {utc}",
            )
            self.assertEqual(r.sources[0]["target_occurrence"], occurrence)
        r = self.answer("2027-04-04 01:45 Australia/Lord_Howe to UTC")
        self.assertEqual(r.route, zones.CLARIFY)
        self.assertIn("first occurrence: UTC+11:00 (2027-04-03 14:45 UTC)", r.text)
        self.assertIn("second occurrence: UTC+10:30 (2027-04-03 15:15 UTC)", r.text)
        self.converted(
            "2027-04-04 01:45 Australia/Lord_Howe second occurrence to UTC",
            "Australia/Lord_Howe (UTC+10:30, second occurrence)",
            "UTC+00:00",
            "2027-04-03 15:15",
        )

    def test_gap_invalid_date_fold_selection_and_subminute_rejected(self):
        for text in ("2027-03-14 02:30 America/Chicago to UTC", "2011-12-30 12:00 Pacific/Apia to UTC"):
            r = self.answer(text)
            self.assertEqual(r.route, zones.CLARIFY)
            self.assertIn("does not exist", r.text)
        for text, reason in (
            ("2026-12-01 15:30 America/Chicago first occurrence to Europe/London", "not repeated"),
            ("2027-02-29 12:00 UTC to Europe/London", "couldn't resolve"),
            ("1900-01-01 12:00 Europe/Paris to UTC", "couldn't resolve"),
            ("1900-01-01 12:00 UTC to Europe/Paris", "couldn't verify"),
            ("9999-12-31 23:59 UTC to Pacific/Kiritimati", "couldn't verify"),
            ("first occurrence", "restate the full exact"),
        ):
            r = self.answer(text)
            self.assertEqual(r.route, zones.CLARIFY, text)
            self.assertIn(reason, r.text)
            self.assertEqual(r.sources, ())

    def test_no_abbreviation_city_relative_ambiguous_or_mixed_guess(self):
        for text in (
            "Convert 2026-12-01 3 PM CST to PST",
            "Convert 2026-12-01 15:30 GMT to Europe/London",
            "Convert 2026-12-01 03:30 america/chicago to Europe/London",
            "Convert 2026-12-01 15:30 America/Bad_Zone to UTC",
            "Convert tomorrow 3 PM Chicago to London",
            "What time is 3 PM in Chicago in London?",
            "Convert 12/1/26 3 PM CST to PST",
            "Convert 2026-12-01 3:30 America/Chicago to UTC",
            "Convert 2026-12-01 at 3 America/Chicago to UTC",
            "Convert 2026-12-01 24:00 UTC to Europe/London",
            "Convert 2026-12-01 13 PM UTC to Europe/London",
            "Convert 2026-12-01 at 12 UTC to Europe/London",
            "Convert 2026-12-01 15:30 UTC+05:30 to Europe/London",
            "Convert EST to PST",
        ):
            r = self.answer(text)
            self.assertEqual(r.route, zones.CLARIFY, text)
            self.assertEqual(r.sources, ())
            self.assertNotIn("UTC instant:", r.text)
        for text in (
            "Convert 2026-12-01 15:30 America/Chicago to UTC for mission timing",
            "Convert 2026-12-01 15:30 America/Chicago to UTC and send Joe a message",
            "Convert 2026-12-01 15:30 UTC to Europe/London for medication timing",
            "Convert 2026-12-01 15:30 UTC to Europe/London\nthen call Joe",
            "Convert 2026-12-01 15:30 UTC to Europe/London for a dive",
        ):
            self.assertEqual(self.answer(text).route, zones.UNSUPPORTED, text)
        for text in (
            "What time is it in Europe/London?",
            "what time is it?",
            "Convert 3 hours to minutes",
            "Convert 12 inches to centimeters",
            "What is 50 °C in Fahrenheit?",
            "Tell me a story",
        ):
            self.assertIsNone(self.answer(text), text)

    def test_reuse_exact_resolver_and_provenance_no_literal_dates_in_metadata(self):
        text = "Convert 2026-12-01 15:30 America/Chicago to Europe/London"
        with patch.object(zones, "wall_time", wraps=wall_time) as resolve:
            reply = self.answer(text)
            self.assertEqual(resolve.call_count, 2)
            self.assertEqual(resolve.call_args_list[0].args, ("2026-12-01", "15:30", "America/Chicago"))
            self.assertEqual(resolve.call_args_list[1].args, ("2026-12-01", "21:30", "Europe/London"))
        styles = [self.answer(text, p) for p in ("friend", "butler", "robotic")]
        self.assertEqual(len({r.text for r in styles}), 3)
        self.assertTrue(
            all("UTC instant: 2026-12-01 21:30 UTC" in r.text and r.sources == reply.sources for r in styles)
        )
        meta = reply.sources[0]
        self.assertEqual(meta["resolver"], zones.WALL_VERSION)
        self.assertEqual(meta["rules"], "installed-local-IANA-zoneinfo")
        self.assertNotIn("2026-12-01", repr(meta))
        timing = {}
        zones.record_timing(timing, reply)
        self.assertEqual(timing["reply_route"], zones.VERSION + ":" + zones.ROUTE)
        self.assertEqual(timing["fact_sources"], [meta])
        with patch.object(zones, "_available_zones", return_value=frozenset()):
            self.assertEqual(self.answer(text).route, zones.CLARIFY)


if __name__ == "__main__":
    unittest.main()
