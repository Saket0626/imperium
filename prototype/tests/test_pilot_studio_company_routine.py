"""Literal private routine journal exactness, no model, dispatch or progress."""

import unittest

from imperium.pilot import privacy, studio_company_routine as routine
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_offline_owner import OfflineOwnerTests


class CompanyRoutineTests(unittest.TestCase):
    def setUp(self):
        self.case = OfflineOwnerTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.build_offline()
        self.case.session.close()
        self.store, self.owner = self.case.store, self.case.owner
        self.session = self.make(self.case.pilot)
        self.serial = 0
        self.turn("Company on personal")

    def make(self, pilot):
        s = LocalVoiceSession(pilot, self.owner, browser_live=lambda: True, studio_origin=True)
        self.addCleanup(s.close)
        return s

    def turn(self, text, *, display=True):
        request = f"{self.session.generation + 1:024x}"
        g, event, token = self.session.begin(text, browser_request=request)
        reply = self.session.generate(text, g, event, token)
        if display:
            self.assertTrue(self.session.acknowledge_displayed(g, request, len(reply["text"])))

    def call(self, op, **fields):
        self.serial += 1
        return routine.execute(
            self.session,
            {
                "type": "studio-company-routine",
                "operation": op,
                "request": f"{self.serial:024x}",
                "scope": self.session.context_generation(),
                "generation": self.session.generation,
                **fields,
            },
        )

    def save(self, title="Evening at home", steps=None, expected=None):
        result = self.call(
            "save",
            title=title,
            steps=["Read a page", "Write <home> 第二行"] if steps is None else steps,
            expected=expected,
        )
        self.assertEqual(result["status"], "saved", result)
        return result["routine"]

    def effects(self):
        with self.store.read_db() as db:
            return {
                t: [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY rowid")]
                for t in (
                    "home_drafts",
                    "tasks",
                    "receipts",
                    "messages",
                    "memories",
                    "company_facts",
                    "studio_local_checklist",
                    "usage",
                )
            }

    def test_exact_crud_stale_and_aba_no_effects(self):
        before = self.effects()
        self.assertIsNone(self.call("inspect")["routine"])
        a = self.save()
        self.assertEqual(self.call("inspect")["routine"], a)
        self.assertEqual(
            self.call("save", title="Other", steps=["A", "B"], expected=None), {"status": "changed"}
        )
        b = self.save("Corrected", ["First", "Second"], a["digest"])
        self.assertEqual(self.call("delete", expected=a["digest"]), {"status": "changed"})
        self.assertEqual(self.call("delete", expected=b["digest"])["status"], "deleted")
        c = self.save("Corrected", ["First", "Second"])
        self.assertNotEqual(b["digest"], c["digest"])
        self.assertEqual(self.call("delete", expected=b["digest"]), {"status": "changed"})
        self.assertEqual(self.effects(), before)
        for title, steps in (
            (" A", ["a", "b"]),
            ("Fine", ["one"]),
            ("Fine", ["x"] * 9),
            ("Fine", ["a\nnext", "b"]),
            ("Fine", ["é" * 91, "b"]),
        ):
            self.assertEqual(
                self.call("save", title=title, steps=steps, expected=c["digest"]), {"status": "unavailable"}
            )
        self.assertEqual(
            self.call(
                "save", title="Fine", steps=["a", "b"], expected=c["digest"], recipient="example@test.invalid"
            ),
            {"status": "unavailable"},
        )
        self.assertEqual(self.call("inspect")["routine"], c)

    def test_private_context_restart_peers_and_scope(self):
        personal = self.save()
        self.turn("Company on habitat")
        self.assertIsNone(self.call("inspect")["routine"])
        habitat = self.save("Habitat evening", ["Read", "Write home"])
        self.session.close()
        self.session = self.make(self.case.pilot)
        self.assertEqual(self.call("inspect")["routine"], habitat)
        peer = self.make(self.case.pilot)
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        peer.close()
        self.turn("Company on personal")
        self.assertEqual(self.call("inspect")["routine"], personal)
        self.assertEqual(
            self.call("inspect", generation=self.session.generation - 1), {"status": "unavailable"}
        )
        self.turn("Company on drycrew")
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        self.turn("Company on personal")
        self.turn("Priority mute", display=False)
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        self.turn("Resume company")
        self.assertEqual(self.call("inspect")["routine"], personal)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (self.owner,))
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})

    def test_normal_clear_and_scoped_privacy_erase(self):
        self.save()
        self.turn("Company on habitat")
        self.save("Habitat", ["Journal", "Read"])
        self.turn("Company on personal")
        self.session.close()
        self.session = self.make(self.case.f.pilot)
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        self.turn("Company clear", display=False)
        with self.store.read_db() as db:
            self.assertEqual(
                [tuple(r) for r in db.execute("SELECT context,title FROM studio_company_routine")],
                [("habitat", "Habitat")],
            )
        self.session.close()
        self.session = self.make(self.case.pilot)
        self.turn("Company on personal")
        self.save("Keep personal", ["A", "B"])
        self.session.close()
        result = privacy.erase_company(self.store, self.owner, "habitat")
        self.assertEqual(result["state"], "complete")
        with self.store.read_db() as db:
            self.assertEqual(
                [tuple(r) for r in db.execute("SELECT context,title FROM studio_company_routine")],
                [("personal", "Keep personal")],
            )
