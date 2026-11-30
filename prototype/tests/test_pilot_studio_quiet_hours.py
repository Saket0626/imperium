"""Exact owner quiet preference CAS and read-only check-in schedule projection."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot import company_controls as company, studio_quiet_hours as quiet
from imperium.pilot.policy import contact_decision
from imperium.pilot.store import Store, encode, identity
from test_pilot_studio_conversation_focus import StudioConversationFocusTests


class StudioQuietHoursTests(unittest.TestCase):
    def fixture(self, offline=False):
        self.case = StudioConversationFocusTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.base, self.session = self.case.fixture(offline=offline)
        self.store, self.owner = self.case.store, self.case.owner
        self.store.set_preferences(
            self.owner, {"communication": {"wording_profile": "butler", "voice": {"speed": 0.9}}}
        )

    def prefs(self):
        return self.store.account(self.owner)["preferences"]

    def view(self):
        return quiet.projection(
            self.prefs(),
            self.store.account(self.owner)["timezone"],
            self.session.context_generation(),
            self.store.clock(),
        )

    def expected(self):
        return {k: self.view()["saved"][k] for k in ("timezone", "start", "end")}

    def call(self, op, mode, start=None, end=None, expected=None, scope=None, generation=None):
        return quiet.change(
            self.session,
            self.session.context_generation() if scope is None else scope,
            self.session.generation if generation is None else generation,
            op,
            mode,
            start,
            end,
            expected or self.expected(),
        )

    def effects(self):
        with self.store.read_db() as db:
            return {
                t: [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY rowid")]
                for t in ("company_controls", "tasks", "messages", "memories", "usage", "schedules")
            }

    def audit(self):
        with self.store.read_db() as db:
            return [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT detail FROM activity WHERE account_id=? AND event='preferences-updated' AND json_extract(detail,'$.source')='studio-quiet-hours'",
                    (self.owner,),
                )
            ]

    def test_preview_save_reset_exact_no_work_or_schedule(self):
        self.fixture()
        before = self.prefs()
        effects = self.effects()
        self.assertEqual(self.view()["saved"]["mode"], "off")
        result = self.call("preview", "all-day")
        self.assertEqual(result["status"], "preview")
        self.assertEqual(result["candidate"]["routine"]["sms"], {"allowed": False, "reason": "quiet-hours"})
        self.assertEqual(self.prefs(), before)
        self.assertEqual(self.audit(), [])
        result = self.call("save", "all-day")
        self.assertEqual(result["status"], "saved")
        self.assertEqual(self.prefs()["quiet_start"], "00:00")
        self.assertEqual(self.prefs()["quiet_end"], "00:00")
        self.assertEqual(self.prefs()["communication"], before["communication"])
        self.assertEqual(self.call("save", "all-day")["status"], "unchanged")
        self.assertEqual(self.call("save", "window", "22:00", "07:00")["status"], "saved")
        self.assertEqual(self.call("save", "off")["status"], "saved")
        self.assertEqual(self.audit()[0]["update"], {"quiet_start": "00:00", "quiet_end": "00:00"})
        self.assertEqual(len(self.audit()), 3)
        self.assertEqual(self.effects(), effects)

    def test_current_cas_scope_zone_and_unrelated_voice_preservation(self):
        self.fixture(offline=True)
        old = self.expected()
        effects = self.effects()
        self.store.set_preferences(self.owner, {"communication": {"voice": {"speed": 1.2}}})
        self.assertEqual(self.call("save", "window", "08:00", "10:00", expected=old)["status"], "saved")
        self.assertEqual(self.prefs()["communication"]["voice"]["speed"], 1.2)
        self.assertEqual(self.call("save", "off", expected=old)["status"], "changed")
        for mode, start, end in [
            ("window", "07:00", "07:00"),
            ("window", "7:00", "23:00"),
            ("window", "24:00", "00:00"),
            ("off", "07:00", None),
            ("always", None, None),
        ]:
            self.assertEqual(self.call("save", mode, start, end), {"status": "unavailable"})
        self.assertEqual(
            self.call("save", "off", scope=self.session.context_generation() + 1), {"status": "unavailable"}
        )
        self.assertEqual(
            self.call("save", "off", generation=self.session.generation + 1), {"status": "unavailable"}
        )
        current = self.expected()
        self.store.set_preferences(self.owner, {"timezone": "America/New_York"})
        self.assertEqual(self.call("save", "off", expected=current)["status"], "changed")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (self.owner,))
        self.assertEqual(self.call("save", "off"), {"status": "unavailable"})
        self.assertEqual(self.effects(), effects)

    def test_connected_current_checkin_slot_policy_and_offline_exclusion(self):
        self.fixture()
        self.store.set_preferences(self.owner, {"quiet_start": "17:00", "quiet_end": "19:00"})
        req = "f" * 24
        generation, event, token = self.session.begin("Company on habitat", browser_request=req)
        ans = self.session.generate("Company on habitat", generation, event, token)
        self.assertTrue(self.session.acknowledge_displayed(generation, req, len(ans["text"])))
        company.configure(
            self.store, self.owner, "habitat", "Company check-ins daily at 18:00 America/Chicago"
        )
        scope = self.session.context_generation()
        before = self.effects()
        with self.store.read_db() as db:
            projection = quiet.checkin_projection(self.session, db, scope, self.prefs(), self.store.clock())
        self.assertEqual(projection["state"], "scheduled")
        self.assertEqual(projection["context"], "habitat")
        self.assertEqual(projection["time"], "18:00")
        self.assertFalse(projection["routine_at_slot"]["allowed"])
        self.assertEqual(projection["routine_at_slot"]["reason"], "quiet-hours")
        self.assertNotIn("anchor", projection)
        self.assertNotIn("route", projection)
        self.assertEqual(self.effects(), before)
        with self.store.read_db() as db:
            self.assertIsNone(
                quiet.checkin_projection(self.session, db, scope + 1, self.prefs(), self.store.clock())
            )
            self.session.owner_offline = True
            try:
                self.assertIsNone(
                    quiet.checkin_projection(self.session, db, scope, self.prefs(), self.store.clock())
                )
            finally:
                self.session.owner_offline = False
        self.assertEqual(self.call("save", "off"), {"status": "unavailable"})

    def test_signed_order_helper_newer_equal_and_unrelated(self):
        self.fixture()
        now = self.store.clock()
        with self.store.db() as db:
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'preferences-updated',?,?)",
                (
                    self.owner,
                    encode(
                        {"source": "fixture-local", "update": {"quiet_start": "20:00", "quiet_end": "06:00"}}
                    ),
                    now,
                ),
            )
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'preferences-updated',?,?)",
                (
                    self.owner,
                    encode({"source": "fixture-other", "update": {"preferred_channels": ["sms"]}}),
                    now + 10,
                ),
            )
            self.assertTrue(quiet.superseded_signed_edit(db, self.owner, now - 1))
            self.assertTrue(quiet.superseded_signed_edit(db, self.owner, now))
            self.assertFalse(quiet.superseded_signed_edit(db, self.owner, now + 1))

    def test_signed_intake_cannot_replace_newer_equal_local_quiet_choice(self):
        with TemporaryDirectory(prefix="vance-quiet-signed-") as folder:
            now = [1795000000.0]
            store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: now[0])
            store.register(
                "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            store.set_preferences(
                "owner", {"quiet_start": "22:00", "quiet_end": "07:00"}, source="studio-quiet-hours"
            )
            for event, authored in (("older", now[0] - 2), ("equal", now[0])):
                self.assertEqual(
                    store.receive("owner", event, "Disable quiet hours", bandwidth_created_at=authored),
                    "accepted",
                )
                self.assertEqual(store.account("owner")["preferences"]["quiet_start"], "22:00")
                task = store.task(identity("owner", "conversation", event))
                self.assertEqual(task["args"]["preference_update_ignored"], "superseded")
            now[0] += 1
            self.assertEqual(
                store.receive("owner", "fresh", "Disable quiet hours", bandwidth_created_at=now[0]),
                "accepted",
            )
            self.assertIsNone(store.account("owner")["preferences"]["quiet_start"])
            # Unrelated same-time preference edits do not fence a quiet update.
            self.assertEqual(store.receive("owner", "unsig", "Set quiet hours 18:00 to 19:00"), "accepted")
            self.assertEqual(store.account("owner")["preferences"]["quiet_start"], "18:00")

    def test_policy_uses_account_zone_and_window_rules_without_new_authority(self):
        self.fixture()
        self.assertEqual(self.call("save", "window", "20:00", "07:00")["status"], "saved")
        from datetime import datetime
        from zoneinfo import ZoneInfo

        zone = ZoneInfo(self.store.account(self.owner)["timezone"])
        late = datetime(2027, 11, 7, 1, 30, tzinfo=zone).timestamp()
        noon = datetime(2027, 11, 7, 12, 0, tzinfo=zone).timestamp()
        self.assertEqual(contact_decision(self.prefs(), late)["reason"], "quiet-hours")
        self.assertTrue(contact_decision(self.prefs(), noon)["allowed"])


if __name__ == "__main__":
    unittest.main()
