"""Isolated calendar form wall-clock and owner-source proof contract."""

from datetime import datetime, timezone
import json
import unittest
from imperium.pilot import studio_calendar_entry as entry
from imperium.pilot.contracts import ProviderError

ZONE = "America/Chicago"
FORM = {
    "summary": "  Review prototype — 資料  ",
    "start": "2027-02-03T12:30:00-06:00",
    "end": "2027-02-03T13:15:00-06:00",
    "timezone": ZONE,
}
OWNER = "fixture-owner"
EVENT = "local-voice:" + "1" * 32 + ":7"
CREATED = datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp()


class CalendarEntryTests(unittest.TestCase):
    def test_canonical_literal_and_fixed_personal_defaults(self):
        text = entry.command(FORM)
        self.assertEqual(text, entry.PREFIX + json.dumps(FORM, ensure_ascii=False, separators=(",", ":")))
        self.assertEqual(
            entry.arguments(text), FORM | {"calendar_id": "primary", "attendees": [], "send_updates": "none"}
        )
        self.assertEqual(
            entry.arguments(entry.PREFIX + json.dumps(FORM, ensure_ascii=True)), entry.arguments(text)
        )
        self.assertTrue(entry.recognizes(text))
        self.assertFalse(entry.recognizes("Schedule an appointment next Friday"))
        # HTML, quote, instruction, and contact-like strings remain literal title.
        title = "Meet <Mia>; do not send an email to joe@example.test"
        self.assertEqual(entry.arguments(entry.command(FORM | {"summary": title}))["summary"], title)

    def test_closed_literal_form_reject_extra_and_duplicate_fields(self):
        for extra in (
            {"calendar_id": "other"},
            {"attendees": []},
            {"send_updates": "none"},
            {"description": ""},
            {"action": None},
            {"etag": "x"},
            {"recurrence": []},
        ):
            with (
                self.subTest(extra=extra),
                self.assertRaisesRegex(ProviderError, "invalid-calendar-entry-form"),
            ):
                entry.arguments(entry.PREFIX + json.dumps(FORM | extra))
        for raw in (
            "{}",
            "null",
            "[]",
            json.dumps(FORM)[:-1] + ',"summary":"Changed"}',
            json.dumps(FORM)[:-1] + ',"summary":NaN}',
            json.dumps(FORM)[:-1] + ',"summary":Infinity}',
            json.dumps(FORM) + " trailing",
        ):
            with self.subTest(raw=raw), self.assertRaisesRegex(ProviderError, "invalid-calendar-entry-form"):
                entry.arguments(entry.PREFIX + raw)
        for value in ("", "  ", "x" * 201, "x\ny", "x\x00", "x\u202ey", True, None, [], "\ud800"):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ProviderError, "invalid-calendar-entry-form"),
            ):
                entry.command(FORM | {"summary": value})

    def test_wall_preview_ordinary_minute_exact(self):
        r = entry.wall_time("2027-02-03", "12:30", ZONE)
        self.assertEqual(r["status"], "ready")
        self.assertEqual(
            r["choices"], [{"choice": "only", "instant": FORM["start"], "utc": "2027-02-03T18:30:00+00:00"}]
        )
        self.assertEqual(r["selected"], r["choices"][0])
        self.assertIsNone(entry.wall_time("2027-02-03", "12:30", ZONE, "first"))
        utc = entry.wall_time("2027-02-03", "12:30", "UTC", "only")
        self.assertEqual(utc["selected"]["instant"], "2027-02-03T12:30:00+00:00")

    def test_dst_fold_requires_explicit_choice_and_nonexistent_rejected(self):
        spring = entry.wall_time("2027-03-14", "02:30", ZONE)
        self.assertEqual(spring["status"], "nonexistent")
        self.assertEqual(spring["choices"], [])
        self.assertIsNone(spring["selected"])
        fall = entry.wall_time("2027-11-07", "01:30", ZONE)
        self.assertEqual(fall["status"], "ambiguous")
        self.assertIsNone(fall["selected"])
        self.assertEqual(
            [x["instant"] for x in fall["choices"]],
            ["2027-11-07T01:30:00-05:00", "2027-11-07T01:30:00-06:00"],
        )
        for index, name in enumerate(("first", "second")):
            self.assertEqual(
                entry.wall_time("2027-11-07", "01:30", ZONE, name)["selected"], fall["choices"][index]
            )
        # Exact repeated labels spanning both folds is a one-hour positive event.
        start, end = [x["instant"] for x in fall["choices"]]
        self.assertEqual(entry.arguments(entry.command(FORM | {"start": start, "end": end}))["start"], start)
        with self.assertRaises(ProviderError):
            entry.command(FORM | {"start": end, "end": start})
        for value in ("2027-03-14T02:30:00-06:00", "2027-03-14T02:30:00-05:00", "2027-11-07T01:30:00-04:00"):
            with self.subTest(value=value), self.assertRaises(ProviderError):
                entry.command(
                    FORM
                    | {
                        "start": value,
                        "end": "2027-11-07T04:00:00-06:00"
                        if "11-07" in value
                        else "2027-03-14T04:00:00-05:00",
                    }
                )

    def test_unsupported_clock_zone_and_duration_rejected(self):
        for value in (
            "2027-02-03T12:30:00-05:00",
            "2027-02-03T12:30",
            "2027-02-03T12:30:01-06:00",
            "2027-2-3T12:30:00-06:00",
            "2027-02-03T12:30:00Z",
            "2027-02-03T12:30:00-00:00",
            "2027-02-30T12:30:00-06:00",
        ):
            with self.subTest(value=value), self.assertRaises(ProviderError):
                entry.command(FORM | {"start": value})
        for zone in ("CST", "Not/AZone", "../UTC", "America/Chicago\\other", "", None):
            with self.subTest(zone=zone):
                self.assertIsNone(entry.wall_time("2027-02-03", "12:30", zone))
        for date, clock in (
            ("2027-02-30", "12:30"),
            ("2027-02-03", "24:00"),
            ("2027-02-03", "2:30 PM"),
            ("2027-2-3", "12:30"),
        ):
            self.assertIsNone(entry.wall_time(date, clock, ZONE))
        for end in (FORM["start"], "2027-02-03T12:29:00-06:00", "2027-02-10T12:31:00-06:00"):
            with self.assertRaises(ProviderError):
                entry.command(FORM | {"end": end})
        self.assertEqual(
            entry.arguments(entry.command(FORM | {"end": "2027-02-10T12:30:00-06:00"}))["end"],
            "2027-02-10T12:30:00-06:00",
        )
        # elapsed time, not naive wall duration, is bounded across DST
        with self.assertRaises(ProviderError):
            entry.command(FORM | {"start": "2027-11-01T12:30:00-05:00", "end": "2027-11-08T12:30:00-06:00"})
        self.assertEqual(
            entry.arguments(
                entry.command(
                    FORM | {"start": "2027-03-08T12:30:00-06:00", "end": "2027-03-15T12:30:00-05:00"}
                )
            )["end"],
            "2027-03-15T12:30:00-05:00",
        )

    def test_exact_binding_recomputed_without_authority(self):
        source = entry.command(FORM)
        args = entry.arguments(source)
        metadata = entry.proof(OWNER, EVENT, source, CREATED, ZONE, args)
        kw = {
            "owner": OWNER,
            "event_id": EVENT,
            "source_text": source,
            "source_created": CREATED,
            "source_zone": ZONE,
            "owner_timezone": ZONE,
            "now": CREATED + 30,
        }
        self.assertTrue(entry.validate_proof(metadata, entry.CREATE, args, **kw))
        self.assertEqual(
            set(metadata),
            {
                "version",
                "account_id",
                "source_event_id",
                "source_created",
                "source_timezone",
                "source_digest",
                "payload_digest",
            },
        )
        self.assertNotIn(FORM["summary"], json.dumps(metadata))
        for override in (
            {"owner": "peer"},
            {"event_id": "local-voice:" + "2" * 32 + ":7"},
            {"source_text": entry.PREFIX + json.dumps(FORM)},
            {"source_created": CREATED + 1},
            {"source_zone": "UTC"},
            {"owner_timezone": "UTC"},
            {"now": CREATED + 86400},
            {"now": CREATED - 1},
            {"now": float("nan")},
        ):
            with (
                self.subTest(override=override),
                self.assertRaisesRegex(ProviderError, "calendar-entry-proof-invalid"),
            ):
                entry.validate_proof(metadata, entry.CREATE, args, **(kw | override))
        for changed in (
            args | {"summary": "Other"},
            args | {"calendar_id": "other"},
            args | {"attendees": ["joe@example.test"]},
            args | {"send_updates": "all"},
            args | {"description": "hidden"},
            args | {"start": args["end"]},
        ):
            with self.subTest(changed=changed), self.assertRaises(ProviderError):
                entry.validate_proof(metadata, entry.CREATE, changed, **kw)
        for changed in (
            metadata | {"version": "old"},
            metadata | {"payload_digest": "x" * 64},
            metadata | {"source_digest": "a" * 64},
            metadata | {"extra": True},
        ):
            with self.subTest(changed=changed), self.assertRaises(ProviderError):
                entry.validate_proof(changed, entry.CREATE, args, **kw)
        with self.assertRaises(ProviderError):
            entry.validate_proof(metadata, "calendar.update", args, **kw)
        with self.assertRaises(ProviderError):
            entry.proof(OWNER, "sms-event", source, CREATED, ZONE, args)


if __name__ == "__main__":
    unittest.main()
