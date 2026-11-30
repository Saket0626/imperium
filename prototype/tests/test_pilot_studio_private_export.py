"""Exact current private offline records; no conversation/work/connected export."""

import unittest

from imperium.pilot import studio_offline_handoff as handoff, studio_private_export as export
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.presence import _save_home_draft
from test_pilot_offline_owner import OfflineOwnerTests


class PrivateContextExportTests(unittest.TestCase):
    def setUp(self):
        self.case = OfflineOwnerTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.build_offline()
        self.case.session.close()
        self.store, self.owner = self.case.store, self.case.owner
        self.session = self.make(self.case.pilot)
        self.serial = 0
        self.turn("Company on habitat")

    def make(self, pilot):
        s = LocalVoiceSession(pilot, self.case.owner, browser_live=lambda: True, studio_origin=True)
        self.addCleanup(s.close)
        return s

    def turn(self, text):
        request = f"{self.session.generation + 1:024x}"
        generation, event, token = self.session.begin(text, browser_request=request)
        response = self.session.generate(text, generation, event, token)
        self.assertTrue(self.session.acknowledge_displayed(generation, request, len(response["text"])))

    def frame(self, op, **fields):
        self.serial += 1
        return {
            "type": "studio-private-context-export",
            "operation": op,
            "request": f"{self.serial:024x}",
            "scope": self.session.context_generation(),
            "generation": self.session.generation,
            **fields,
        }

    def call(self, op, **fields):
        return export.execute(self.session, self.frame(op, **fields))

    def save(self, subject="Message for home", body="Exact <literal>\n第二行"):
        frame = self.frame("save", subject=subject, body=body)
        frame["type"] = "studio-offline-handoff"
        result = handoff.execute(self.session, frame)
        self.assertEqual(result["status"], "saved")
        return result["note"]

    def snapshot(self):
        with self.store.read_db() as db:
            return "\n".join(db.iterdump())

    def test_exact_selected_private_file_excludes_other_material(self):
        self.turn("Remember favorite: A blue notebook")
        self.save()
        self.turn("Company on personal")
        self.turn("Remember other: Never in habitat export")
        self.save("Other note", "Do not export")
        self.turn("Company on habitat")
        with self.store.db() as db:
            db.execute(
                "INSERT INTO company_facts VALUES(?,?,?,?,?,?)",
                (self.owner, "habitat", "unproven", "Not explicit", "provider-fixture", self.store.clock()),
            )
            _save_home_draft(
                db,
                self.owner,
                "habitat",
                "connected-private-fixture",
                {"to": "synthetic@example.test", "subject": "Connected draft", "body": "Not included"},
                self.store.clock(),
            )
        self.store.remember(
            self.owner, "normal-only", "Do not export normal fact", "fixture", owner_explicit=True
        )
        before = self.snapshot()
        view = self.call("inspect")
        self.assertEqual(view["status"], "inspected")
        self.assertEqual(view["context"], "habitat")
        self.assertEqual(len(view["records"]), 2)
        fact, note = view["records"]
        self.assertEqual((fact["name"], fact["content"]), ("favorite", "A blue notebook"))
        self.assertEqual(note["body"], "Exact <literal>\n第二行")
        result = self.call("download", selected=[note["ref"]])
        self.assertEqual(result["status"], "download-ready")
        self.assertEqual(result["payload"]["records"], [{k: v for k, v in note.items() if k != "ref"}])
        self.assertNotIn("account_id", result["payload"])
        both = self.call("download", selected=[note["ref"], fact["ref"]])
        self.assertEqual([r["kind"] for r in both["payload"]["records"]], ["note", "fact"])
        self.assertEqual(self.snapshot(), before)

    def test_changed_deleted_and_wrong_context_selection_no_payload(self):
        self.turn("Remember favorite: Old value")
        note = self.save()
        prior = self.call("inspect")["records"]
        fact_ref, note_ref = [r["ref"] for r in prior]
        self.turn("Remember favorite: New value")
        self.assertEqual(self.call("download", selected=[fact_ref]), {"status": "changed"})
        frame = self.frame("delete", id=note["id"], digest=note["digest"])
        frame["type"] = "studio-offline-handoff"
        self.assertEqual(handoff.execute(self.session, frame)["status"], "deleted")
        self.assertEqual(self.call("download", selected=[note_ref]), {"status": "changed"})
        self.turn("Company on personal")
        self.assertEqual(self.call("inspect")["records"], [])
        self.assertEqual(self.call("download", selected=[fact_ref]), {"status": "changed"})

    def test_closed_frames_scope_mute_revoke_normal_and_drycrew(self):
        self.save()
        ref = self.call("inspect")["records"][0]["ref"]
        for selected in ([], [ref, ref], ["x" * 64], {"ref": ref}, [ref] * 37):
            self.assertEqual(self.call("download", selected=selected), {"status": "unavailable"})
        self.assertEqual(
            self.call("inspect", scope=self.session.context_generation() + 1), {"status": "unavailable"}
        )
        self.assertEqual(
            self.call("inspect", generation=self.session.generation + 1), {"status": "unavailable"}
        )
        self.assertEqual(
            self.call("download", selected=[ref], recipient="synthetic@example.test"),
            {"status": "unavailable"},
        )
        self.turn("Company on drycrew")
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        self.turn("Company on habitat")
        with self.store.db() as db:
            db.execute(
                "UPDATE company_state SET muted=1,generation=generation+1 WHERE account_id=?", (self.owner,)
            )
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=0 WHERE account_id=?", (self.owner,))
        self.session.close()
        self.session = self.make(self.case.f.pilot)
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})
        self.session.close()
        self.session = self.make(self.case.pilot)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (self.owner,))
        self.assertEqual(self.call("inspect"), {"status": "unavailable"})

    def test_bounded_proven_fact_set(self):
        with self.store.db() as db:
            for i in range(25):
                event = f"synthetic-proven-fact-{i}"
                db.execute(
                    "INSERT INTO company_turns VALUES(?,?,?,?,NULL)",
                    (self.owner, event, "habitat", self.session.context_generation(db)),
                )
                db.execute(
                    "INSERT INTO company_facts VALUES(?,?,?,?,?,?)",
                    (self.owner, "habitat", f"Fact {i:02}", f"Value {i}", event, self.store.clock()),
                )
        result = self.call("inspect")
        self.assertEqual(result["status"], "inspected")
        self.assertTrue(result["facts_more"])
        self.assertEqual(len(result["records"]), 20)


if __name__ == "__main__":
    unittest.main()
