"""Fact inspection is explicit, local, scoped and incapable of executing work."""

import unittest
from imperium.pilot.presence import current_db

from imperium.pilot import studio_memory
from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_local_review as review_fixture


class StudioMemoryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = review_fixture.LocalReviewTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.store = self.fixture.store
        self.session = self.fixture.session

    def page(self, offset=0):
        return studio_memory.read(self.session, self.session.context_generation(), offset)

    def test_normal_and_private_spaces_never_mix(self):
        self.store.remember("owner", "Class", "Ordinary school fact", "fixture-normal")
        normal = self.session.context_generation()
        self.assertEqual(self.page()["facts"][0]["content"], "Ordinary school fact")
        self.assertEqual(self.store.receive("owner", "fixture-personal", "Company on personal"), "accepted")
        self.assertIsNone(studio_memory.read(self.session, normal))
        self.assertEqual(self.page()["facts"], [])
        self.fixture.turn("Remember Class: private company fact")
        self.assertEqual(self.page()["context"], "personal")
        self.assertEqual(self.page()["facts"][0]["content"], "private company fact")
        self.assertEqual(self.store.receive("owner", "fixture-work", "Company on work"), "accepted")
        self.assertEqual(self.page()["facts"], [])
        self.assertEqual(self.store.receive("owner", "fixture-off", "Company off"), "accepted")
        self.assertEqual(self.page()["facts"][0]["content"], "Ordinary school fact")
        self.assertEqual(self.fixture.http.calls, [])

    def test_pagination_and_read_only_rejoin(self):
        for i in range(23):
            self.store.remember("owner", f"fact {i:02}", f"Value {i}", f"source-{i}")
        self.assertTrue(self.page()["more"])
        self.assertEqual(len(self.page()["facts"]), 20)
        self.assertEqual(len(self.page(20)["facts"]), 3)
        self.assertFalse(self.page(20)["more"])
        self.assertNotIn("source-", str(self.page()))
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
        self.session.close()
        self.assertIsNone(self.page())
        self.session = LocalVoiceSession(self.fixture.pilot, "owner")
        self.addCleanup(self.session.close)
        self.assertEqual(len(self.page()["facts"]), 20)

    def test_mute_and_forget_fail_closed(self):
        self.store.remember("owner", "Favorite", "Private content", "fixture-memory")
        self.assertTrue(self.page()["facts"])
        self.store.receive("owner", "fixture-company", "Company on personal")
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=1 WHERE account_id='owner'")
        self.assertIsNone(self.page())
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=0 WHERE account_id='owner'")
        self.store.receive("owner", "fixture-end", "Company off")
        self.store.forget("owner", "Favorite")
        self.assertIsNone(self.page())
        self.session = LocalVoiceSession(self.fixture.pilot, "owner")
        self.addCleanup(self.session.close)
        self.assertEqual(self.page()["facts"], [])

    def test_invalid_scope_and_other_account(self):
        self.store.register(
            "other", "+13125550131", "+13125550132", "123456", "UTC", sms_provider="bandwidth"
        )
        self.store.remember("other", "Other", "Other account data", "other-source")
        self.assertEqual(self.page()["facts"], [])
        for scope, offset in ((True, 0), (-1, 0), (0, True), (0, 10001)):
            self.assertIsNone(studio_memory.read(self.session, scope, offset))

    def test_erased_source_never_projects_even_if_copy_remains(self):
        self.store.remember("owner", "Erased", "Do not show", "erased-source")
        self.store.remember("owner", "Keep", "Current value", "current-source")
        self.store.remember("owner", "Imported", "Provider-derived content", "drive:fixture")
        with self.store.db() as db:
            db.execute(
                "INSERT INTO privacy_jobs VALUES(?,?,?,?,?,?)",
                ("fixture-job", "owner", "test", "completed", self.store.clock(), "{}"),
            )
            db.execute(
                "INSERT INTO privacy_items VALUES(?,?,?,?)",
                ("fixture-job", "owner", "erased-source", "event"),
            )
        page = self.page()
        self.assertEqual([item["name"] for item in page["facts"]], ["Keep"])
        self.assertFalse(page["more"])
        self.assertEqual(page["facts"][0]["source"], "local-record")

    def mutate(self, operation, name, content, expected=None, *, request="1" * 24, scope=None, confirm=False):
        return studio_memory.mutate(
            self.session,
            scope=self.session.context_generation() if scope is None else scope,
            operation=operation,
            name=name,
            content=content,
            expected_digest=expected,
            request=request,
            confirm_clear=confirm,
        )

    def test_local_save_and_correction_exact_cas_fence_old_conversation(self):
        self.assertEqual(self.store.receive("owner", "prior-message", "What do you remember?"), "accepted")
        original_scope = self.session.context_generation()
        original_epoch = self.store.account("owner")["epoch"]
        saved = self.mutate("save", "Project", "Maple", scope=original_scope)
        self.assertEqual(saved, {"status": "saved", "scope": original_scope + 1})
        self.assertEqual(self.store.account("owner")["epoch"], original_epoch)
        self.assertEqual(self.store.memories("owner")[0]["content"], "Maple")
        first = self.page()["facts"][0]
        self.assertEqual(first["source"], "owner-saved")
        self.assertEqual(self.mutate("save", "Project", "Wrong", request="2" * 24)["status"], "changed")
        self.assertEqual(
            self.mutate("save", "Project", "Wrong", first["digest"], request="3" * 24, scope=original_scope)[
                "status"
            ],
            "unavailable",
        )
        self.assertEqual(
            self.mutate("save", "Project", "Wrong", first["digest"], request="1" * 24)["status"], "changed"
        )
        with self.store.read_db() as db:
            self.assertFalse(current_db(db, "owner", "prior-message"))
            self.assertGreater(
                db.execute("SELECT COUNT(*) FROM messages WHERE account_id='owner'").fetchone()[0], 0
            )
        corrected = self.mutate("save", "Project", "Birch", first["digest"], request="4" * 24)
        self.assertEqual(corrected["status"], "saved")
        self.assertEqual(self.page()["facts"][0]["content"], "Birch")
        self.assertEqual(
            self.mutate("save", "Project", "Old", first["digest"], request="5" * 24)["status"], "changed"
        )
        self.assertEqual(self.fixture.http.calls, [])

    def test_local_forget_requires_confirmed_exact_value_and_rejoin(self):
        self.store.remember("owner", "Project", "Old name", "fixture-source")
        self.store.remember("owner", "Retain", "Other fact", "fixture-retain")
        self.store.receive("owner", "old-thread", "Private old text")
        target = next(f for f in self.page()["facts"] if f["name"] == "Project")
        self.assertEqual(
            self.mutate("forget", "Project", None, target["digest"])["status"], "confirmation-required"
        )
        self.assertEqual(self.mutate("forget", "Project", None, "f" * 64, confirm=True)["status"], "changed")
        self.assertEqual(
            self.mutate("forget", "Project", None, target["digest"], confirm=True)["status"], "forgotten"
        )
        self.assertIsNone(self.page())
        self.session = LocalVoiceSession(self.fixture.pilot, "owner")
        self.addCleanup(self.session.close)
        self.assertEqual([f["name"] for f in self.page()["facts"]], ["Retain"])
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM messages WHERE account_id='owner'").fetchone()[0], 0
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM activity WHERE event='studio-memory-forgotten'").fetchone()[
                    0
                ],
                1,
            )
            self.assertFalse(current_db(db, "owner", "old-thread"))

    def test_local_mutation_private_mute_provider_and_busy_denied(self):
        self.store.remember("owner", "Imported", "Provider-derived", "drive:fixture")
        self.assertEqual(self.mutate("save", "Imported", "Wrong")["status"], "changed")
        self.session.busy = True
        self.assertEqual(self.mutate("save", "Test", "New")["status"], "unavailable")
        self.session.busy = False
        self.store.receive("owner", "private", "Company on personal")
        self.assertEqual(self.mutate("save", "Test", "New")["status"], "unavailable")
        self.store.receive("owner", "normal", "Company off")
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=1 WHERE account_id='owner'")
        self.assertEqual(self.mutate("save", "Test", "New")["status"], "unavailable")

    def test_older_authenticated_text_memory_commands_cannot_overwrite_after_local_save(self):
        self.assertEqual(self.store.receive("owner", "old-remember", "Remember Project: Stale"), "accepted")
        self.assertEqual(self.store.receive("owner", "old-forget", "Forget Project"), "accepted")
        self.assertEqual(self.mutate("save", "Project", "Current local value")["status"], "saved")
        # The signed/authorized older conversation tasks now have stale
        # context generation. An executor reclaim cannot apply their writes.
        for _ in range(5):
            if not self.fixture.pilot.run_once():
                break
        self.assertEqual(self.store.memories("owner")[0]["content"], "Current local value")
        self.assertEqual(self.fixture.http.calls, [])
