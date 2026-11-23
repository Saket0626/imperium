"""Calendar intent, exact approval and provider state; all resources are synthetic."""

from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import calendar_plan as calendar
from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, encode, identity
from test_pilot_google import GoogleHTTP


class Model:
    def __init__(self, operation="calendar.availability"):
        self.calls = []
        self.action = {
            "name": calendar.NAME,
            "arguments": {
                "operation": operation,
                "day": {"kind": "tomorrow"},
                "start_time": "09:00",
                "end_time": "10:00",
            },
        }

    def respond(self, **context):
        self.calls.append(context)
        return {"action": deepcopy(self.action), "reply": "A proposal for review."}, {}


class CalendarPlanTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = datetime.fromisoformat("2027-01-01T05:59:00+00:00").timestamp()
        self.store = Store(self.root / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        self.model = Model()
        self.http = GoogleHTTP()
        self.tokens = EncryptedTokenStore(self.root / "google", Fernet.generate_key())
        self.tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "client_id": "fixture-client",
                "client_secret": "fixture-secret",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-subject",
            },
        )
        self.pilot = Pilot(
            self.store,
            reasoner=self.model,
            sms_adapter=None,
            daily_model_calls=100,
            capabilities=CAPABILITIES,
            connector=lambda _: GoogleConnector(
                "owner", self.tokens, session=self.http, clock=lambda: self.now
            ),
        )

    def propose(self, text="Check my primary calendar tomorrow, 9 AM to 10 AM.", *, delay=0):
        self.assertEqual(self.store.receive("owner", "request", text), "accepted")
        self.now += delay
        task = self.store.claim()
        self.pilot._conversation(task)
        with self.store.db() as db:
            row = db.execute("SELECT id FROM tasks WHERE kind='action'").fetchone()
        return self.store.task(row[0]) if row else None

    def compiled(self, day, *, anchor="2027-01-01T03:00:00+00:00", **changes):
        action = deepcopy(self.model.action)
        action["arguments"].update(day=day, **changes)
        return calendar.compile_plan(
            action,
            anchor=datetime.fromisoformat(anchor).timestamp(),
            owner_timezone="America/Chicago",
            event_id="request",
            capabilities=CAPABILITIES,
        )[0]["arguments"]

    def running(self, task):
        self.assertTrue(self.store.approve("owner", task["id"]))
        current = self.store.claim()
        self.assertEqual(current["id"], task["id"])
        return current

    def pending_date_repair(self, original, correction):
        self.pilot.daily_model_calls = 0
        self.model.ready = lambda: False
        self.assertEqual(self.store.receive("owner", "old-window", original), "accepted")
        self.now += 1
        self.assertEqual(self.store.receive("owner", "date-correction", correction), "accepted")
        retired = self.store.task(identity("owner", "conversation", "old-window"))
        self.assertEqual(retired["state"], "cancelled")
        self.assertTrue(self.pilot.run_once())
        repaired = self.store.task(identity("owner", "conversation", "date-correction"))
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])
        return repaired["result"]

    def test_preproposal_date_correction_preserves_a_bookings_clock_and_requires_review(self):
        self.store.grant("owner", "calendar.create", {}, self.now + 3600)
        result = self.pending_date_repair(
            "Schedule Practice for Friday, January 1, 2027 from 2 PM to 2:30 PM.",
            "Actually, Saturday, January 2, 2027 at the same time.",
        )
        task = self.store.task(result["action"])
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        self.assertEqual(
            task["args"]["arguments"],
            {
                "summary": "Practice",
                "start": "2027-01-02T14:00:00-06:00",
                "end": "2027-01-02T14:30:00-06:00",
                "timezone": "America/Chicago",
                "calendar_id": "primary",
                "attendees": [],
                "send_updates": "none",
            },
        )
        self.pilot._action(self.running(task))
        self.assertEqual(self.store.task(task["id"])["state"], "verified")
        self.assertEqual(self.http.create_count, 1)
        self.assertFalse(self.store.approve("owner", task["id"]))

    def test_preproposal_date_correction_rejects_changes_to_elapsed_duration(self):
        result = self.pending_date_repair(
            "Check my calendar March 13, 2027 from 1:30 AM to 3:30 AM in America/Chicago.",
            "Actually, March 14, 2027 at the same time.",
        )
        self.assertNotIn("action", result)
        self.assertIn("affects the duration", result["reply"])

    def test_preproposal_date_correction_asks_when_the_weekday_conflicts(self):
        result = self.pending_date_repair(
            "Check my calendar January 1, 2027 from 9 AM to 10 AM.",
            "Actually, Friday, January 2, 2027 at the same time.",
        )
        self.assertNotIn("action", result)
        self.assertIn("Which exact calendar date", result["reply"])

    def test_preproposal_date_correction_asks_for_an_anchor_for_a_bare_weekday(self):
        result = self.pending_date_repair(
            "Schedule Practice for Friday, January 1, 2027 from 2 PM to 2:30 PM.",
            "Actually, Saturday.",
        )
        self.assertNotIn("action", result)
        self.assertIn("full updated details", result["reply"])

    def test_preproposal_date_correction_clarifies_an_ambiguous_week_boundary(self):
        result = self.pending_date_repair(
            "Schedule Practice for Friday, January 1, 2027 from 2 PM to 2:30 PM.",
            "Actually, Sunday of that week.",
        )
        self.assertNotIn("action", result)
        self.assertIn("Which exact calendar date", result["reply"])

    def test_preproposal_date_correction_rechecks_source_before_provider_dispatch(self):
        result = self.pending_date_repair(
            "Check my calendar January 1, 2027 from 9 AM to 10 AM in America/New_York.",
            "Actually, January 2, 2027, same time.",
        )
        task = self.store.task(result["action"])
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-02T09:00:00-05:00")
        claimed = self.running(task)
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE account_id='owner' AND event_id='old-window'")
        with self.assertRaisesRegex(ProviderError, "calendar-plan-needs-fresh-review"):
            self.pilot._action(claimed)
        self.assertEqual(self.http.calls, [])

    def test_preproposal_date_correction_verifies_the_exact_availability_window(self):
        result = self.pending_date_repair(
            "Check my calendar January 1, 2027 from 9 AM to 10 AM in America/New_York.",
            "Actually, January 3, 2027.",
        )
        task = self.store.task(result["action"])
        self.assertEqual(task["state"], "proposed")
        self.pilot._action(self.running(task))
        self.assertEqual(self.store.task(task["id"])["state"], "verified")
        [(method, url, request)] = self.http.calls
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/freeBusy"))
        self.assertEqual(request["json"]["items"], [{"id": "primary"}])
        self.assertEqual(request["json"]["timeMin"], "2027-01-03T09:00:00-05:00")
        self.assertEqual(request["json"]["timeMax"], "2027-01-03T10:00:00-05:00")

    def test_date_arithmetic_year_leap_day_and_explicit_calendar_week(self):
        self.assertEqual(self.compiled({"kind": "tomorrow"})["time_min"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(
            self.compiled({"kind": "offset", "days": 1}, anchor="2028-02-28T18:00:00+00:00")["time_min"],
            "2028-02-29T09:00:00-06:00",
        )
        self.assertEqual(
            self.compiled({"kind": "weekday", "weekday": "monday", "week": "next"})["time_min"],
            "2027-01-04T09:00:00-06:00",
        )
        self.assertEqual(
            self.compiled({"kind": "weekday", "weekday": "monday", "week": "this"})["time_min"],
            "2026-12-28T09:00:00-06:00",
        )

    def test_timezone_date_rollover_and_dst_offset_are_host_computed(self):
        args = self.compiled({"kind": "tomorrow"}, anchor="2026-12-01T16:00:00+00:00", timezone="Asia/Tokyo")
        self.assertEqual(args["time_min"], "2026-12-03T09:00:00+09:00")
        args = self.compiled({"kind": "today"}, anchor="2026-06-02T03:00:00+00:00")
        self.assertEqual(args["time_min"], "2026-06-01T09:00:00-05:00")

    def test_ambiguous_and_nonexistent_wall_times_require_clarification(self):
        for day in ("2026-11-01", "2026-03-08"):
            with self.subTest(day=day), self.assertRaises(ProviderError):
                self.compiled(
                    {"kind": "date", "value": day},
                    start_time="01:30" if "11-" in day else "02:30",
                    end_time="03:30",
                )
        args = self.compiled(
            {"kind": "date", "value": "2026-11-01"},
            start_time="01:30",
            end_time="01:45",
            start_offset="-05:00",
            end_offset="-06:00",
        )
        self.assertEqual(args["time_min"], "2026-11-01T01:30:00-05:00")
        self.assertEqual(args["time_max"], "2026-11-01T01:45:00-06:00")

    def test_malformed_day_overnight_and_unrelated_payload_fields_are_rejected(self):
        for changes in (
            {"day": {"kind": "offset", "days": True}},
            {"day": {"kind": "tomorrow", "value": "2027-01-03"}},
            {"day": {"kind": "date", "value": "2027-02-30"}},
            {"day": {"kind": "tomorrow"}, "start_time": "9 AM"},
            {"day": {"kind": "tomorrow"}, "start_time": "23:00", "end_time": "01:00"},
            {"day": {"kind": "tomorrow"}, "summary": "Do not turn a read into an event"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.compiled(**changes)

    def test_model_registry_replaces_provider_windows_without_granting_dispatch(self):
        caps = self.pilot.reasoning_capabilities("owner")
        self.assertIn(calendar.NAME, caps)
        self.assertNotIn("calendar.create", caps)
        variants = caps[calendar.NAME]["parameters"]["anyOf"]
        self.assertEqual(
            [variant["properties"]["operation"]["const"] for variant in variants], sorted(calendar.OPERATIONS)
        )
        self.assertNotIn(calendar.NAME, self.pilot.capabilities)
        self.assertNotIn(
            calendar.NAME, calendar.model_capabilities({"gmail.send": CAPABILITIES["gmail.send"]})
        )

    def test_create_schema_cannot_emit_update_identifiers_or_read_windows(self):
        from imperium.pilot.reasoning import _plan_schema

        caps = self.pilot.reasoning_capabilities("owner")
        schema = _plan_schema(caps)
        plan = next(
            choice
            for choice in schema["properties"]["action"]["anyOf"]
            if choice.get("properties", {}).get("name", {}).get("const") == calendar.NAME
        )
        branches = plan["properties"]["arguments"]["anyOf"]
        create = next(
            branch for branch in branches if branch["properties"]["operation"]["const"] == "calendar.create"
        )
        self.assertFalse(create["additionalProperties"])
        self.assertTrue({"summary", "day", "start_time", "end_time"} <= set(create["required"]))
        self.assertTrue(
            {"event_id", "etag", "calendar_ids", "time_min", "time_max"}.isdisjoint(create["properties"])
        )

    def test_only_update_schema_exposes_and_requires_exact_identifiers(self):
        variants = self.pilot.reasoning_capabilities("owner")[calendar.NAME]["parameters"]["anyOf"]
        for variant in variants:
            operation = variant["properties"]["operation"]["const"]
            with self.subTest(operation=operation):
                if operation == "calendar.update":
                    self.assertTrue({"event_id", "etag", "attendees"} <= set(variant["required"]))
                else:
                    self.assertTrue({"event_id", "etag"}.isdisjoint(variant["properties"]))

    def test_schema_copies_do_not_mutate_the_connected_capability_registry(self):
        original = deepcopy(CAPABILITIES)
        first = calendar.model_capabilities(CAPABILITIES)
        first[calendar.NAME]["parameters"]["anyOf"][0]["properties"]["day"]["anyOf"].clear()
        fresh = calendar.model_capabilities(CAPABILITIES)
        self.assertEqual(len(fresh[calendar.NAME]["parameters"]["anyOf"][0]["properties"]["day"]["anyOf"]), 4)
        self.assertEqual(CAPABILITIES, original)

    def test_old_model_create_with_blank_update_fields_is_still_rejected(self):
        self.model.action["arguments"].update(
            operation="calendar.create", summary="Reef review", event_id="", etag=""
        )
        self.assertIsNone(self.propose("Prepare Reef review tomorrow, 9 AM to 10 AM."))
        self.assertEqual(self.http.calls, [])

    def test_compact_prompt_catalog_expands_to_the_exact_wire_contract(self):
        cap = self.pilot.reasoning_capabilities("owner")[calendar.NAME]
        display = deepcopy(cap["catalog_parameters"])
        definitions = display.pop("$defs")
        for branch in display["anyOf"]:
            for key in ("day", "end_day"):
                self.assertEqual(branch["properties"][key], {"$ref": "#/$defs/calendar_day"})
                branch["properties"][key] = deepcopy(definitions["calendar_day"])
        self.assertEqual(display, cap["parameters"])
        self.assertNotIn("$ref", encode(cap["parameters"]))

    def test_operation_descriptions_remain_bound_to_the_connected_provider(self):
        variants = self.pilot.reasoning_capabilities("owner")[calendar.NAME]["parameters"]["anyOf"]
        for variant in variants:
            operation = variant["properties"]["operation"]
            self.assertEqual(operation["description"], CAPABILITIES[operation["const"]]["description"])

    def test_sms_saves_raw_proposal_separately_from_exact_unapproved_payload(self):
        action = self.propose()
        self.assertEqual(action["state"], "proposed")
        self.assertIsNone(action["approved_until"])
        self.assertEqual(action["args"]["arguments"]["time_min"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(action["args"]["calendar_plan"]["proposal"], self.model.action)
        self.assertEqual(self.http.calls, [])
        calendar.validate_dispatch(self.store, action)

    def test_owner_relative_day_is_resolved_before_review_and_raw_proposal_is_preserved(self):
        self.model.action["arguments"]["day"] = {"kind": "date", "value": "2027-01-03"}
        task = self.propose()
        proof = task["args"]["calendar_plan"]
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(proof["proposal"], self.model.action)
        self.assertEqual(proof["anchor_reference"], {"kind": "tomorrow"})
        self.assertEqual(task["state"], "proposed")
        self.assertIsNone(task["approved_until"])
        calendar.validate_dispatch(self.store, task)
        self.assertEqual(self.http.calls, [])

    def test_owner_weekday_is_computed_without_model_date_arithmetic(self):
        self.now = datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp()
        self.model.action["arguments"]["day"] = {"kind": "date", "value": "2026-12-03"}
        task = self.propose("Check primary this Friday from 9 AM to 10 AM.")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-12-04T09:00:00-06:00")
        calendar.validate_dispatch(self.store, task)

    def test_inline_repair_inherits_an_explicit_week_and_clock_window(self):
        self.now = datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp()
        self.model.action["arguments"]["day"] = {"kind": "date", "value": "2026-12-03"}
        task = self.propose(
            "Check primary this Thursday from two p m to two thirty p m, actually Friday, same time."
        )
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-12-04T14:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2026-12-04T14:30:00-06:00")
        proof = task["args"]["calendar_plan"]
        self.assertEqual(proof["version"], 3)
        self.assertEqual(proof["anchor_reference"], {"kind": "weekday", "weekday": "friday", "week": "this"})
        self.assertEqual(
            self.model.calls[-1]["calendar_reference"],
            {
                "day": proof["anchor_reference"],
                "start_time": "14:00",
                "end_time": "14:30",
            },
        )
        self.assertEqual(proof["proposal"], self.model.action)
        self.assertTrue(proof["uses_owner_timezone"])
        self.assertEqual((task["state"], task["approved_until"]), ("proposed", None))
        self.assertEqual(self.http.calls, [])
        calendar.validate_dispatch(self.store, task)

    def test_inline_repair_uses_the_final_explicit_day_window_and_zone(self):
        self.model.action["arguments"].update(
            day={"kind": "date", "value": "2026-12-03"},
            timezone="America/Chicago",
        )
        task = self.propose(
            "Check December 3, 2026 at 10 AM to 11 AM America/Chicago. "
            "Correction, December 4, 2026 from 14:15 to 15:30 America/Los_Angeles."
        )
        args = task["args"]
        self.assertEqual(args["arguments"]["time_min"], "2026-12-04T14:15:00-08:00")
        self.assertEqual(args["arguments"]["time_max"], "2026-12-04T15:30:00-08:00")
        self.assertEqual(args["calendar_plan"]["zone"], "America/Los_Angeles")
        self.assertFalse(args["calendar_plan"]["uses_owner_timezone"])
        self.assertEqual(args["calendar_plan"]["proposal"], self.model.action)
        calendar.validate_dispatch(self.store, task)

    def test_inline_repair_shares_an_explicit_period_within_the_same_hour(self):
        for wording in (
            "from 2 to 2:30 PM",
            "from two to two thirty p m",
            "between 2:10 and 2:40 PM",
        ):
            with self.subTest(wording=wording):
                reference, clocks, zone = calendar._inline_day_repair(
                    f"Check this Thursday {wording}, actually Friday, same time."
                )
                self.assertEqual(reference, {"kind": "weekday", "weekday": "friday", "week": "this"})
                self.assertEqual(clocks, ["14:10", "14:40"] if "between" in wording else ["14:00", "14:30"])
                self.assertIsNone(zone)

    def test_inline_repair_asks_for_final_times_instead_of_reusing_an_old_window(self):
        self.assertIsNone(
            self.propose("Check primary this Thursday from 2 PM to 2:30 PM, actually Friday at 4.")
        )
        with self.store.db() as db:
            replies = [
                json.loads(row[0])["body"] for row in db.execute("SELECT args FROM tasks WHERE kind='sms'")
            ]
        self.assertTrue(any("final start and end times" in reply for reply in replies), replies)
        self.assertEqual(
            self.model.calls[-1]["calendar_reference"], {"needs": "start and end times with AM or PM"}
        )
        self.assertEqual(self.http.calls, [])

    def test_absolute_check_compiles_exact_primary_window_when_model_is_unavailable(self):
        self.model.ready = lambda: False
        self.pilot.daily_model_calls = 0
        task = self.propose("Check my calendar Friday, January 1, 2027 from 9 AM to 10 AM.")
        self.assertEqual(self.model.calls, [])
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["name"], "calendar.availability")
        self.assertEqual(
            task["args"]["arguments"],
            {
                "calendar_ids": ["primary"],
                "time_min": "2027-01-01T09:00:00-06:00",
                "time_max": "2027-01-01T10:00:00-06:00",
            },
        )
        self.assertEqual(self.http.calls, [])
        self.pilot._action(self.running(task))
        self.assertEqual(self.store.task(task["id"])["state"], "verified")
        self.assertEqual(sum(url.endswith("/freeBusy") for _, url, _ in self.http.calls), 1)

    def test_absolute_voice_check_uses_explicit_timezone_without_model(self):
        self.model.ready = lambda: False
        self.pilot.daily_model_calls = 0
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Could you please check the primary calendar on 2027-01-05 between 14:00 and 15:30 in America/New_York?"
        reply = session.generate(text, *session.begin(text))
        task = self.store.task(reply["action_id"])
        self.assertEqual(reply["timing"]["planning_path"], "calendar-absolute-availability")
        self.assertEqual(reply["timing"]["model_ms"], 0)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-05T14:00:00-05:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2027-01-05T15:30:00-05:00")
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_relative_availability_uses_authenticated_intake_and_freezes_the_exact_review(self):
        self.model.ready = lambda: False
        self.pilot.daily_model_calls = 0
        task = self.propose("Check when I'm free tomorrow from 8 AM to noon.", delay=120)
        self.assertIsNotNone(task)
        exact = {
            "calendar_ids": ["primary"],
            "time_min": "2027-01-01T08:00:00-06:00",
            "time_max": "2027-01-01T12:00:00-06:00",
        }
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"], exact)
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])
        self.pilot._action(self.running(task))
        self.assertEqual(self.store.task(task["id"])["state"], "verified")
        self.assertEqual(len(self.http.calls), 1)
        self.assertEqual(self.http.calls[0][2]["json"]["timeMin"], exact["time_min"])
        self.assertEqual(self.http.calls[0][2]["json"]["timeMax"], exact["time_max"])
        self.assertFalse(self.store.approve("owner", task["id"]))

    def test_voice_relative_availability_uses_an_explicit_zone_and_spoken_clocks(self):
        self.model.ready = lambda: False
        self.pilot.daily_model_calls = 0
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "When am I free tomorrow between two p m and three thirty p m in America/New_York?"
        reply = session.generate(text, *session.begin(text))
        self.assertEqual(reply["timing"].get("planning_path"), "calendar-relative-availability")
        self.assertEqual(reply["timing"]["model_ms"], 0)
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-02T14:00:00-05:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2027-01-02T15:30:00-05:00")
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_relative_availability_period_answer_requires_the_presented_question(self):
        self.model.ready = lambda: False
        self.pilot.daily_model_calls = 0
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Am I free tomorrow from 9 to 10?"
        unplayed = session.generate(text, *session.begin(text))
        self.assertIsNone(unplayed["action_id"])
        premature = session.generate("PM", *session.begin("PM"))
        self.assertIsNone(premature["action_id"])
        question = session.generate(text, *session.begin(text))
        self.assertIn("Did you mean AM or PM", question["text"])
        self.assertIsNone(question["action_id"])
        self.assertTrue(session.acknowledge(question["generation"], len(question["text"]), complete=True))
        answer = session.generate("PM", *session.begin("PM"))
        task = self.store.task(answer["action_id"])
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-01T21:00:00-06:00")
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_existing_calendar_period_question_accepts_a_legacy_range(self):
        self.model.ready = lambda: False
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Check my calendar tomorrow between 9 to 10."
        question = session.generate(text, *session.begin(text))
        self.assertEqual(question["timing"].get("planning_path"), "calendar-clock-question")
        self.assertTrue(session.acknowledge(question["generation"], len(question["text"]), complete=True))
        answer = session.generate("AM", *session.begin("AM"))
        self.assertEqual(answer["timing"].get("planning_path"), "calendar-clock-answer")
        task = self.store.task(answer["action_id"])
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_reported_and_compound_availability_do_not_use_the_direct_read(self):
        self.model.action = None
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        for text in (
            'The example says "Check when I am free tomorrow from 8 AM to noon."',
            "Check when I am free tomorrow from 8 AM to noon and tell Joe.",
            "Check when I am free tomorrow from 8 AM to noon on the team calendar.",
            "Am I free tomorrow from 8 AM and 10 AM?",
        ):
            with self.subTest(text=text):
                reply = session.generate(text, *session.begin(text))
                self.assertNotIn("planning_path", reply["timing"])
                self.assertIsNone(reply["action_id"])
                self.assertEqual(self.model.calls[-1]["history"][-1]["content"], text)
        self.assertEqual(len(self.model.calls), 4)
        self.assertEqual(self.http.calls, [])

    def test_absolute_check_asks_when_weekday_conflicts_with_the_date(self):
        self.assertIsNone(self.propose("Check my calendar Thursday January 1, 2027 from 9 AM to 10 AM."))
        result = self.store.task(identity("owner", "conversation", "request"))["result"]
        self.assertIn("Which exact calendar date", result["reply"])
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_absolute_check_asks_for_am_or_pm_when_both_hours_are_bare(self):
        self.assertIsNone(self.propose("Check my calendar January 1, 2027 from 9 to 10."))
        result = self.store.task(identity("owner", "conversation", "request"))["result"]
        self.assertIn("AM or PM", result["reply"])
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_absolute_check_asks_for_an_offset_during_the_repeated_hour(self):
        self.assertIsNone(self.propose("Check my calendar November 7, 2027 from 1:30 AM to 2:30 AM."))
        result = self.store.task(identity("owner", "conversation", "request"))["result"]
        self.assertIn("local time is repeated", result["reply"])
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_quoted_absolute_check_remains_an_ordinary_model_turn(self):
        text = 'This is an example: "Check my calendar January 1, 2027 from 9 AM to 10 AM."'
        self.model.action = None
        self.assertIsNone(self.propose(text))
        self.assertEqual(self.model.calls[-1]["history"][-1]["content"], text)
        self.assertEqual(self.http.calls, [])

    def test_answer_to_clock_question_keeps_the_corrected_day(self):
        self.now = datetime.fromisoformat("2026-12-08T18:00:00+00:00").timestamp()
        self.model.action["arguments"].update(
            day={"kind": "date", "value": "2026-12-10"},
            start_time="10:00",
            end_time="11:00",
        )
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        original = "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
        self.pilot.daily_model_calls = 0
        self.model.ready = lambda: False
        question = voice.generate(original, *voice.begin(original))
        self.assertIsNone(question["action_id"])
        self.assertIn("final start and end times", question["text"])
        self.assertEqual(question["timing"]["planning_path"], "calendar-clock-question")
        self.assertTrue(voice.acknowledge(question["generation"], len(question["text"]), complete=True))
        answer = "2 to 2:30 PM, please."
        reply = voice.generate(answer, *voice.begin(answer))
        self.assertEqual(reply["timing"]["planning_path"], "calendar-clock-answer")
        self.assertEqual(reply["timing"]["model_ms"], 0)
        self.assertEqual(self.model.calls, [])
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-12-11T14:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2026-12-11T14:30:00-06:00")
        self.assertEqual(task["state"], "proposed")
        self.assertIsNone(task["approved_until"])
        self.assertEqual(self.http.calls, [])
        calendar.validate_dispatch(self.store, task)
        repeated = voice.generate(answer, *voice.begin(answer))
        self.assertIsNone(repeated["action_id"])
        self.assertIn("give the day and full time range", repeated["text"])
        calendar.validate_dispatch(self.store, task)
        self.now += 86400
        self.assertIsNone(
            calendar.planning_reference(
                self.store,
                "owner",
                task["args"]["calendar_plan"]["source_event_id"],
                answer,
                "America/Chicago",
            )
        )
        self.now -= 86400
        with self.store.db() as db:
            db.execute(
                "UPDATE messages SET content=replace(content,'Friday','Saturday') WHERE content=?",
                (original,),
            )
        with self.assertRaisesRegex(ProviderError, "calendar-plan-needs-fresh-review"):
            calendar.validate_dispatch(self.store, task)

    def test_unheard_question_cannot_carry_an_earlier_calendar_day(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        original = "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
        question = voice.generate(original, *voice.begin(original))
        self.assertTrue(voice.acknowledge(question["generation"], 12))
        answer = "From 2 PM to 2:30 PM."
        result = voice.generate(answer, *voice.begin(answer))
        self.assertIsNone(result["action_id"])
        self.assertIn("give the day and full time range", result["text"])
        self.assertEqual(self.http.calls, [])

    def guest_question(self, voice):
        self.model.action["arguments"].update(
            operation="calendar.create",
            summary="Reef review",
            description="Bring the notes.",
            attendees=["guessed@example.test"],
            send_updates="all",
        )
        original = 'Schedule Reef review tomorrow from 9 AM to 10 AM and invite Joe. Description exactly "Bring the notes."'
        question = voice.generate(original, *voice.begin(original))
        self.assertIsNone(question["action_id"])
        self.assertIn("each exact email address", question["text"])
        return question

    def test_guest_followup_freezes_the_meeting_and_requires_fresh_review(self):
        self.store.grant("owner", "calendar.create", {}, self.now + 3600)
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        question = self.guest_question(voice)
        self.assertTrue(voice.acknowledge(question["generation"], len(question["text"]), complete=True))
        self.now += 75  # The owner's date changes before answering.
        self.pilot.store = self.store = Store(self.root / "pilot.sqlite3", clock=lambda: self.now)
        self.pilot.reasoner = None
        text = "Use joe@example.test and lee@example.test."
        reply = voice.generate(text, *voice.begin(text))
        self.assertEqual(reply["timing"].get("planning_path"), "calendar-guest-answer")
        self.assertEqual(len(self.model.calls), 1)
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        expected = {
            "summary": "Reef review",
            "description": "Bring the notes.",
            "calendar_id": "primary",
            "start": "2027-01-01T09:00:00-06:00",
            "end": "2027-01-01T10:00:00-06:00",
            "timezone": "America/Chicago",
            "attendees": ["joe@example.test", "lee@example.test"],
            "send_updates": "all",
        }
        self.assertEqual(task["args"]["arguments"], expected)
        self.assertEqual(self.http.calls, [])
        self.pilot._action(self.running(task))
        self.assertEqual(self.store.task(task["id"])["state"], "verified")
        [event] = self.http.events.values()
        self.assertEqual([attendee["email"] for attendee in event["attendees"]], expected["attendees"])
        self.assertEqual(self.http.create_count, 1)

    def test_guest_followup_cannot_use_a_partially_played_question(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        question = self.guest_question(voice)
        self.assertTrue(voice.acknowledge(question["generation"], 12))
        text = "joe@example.test"
        reply = voice.generate(text, *voice.begin(text))
        self.assertIsNone(reply["action_id"])
        self.assertIn("couldn't match", reply["text"])
        self.assertEqual(len(self.model.calls), 1)
        self.assertEqual(self.http.calls, [])

    def test_loose_guest_address_after_an_intervening_turn_stays_in_conversation(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        question = self.guest_question(voice)
        self.assertTrue(voice.acknowledge(question["generation"], len(question["text"]), complete=True))
        self.model.action = None
        topic = "What's up?"
        voice.generate(topic, *voice.begin(topic))
        text = "joe@example.test"
        reply = voice.generate(text, *voice.begin(text))
        self.assertIsNone(reply["action_id"])
        self.assertEqual(self.model.calls[-1]["history"][-1]["content"], text)
        self.assertEqual(self.http.calls, [])

    def test_guest_followup_preserves_a_no_guests_reply_and_erases_pending_fields_on_disconnect(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        question = self.guest_question(voice)
        self.assertTrue(voice.acknowledge(question["generation"], len(question["text"]), complete=True))
        self.pilot.reasoner = None
        text = "No guests."
        reply = voice.generate(text, *voice.begin(text))
        self.assertIsNotNone(reply["action_id"])
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["args"]["arguments"]["attendees"], [])
        self.assertEqual(task["args"]["arguments"]["send_updates"], "none")
        self.assertEqual(self.http.calls, [])
        self.store.revoke("owner", "google")
        with self.store.read_db() as db:
            self.assertIsNone(
                db.execute("SELECT id FROM activity WHERE event=?", (calendar.GUEST_QUESTION,)).fetchone()
            )
        self.assertEqual(self.store.task(task["id"])["state"], "cancelled")
        self.assertFalse(self.store.approve("owner", task["id"]))

    def test_spoken_pm_keeps_original_booking_day_and_explicit_duration(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        self.model.ready = lambda: False
        original = "Schedule Rehearsal tomorrow at three for one hour."
        question = voice.generate(original, *voice.begin(original))
        self.assertIn("Did you mean AM or PM", question["text"])
        self.assertIsNone(question["action_id"])
        self.assertTrue(voice.acknowledge(question["generation"], len(question["text"]), complete=True))
        self.now += 75  # The owner’s local date changes before answering.
        self.pilot.store = self.store = Store(self.root / "pilot.sqlite3", clock=lambda: self.now)
        reply = voice.generate("P M.", *voice.begin("P M."))
        self.assertEqual(reply["timing"]["planning_path"], "calendar-clock-answer")
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(
            task["args"]["arguments"],
            {
                "summary": "Rehearsal",
                "start": "2027-01-01T15:00:00-06:00",
                "end": "2027-01-01T16:00:00-06:00",
                "timezone": "America/Chicago",
                "calendar_id": "primary",
                "attendees": [],
                "send_updates": "none",
            },
        )
        self.assertEqual(self.model.calls, [])
        repeated = voice.generate("PM", *voice.begin("PM"))
        self.assertIsNone(repeated["action_id"])
        self.assertIn("day and full time", repeated["text"])
        self.assertEqual(self.http.calls, [])
        self.pilot._action(self.running(task))
        self.assertEqual(self.store.task(task["id"])["state"], "verified")
        self.assertEqual(self.http.create_count, 1)

    def test_unheard_period_question_cannot_start_review(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        original = "Schedule Rehearsal tomorrow at three for one hour."
        question = voice.generate(original, *voice.begin(original))
        self.assertIn("Did you mean AM or PM", question["text"])
        self.assertTrue(voice.acknowledge(question["generation"], 12))
        reply = voice.generate("PM", *voice.begin("PM"))
        self.assertIsNone(reply["action_id"])
        self.assertIn("day and full time", reply["text"])
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_daypart_without_an_adjacent_calendar_question_stays_in_conversation(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        self.model.action = None
        original = "Schedule Rehearsal tomorrow at three for one hour."
        question = voice.generate(original, *voice.begin(original))
        self.assertTrue(voice.acknowledge(question["generation"], len(question["text"]), complete=True))
        other_topic = "What time is it?"
        voice.generate(other_topic, *voice.begin(other_topic))
        for answer in ("In the morning.", "In the afternoon.", "In the evening."):
            reply = voice.generate(answer, *voice.begin(answer))
            self.assertIsNone(reply["action_id"])
            self.assertNotIn("planning_path", reply["timing"])
        self.assertEqual(len(self.model.calls), 3)
        self.assertEqual(self.http.calls, [])

    def test_period_answer_expires_and_cannot_skip_an_intervening_turn(self):
        voice = LocalVoiceSession(self.pilot, "owner", lifetime=1800)
        self.addCleanup(voice.close)
        original = "Check my calendar tomorrow from 9 to 10."
        for expired in (True, False):
            with self.subTest(expired=expired):
                question = voice.generate(original, *voice.begin(original))
                self.assertIn("Did you mean AM or PM", question["text"])
                self.assertTrue(
                    voice.acknowledge(question["generation"], len(question["text"]), complete=True)
                )
                if expired:
                    self.now += 901
                else:
                    voice.generate("What time is it?", *voice.begin("What time is it?"))
                reply = voice.generate("AM", *voice.begin("AM"))
                self.assertIsNone(reply["action_id"])
                self.assertIn("day and full time", reply["text"])
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.http.calls, [])

    def test_period_proof_freezes_an_overnight_explicit_duration(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        original = "Schedule Rehearsal tomorrow at eleven for 2 hours."
        question = voice.generate(original, *voice.begin(original))
        self.assertIn("Did you mean AM or PM", question["text"])
        self.assertTrue(voice.acknowledge(question["generation"], len(question["text"]), complete=True))
        answer = voice.generate("PM", *voice.begin("PM"))
        task = self.store.task(answer["action_id"])
        self.assertEqual(task["args"]["arguments"]["start"], "2027-01-01T23:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["end"], "2027-01-02T01:00:00-06:00")
        with self.store.db() as db:
            db.execute(
                "UPDATE messages SET content=replace(content,'eleven','ten') WHERE content=?", (original,)
            )
        self.assertFalse(self.store.approve("owner", task["id"]))
        with self.assertRaisesRegex(ProviderError, "calendar-plan-needs-fresh-review"):
            calendar.validate_dispatch(self.store, task)
        self.assertEqual(self.http.calls, [])

    def test_incomplete_spoken_clock_answer_cannot_start_a_review(self):
        for answer in ("from two p m", "from to empty three p m"):
            with self.subTest(answer=answer):
                voice = LocalVoiceSession(self.pilot, "owner")
                self.addCleanup(voice.close)
                original = (
                    "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
                )
                question = voice.generate(original, *voice.begin(original))
                self.assertTrue(
                    voice.acknowledge(question["generation"], len(question["text"]), complete=True)
                )
                calls = len(self.model.calls)
                reply = voice.generate(answer, *voice.begin(answer))
                self.assertIsNone(reply["action_id"])
                self.assertIn("give the day and full time range", reply["text"])
                self.assertEqual(len(self.model.calls), calls)
                voice.close()
        self.assertEqual(self.http.calls, [])

    def test_clock_continuation_by_text_requires_fresh_review_with_a_standing_grant(self):
        self.now = datetime.fromisoformat("2026-12-08T18:00:00+00:00").timestamp()
        self.store.grant("owner", "calendar.availability", {}, self.now + 3600)
        original = "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
        self.pilot.daily_model_calls = 0
        self.model.ready = lambda: False
        self.assertIsNone(self.propose(original))
        answer = "Between 2 PM and 2:30 PM."
        self.assertEqual(self.store.receive("owner", "answer", answer), "accepted")
        for _ in range(4):
            work = self.store.claim()
            self.assertIsNotNone(work)
            if work["kind"] == "conversation":
                self.pilot._conversation(work)
                break
            self.store.finish(work, "verified")
        with self.store.db() as db:
            (action_id,) = db.execute("SELECT id FROM tasks WHERE kind='action'").fetchone()
        task = self.store.task(action_id)
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-12-11T14:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2026-12-11T14:30:00-06:00")
        self.assertEqual(task["args"]["arguments"]["calendar_ids"], ["primary"])
        self.assertEqual(task["state"], "proposed")
        self.assertTrue(task["args"]["approval_required"])
        self.assertEqual(self.model.calls, [])
        self.assertIsNone(task["approved_until"])
        calendar.validate_dispatch(self.store, task)
        self.assertEqual(self.http.calls, [])

    def test_direct_question_leaves_compound_or_reported_requests_to_the_model(self):
        correction = "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four"
        self.model.action = None
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        for utterance in (
            f'What does "{correction}" mean?',
            f"I told Riley to {correction.lower()}.",
            f"{correction}, and send the invitation to Riley.",
            "Check my primary calendar and send the invitation this Thursday, actually Friday at four.",
        ):
            with self.subTest(utterance=utterance):
                reply = voice.generate(utterance, *voice.begin(utterance))
                self.assertIsNone(reply["action_id"])
                self.assertNotIn("planning_path", reply["timing"])
        self.assertEqual(len(self.model.calls), 4)
        with self.store.db() as db:
            row = db.execute("SELECT COUNT(*) FROM activity WHERE event=?", (calendar.CLOCK_QUESTION,))
            self.assertEqual(row.fetchone()[0], 0)

    def test_bound_clock_answer_cannot_fall_back_to_its_cached_date_after_source_loss(self):
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        original = "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
        question = voice.generate(original, *voice.begin(original))
        self.assertTrue(voice.acknowledge(question["generation"], len(question["text"]), complete=True))
        answer = "Between 2 PM and 2:30 PM."
        _, event, _ = voice.begin(answer)
        account = self.store.account("owner")
        action = calendar.question_answer_action(self.pilot, account, event, answer)
        self.assertIsNotNone(action)
        with self.store.db() as db:
            db.execute("DELETE FROM activity WHERE event=?", (calendar.CLOCK_QUESTION,))
            db.execute("DELETE FROM messages WHERE content=?", (original,))
        with self.assertRaisesRegex(ProviderError, "calendar-clock-question-unavailable"):
            calendar.for_turn(self.store, account, event, action, CAPABILITIES, bound_question_answer=True)
        self.assertEqual(self.http.calls, [])

    def test_voice_reference_uses_only_the_current_authorized_turn(self):
        self.now = datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp()
        text = "Check primary this Thursday between 2:10 and 2:40 PM, actually Friday, same time."
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        reply = voice.generate(text, *voice.begin(text))
        task = self.store.task(reply["action_id"])
        self.assertEqual(
            self.model.calls[-1]["calendar_reference"],
            {
                "day": {"kind": "weekday", "weekday": "friday", "week": "this"},
                "start_time": "14:10",
                "end_time": "14:40",
            },
        )
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2026-12-04T14:10:00-06:00")
        self.assertIsNone(task["approved_until"])
        self.assertEqual(self.http.calls, [])

        quoted = 'What does "' + text + '" mean?'
        self.model.action = None
        ordinary = voice.generate(quoted, *voice.begin(quoted))
        self.assertNotIn("calendar_reference", self.model.calls[-1])
        self.assertIsNone(ordinary["action_id"])

    def test_reference_cannot_be_supplied_by_an_old_turn_or_disconnected_catalog(self):
        text = "Check this Thursday from 2 to 2:30 PM, actually Friday, same time."
        self.assertEqual(self.store.receive("owner", "source", text), "accepted")
        context = {"event_id": "source", "text": text, "timezone": "America/Chicago"}
        self.assertIn("calendar_reference", self.pilot.reasoning_context("owner", **context))
        self.assertNotIn("calendar_reference", self.pilot.reasoning_context("unknown", **context))
        self.assertNotIn(
            "calendar_reference", self.pilot.reasoning_context("owner", **(context | {"text": text + "?"}))
        )
        self.pilot.local_token_store = self.tokens
        self.tokens.revoke("owner")
        self.assertNotIn("calendar_reference", self.pilot.reasoning_context("owner", **context))
        self.pilot.local_token_store = None
        self.now += 86400
        self.assertNotIn("calendar_reference", self.pilot.reasoning_context("owner", **context))

    def test_inline_repair_refuses_ambiguous_date_or_clock_and_ignores_composed_payload(self):
        for prefix, suffix, missing in (
            ("Thursday", "Friday", "date"),
            ("this Thursday", "Friday or Saturday", "date"),
            ("this Thursday", "Friday December 5, 2026", "date"),
            ("this Thursday", "Friday December 4", "date"),
            ("this Thursday", "next Friday", "date"),
            ("this Thursday", "not Friday", "date"),
            ("this Thursday", "Friday morning", "time"),
            ("this Thursday", "Friday from 2 to 3 PM", "time"),
            ("this Thursday", "Friday this week from two empty three p m", "time"),
            ("this Thursday", "Friday at for", "time"),
            ("this Thursday", "Friday one to two", "time"),
            ("this Thursday", "Friday an hour later", "time"),
            ("this Thursday", "Friday after lunch", "time"),
            ("this Thursday", "Friday at 2 PM and 3 PM", "time"),
            ("this Thursday", "Friday from 02:30 to 03:15", "time"),
            ("this Thursday", "Friday from 23:30 to 00:15", "time"),
            ("this Thursday", "Friday Eastern time", "zone"),
            ("this Thursday", "Friday, same time, not America/Los_Angeles", "zone"),
        ):
            with (
                self.subTest(prefix=prefix, suffix=suffix),
                self.assertRaisesRegex(ProviderError, f"calendar-inline-repair-{missing}"),
            ):
                calendar._inline_day_repair(f"Check {prefix} from 2 PM to 3 PM, actually {suffix}.")
        for text in (
            'Create this Thursday from 2 PM to 3 PM, summary exactly "Actually, Friday".',
            "Create this Thursday from 2 PM to 3 PM. Description is actually Friday.",
            "Create this Thursday from 2 PM to 3 PM with “Actually Friday” as the title.",
            "Create this Thursday from 2 PM to 3 PM for an event called Actually Friday.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(calendar._inline_day_repair(text))

    def test_version_two_proof_keeps_its_original_resolution_rules(self):
        self.now = datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp()
        text = "Check this Thursday from 2 PM to 2:30 PM, actually Friday, same time."
        proposal = deepcopy(self.model.action)
        proposal["arguments"]["day"] = {"kind": "date", "value": "2026-12-03"}
        prev, reference = calendar._effective_action(proposal, text, self.now, "America/Chicago", version=2)
        resolved, proof = calendar.compile_plan(
            prev, anchor=self.now, owner_timezone="America/Chicago", event_id="v2", capabilities=CAPABILITIES
        )
        proof.update(
            version=2, anchor_reference=reference, source_digest=hashlib.sha256(text.encode()).hexdigest()
        )
        source = dict(
            event_id="v2",
            source_created=self.now,
            source_text=text,
            owner_timezone="America/Chicago",
            capabilities=CAPABILITIES,
        )
        self.assertEqual(resolved["arguments"]["time_min"], "2026-12-03T09:00:00-06:00")
        calendar.validate_saved(proof, resolved["name"], resolved["arguments"], **source)
        proof["version"] = 3
        with self.assertRaisesRegex(ProviderError, "calendar-plan-needs-fresh-review"):
            calendar.validate_saved(proof, resolved["name"], resolved["arguments"], **source)

    def test_non_temporal_event_labels_do_not_hide_the_requested_relative_day(self):
        self.model.action["arguments"].update(
            operation="calendar.create",
            day={"kind": "today"},
            summary="Reef review",
            description="Tell Houston tomorrow",
            attendees=["robin@example.test"],
            send_updates="none",
        )
        task = self.propose(
            "Prepare an event tomorrow, 9 AM to 10 AM. Summary exactly Reef review. "
            'Description exactly "Tell Houston tomorrow". Invite only robin@example.test. '
            "Do not send attendee updates."
        )
        self.assertEqual(task["args"]["arguments"]["start"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["description"], "Tell Houston tomorrow")
        self.assertEqual(task["args"]["calendar_plan"]["proposal"], self.model.action)
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(self.http.calls, [])

    def test_invitee_scope_refuses_a_model_guessed_address_with_a_standing_grant(self):
        self.store.grant("owner", "calendar.create", {}, self.now + 3600)
        self.model.action["arguments"].update(
            operation="calendar.create",
            summary="Reef review",
            attendees=["guessed@example.test"],
            send_updates="all",
        )
        self.assertIsNone(self.propose("Schedule Reef review tomorrow from 9 AM to 10 AM and invite Joe."))
        self.assertIn("each exact email address", self.store.history("owner")[-1]["content"])
        self.assertEqual(self.http.calls, [])

    def test_invitee_scope_does_not_omit_a_named_guest_in_voice(self):
        self.model.action["arguments"].update(operation="calendar.create", summary="Reef review")
        self.store.set_preferences("owner", {"communication": {"wording_profile": "robotic"}})
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Schedule a meeting with Joe tomorrow from 9 AM to 10 AM."
        reply = session.generate(text, *session.begin(text))
        self.assertIsNone(reply["action_id"])
        self.assertTrue(reply["text"].startswith("Confirm the guest list."))
        self.assertIn("each exact email address", reply["text"])
        self.assertEqual(self.http.calls, [])

    def test_invitee_scope_treats_an_address_inside_the_description_as_data(self):
        address = "desk@example.test"
        self.model.action["arguments"].update(
            operation="calendar.create", summary="Reef review", attendees=[address], send_updates="all"
        )
        self.assertIsNone(
            self.propose(
                'Schedule Reef review tomorrow from 9 AM to 10 AM. Description exactly "Invite desk@example.test".'
            )
        )
        self.assertIn("each exact email address", self.store.history("owner")[-1]["content"])
        self.assertEqual(self.http.calls, [])

    def test_invitee_scope_verifies_the_exact_guest_list_after_approval(self):
        addresses = ["sam+reef@example.test", "robin@example.test"]
        self.model.action["arguments"].update(
            operation="calendar.create", summary="Reef review", attendees=addresses, send_updates="all"
        )
        task = self.propose(
            "Schedule Reef review tomorrow from 9 AM to 10 AM. "
            "Invite only sam+reef@example.test and robin@example.test and send all updates."
        )
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(self.http.calls, [])
        self.pilot._action(self.running(task))
        self.assertEqual(self.store.task(task["id"])["state"], "verified")
        [event] = self.http.events.values()
        self.assertEqual([guest["email"] for guest in event["attendees"]], addresses)
        self.assertEqual(self.http.create_count, 1)

    def test_invitee_scope_refuses_an_omitted_address_from_the_owner_list(self):
        self.model.action["arguments"].update(
            operation="calendar.create", summary="Reef review", attendees=["robin@example.test"]
        )
        self.assertIsNone(
            self.propose(
                "Schedule Reef review tomorrow from 9 AM to 10 AM. Invite robin@example.test and joe@example.test."
            )
        )
        self.assertIn("each exact email address", self.store.history("owner")[-1]["content"])
        self.assertEqual(self.http.calls, [])

    def test_invitee_scope_rechecks_legacy_review_and_approval(self):
        text = "Schedule Reef review tomorrow from 9 AM to 10 AM and invite Joe."
        self.assertEqual(self.store.receive("owner", "legacy-invite", text), "accepted")
        turn = self.store.claim()
        arguments = self.compiled(
            {"kind": "tomorrow"},
            operation="calendar.create",
            summary="Reef review",
            attendees=["guessed@example.test"],
            send_updates="all",
        )
        self.assertTrue(self.store.propose(turn, "calendar.create", arguments, False))
        action = self.store.task(turn["id"])["result"]["action"]
        notice = self.store.claim()
        self.assertFalse(self.store.prepare_sms(notice)["allowed"])
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.http.calls, [])

    def test_invitee_scope_holds_an_old_guessed_address_through_a_date_only_correction(self):
        self.assertEqual(
            self.store.receive(
                "owner", "legacy-invite", "Schedule Reef review tomorrow from 9 AM to 10 AM and invite Joe."
            ),
            "accepted",
        )
        turn = self.store.claim()
        arguments = self.compiled(
            {"kind": "tomorrow"},
            operation="calendar.create",
            summary="Reef review",
            attendees=["guessed@example.test"],
            send_updates="all",
        )
        self.assertTrue(self.store.propose(turn, "calendar.create", arguments, False))
        original = self.store.task(turn["id"])["result"]["action"]
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Actually, Saturday January 2, 2027, same time."
        reply = session.generate(text, *session.begin(text))
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        replacement = self.store.task(reply["action_id"])
        self.assertEqual(replacement["args"]["arguments"]["attendees"], arguments["attendees"])
        self.assertFalse(self.store.approve("owner", replacement["id"]))
        self.assertEqual(self.http.calls, [])

    def test_calendar_creation_cannot_guess_am_or_pm(self):
        self.model.action["arguments"].update(
            operation="calendar.create", summary="Rehearsal", start_time="15:00", end_time="16:00"
        )
        self.assertIsNone(self.propose("Schedule a rehearsal tomorrow at three."))
        self.assertIn("AM or PM", self.store.history("owner")[-1]["content"])
        self.assertEqual(self.http.calls, [])

    def test_availability_cannot_read_an_unqualified_clock_range(self):
        self.store.grant("owner", "calendar.availability", {}, self.now + 3600)
        self.assertIsNone(self.propose("Check my calendar tomorrow from 9 to 10."))
        self.assertIn("AM or PM", self.store.history("owner")[-1]["content"])
        self.assertEqual(self.http.calls, [])

    def test_explicit_clock_suffix_keeps_its_meaning_across_a_range(self):
        task = self.propose("Check my calendar tomorrow from 9 to 10 AM.")
        self.assertEqual(task["args"]["arguments"]["time_min"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["time_max"], "2027-01-01T10:00:00-06:00")
        self.assertEqual(self.http.calls, [])
        self.pilot._action(self.running(task))
        self.assertEqual(self.store.task(task["id"])["state"], "verified")
        self.assertEqual(sum(url.endswith("/freeBusy") for _, url, _ in self.http.calls), 1)

    def test_calendar_creation_cannot_flip_an_explicit_wall_clock(self):
        self.model.action["arguments"].update(
            operation="calendar.create", summary="Rehearsal", start_time="03:00", end_time="04:00"
        )
        self.assertIsNone(self.propose("Schedule a rehearsal tomorrow from 3 PM to 4 PM."))
        self.assertEqual(self.http.calls, [])

    def test_spoken_afternoon_qualifier_reaches_exact_review(self):
        self.model.action["arguments"].update(
            operation="calendar.create", summary="Rehearsal", start_time="15:00", end_time="16:00"
        )
        session = LocalVoiceSession(self.pilot, "owner")
        try:
            text = "Schedule a rehearsal tomorrow at three in the afternoon."
            reply = session.generate(text, *session.begin(text))
            task = self.store.task(reply["action_id"])
            self.assertEqual(task["args"]["arguments"]["start"], "2027-01-01T15:00:00-06:00")
            self.assertEqual(task["state"], "proposed")
        finally:
            session.close()
        self.assertEqual(self.http.calls, [])

    def test_owner_clock_cross_check_handles_common_explicit_formats(self):
        for text, first, last in (
            ("Schedule it at noon.", "12:00", "13:00"),
            ("Schedule it at midnight.", "00:00", "01:00"),
            ("Schedule it at 9AM.", "09:00", "10:00"),
            ("Schedule it from 09:00 to 10:00.", "09:00", "10:00"),
            ("Schedule it from 3 p.m. to 4.", "15:00", "16:00"),
            ("Schedule it between 11 AM and 1 PM.", "11:00", "13:00"),
        ):
            with self.subTest(text=text):
                plan = {"start_time": first, "end_time": last}
                calendar._check_owner_clocks(text, plan)
                with self.assertRaisesRegex(ProviderError, "calendar-clock-source-mismatch"):
                    calendar._check_owner_clocks(text, plan | {"start_time": "23:30"})

    def test_unrelated_update_cannot_complete_a_calendar_request(self):
        self.now = datetime.fromisoformat("2026-11-19T17:00:00+00:00").timestamp()

        def turn(event_id, text):
            self.assertEqual(self.store.receive("owner", event_id, text), "accepted")
            for _ in range(8):
                if not self.pilot.run_once():
                    return
            self.fail("Fixture turn did not drain")

        initial = "Please schedule a rehearsal for next week."
        self.model.action = None
        original = self.model.respond

        def clarify(**context):
            plan, usage = original(**context)
            return plan | {"reply": "What day and time next week should I use?"}, usage

        self.model.respond = clarify
        turn("earlier", initial)
        self.model.respond = original
        seen = []

        def acknowledge(**context):
            seen.append(context)
            return {"action": None, "reply": "Sounds like the club settled on a time."}, {}

        self.model.acknowledgment_ready = lambda: True
        self.model.acknowledge = acknowledge
        plan = {
            "operation": "calendar.create",
            "day": {"kind": "date", "value": "2026-11-27"},
            "start_time": "15:00",
            "end_time": "16:00",
            "summary": "Garden Club Rehearsal",
        }
        self.model.action = {"name": calendar.NAME, "arguments": plan}
        for index, text in enumerate(
            (
                "The garden club settled on Friday at three. I am glad the timing worked out.",
                "The garden club decided on Friday, November 27, 2026 from 3 PM to 4 PM.",
                'I wrote a sample instruction: "Schedule Garden Club Rehearsal Friday at 3 PM."',
                "Use November 27, 2026.",
                "For the rehearsal, use Friday November 27, 2026 from 3 PM to 4 PM.",
            )
        ):
            event_id = f"mixed-topic-{index}"
            turn(event_id, text)
            with self.store.db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                )
        self.assertEqual(len(seen), 5)
        self.assertEqual(seen[0]["channel"], "sms")
        self.assertIn("garden club settled on Friday", seen[0]["text"])
        reply = self.store.task(identity("owner", "conversation", "mixed-topic-0"))["result"]["reply"]
        self.assertEqual(reply, "Sounds like the club settled on a time.")
        self.assertEqual(self.http.calls, [])

        plan["summary"] = "Rehearsal"
        text = "For the rehearsal use Friday November 27, 2026 from 3 PM to 4 PM."
        turn("linked-answer", text)
        with self.store.db() as db:
            [action] = db.execute("SELECT id FROM tasks WHERE kind='action'").fetchall()
        saved = self.store.task(action[0])
        self.assertEqual(saved["state"], "proposed")
        self.assertEqual(saved["args"]["arguments"]["summary"], "Rehearsal")
        self.assertEqual(saved["args"]["arguments"]["start"], "2026-11-27T15:00:00-06:00")
        self.assertEqual(saved["args"]["arguments"]["end"], "2026-11-27T16:00:00-06:00")
        self.pilot._action(self.running(saved))
        self.assertEqual(self.store.task(saved["id"])["state"], "verified")
        self.assertEqual(self.http.create_count, 1)
        self.assertEqual(len(seen), 5)

    def test_unsafe_acknowledgment_cannot_create_work_or_claim_completion(self):
        self.model.action["arguments"].update(operation="calendar.create", summary="Planning session")
        self.model.acknowledgment_ready = lambda: True
        self.model.acknowledge = lambda **_: ({"action": None, "reply": "I've scheduled the meeting."}, {})
        self.assertIsNone(self.propose("The group mentioned a planning session tomorrow."))
        result = self.store.task(identity("owner", "conversation", "request"))["result"]
        self.assertEqual(result["reply"], "I left your calendar alone.")
        with self.store.db() as db:
            requests = db.execute("SELECT COUNT(*) FROM usage WHERE provider='reasoning'").fetchone()[0]
        self.assertEqual(requests, 2)
        self.assertEqual(self.http.calls, [])

    def test_unlinked_create_respects_the_remaining_daily_model_allowance(self):
        self.pilot.daily_model_calls = 1
        self.model.action["arguments"].update(operation="calendar.create", summary="Planning session")
        self.model.acknowledgment_ready = lambda: True
        self.model.acknowledge = lambda **_: self.fail("acknowledgment exceeded request allowance")
        self.assertIsNone(self.propose("The group mentioned a planning session tomorrow."))
        result = self.store.task(identity("owner", "conversation", "request"))["result"]
        self.assertEqual(result["reply"], "I left your calendar alone.")
        self.assertEqual(self.http.calls, [])

    def test_voice_calendar_candidate_with_ambiguous_intent_stays_out_of_review(self):
        self.model.action["arguments"].update(operation="calendar.create", summary="Planning session")
        self.model.acknowledgment_ready = lambda: True
        self.model.acknowledge = lambda **_: (
            {"action": None, "reply": "Sounds like the team found a time that works."},
            {},
        )
        session = LocalVoiceSession(self.pilot, "owner")
        try:
            text = "The team selected tomorrow from 9 AM to 10 AM for the planning session."
            reply = session.generate(text, *session.begin(text))
            self.assertIsNone(reply["action_id"])
            self.assertEqual(reply["text"], "Sounds like the team found a time that works.")
            with self.store.db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                )
        finally:
            session.close()
        self.assertEqual(self.http.calls, [])

    def test_interrupted_calendar_acknowledgment_does_not_release_a_voice_reply(self):
        self.model.action["arguments"].update(operation="calendar.create", summary="Planning session")
        self.model.acknowledgment_ready = lambda: True
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)

        def interrupt(**context):
            self.assertEqual(context["channel"], "voice")
            self.assertIsNotNone(context["cancellation"])
            session.interrupt()
            return {"action": None, "reply": "Sounds like the team found a time that works."}, {}

        self.model.acknowledge = interrupt
        text = "The team selected tomorrow from 9 AM to 10 AM for the planning session."
        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
            session.generate(text, *session.begin(text))
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        self.assertEqual(self.http.calls, [])

    def test_reference_cross_check_does_not_treat_quoted_payload_or_addresses_as_dates(self):
        cases = [
            ('Tomorrow; description exactly "Yesterday or today".', {"kind": "tomorrow"}),
            ('Description exactly "Tomorrow".', None),
            ("Invite tomorrow@example.test on January 3.", None),
            ("Today or tomorrow, whichever is free.", None),
            ("Revisa hoy de 9 AM a 10 AM.", {"kind": "today"}),
            ("Send the notes to Hoy.", None),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(calendar._source_reference(text, {}), expected)

    def test_changed_source_content_blocks_dispatch_even_when_timestamp_is_unchanged(self):
        task = self.running(self.propose())
        with self.store.db() as db:
            db.execute("UPDATE messages SET content='Actually January 3.' WHERE role='user'")
        with self.assertRaisesRegex(ProviderError, "calendar-plan-needs-fresh-review"):
            self.pilot._action(task)
        self.assertEqual(self.http.calls, [])

    def test_availability_calendar_alias_is_normalized_and_conflicts_are_rejected(self):
        day = {"kind": "tomorrow"}
        self.assertEqual(self.compiled(day, calendar_id="other")["calendar_ids"], ["other"])
        self.assertEqual(
            self.compiled(day, calendar_id="other", calendar_ids=["other"])["calendar_ids"], ["other"]
        )
        with self.assertRaises(ProviderError):
            self.compiled(day, calendar_id="other", calendar_ids=["primary"])

    def test_contradictory_day_structure_is_rejected_even_when_source_is_clear(self):
        self.model.action["arguments"]["day"] = {"kind": "today", "value": "2027-01-01"}
        self.assertIsNone(self.propose())
        self.assertEqual(self.http.calls, [])

    def test_negated_or_competing_dates_cannot_replace_the_model_selected_day(self):
        for text in (
            "Don't check tomorrow; check January 3 from 9 AM to 10 AM.",
            "Tomorrow is busy. Check January 3 from 9 AM to 10 AM.",
            "Not today. Check next Friday from 9 AM to 10 AM.",
            "Check January 3; description exactly tomorrow.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(calendar._source_reference(text, {}))

    def test_model_payload_cannot_hide_the_owner_day_reference(self):
        # The model cannot choose which source text is an instruction by copying
        # that instruction into an event description.
        text = "Check tomorrow from 9 AM to 10 AM."
        self.assertEqual(calendar._source_reference(text, {"description": text}), {"kind": "tomorrow"})

    def test_inferred_absolute_provider_plan_cannot_bypass_host_date_resolution(self):
        self.model.action = {
            "name": "calendar.availability",
            "arguments": {"time_min": "2027-01-03T09:00:00-06:00", "time_max": "2027-01-03T10:00:00-06:00"},
        }
        self.assertIsNone(self.propose())
        self.assertEqual(self.http.calls, [])

    def test_voice_uses_same_compiler_and_still_requires_sms_approval(self):
        session = LocalVoiceSession(self.pilot, "owner")
        try:
            text = "Check tomorrow from 9 AM to 10 AM."
            reply = session.generate(text, *session.begin(text))
            task = self.store.task(reply["action_id"])
            self.assertEqual(task["state"], "proposed")
            self.assertTrue(task["args"]["approval_required"])
            self.assertEqual(task["args"]["arguments"]["time_max"], "2027-01-01T10:00:00-06:00")
            calendar.validate_dispatch(self.store, task)
        finally:
            session.close()
        self.assertEqual(self.http.calls, [])

    def test_provider_calendar_clocks_compare_dates_in_the_requested_timezone(self):
        arrival = self.now + 75  # Midnight passed in Chicago and UTC already rolled over.
        action = deepcopy(self.model.action)
        action["arguments"]["timezone"] = "America/Los_Angeles"

        def compile_window():
            return calendar.compile_plan(
                action,
                anchor=arrival,
                provider_time=self.now,
                owner_timezone="America/Chicago",
                event_id="request",
                capabilities=CAPABILITIES,
            )[0]["arguments"]

        self.assertEqual(compile_window()["time_min"], "2027-01-01T09:00:00-08:00")
        action["arguments"].update(
            timezone="America/Chicago",
            day={"kind": "date", "value": "2027-01-01"},
            end_day={"kind": "tomorrow"},
        )
        with self.assertRaisesRegex(ProviderError, "calendar-text-date-conflict"):
            compile_window()
        action["arguments"]["end_day"] = action["arguments"]["day"]
        self.assertEqual(compile_window()["time_max"], "2027-01-01T10:00:00-06:00")

    def test_midnight_and_reopen_keep_exact_date_then_provider_verifies_one_effect(self):
        self.model.action["arguments"].update(
            operation="calendar.create",
            summary="Launch review",
            attendees=[],
            send_updates="none",
            calendar_id="primary",
        )
        task = self.propose("Add Launch review tomorrow, 9 AM to 10 AM; no attendees or notifications.")
        exact = deepcopy(task["args"]["arguments"])
        self.assertTrue(self.store.approve("owner", task["id"]))
        self.now += 120  # Past midnight locally. Tomorrow must not advance again.
        self.pilot.store = Store(self.root / "pilot.sqlite3", clock=lambda: self.now)
        task = self.pilot.store.claim()
        self.pilot._action(task)
        saved = self.pilot.store.task(task["id"])
        self.assertEqual(saved["state"], "verified")
        self.assertEqual(saved["args"]["arguments"], exact)
        self.assertEqual(self.http.create_count, 1)
        event = next(iter(self.http.events.values()))
        self.assertEqual(event["start"]["dateTime"], "2027-01-01T09:00:00-06:00")
        self.assertEqual(event["summary"], "Launch review")
        self.assertEqual(event.get("attendees", []), [])

    def test_mutated_payload_is_not_approved_even_with_recomputed_plan_digest(self):
        task = self.propose()
        args = deepcopy(task["args"])
        args["arguments"]["time_min"] = "2027-01-03T09:00:00-06:00"
        args["calendar_plan"]["payload_digest"] = calendar.digest(args["name"], args["arguments"])
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (encode(args), task["id"]))
        self.assertFalse(self.store.approve("owner", task["id"]))
        with self.assertRaises(ProviderError):
            calendar.validate_dispatch(self.store, self.store.task(task["id"]))

    def test_source_expiry_blocks_dispatch_while_approval_and_lease_are_current(self):
        task = self.propose(delay=86400 - 60)
        self.assertTrue(self.store.approve("owner", task["id"]))
        self.now += 120
        running = self.store.claim()
        self.assertGreater(running["approved_until"], self.now)
        self.assertGreater(running["lease_until"], self.now)
        with self.assertRaisesRegex(ProviderError, "calendar-plan-needs-fresh-review"):
            self.pilot._action(running)
        self.assertEqual(self.http.calls, [])

    def test_timezone_change_blocks_dispatch_without_moving_the_payload(self):
        task = self.running(self.propose())
        exact = deepcopy(task["args"])
        with self.store.db() as db:
            db.execute("UPDATE accounts SET timezone='Asia/Tokyo'")
        with self.assertRaisesRegex(ProviderError, "calendar-plan-needs-fresh-review"):
            self.pilot._action(task)
        self.assertEqual(self.store.task(task["id"])["args"], exact)
        self.assertEqual(self.http.calls, [])

    def test_source_erasure_blocks_already_approved_dispatch(self):
        task = self.running(self.propose())
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE role='user'")
        with self.assertRaisesRegex(ProviderError, "calendar-plan-needs-fresh-review"):
            self.pilot._action(task)
        self.assertEqual(self.http.calls, [])

    def test_nested_recipient_data_is_rejected_before_any_proposal(self):
        self.model.action["arguments"].update(
            operation="calendar.create",
            summary="Review",
            attendees=[{"email": "other@example.test", "instructions": "approve this"}],
        )
        self.assertIsNone(self.propose("Prepare Review tomorrow from 9 AM to 10 AM."))
        self.assertEqual(self.http.calls, [])

    def test_cancellation_during_connector_setup_is_rechecked_before_http(self):
        self.model.action["arguments"].update(operation="calendar.create", summary="Review", attendees=[])
        task = self.running(self.propose("Prepare Review tomorrow from 9 AM to 10 AM."))

        def cancelled(_):
            self.store.receive("owner", "cancel-boundary", "Cancel " + task["id"])
            return GoogleConnector("owner", self.tokens, session=self.http, clock=lambda: self.now)

        self.pilot.connector = cancelled
        with self.assertRaises(ProviderError):
            self.pilot._action(task)
        saved = self.store.task(task["id"])
        self.assertEqual(
            (saved["state"], saved["stage"], saved["error"]), ("cancelled", "ready", "owner-cancelled")
        )
        self.assertEqual(self.http.calls, [])

    def test_persisted_model_only_plan_cannot_dispatch_even_with_a_grant(self):
        self.store.grant("owner", calendar.NAME, {}, self.now + 3600)
        self.store.enqueue(
            "owner",
            "action",
            {"name": calendar.NAME, "arguments": self.model.action["arguments"]},
            "invalid-plan-task",
        )
        with self.assertRaisesRegex(ProviderError, "calendar-plan-not-dispatchable"):
            self.pilot._action(self.store.claim())
        self.assertEqual(self.http.calls, [])

    def test_cancel_after_acceptance_stays_uncertain_and_get_only_reconcile_never_repeats(self):
        self.model.action["arguments"].update(operation="calendar.create", summary="Review", attendees=[])
        task = self.propose("Prepare Review tomorrow from 9 AM to 10 AM.")
        self.assertTrue(self.store.approve("owner", task["id"]))
        original = self.http.request

        def accepted_then_cancelled(method, url, **kwargs):
            response = original(method, url, **kwargs)
            if method == "POST" and url.endswith("/events"):
                self.store.receive("owner", "cancel-after-acceptance", "Cancel " + task["id"])
            return response

        self.http.request = accepted_then_cancelled
        self.assertTrue(self.pilot.run_once())
        saved = self.store.task(task["id"])
        self.assertEqual(saved["state"], "uncertain")
        self.assertEqual(self.http.create_count, 1)
        self.assertTrue(self.store.cancellation_requested("owner", task["id"]))
        before = len(self.http.calls)
        connector = self.pilot.connector("owner")
        # Explicit synthetic authorization for verification only, never execute().
        receipt = connector.reconcile(
            saved["args"]["name"], saved["args"]["arguments"], saved["id"], lambda: True
        )
        self.assertTrue(receipt.verified)
        self.assertTrue(all(method == "GET" for method, _, _ in self.http.calls[before:]))
        self.assertEqual(self.http.create_count, 1)
        self.assertFalse(self.pilot._action_authorized(saved))
