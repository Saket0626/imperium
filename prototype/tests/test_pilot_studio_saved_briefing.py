"""Exact saved briefing read; no provider refresh or conversation mutation."""

import unittest
from types import SimpleNamespace

from imperium.pilot import studio_saved_briefing as saved
from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_briefing_schedule_status as fixture


class StudioSavedBriefingTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.BriefingScheduleStatusTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.s, self.store, self.pilot = self.f.session, self.f.store, self.f.pilot

    def view(self):
        return saved.project(self.s, self.s.context_generation(), self.s.generation)

    def brief(self, key="first", subject="Fixture workshop <literal>"):
        return self.f.fixture.saved_briefing(key, subject)

    def journal(self):
        with self.store.read_db() as db:
            return "\n".join(db.iterdump())

    def test_empty_exact_saved_snapshot_and_no_mutation(self):
        self.assertIsNone(self.view())
        task = self.brief()
        before = self.journal()
        calls = len(self.f.fixture.model.contexts)
        result = self.view()
        self.assertIsNotNone(result)
        self.assertEqual(result["version"], saved.VERSION)
        self.assertIn("Fixture workshop <literal>", result["content"])
        self.assertEqual(result["coverage"][0]["category"], "meetings")
        self.assertEqual(result["coverage"][0]["status"], "retrieved")
        self.assertEqual(result["display_ms"], 30000)
        self.assertNotIn(task, str(result))
        self.assertEqual(self.journal(), before)
        self.assertEqual(len(self.f.fixture.model.contexts), calls)

    def test_no_older_fallback_after_latest_corruption_or_erasure(self):
        first = self.brief("earlier", "Earlier fixture")
        self.f.fixture.now += 1
        latest = self.brief("later", "Later fixture")
        self.assertIn("Later fixture", self.view()["content"])
        self.assertNotIn("Earlier fixture", self.view()["content"])
        with self.store.db() as db:
            db.execute(
                "UPDATE messages SET content='Substituted text' WHERE event_id=? AND role='assistant'",
                (latest,),
            )
        self.assertIsNone(self.view())
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE event_id=? AND role='assistant'", (latest,))
        self.assertIsNone(self.view())
        self.assertEqual(self.store.task(first)["state"], "verified")

    def test_privacy_scope_epoch_and_offline_refuse(self):
        self.brief()
        self.assertIsNotNone(self.view())
        self.assertIsNone(saved.project(self.s, 99, self.s.generation))
        self.s.busy = True
        self.assertIsNone(self.view())
        self.s.busy = False
        self.s.owner_offline = True
        self.assertIsNone(self.view())
        self.s.owner_offline = False
        frame = self.s.generate("Company on habitat", *self.s.begin("Company on habitat"))
        self.assertTrue(self.s.acknowledge(frame["generation"], len(frame["text"]), complete=True))
        self.assertIsNone(self.view())
        frame = self.s.generate("Company off", *self.s.begin("Company off"))
        self.assertTrue(self.s.acknowledge(frame["generation"], len(frame["text"]), complete=True))
        self.assertIsNotNone(self.view())
        self.s.close()
        self.assertIsNone(self.view())

    def test_freshness_category_and_revocation_rechecked(self):
        self.brief()
        self.assertIsNotNone(self.view())
        self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
        self.assertIsNone(self.view())
        self.store.set_preferences("owner", {"briefing_categories": ["meetings"]})
        self.assertIsNotNone(self.view())
        prior = self.pilot.local_token_store
        self.pilot.local_token_store = SimpleNamespace(
            revoked_revision=lambda *_args, **_kw: None,
            status=lambda *_args, **_kw: {"connected": False},
        )
        try:
            self.assertIsNone(self.view())
        finally:
            self.pilot.local_token_store = prior
        self.store.revoke("owner", "google")
        self.assertIsNone(self.view())

    def test_stale_snapshot_even_with_current_grant_and_session(self):
        self.brief()
        self.assertIsNotNone(self.view())
        self.f.fixture.now += 13 * 3600
        self.s.close()
        self.store.grant("owner", "calendar.list", {"calendar_id": "primary"}, self.f.fixture.now + 3600)
        self.s = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.s.close)
        self.assertIsNone(self.view())


if __name__ == "__main__":
    unittest.main()
