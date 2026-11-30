"""Exact existing scoped private Forget semantics, no model or external work."""

import unittest

from imperium.pilot import studio_company_forget as forget, studio_memory
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import encode
from test_pilot_offline_owner import OfflineOwnerTests


class PrivateForgetTests(unittest.TestCase):
    def setUp(self):
        self.case = OfflineOwnerTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.build_offline()
        self.case.session.close()
        self.store, self.owner = self.case.store, self.case.owner
        self.session = self.make(self.case.pilot)
        self.turn("Company on personal")

    def make(self, pilot):
        s = LocalVoiceSession(pilot, self.owner, browser_live=lambda: True, studio_origin=True)
        self.addCleanup(s.close)
        return s

    def turn(self, text, display=True):
        req = f"{self.session.generation + 1:024x}"
        g, e, t = self.session.begin(text, browser_request=req)
        r = self.session.generate(text, g, e, t)
        if display:
            self.assertTrue(self.session.acknowledge_displayed(g, req, len(r["text"])))
        return r

    def page(self):
        return studio_memory.read(self.session, self.session.context_generation())

    def selected(self, name):
        return next(f for f in self.page()["facts"] if f["name"] == name)

    def preview(self, fact):
        return forget.preview(
            self.session,
            self.session.context_generation(),
            self.session.generation,
            fact["name"],
            fact["private_forget_digest"],
        )

    def confirm(self, pending, confirmed=True):
        return forget.confirm(
            self.session,
            pending,
            self.session.context_generation(),
            self.session.generation,
            pending.token,
            confirmed,
        )

    def journal(self):
        with self.store.read_db() as db:
            return "\n".join(db.iterdump())

    def rows(self, sql, args=()):
        with self.store.read_db() as db:
            return [tuple(r) for r in db.execute(sql, args)]

    def effects(self):
        return {
            t: self.rows(f"SELECT * FROM {t} ORDER BY rowid")
            for t in (
                "home_drafts",
                "studio_offline_handoff",
                "studio_company_routine",
                "tasks",
                "receipts",
                "memories",
                "usage",
            )
        }

    def test_exact_scoped_forget_recall_off_keeps_other_facts_work_and_contexts(self):
        self.turn("Remember pet: Personal name")
        self.turn("Remember keep: Personal other")
        self.turn("Company on habitat")
        self.turn("Remember pet: Habitat name")
        self.turn("Company off")
        self.turn("Company on personal")
        self.turn("Company recall off")
        # Independent retained literal private artifacts, not execution work.
        now = self.store.clock()
        epoch = self.store.account(self.owner)["epoch"]
        with self.store.db() as db:
            db.execute(
                "INSERT INTO home_drafts(id,account_id,context,payload,state,created,epoch) VALUES(?,?,?,?,?,?,?)",
                (
                    "a" * 32,
                    self.owner,
                    "personal",
                    encode({"to": "fixture@example.test", "subject": "Keep", "body": "Separate draft"}),
                    "queued-local",
                    now,
                    epoch,
                ),
            )
            db.execute(
                "INSERT INTO studio_offline_handoff VALUES(?,?,?,?,?,?,?)",
                (self.owner, "personal", "b" * 32, 1, "Note", "Keep separate", now),
            )
            db.execute(
                "INSERT INTO studio_company_routine VALUES(?,?,?,?,?,?,?)",
                (self.owner, "personal", "c" * 32, 1, "Routine", encode(["Read", "Write"]), now),
            )
        selected = self.selected("pet")
        self.assertEqual(selected["content"], "Personal name")
        before = self.journal()
        other = self.effects()
        old_other = self.rows(
            "SELECT m.event_id,m.role,m.content FROM messages m WHERE account_id=? AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id AND c.context='personal') ORDER BY m.rowid",
            (self.owner,),
        )
        expected_copies = self.rows(
            "SELECT COUNT(*) FROM messages m WHERE account_id=? AND EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id AND c.context='personal')",
            (self.owner,),
        )[0][0]
        p, r = self.preview(selected)
        self.assertEqual(r["status"], "review")
        self.assertEqual(r["fact"]["digest"], selected["private_forget_digest"])
        self.assertEqual(self.journal(), before)
        self.assertEqual(self.confirm(p, False), {"status": "unavailable"})
        self.assertEqual(self.journal(), before)
        result = self.confirm(p)
        self.assertEqual(result["status"], "forgotten")
        self.assertEqual(result["cleared_copies"], expected_copies)
        self.assertEqual(result["context"], "personal")
        self.assertEqual(self.effects(), other)
        self.assertEqual(self.store.account(self.owner)["epoch"], epoch)
        self.assertEqual(
            self.rows("SELECT context,name,content FROM company_facts ORDER BY context,name"),
            [("habitat", "pet", "Habitat name"), ("personal", "keep", "Personal other")],
        )
        self.assertEqual(
            self.rows(
                "SELECT m.event_id,m.role,m.content FROM messages m WHERE account_id=? ORDER BY m.rowid",
                (self.owner,),
            ),
            old_other,
        )
        self.assertEqual(self.confirm(p), {"status": "unavailable"})
        self.session.close()
        self.session = self.make(self.case.pilot)
        self.assertEqual([f["name"] for f in self.page()["facts"]], ["keep"])
        self.assertEqual(self.selected("keep")["content"], "Personal other")
        self.turn("Company on habitat")
        self.assertEqual(self.selected("pet")["content"], "Habitat name")
        self.assertFalse(self.case.model.calls)

    def test_stale_digest_name_aba_and_context(self):
        self.turn("Remember person: Same literal")
        original = self.selected("person")
        p, _ = self.preview(original)
        self.turn("Remember person: Revised")
        self.turn("Remember person: Same literal")
        current = self.selected("person")
        self.assertNotEqual(current["private_forget_digest"], original["private_forget_digest"])
        self.assertEqual(self.preview(original), (None, {"status": "changed"}))
        self.assertEqual(self.confirm(p), {"status": "unavailable"})
        p, _ = self.preview(current)
        before = self.journal()
        # Same exact scope and generation, but the selected value changed in
        # the journal before confirmation. The transaction must not delete it.
        with self.store.db() as db:
            db.execute(
                "UPDATE company_facts SET content='Newer' WHERE account_id=? AND context='personal' AND name='person'",
                (self.owner,),
            )
        self.assertEqual(self.confirm(p), {"status": "changed"})
        self.assertEqual(
            self.rows("SELECT content FROM company_facts WHERE context='personal' AND name='person'"),
            [("Newer",)],
        )
        self.assertNotEqual(self.journal(), before)
        self.turn("Company on habitat")
        self.assertEqual(self.preview(current), (None, {"status": "changed"}))

    def test_normal_peer_mute_expiry_epoch_and_revoke(self):
        self.turn("Remember person: Scope proof")
        selected = self.selected("person")
        p, _ = self.preview(selected)
        self.case.f.now = p.expires + 1
        self.assertEqual(self.confirm(p), {"status": "expired"})
        # New current session retains the literal fact without an old review.
        self.session.close()
        self.session = self.make(self.case.pilot)
        peer = self.make(self.case.pilot)
        self.assertNotIn("private_forget_digest", self.selected("person"))
        peer.close()
        self.turn("Priority mute", display=False)
        self.assertEqual(self.preview(selected), (None, {"status": "unavailable"}))
        self.turn("Resume company")
        self.turn("Company on drycrew")
        self.assertEqual(self.preview(selected), (None, {"status": "unavailable"}))
        self.turn("Company on personal")
        selected = self.selected("person")
        self.session.close()
        self.session = self.make(self.case.f.pilot)
        self.assertNotIn("private_forget_digest", self.selected("person"))
        self.assertEqual(self.preview(selected), (None, {"status": "unavailable"}))
        self.session.close()
        self.session = self.make(self.case.pilot)
        selected = self.selected("person")
        p, _ = self.preview(selected)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (self.owner,))
        self.assertEqual(self.confirm(p), {"status": "unavailable"})
        self.assertEqual(
            self.rows("SELECT content FROM company_facts WHERE context='personal' AND name='person'"),
            [("Scope proof",)],
        )
