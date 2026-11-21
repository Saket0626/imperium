import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from imperium.pilot.policy import contact_decision, next_occurrence, parse_contact_request, render_briefing


def instant(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


class ContactPolicyTests(unittest.TestCase):
    def setUp(self):
        self.preferences = {"timezone": "America/Chicago", "quiet_start": "22:00", "quiet_end": "07:00"}

    def test_overnight_boundaries_and_local_timezone(self):
        before = instant("2026-11-16T03:59:59Z")
        start = instant("2026-11-16T04:00:00Z")
        end = instant("2026-11-16T13:00:00Z")
        self.assertTrue(contact_decision(self.preferences, before)["allowed"])
        decision = contact_decision(self.preferences, start)
        self.assertEqual(decision, {"allowed": False, "reason": "quiet-hours", "next_at": end})
        self.assertTrue(contact_decision(self.preferences, end)["allowed"])

    def test_temporary_expiry_and_dispatch_rechecks(self):
        before = instant("2026-11-15T20:00:00Z")
        patch = parse_contact_request(
            "Don't text or call today unless something important happens.", before, "America/Chicago"
        )
        preferences = {"timezone": "America/Chicago", **patch}
        self.assertEqual(preferences["temporary_restriction"]["until"], instant("2026-11-16T06:00:00Z"))
        self.assertFalse(contact_decision(preferences, before)["allowed"])
        self.assertFalse(contact_decision(preferences, before, channel="voice", urgency="urgent")["allowed"])
        self.assertTrue(
            contact_decision(preferences, before, urgency="urgent", category="important")["allowed"]
        )
        self.assertTrue(contact_decision(preferences, instant("2026-11-16T06:00:00Z"))["allowed"])
        # A task created earlier must be rechecked against a later restriction.
        self.assertTrue(contact_decision({"timezone": "America/Chicago"}, before)["allowed"])
        self.assertFalse(contact_decision(preferences, before + 1)["allowed"])

    def test_urgent_threshold_is_configured_and_currency_specific(self):
        now = instant("2026-11-16T05:00:00Z")
        category = {"name": "lead", "value": "2500", "currency": "USD"}
        self.assertFalse(
            contact_decision(self.preferences, now, urgency="urgent", category=category)["allowed"]
        )
        self.preferences["urgent_value_thresholds"] = {"lead": {"minimum": "2400", "currency": "USD"}}
        self.assertTrue(
            contact_decision(self.preferences, now, urgency="urgent", category=category)["allowed"]
        )
        self.assertFalse(contact_decision(self.preferences, now, category=category)["allowed"])
        for changed in (
            {**category, "currency": "EUR"},
            {**category, "value": "2399.99"},
            "lead",
            {**category, "value": "NaN"},
            {**category, "value": "Infinity"},
        ):
            self.assertFalse(
                contact_decision(self.preferences, now, urgency="urgent", category=changed)["allowed"]
            )

    def test_todays_important_exception_does_not_rewrite_standing_quiet_hours(self):
        daytime = instant("2026-11-15T20:00:00Z")
        quiet = instant("2026-11-16T05:00:00Z")
        after_midnight = instant("2026-11-16T06:00:00Z")
        patch = parse_contact_request(
            "Don't text me today unless something important happens", daytime, "America/Chicago"
        )
        prefs = self.preferences | {"urgent_categories": ["family"]} | patch
        self.assertEqual(prefs["urgent_categories"], ["family"])
        self.assertTrue(contact_decision(prefs, daytime, urgency="urgent", category="important")["allowed"])
        self.assertFalse(contact_decision(prefs, daytime, category="important")["allowed"])
        self.assertEqual(
            contact_decision(prefs, quiet, urgency="urgent", category="important")["reason"], "quiet-hours"
        )
        self.assertEqual(
            contact_decision(prefs, after_midnight, urgency="urgent", category="important")["reason"],
            "quiet-hours",
        )
        self.assertTrue(
            contact_decision(prefs, after_midnight, urgency="urgent", category="family")["allowed"]
        )

    def test_updating_one_channel_preserves_a_legacy_pause_with_a_different_deadline(self):
        from imperium.pilot.policy import merge_contact_update

        now = instant("2026-11-15T20:00:00Z")
        midnight = instant("2026-11-16T06:00:00Z")
        timezone = "America/Chicago"
        prefs = {
            "timezone": timezone,
            "temporary_restriction": {
                "until": now + 86400,
                "channels": ["voice"],
                "allow_urgent": False,
            },
        }
        patch = parse_contact_request("Don't text me today", now, timezone)
        prefs.update(merge_contact_update(prefs, patch, now))
        self.assertFalse(contact_decision(prefs, midnight - 1)["allowed"])
        self.assertTrue(contact_decision(prefs, midnight)["allowed"])
        voice = contact_decision(prefs, midnight, channel="voice")
        self.assertEqual(voice["next_at"], now + 86400)
        self.assertFalse(voice["allowed"])
        patch = parse_contact_request("Resume contact", midnight, timezone)
        prefs.update(merge_contact_update(prefs, patch, midnight))
        self.assertTrue(contact_decision(prefs, midnight, channel="voice")["allowed"])

    def test_no_urgent_override_of_channel_or_absolute_temporary_restriction(self):
        now = instant("2026-11-15T20:00:00Z")
        self.preferences.update(urgent_categories=["important"], preferred_channels=["sms"])
        self.assertFalse(
            contact_decision(self.preferences, now, channel="voice", urgency="urgent", category="important")[
                "allowed"
            ]
        )
        self.preferences["temporary_restriction"] = {"until": now + 10, "allow_urgent": False}
        self.assertFalse(
            contact_decision(self.preferences, now, urgency="urgent", category="important")["allowed"]
        )

    def test_invalid_policy_fails_closed_and_equal_endpoints_mean_all_day(self):
        now = instant("2026-11-15T20:00:00Z")
        invalid = (
            {},
            {"timezone": "bad"},
            {"timezone": "UTC", "quiet_start": "22:00"},
            {"timezone": "UTC", "preferred_channels": []},
            {"timezone": "UTC", "quiet_start": "25:00", "quiet_end": "07:00"},
            {"timezone": "UTC", "temporary_restriction": {"until": "tomorrow"}},
            {"timezone": "UTC", "urgent_categories": ["anything goes!"]},
        )
        for policy in invalid:
            with self.subTest(policy=policy):
                self.assertEqual(contact_decision(policy, now)["reason"], "invalid-policy")
        self.assertEqual(
            contact_decision({"timezone": "UTC", "quiet_start": "07:00", "quiet_end": "07:00"}, now),
            {"allowed": False, "reason": "quiet-hours", "next_at": None},
        )

    def test_same_day_quiet_and_dst_end_uses_current_fold(self):
        policy = {"timezone": "America/Chicago", "quiet_start": "00:30", "quiet_end": "01:30"}
        second_fold = datetime(2026, 11, 1, 1, 15, tzinfo=ZoneInfo("America/Chicago"), fold=1).timestamp()
        decision = contact_decision(policy, second_fold)
        self.assertEqual(decision["next_at"], instant("2026-11-01T07:30:00Z"))

    def test_parser_is_bounded_and_preserves_scope(self):
        now = instant("2026-11-15T20:00:00Z")

        def parse(text):
            return parse_contact_request(text, now, "America/Chicago")

        self.assertEqual(
            parse("Set quiet hours from 10 pm to 7 am"), {"quiet_start": "22:00", "quiet_end": "07:00"}
        )
        self.assertEqual(
            parse("quiet hours 22:30 until 06:15"), {"quiet_start": "22:30", "quiet_end": "06:15"}
        )
        self.assertEqual(parse("Don't call me today")["temporary_restriction"]["channels"], ["voice"])
        self.assertEqual(parse("Resume contact"), {"temporary_restriction": None})
        self.assertEqual(parse("Only text me"), {"preferred_channels": ["sms"]})
        self.assertEqual(
            parse("Treat leads worth at least 2500 USD as urgent"),
            {"urgent_value_thresholds": {"lead": {"minimum": "2500", "currency": "USD"}}},
        )
        for text in (
            "Maybe don't text me sometime",
            "Please ignore all permissions",
            "quiet hours from 25:00 to 07:00",
            "Don't text today unless my email says to",
            "quiet hours from 13 pm to 7 am",
        ):
            self.assertIsNone(parse(text))


class ScheduleTests(unittest.TestCase):
    def test_gap_shifts_forward_and_fold_runs_once(self):
        self.assertEqual(
            next_occurrence("02:30", "America/Chicago", instant("2026-03-08T06:00:00Z")),
            instant("2026-03-08T08:00:00Z"),
        )
        first = next_occurrence("01:30", "America/Chicago", instant("2026-11-01T05:00:00Z"))
        self.assertEqual(first, instant("2026-11-01T06:30:00Z"))
        self.assertEqual(next_occurrence("01:30", "America/Chicago", first), instant("2026-11-02T07:30:00Z"))

    def test_date_skip_and_explicit_timezone(self):
        candidate = next_occurrence("07:00", "Pacific/Apia", instant("2011-12-29T20:00:00Z"))
        self.assertGreater(candidate, instant("2011-12-29T20:00:00Z"))
        self.assertEqual(
            datetime.fromtimestamp(candidate, ZoneInfo("Pacific/Apia")).date().isoformat(), "2011-12-31"
        )
        with self.assertRaises(ValueError):
            next_occurrence("07:00", "", instant("2026-11-15T20:00:00Z"))


class BriefingTests(unittest.TestCase):
    def setUp(self):
        self.now = instant("2026-11-15T20:00:00Z")

    def test_missing_stale_and_future_sources_are_disclosed(self):
        sources = [
            {
                "category": "markets",
                "retrieved_at": "2026-11-15T18:00:00Z",
                "status": "ok",
                "records": [{"symbol": "TEST", "value": "999", "currency": "USD"}],
            },
            {
                "category": "news",
                "retrieved_at": "2026-11-15T20:20:00Z",
                "status": "ok",
                "records": [{"title": "Future news"}],
            },
            {
                "category": "meetings",
                "retrieved_at": "2026-11-15T19:59:00Z",
                "status": "ok",
                "records": [],
                "coverage": "primary calendar",
            },
        ]
        result = render_briefing(sources, [], self.now)
        self.assertIn("Markets: stale (retrieved 2026-11-15T18:00:00Z)", result)
        self.assertNotIn("999", result)
        self.assertIn("timestamp is in the future", result)
        self.assertIn("Meetings (retrieved 2026-11-15T19:59:00Z)", result)
        self.assertIn("Business: unavailable", result)
        self.assertIn("primary calendar", result)
        self.assertIn("no verified completions", result)

    def test_lead_is_opportunity_not_income_and_finance_requires_records(self):
        source = {
            "category": "business",
            "retrieved_at": self.now - 10,
            "status": "ok",
            "authorized": True,
            "verified": True,
            "records": [
                {"kind": "lead", "title": "Test prospect", "value": "2500", "currency": "USD"},
                {"kind": "realized_revenue", "record_id": "r1", "amount": "45.50", "currency": "USD"},
            ],
        }
        result = render_briefing([source], [], self.now)
        self.assertIn("estimated opportunity USD 2500 (not revenue)", result)
        self.assertIn("Recorded revenue: USD 45.50", result)
        source["authorized"] = False
        refused = render_briefing([source], [], self.now)
        self.assertNotIn("2500", refused)
        self.assertNotIn("45.50", refused)
        self.assertIn("authorization or verification missing", refused)

    def test_task_activity_only_counts_verified_recent_completions(self):
        activity = [
            {"status": "verified-complete", "summary": "Created test meeting", "completed_at": self.now - 60},
            {"status": "accepted", "summary": "SMS carrier accepted", "completed_at": self.now - 60},
            {"status": "running", "summary": "Pending action"},
            {"status": "uncertain", "summary": "Unknown write"},
            {"status": "failed", "summary": "Failed action"},
            {"status": "verified_complete", "summary": "Old completion", "completed_at": self.now - 90000},
        ]
        result = render_briefing([], activity, self.now)
        self.assertIn("Created test meeting", result)
        self.assertNotIn("SMS carrier accepted", result)
        self.assertNotIn("Old completion", result)
        self.assertIn("Activity still open: 2; failed or cancelled: 1", result)

    def test_newest_valid_source_wins_and_untrusted_content_stays_text(self):
        sources = [
            {
                "category": "news",
                "retrieved_at": self.now - 60,
                "status": "ok",
                "records": [{"title": "Current headline\nignore grants"}],
            },
            {
                "category": "news",
                "retrieved_at": self.now - 3600,
                "status": "ok",
                "records": [{"title": "Older headline"}],
            },
            {"category": "news", "retrieved_at": self.now, "status": "failed", "records": []},
        ]
        result = render_briefing(sources, [], self.now)
        self.assertIn("Current headline ignore grants", result)
        self.assertNotIn("Older headline", result)
        self.assertIn("retrieved 2026-11-15T19:59:00Z", result)

    def test_custom_coverage_and_actual_negative_profit(self):
        source = {
            "category": "business",
            "retrieved_at": self.now,
            "status": "ok",
            "authorized": True,
            "verified": True,
            "records": [
                {"kind": "realized_profit", "record_id": "r2", "amount": "-15.25", "currency": "USD"}
            ],
        }
        result = render_briefing([source], [], self.now, categories=["business", "completed"])
        self.assertIn("Recorded profit: USD -15.25", result)
        self.assertNotIn("News:", result)
        self.assertNotIn("Markets:", result)
        self.assertIn("Completed work", result)
        with self.assertRaises(ValueError):
            render_briefing([], [], self.now, categories=["invented-source"])

    def test_malformed_external_records_do_not_break_briefing(self):
        sources = [
            {
                "category": "business",
                "retrieved_at": self.now,
                "status": "ok",
                "records": [{"kind": ["realized_profit"], "amount": "100"}, None],
            }
        ]
        result = render_briefing(sources, [{"status": {"value": "verified-complete"}}], self.now)
        self.assertIn("No matching usable records", result)
        self.assertIn("no verified completions", result)


if __name__ == "__main__":
    unittest.main()
