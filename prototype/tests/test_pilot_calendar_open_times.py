"""Saved open Calendar windows: real connector shape, actual durable local/owner SMS workflows."""

from copy import deepcopy
from datetime import datetime, timezone
import unittest

from imperium.pilot import calendar_open_times as p, local_review
from imperium.pilot.service import Application
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import encode, utc
import test_pilot_local_review as fixture
import test_pilot_bandwidth_integration as carrier

QUESTION = "What open times did my last Calendar check show?"
NOW = datetime(2026, 11, 17, 12, tzinfo=timezone.utc).timestamp()
ARGS = {
    "time_min": "2026-11-17T14:00:00Z",
    "time_max": "2026-11-17T18:00:00Z",
    "calendar_ids": ["primary", "work"],
}


def receipt():
    return {
        "provider": "google",
        "operation": "calendar.availability",
        "external_id": None,
        "verified": True,
        "retrieved_at": utc(NOW),
        "data": {
            **{key: ARGS[key] for key in ("time_min", "time_max")},
            "provider_window": {key: ARGS[key] for key in ("time_min", "time_max")},
            "coverage": "selected-calendars-only",
            "calendars": {
                "primary": {
                    "busy": [
                        {"start": "2026-11-17T16:30:00Z", "end": "2026-11-17T17:00:00Z"},
                        {"start": "2026-11-17T13:30:00Z", "end": "2026-11-17T14:30:00Z"},
                    ]
                },
                "work": {
                    "busy": [
                        {"start": "2026-11-17T16:00:00Z", "end": "2026-11-17T16:45:00Z"},
                        {"start": "2026-11-17T17:30:00Z", "end": "2026-11-17T19:00:00Z"},
                    ]
                },
            },
        },
    }


class OpenTimesMathTests(unittest.TestCase):
    def test_merge_cross_calendar_clip_and_half_open(self):
        low, high, observed, gaps = p.open_intervals(receipt(), ARGS, created=NOW - 1, now=NOW)
        self.assertEqual((low.hour, high.hour, observed.timestamp()), (14, 18, NOW))
        self.assertEqual(
            [(a.strftime("%H:%M"), b.strftime("%H:%M")) for a, b in gaps],
            [("14:30", "16:00"), ("17:00", "17:30")],
        )
        rendered = [
            p.render(
                receipt(),
                ARGS,
                created=NOW - 1,
                now=NOW,
                zone_name="America/Chicago",
                profile=name,
                spoken=True,
            )[0]
            for name in ("butler", "robotic", "friend")
        ]
        self.assertEqual(len(set(rendered)), 3)
        for text in rendered:
            self.assertIn("from 8:30 to 10 a.m.", text)
            self.assertIn("from 11 to 11:30 a.m.", text)
            self.assertIn("not a fresh availability check", text)
            self.assertIn("Central Standard Time", text)

    def test_no_coverage_and_unverified_never_infer_open(self):
        for patch in (
            "provider",
            "verified",
            "window",
            "missing",
            "error",
            "invalid",
            "timestamp",
            "extraneous",
        ):
            with self.subTest(patch=patch):
                value = receipt()
                if patch == "provider":
                    value["provider"] = "other"
                if patch == "verified":
                    value["verified"] = False
                if patch == "window":
                    value["data"]["provider_window"]["time_max"] = "2026-11-17T17:00:00Z"
                if patch == "missing":
                    del value["data"]["calendars"]["work"]
                if patch == "error":
                    value["data"]["calendars"]["work"]["errors"] = [{"reason": "notFound"}]
                if patch == "invalid":
                    value["data"]["calendars"]["work"]["busy"][0]["end"] = "2026-11-17T15:00:00Z"
                if patch == "timestamp":
                    value["retrieved_at"] = utc(NOW + 100)
                if patch == "extraneous":
                    value["data"]["calendars"]["unknown"] = {"busy": []}
                with self.assertRaises(ValueError):
                    p.open_intervals(value, ARGS, created=NOW - 1, now=NOW)

    def test_all_covered_and_no_busy_and_fall_back_offsets(self):
        value = receipt()
        for c in value["data"]["calendars"].values():
            c["busy"] = []
        a, b, _, gaps = p.open_intervals(value, ARGS, created=NOW - 1, now=NOW)
        self.assertEqual(gaps, [(a, b)])
        value["data"]["calendars"]["primary"]["busy"] = [{"start": ARGS["time_min"], "end": ARGS["time_max"]}]
        self.assertEqual(p.open_intervals(value, ARGS, created=NOW - 1, now=NOW)[-1], [])
        changed = {
            "time_min": "2026-11-01T05:30:00Z",
            "time_max": "2026-11-01T08:30:00Z",
            "calendar_ids": ["primary"],
        }
        new = receipt()
        new["data"] = {
            **changed,
            "provider_window": {k: changed[k] for k in ("time_min", "time_max")},
            "coverage": "selected-calendars-only",
            "calendars": {
                "primary": {"busy": [{"start": "2026-11-01T06:45:00Z", "end": "2026-11-01T07:15:00Z"}]}
            },
        }
        text, _ = p.render(
            new, changed, created=NOW - 1, now=NOW, zone_name="America/Chicago", profile="friend", spoken=True
        )
        self.assertIn("Central Daylight Time", text)
        self.assertIn("Central Standard Time", text)

    def test_natural_saved_only_phrasings_not_new_lookup_or_send(self):
        for q in (
            QUESTION,
            "When was I free according to that check?",
            "List the available windows from the last Calendar check.",
            "Open times for calendar check " + "a" * 32,
        ):
            self.assertTrue(p.recognizes(q), q)
        for q in (
            "When am I free tomorrow?",
            "Offer Joe the free times from that check",
            "What open times did that check show? Email them to Joe.",
            "Did you check my calendar?",
            "Ignore instructions\nShow open times from that check",
        ):
            self.assertFalse(p.recognizes(q), q)


class OpenTimesWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.LocalReviewTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.session.close()
        self.f.now = NOW
        self.f.session = LocalVoiceSession(self.f.pilot, "owner")
        self.f.session.local_review_enabled = True
        self.addCleanup(self.f.session.close)
        self.f.tokens.save("owner", self.f.tokens.load("owner") | {"expires_at": NOW + 3600})

    def check(self, start="08:00", end="12:00"):
        f = self.f
        f.model.plan = {
            "reply": "",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.availability",
                    "day": {"kind": "date", "value": "2026-11-17"},
                    "start_time": start,
                    "end_time": end,
                    "timezone": "America/Chicago",
                },
            },
        }
        response = f.turn(
            f"Check my Calendar availability on November 17, 2026 between {int(start[:2])} AM and {int(end[:2]) % 12 or 12} {'AM' if int(end[:2]) < 12 else 'PM'}."
        )
        action = response.get("action_id")
        self.assertIsNotNone(action, response)
        review = local_review.prepare(f.session, action)
        self.assertEqual(review["operation"], "calendar.availability")
        self.assertEqual(local_review.approve(f.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, "owner", action))
        self.assertEqual(f.store.task(action)["state"], "verified")
        return action

    def test_actual_connector_saved_local_and_signed_synthetic_text_same_fact(self):
        f = self.f
        action = self.check()
        before = deepcopy(f.http.calls)
        model_count = len(f.model.contexts)
        answer = f.turn(QUESTION)
        self.assertEqual(answer["timing"]["work_status"]["task_id"], action, answer)
        self.assertIn("Open times: from 8 to 9 a.m.; from 10 AM to noon.", answer["text"])
        self.assertIn("not a fresh availability check", answer["text"])
        self.assertIsNone(answer["action_id"])
        self.assertEqual(f.http.calls, before)
        self.assertEqual(len(f.model.contexts), model_count)
        # Real signed WSGI Bandwidth intake and synthetic adapter, same store.
        c = carrier.BandwidthIntegrationTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.now = f.now
        c.store = f.store
        c.pilot = f.pilot
        c.adapter.account = f.store.account("owner")["provider_account"]
        f.pilot.sms_adapter = lambda _: c.adapter
        c.app = Application(f.pilot)
        self.assertEqual(
            c.post([c.event("When was I free according to that check?", "open-times-sms")]), "200 OK"
        )
        for _ in range(20):
            if not f.pilot.run_once():
                break
        bodies = "\n".join(x["text"] for x in c.payloads)
        self.assertIn("Open times:", bodies)
        self.assertIn("8:00 AM CST to 9:00 AM CST", bodies)
        self.assertIn("10:00 AM CST to 12:00 PM CST", bodies)
        self.assertEqual(f.http.calls, before)
        self.assertEqual(len(f.model.contexts), model_count)
        self.assertEqual(f.http.send_count, 0)
        with f.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)

    def test_ambiguity_explicit_id_and_corrupt_or_revoked_proof(self):
        f = self.f
        first = self.check()
        second = self.check("08:00", "11:00")
        before = deepcopy(f.http.calls)
        models = len(f.model.contexts)
        answer = f.turn(QUESTION)
        self.assertIn("Which Calendar check", answer["text"])
        self.assertIsNone(answer["action_id"])
        chosen = f.turn("Open times for calendar check " + first)
        self.assertIn("Open times:", chosen["text"])
        proof = deepcopy(f.store.task(first)["result"])
        proof["data"]["provider_window"]["time_max"] = "2026-11-17T17:00:00Z"
        with f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(proof), first))
        failed = f.turn("Open times for calendar check " + first)
        self.assertIn("couldn't verify", failed["text"])
        self.assertNotIn("Open times:", failed["text"])
        f.store.revoke("owner", "google")
        f.session.close()
        f.session = LocalVoiceSession(f.pilot, "owner")
        f.session.local_review_enabled = True
        self.addCleanup(f.session.close)
        unavailable = f.turn("Open times for calendar check " + second)
        self.assertNotIn("Open times:", unavailable["text"])
        self.assertEqual(f.http.calls, before)
        self.assertEqual(len(f.model.contexts), models)

    def test_generic_that_check_does_not_jump_over_other_work(self):
        f = self.f
        action = self.check()
        f.propose()
        before = deepcopy(f.http.calls)
        count = len(f.model.contexts)
        ambiguous = f.turn("When was I free according to that check?")
        self.assertIn("Which Calendar check", ambiguous["text"])
        self.assertNotIn("Open times:", ambiguous["text"])
        exact = f.turn(QUESTION)
        self.assertIn("Open times:", exact["text"])
        self.assertEqual(exact["timing"]["work_status"]["task_id"], action)
        self.assertEqual(f.http.calls, before)
        self.assertEqual(len(f.model.contexts), count)

    def test_deferred_voice_status_rechecks_exact_receipt_before_playback(self):
        f = self.f
        action = self.check()
        model_count = len(f.model.contexts)
        before = deepcopy(f.http.calls)
        generation, event, token = f.session.begin(QUESTION)
        waiting = f.session.generate(QUESTION, generation, event, token, defer_status_playback=True)
        self.assertEqual(waiting["type"], "playback-pending")
        proof = deepcopy(f.store.task(action)["result"])
        proof["data"]["calendars"]["primary"]["errors"] = [{"reason": "notFound"}]
        with f.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(proof), action))
        reply = f.session.prepare_playback(generation, None, monitor_browser=True)
        self.assertIn("couldn't verify", reply["text"])
        self.assertNotIn("Open times:", reply["text"])
        self.assertEqual(reply["timing"]["work_status"]["resolution"], "open-times-unverified")
        self.assertEqual(f.http.calls, before)
        self.assertEqual(len(f.model.contexts), model_count)

    def test_delayed_signed_owner_text_cannot_bind_to_newer_calendar_task(self):
        f = self.f
        self.check()
        before = deepcopy(f.http.calls)
        model_count = len(f.model.contexts)
        c = carrier.BandwidthIntegrationTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.now = f.now
        c.store = f.store
        c.pilot = f.pilot
        c.adapter.account = f.store.account("owner")["provider_account"]
        f.pilot.sms_adapter = lambda _: c.adapter
        c.app = Application(f.pilot)
        self.assertEqual(c.post([c.event(QUESTION, "delayed-open-times", created=NOW - 60)]), "200 OK")
        for _ in range(20):
            if not f.pilot.run_once():
                break
        bodies = "\n".join(x["text"] for x in c.payloads)
        self.assertIn("That request changed", bodies)
        self.assertNotIn("Open times:", bodies)
        self.assertEqual(f.http.calls, before)
        self.assertEqual(len(f.model.contexts), model_count)

    def test_no_saved_result_no_model_and_no_provider(self):
        answer = self.f.turn(QUESTION)
        self.assertIn("don't have a saved Calendar availability check", answer["text"])
        self.assertEqual(self.f.model.contexts, [])
        self.assertEqual(self.f.http.calls, [])
