"""Content-free lane badge projection from current authenticated Studio state."""

import unittest
from imperium.pilot.studio_state import snapshot
from test_pilot_studio_conversation_lanes import StudioConversationLaneTests as LaneFixture


class LaneBadgeTests(unittest.TestCase):
    def attach(self, *, offline=False):
        f = LaneFixture()
        f.fixture(offline=offline)
        self.addCleanup(f.doCleanups)
        self.f = f
        return f.session

    def test_current_badge_busy_peer_and_epoch(self):
        s = self.attach()
        start = snapshot(s)["lane_badge"]
        self.assertEqual(
            start,
            {
                "version": "studio-conversation-lane-badge-v1",
                "scope": s.context_generation(),
                "focus_serial": 0,
                "lane": "general",
                "lane_generation": 0,
                "admitted": False,
                "requires_reselect": False,
                "offline": False,
            },
        )
        self.f.switch("work")
        work = snapshot(s)["lane_badge"]
        self.assertEqual((work["lane"], work["focus_serial"], work["lane_generation"]), ("work", 1, 1))
        self.f.fresh()
        self.assertEqual(snapshot(s)["lane_badge"]["lane_generation"], 2)
        g, event, token = s.begin("An ordinary synthetic thought", browser_request="9" * 24)
        self.assertTrue(s.busy)
        self.assertEqual(snapshot(s)["lane_badge"]["lane"], "work")
        self.f.base.model.plan = {"reply": "An ordinary response.", "action": None}
        frame = s.generate("An ordinary synthetic thought", g, event, token)
        self.assertTrue(s.acknowledge_displayed(g, "9" * 24, len(frame["text"])))
        peer = self.f.f.session(self.f.base.pilot)
        self.assertIsNone(snapshot(s)["lane_badge"])
        peer.close()
        self.assertEqual(snapshot(s)["lane_badge"]["lane"], "work")
        with self.f.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (self.f.owner,))
        self.assertIsNone(snapshot(s))

    def test_offline_and_unmarked_origin(self):
        s = self.attach(offline=True)
        self.assertTrue(snapshot(s)["lane_badge"]["offline"])
        self.f.switch("personal")
        self.assertEqual(snapshot(s)["lane_badge"]["lane"], "personal")
        with self.f.store.db() as db:
            db.execute("DELETE FROM studio_session_origins WHERE session_id=?", (s.id,))
        self.assertIsNone(snapshot(s)["lane_badge"])


if __name__ == "__main__":
    unittest.main()
