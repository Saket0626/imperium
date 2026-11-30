"""Scoped literal handoff notes never enter the ordinary home or execution lane."""

import unittest

from imperium.pilot import privacy, studio_offline_handoff as handoff
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_offline_owner import OfflineOwnerTests


class OfflineHandoffTests(unittest.TestCase):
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

    def make(self, pilot, marked=True):
        s = LocalVoiceSession(pilot, self.case.owner, browser_live=lambda: True, studio_origin=marked)
        self.addCleanup(s.close)
        return s

    def turn(self, text):
        request = f"{self.session.generation + 1:024x}"
        generation, event, token = self.session.begin(text, browser_request=request)
        answer = self.session.generate(text, generation, event, token)
        self.assertTrue(self.session.acknowledge_displayed(generation, request, len(answer["text"])))
        return answer

    def call(self, op, **fields):
        self.serial += 1
        return handoff.execute(
            self.session,
            {
                "type": "studio-offline-handoff",
                "operation": op,
                "request": f"{self.serial:024x}",
                "scope": self.session.context_generation(),
                "generation": self.session.generation,
                **fields,
            },
        )

    def save(self, subject="A local subject", body="Literal message <tag>\n第二行"):
        result = self.call("save", subject=subject, body=body)
        self.assertEqual(result["status"], "saved", result)
        return result["note"]

    @staticmethod
    def selection(note):
        return {"id": note["id"], "digest": note["digest"]}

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
                    "usage",
                )
            }

    def test_exact_local_crud_and_stale_revision(self):
        before = self.effects()
        n = self.save()
        listed = self.call("list")["notes"]
        self.assertEqual(listed, [{k: v for k, v in n.items() if k != "body"}])
        self.assertEqual(self.call("get", **self.selection(n))["note"], n)
        edited = self.call("update", **self.selection(n), subject="Corrected", body="Exact update")["note"]
        self.assertEqual(self.call("delete", **self.selection(n)), {"status": "changed"})
        self.assertEqual(self.call("get", **self.selection(edited))["note"]["body"], "Exact update")
        self.assertEqual(self.call("delete", **self.selection(edited))["status"], "deleted")
        self.assertEqual(self.call("list")["notes"], [])
        self.assertEqual(self.effects(), before)

    def test_private_context_restart_reconnect_and_explicit_transfer(self):
        n = self.save()
        self.turn("Company on habitat")
        self.assertEqual(self.call("list")["notes"], [])
        self.assertEqual(self.call("get", **self.selection(n)), {"status": "changed"})
        h = self.save("Habitat", "Different context")
        self.turn("Company on personal")
        self.session.close()
        self.session = self.make(self.case.pilot)
        self.assertEqual(self.call("get", **self.selection(n))["note"], n)
        self.assertEqual(self.call("transfer", **self.selection(n)), {"status": "unavailable"})
        self.session.close()
        self.session = self.make(self.case.f.pilot)
        self.assertEqual(self.call("get", **self.selection(n))["note"], n)
        self.assertEqual(self.call("save", subject="No", body="No"), {"status": "unavailable"})
        with self.store.db() as db:
            db.execute("UPDATE company_state SET link='online' WHERE account_id=?", (self.owner,))
        before = self.effects()
        self.assertEqual(self.call("transfer", **self.selection(n))["note"], n)
        self.assertEqual(self.effects(), before)
        self.turn("Company on habitat")
        self.assertEqual(self.call("get", **self.selection(h))["note"], h)

    def test_negative_and_limits(self):
        n = self.save()
        for args in (
            {"scope": self.session.context_generation() + 1},
            {"generation": self.session.generation + 1},
            {"subject": "Bad\n", "body": "body"},
            {"subject": "Fine", "body": "a\r\nb"},
            {"subject": "Fine", "body": "é" * 241},
            {"subject": "Fine", "body": "body", "recipient": "x@example.org"},
        ):
            if "subject" in args:
                self.assertEqual(self.call("save", **args), {"status": "unavailable"})
            else:
                self.assertEqual(self.call("list", **args), {"status": "unavailable"})
        peer = self.make(self.case.pilot)
        self.assertEqual(self.call("get", **self.selection(n)), {"status": "unavailable"})
        peer.close()
        self.turn("Company on drycrew")
        self.assertEqual(self.call("list"), {"status": "unavailable"})
        self.turn("Company on personal")
        with self.store.db() as db:
            db.execute(
                "UPDATE company_state SET muted=1,generation=generation+1 WHERE account_id=?", (self.owner,)
            )
        self.assertEqual(self.call("get", **self.selection(n)), {"status": "unavailable"})
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=0 WHERE account_id=?", (self.owner,))
            db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (self.owner,))
        self.assertEqual(self.call("get", **self.selection(n)), {"status": "unavailable"})

    def test_company_clear_preserves_other_context(self):
        self.save()
        self.turn("Company on habitat")
        other = self.save("Other", "Keep this habitat note")
        self.turn("Company on personal")
        self.session.close()
        self.session = self.make(self.case.f.pilot)
        request = f"{self.session.generation + 1:024x}"
        generation, event, token = self.session.begin("Company clear", browser_request=request)
        self.session.generate("Company clear", generation, event, token)
        with self.store.read_db() as db:
            rows = db.execute(
                "SELECT context,id FROM studio_offline_handoff WHERE account_id=?", (self.owner,)
            ).fetchall()
            self.assertEqual([tuple(r) for r in rows], [("habitat", other["id"])])

    def test_privacy_erase_deletes_exact_context_and_preserves_other(self):
        self.save("Erase this", "Personal handoff")
        self.turn("Company on habitat")
        other = self.save("Keep this", "Habitat handoff")
        self.session.close()
        result = privacy.erase_company(self.store, self.owner, "personal")
        self.assertEqual(result["state"], "complete")
        with self.store.read_db() as db:
            rows = db.execute(
                "SELECT context,id FROM studio_offline_handoff WHERE account_id=?", (self.owner,)
            ).fetchall()
            self.assertEqual([tuple(r) for r in rows], [("habitat", other["id"])])


if __name__ == "__main__":
    unittest.main()
