"""Private reflection literal CAS, restart, privacy and operator priority fixtures."""

import unittest
from unittest.mock import patch

from imperium.pilot import privacy, studio_company_reflection as reflection
from imperium.pilot.crew_mute import publish_request, request_path
from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_offline_owner as owner_fixture
import test_pilot_studio_home_discard as crew_fixture


BODY = "A thought for myself\nLiteral <home> and 第二行. No actions."


class ReflectionTests(unittest.TestCase):
    def setup_profile(self, crew=False):
        if crew:
            fixture = crew_fixture.HomeDiscardTests()
            fixture.setup_profile(crew=True)
            self.store, self.owner, self.pilot = fixture.store, fixture.account, fixture.pilot
            fixture.s.close()
        else:
            fixture = owner_fixture.OfflineOwnerTests()
            fixture.setUp()
            fixture.build_offline()
            fixture.session.close()
            self.store, self.owner, self.pilot = fixture.store, fixture.owner, fixture.pilot
        self.fixture = fixture
        self.addCleanup(fixture.doCleanups)
        self.serial = 0
        self.s = self.make()
        self.turn("Company on habitat" if crew else "Company on personal")

    def make(self, pilot=None):
        s = LocalVoiceSession(pilot or self.pilot, self.owner, browser_live=lambda: True, studio_origin=True)
        self.addCleanup(s.close)
        return s

    def turn(self, text, *, display=True):
        req = f"{self.s.generation + 1:024x}"
        g, e, t = self.s.begin(text, browser_request=req)
        r = self.s.generate(text, g, e, t)
        if display:
            self.assertTrue(self.s.acknowledge_displayed(g, req, len(r["text"])))

    def call(self, operation, **fields):
        self.serial += 1
        return reflection.execute(
            self.s,
            {
                "type": "studio-company-reflection",
                "operation": operation,
                "request": f"{self.serial:024x}",
                "scope": self.s.context_generation(),
                "generation": self.s.generation,
                **fields,
            },
        )

    def inspect(self):
        r = self.call("inspect")
        self.assertEqual(r["status"], "inspected", r)
        return r

    def save(self, text=BODY, expected=None):
        if expected is None:
            expected = self.inspect()["revision"]
        r = self.call("save", expected=expected, body=text)
        self.assertEqual(r["status"], "saved", r)
        return r

    def rows(self, table):
        with self.store.read_db() as db:
            return [tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]

    def effects(self):
        return {
            t: self.rows(t)
            for t in (
                "tasks",
                "messages",
                "memories",
                "company_facts",
                "home_drafts",
                "studio_offline_handoff",
                "studio_company_routine",
                "studio_local_checklist",
                "usage",
                "receipts",
            )
        }

    def test_literal_exact_delete_and_empty_replay_fence(self):
        self.setup_profile()
        before = self.effects()
        empty = self.inspect()
        self.assertIsNone(empty["page"])
        one = self.save(expected=empty["revision"])
        self.assertEqual(one["page"]["body"], BODY)
        self.assertEqual(self.inspect(), one | {"status": "inspected"})
        self.assertEqual(self.call("save", expected=empty["revision"], body="Stale"), {"status": "changed"})
        two = self.save("Corrected\nSecond line", expected=one["revision"])
        self.assertEqual(self.call("delete", expected=one["revision"], confirmed=True), {"status": "changed"})
        self.assertEqual(
            self.call("delete", expected=two["revision"], confirmed=False), {"status": "unavailable"}
        )
        deleted = self.call("delete", expected=two["revision"], confirmed=True)
        self.assertEqual(deleted["status"], "deleted")
        self.assertIsNone(deleted["page"])
        self.assertEqual(self.rows("studio_company_reflection")[0][-2:], (None, None))
        self.assertEqual(self.call("save", expected=empty["revision"], body=BODY), {"status": "changed"})
        self.assertEqual(self.call("save", expected=two["revision"], body=BODY), {"status": "changed"})
        self.assertEqual(
            self.call("delete", expected=deleted["revision"], confirmed=True), {"status": "unavailable"}
        )
        three = self.save(BODY, expected=deleted["revision"])
        self.assertNotEqual(three["revision"], one["revision"])
        self.assertEqual(self.effects(), before)
        for text in ("", "   ", "x\x00y", "Line\r\nline", "é" * 1201):
            self.assertEqual(
                self.call("save", expected=three["revision"], body=text), {"status": "unavailable"}
            )
        self.assertEqual(
            self.call("save", expected=three["revision"], body="fine", to="other@example.test"),
            {"status": "unavailable"},
        )
        self.assertEqual(self.inspect()["page"]["body"], BODY)

    def test_private_context_restart_current_session_and_revocation(self):
        self.setup_profile()
        personal = self.save("Private personal")
        self.turn("Company on habitat")
        self.assertIsNone(self.inspect()["page"])
        habitat = self.save("Private habitat")
        self.s.close()
        self.s = self.make()
        current = self.inspect()
        self.assertEqual(current["page"], habitat["page"])
        self.assertNotEqual(current["revision"], habitat["revision"])
        self.assertEqual(
            self.call("delete", expected=habitat["revision"], confirmed=True), {"status": "changed"}
        )
        self.turn("Company on personal")
        self.assertEqual(self.inspect()["page"], personal["page"])
        self.assertEqual(
            self.call("delete", expected=personal["revision"], confirmed=True), {"status": "changed"}
        )
        self.assertEqual(self.call("inspect", generation=self.s.generation + 1), {"status": "unavailable"})
        peer = self.make()
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        peer.close()
        self.turn("Priority mute", display=False)
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        self.turn("Resume company")
        self.assertEqual(self.inspect()["page"]["body"], "Private personal")
        self.turn("Company on drycrew")
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        self.turn("Company on habitat")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (self.owner,))
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})

    def test_scoped_clear_and_erasure_only_matching_reflection(self):
        self.setup_profile()
        self.save("Remove personal")
        self.turn("Company on habitat")
        self.save("Keep habitat")
        self.turn("Company on personal")
        self.s.close()
        self.s = self.make(self.fixture.f.pilot)
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        self.turn("Company clear", display=False)
        self.assertEqual(
            [(r[1], r[-2]) for r in self.rows("studio_company_reflection")], [("habitat", "Keep habitat")]
        )
        self.s.close()
        self.s = self.make()
        self.turn("Company on personal")
        self.save("Keep personal")
        self.s.close()
        result = privacy.erase_company(self.store, self.owner, "habitat")
        self.assertEqual(result["state"], "complete")
        self.assertEqual(
            [(r[1], r[-2]) for r in self.rows("studio_company_reflection")], [("personal", "Keep personal")]
        )

    def test_crew_priority_interrupt_rolls_back_and_contexts_separate(self):
        self.setup_profile(crew=True)
        original = self.save("Crew habitat")
        self.turn("Company on drycrew")
        dry = self.save("Crew dry")
        self.turn("Company on habitat")
        current = self.inspect()
        self.assertEqual(current["page"], original["page"])
        check = self.s._check_crew_priority
        calls = 0

        def during(db, expected):
            nonlocal calls
            check(db, expected)
            calls += 1
            if calls == 1:
                publish_request(request_path(self.store.path))

        with patch.object(self.s, "_check_crew_priority", side_effect=during):
            self.assertEqual(
                self.call("save", expected=current["revision"], body="Never committed"),
                {"status": "unavailable"},
            )
        self.assertEqual(
            sorted(r[-2] for r in self.rows("studio_company_reflection")),
            sorted([original["page"]["body"], dry["page"]["body"]]),
        )
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})


if __name__ == "__main__":
    unittest.main()
