"""Exact fixture-only saved check-in consent with existing local controls."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot import company_controls as company, studio_checkin_schedule as schedule
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot


class StudioCheckinScheduleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="vance-checkin-studio-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.now = 1795000000.0
        self.store = Store(self.folder / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.pilot = build_owner_pilot(
            {"state_directory": str(self.folder)},
            self.store,
            None,
            "owner",
            allow_local_only=True,
            daily_model_calls=0,
        )
        self.addCleanup(self.pilot.close)
        self.session = LocalVoiceSession(self.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        self.addCleanup(self.session.close)
        self.turn("Company on habitat")
        row = self.store.account("owner")
        self.admission = schedule.RouteAdmission(
            "owner",
            row["epoch"],
            "+13125550101",
            "+13125550102",
            "bandwidth",
            "123456",
            str(Path(self.store.path).resolve()),
        )

    def turn(self, text):
        request = f"{self.session.generation + 1:024x}"
        generation, event, token = self.session.begin(text, browser_request=request)
        reply = self.session.generate(text, generation, event, token)
        self.assertTrue(self.session.acknowledge_displayed(generation, request, len(reply["text"])))

    def preview(self, admission=True, cadence="weekly", time="18:00", zone="America/Chicago", weekday=0):
        return schedule.preview(
            self.session,
            self.session.context_generation(),
            self.session.generation,
            cadence,
            time,
            zone,
            weekday,
            self.admission if admission is True else admission,
        )

    def confirm(self, pending, confirmed=True, admission=True, request="a" * 24):
        return schedule.confirm(
            self.session,
            pending,
            pending.scope if pending else self.session.context_generation(),
            pending.generation if pending else self.session.generation,
            pending.token if pending else "b" * 32,
            confirmed,
            request,
            self.admission if admission is True else admission,
        )

    def dump(self):
        with self.store.read_db() as db:
            return "\n".join(db.iterdump())

    def saved(self):
        return company.settings(self.store, "owner", "habitat")

    def tasks(self):
        with self.store.read_db() as db:
            return [(r[0], r[1]) for r in db.execute("SELECT kind,state FROM tasks ORDER BY created,id")]

    def test_plan_without_admission_never_changes_schedule(self):
        before = self.dump()
        pending, result = self.preview(admission=None)
        self.assertIsNone(pending)
        self.assertIsNone(result["token"])
        self.assertEqual(result["plan"]["reason"], "no-studio-admission")
        self.assertEqual(result["plan"]["owner_suffix"], "0101")
        self.assertNotIn("owner", result["plan"])
        self.assertEqual(self.confirm(None), {"status": "unavailable"})
        self.assertEqual(self.dump(), before)
        for values in (
            ("weekly", "18:00", "America/Chicago", None),
            ("daily", "18:00", "America/Chicago", 3),
            ("daily", "7:00", "America/Chicago", None),
            ("daily", "18:00", "Wrong/Zone", None),
        ):
            p, r = self.preview(cadence=values[0], time=values[1], zone=values[2], weekday=values[3])
            self.assertIsNone(p)
            self.assertEqual(r, {"status": "unavailable"})

    def test_exact_fixture_consent_existing_revision_route_and_no_sms(self):
        self.store.set_preferences("owner", {"quiet_start": "17:00", "quiet_end": "19:00"})
        before = self.dump()
        pending, result = self.preview()
        self.assertIsNotNone(pending)
        self.assertTrue(result["plan"]["eligible"])
        self.assertEqual(result["plan"]["routine_at_slot"]["reason"], "quiet-hours")
        self.assertEqual(self.dump(), before)
        self.assertEqual(self.confirm(pending, False), {"status": "unavailable"})
        self.assertEqual(self.dump(), before)
        result = self.confirm(pending)
        self.assertEqual(result["status"], "saved", result)
        value = self.saved()
        self.assertEqual(
            (value["cadence"], value["local_time"], value["timezone"], value["weekday"]),
            ("weekly", "18:00", "America/Chicago", 0),
        )
        self.assertEqual(value["next_at"], pending.next_at)
        self.assertTrue(value["authorization_current"])
        with self.store.read_db() as db:
            self.assertIsNone(company._checkin_route(db, "owner", value["anchor"])["binding"])
        self.assertEqual(self.tasks(), [("company_checkin_schedule", "verified")])
        self.assertEqual(self.confirm(pending), {"status": "unavailable"})
        self.assertEqual(self.session.context_generation(), pending.scope + 1)
        self.now += 1
        pending2, _ = self.preview(cadence="daily", weekday=None, time="20:00")
        self.assertEqual(self.confirm(pending2, request="c" * 24)["status"], "saved")
        self.assertEqual(self.saved()["cadence"], "daily")
        self.assertEqual(
            self.tasks(), [("company_checkin_schedule", "verified"), ("company_checkin_schedule", "verified")]
        )

    def test_concurrent_changes_and_expiry_recheck(self):
        pending, _ = self.preview()
        self.store.set_preferences("owner", {"quiet_start": "17:00", "quiet_end": "19:00"})
        self.assertEqual(self.confirm(pending), {"status": "changed"})
        self.assertEqual(self.saved()["cadence"], "off")
        pending, _ = self.preview()
        self.now += 91
        self.assertEqual(self.confirm(pending), {"status": "expired"})
        pending, _ = self.preview()
        self.assertEqual(self.confirm(pending, admission=None), {"status": "changed"})
        pending, _ = self.preview()
        self.turn("Company on personal")
        self.assertEqual(self.confirm(pending), {"status": "unavailable"})
        self.turn("Company on habitat")
        pending, _ = self.preview()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
        self.assertEqual(self.confirm(pending), {"status": "unavailable"})
        self.assertEqual(self.saved()["cadence"], "off")

    def test_native_active_or_offline_link_not_silently_changed(self):
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            change = company.parse("Company check-ins daily at 18:00 America/Chicago", "America/Chicago")
            company.configure_db(
                self.store,
                db,
                "owner",
                "habitat",
                change,
                source="synthetic-native",
                messages_binding={"fixture": "native"},
            )
        before = self.dump()
        pending, result = self.preview()
        self.assertIsNone(pending)
        self.assertEqual(result["plan"]["reason"], "native-route")
        self.assertEqual(self.dump(), before)
        with self.store.db() as db:
            company.stop(db, "owner", "habitat", now=self.now)
            db.execute("UPDATE company_state SET link='offline' WHERE account_id='owner'")
        pending, result = self.preview()
        self.assertIsNone(pending)
        self.assertEqual(result["plan"]["reason"], "link-offline")

    def test_signed_delayed_schedule_cannot_replace_newer_studio_consent(self):
        pending, _ = self.preview()
        self.assertEqual(self.confirm(pending)["status"], "saved")
        before = self.saved()
        for event, authored in (("older", self.now - 2), ("equal", self.now)):
            self.assertEqual(
                self.store.receive(
                    "owner",
                    event,
                    "Company check-ins daily at 20:00 America/Chicago",
                    bandwidth_created_at=authored,
                ),
                "accepted",
            )
            self.assertEqual(self.saved()["anchor"], before["anchor"])
            self.assertEqual(self.saved()["revision"], before["revision"])
        self.now += 1
        self.assertEqual(
            self.store.receive(
                "owner",
                "fresh",
                "Company check-ins daily at 20:00 America/Chicago",
                bandwidth_created_at=self.now,
            ),
            "accepted",
        )
        self.assertEqual(self.saved()["local_time"], "20:00")


if __name__ == "__main__":
    unittest.main()
