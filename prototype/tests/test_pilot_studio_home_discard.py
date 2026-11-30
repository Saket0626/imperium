"""Exact never-reviewed independent home draft discard and replay barriers."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import time

from imperium.pilot import presence, studio_home_discard as discard
from imperium.pilot.crew_mute import publish_request, request_path
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, encode

PAYLOAD = {"to": "fixture@example.test", "subject": "A note", "body": "Literal message\nNext line"}


class HomeDiscardTests(unittest.TestCase):
    def setup_profile(self, crew=False):
        tmp = TemporaryDirectory(prefix="vance-home-discard-")
        self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "pilot.sqlite3", clock=time.time)
        account = "crew-habitat" if crew else "owner"
        if crew:
            store.register_local(account, "America/Chicago")
        else:
            store.register(
                account, "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned(account, verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (account,))
        pilot = Pilot(store, reasoner=None, sms_adapter=None, daily_model_calls=0)
        self.addCleanup(pilot.close)
        self.store, self.account, self.pilot = store, account, pilot
        self.s = self.make()
        self.serial = 0
        self.turn("Company on habitat")

    def make(self):
        s = LocalVoiceSession(self.pilot, self.account, browser_live=lambda: True, studio_origin=True)
        self.addCleanup(s.close)
        return s

    def turn(self, text, display=True):
        req = f"{self.s.generation + 1:024x}"
        g, e, t = self.s.begin(text, browser_request=req)
        r = self.s.generate(text, g, e, t)
        if display:
            self.assertTrue(self.s.acknowledge_displayed(g, req, len(r["text"])))
        return e, r

    def home(self, op, request=None, **fields):
        self.serial += 1
        command = {
            "type": "home-drafts",
            "operation": op,
            "scope": self.s.context_generation(),
            "request": request or f"{self.serial:024x}",
            **fields,
        }
        return presence.browser_home_drafts(self.store, self.account, command, self.s._valid)

    def preview(self, draft, priority=None):
        return discard.preview(
            self.s, self.s.context_generation(), self.s.generation, draft["id"], draft["version"], priority
        )

    def confirm(self, p, confirmed=True, priority=None):
        return discard.confirm(
            self.s, p, self.s.context_generation(), self.s.generation, p.token, confirmed, priority
        )

    def rows(self, sql, args=()):
        with self.store.read_db() as db:
            return [tuple(r) for r in db.execute(sql, args)]

    def effects(self):
        return {
            t: self.rows(f"SELECT * FROM {t} ORDER BY rowid")
            for t in (
                "tasks",
                "receipts",
                "messages",
                "company_facts",
                "memories",
                "studio_offline_handoff",
                "studio_company_routine",
                "usage",
            )
        }

    def test_exact_discard_tombstone_replay_restart_and_distinct_new_draft(self):
        self.setup_profile()
        one = self.home("save", "a" * 24, payload=PAYLOAD)["draft"]
        two = self.home("save", "b" * 24, payload=PAYLOAD | {"subject": "Keep other"})["draft"]
        before = self.effects()
        scope = self.s.context_generation()
        p, r = self.preview(one)
        self.assertEqual(r["draft"]["payload"], PAYLOAD)
        self.assertEqual(self.confirm(p, False), {"status": "unavailable"})
        self.assertEqual(len(self.rows("SELECT * FROM home_drafts")), 2)
        self.assertEqual(self.rows("SELECT * FROM home_draft_retired"), [])
        self.assertEqual(self.confirm(p)["status"], "discarded")
        self.assertEqual(self.effects(), before)
        self.assertEqual(self.s.context_generation(), scope)
        self.assertEqual(self.rows("SELECT id FROM home_drafts"), [(two["id"],)])
        tomb = self.rows("SELECT account_id,context,id FROM home_draft_retired")
        self.assertEqual(tomb, [(self.account, "habitat", one["id"])])
        self.s.close()
        self.s = self.make()
        self.turn("Company offline")
        self.turn("Company online")
        with self.assertRaisesRegex(ValueError, "home-draft-unavailable"):
            self.home("save", "a" * 24, payload=PAYLOAD)
        self.assertEqual(self.rows("SELECT id FROM home_drafts"), [(two["id"],)])
        fresh = self.home("save", "c" * 24, payload=PAYLOAD)["draft"]
        self.assertNotEqual(fresh["id"], one["id"])
        self.assertEqual(self.rows("SELECT account_id,context,id FROM home_draft_retired"), tomb)
        # Existing typed QUEUE deterministic event replay cannot restore its
        # own retired ID either; it is not represented as a successful save.
        event, _ = self.turn("HOME QUEUE " + encode(PAYLOAD | {"subject": "Typed"}))
        draft_id = self.rows("SELECT id FROM home_drafts WHERE json_extract(payload,'$.subject')='Typed'")[0][
            0
        ]
        d = self.home("read", id=draft_id)["draft"]
        p, _ = self.preview(d)
        self.assertEqual(self.confirm(p)["status"], "discarded")
        with self.store.db() as db:
            self.assertIsNone(
                presence._save_home_draft(
                    db, self.account, "habitat", event, PAYLOAD | {"subject": "Typed"}, self.store.clock()
                )
            )
        self.assertEqual(self.rows("SELECT id FROM home_drafts WHERE id=?", (draft_id,)), [])

    def test_stale_version_linked_origin_and_reviewed_never_discard(self):
        self.setup_profile()
        d = self.home("save", payload=PAYLOAD)["draft"]
        p, _ = self.preview(d)
        new = self.home("update", id=d["id"], version=d["version"], payload=PAYLOAD | {"subject": "Changed"})[
            "draft"
        ]
        self.assertEqual(self.confirm(p), {"status": "changed"})
        self.assertEqual(self.preview(d), (None, {"status": "changed"}))
        copied = self.home("copy", id=new["id"], version=new["version"], payload=PAYLOAD)["draft"]
        self.assertEqual(self.preview(new), (None, {"status": "not-discardable"}))
        self.assertEqual(self.preview(copied), (None, {"status": "not-discardable"}))
        r = self.home("save", payload=PAYLOAD | {"subject": "Frozen"})["draft"]
        with self.store.db() as db:
            db.execute(
                "UPDATE home_drafts SET state='review-proposed',review_id=? WHERE id=?", ("f" * 32, r["id"])
            )
        self.assertEqual(self.preview(r), (None, {"status": "not-discardable"}))
        self.assertEqual(self.rows("SELECT * FROM home_draft_retired"), [])
        self.turn("Company on personal")
        self.assertEqual(self.preview(new), (None, {"status": "not-discardable"}))

    def test_crew_new_operator_signal_rolls_back_delete_and_tombstone(self):
        self.setup_profile(crew=True)
        d = self.home("save", payload=PAYLOAD)["draft"]
        p, _ = self.preview(d)
        original = self.s._check_crew_priority
        count = 0

        def during(db, expected):
            nonlocal count
            original(db, expected)
            count += 1
            if count == 1:
                publish_request(request_path(self.store.path))

        with patch.object(self.s, "_check_crew_priority", side_effect=during):
            self.assertEqual(self.confirm(p), {"status": "unavailable"})
        self.assertEqual(self.rows("SELECT id FROM home_drafts"), [(d["id"],)])
        self.assertEqual(self.rows("SELECT * FROM home_draft_retired"), [])
        self.assertEqual(self.preview(d), (None, {"status": "unavailable"}))
