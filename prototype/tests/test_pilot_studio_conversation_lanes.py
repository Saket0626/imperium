"""Exact lane mapping, actual fully presented marker, and recall SQL isolation."""

from contextlib import nullcontext
import unittest
from unittest.mock import patch

from imperium.pilot import studio_conversation_focus as focus
from imperium.pilot import studio_conversation_lanes as lanes
from imperium.pilot import presence
import test_pilot_studio_conversation_focus as fixture
import test_pilot_bandwidth_integration as bandwidth_fixture


class StudioConversationLaneTests(unittest.TestCase):
    def fixture(self, offline=False):
        self.f = fixture.StudioConversationFocusTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.base, self.session = self.f.fixture(offline=offline)
        self.store, self.owner = self.f.store, self.f.owner
        self.clock_owner = self.base.f if offline else self.base
        with self.store.db() as db:
            db.executescript(lanes.SCHEMA)

    def binding(self):
        return self.session.context_generation(), self.session.generation

    def preview(self, lane):
        return lanes.preview(self.session, *self.binding(), lane)

    def confirm(self, pending, **extra):
        scope, generation = self.binding()
        return lanes.confirm(
            self.session,
            pending,
            **({"scope": scope, "generation": generation, "token": pending.token, "confirmed": True} | extra),
        )

    def switch(self, lane):
        self.clock_owner.now += 1
        pending, review = self.preview(lane)
        result = self.confirm(pending)
        self.assertEqual(result["status"], "switched")
        self.assertEqual(result["view"]["active_lane"], lane)
        self.assertEqual(result["view"]["lane_generation"], review["to_generation"])
        self.assertEqual(self.confirm(pending), {"status": "unavailable"})
        return result["view"]

    def state(self):
        with self.store.read_db() as db:
            return lanes._state(db, self.owner)

    def fresh(self):
        self.clock_owner.now += 1
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = focus.current_serial(db, self.owner)
            return lanes.advance_fresh(db, self.owner, old, self.session.epoch, self.store.clock())

    def turn(self, text, reply="A synthetic ordinary answer.", *, mark=True, played=False):
        s = self.session
        request = f"{s.generation + 1:024x}"
        g, event, token = s.begin(text, browser_request=request)
        self.base.model.plan = {"reply": reply, "action": None}
        frame = s.generate(text, g, event, token)
        with nullcontext() if mark else patch.object(lanes, "mark_studio_dialogue", return_value=False):
            ok = (
                s.acknowledge(g, len(frame["text"]), complete=True)
                if played
                else s.acknowledge_displayed(g, request, len(frame["text"]))
            )
        self.assertTrue(ok)
        with self.store.read_db() as db:
            marked = (
                db.execute(
                    "SELECT 1 FROM normal_conversation_lane_dialogue WHERE account_id=? AND event_id=?",
                    (self.owner, event),
                ).fetchone()
                is not None
            )
        return event, marked

    def context(self, event, *, allow=True, limit=100):
        with self.store.read_db() as db:
            clause, params = lanes.history_clause(db, self.owner, event, allow_lane_recall=allow)
            current = db.execute(
                "SELECT id FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                (self.owner, event),
            ).fetchone()
            rows = db.execute(
                "SELECT m.event_id,m.role,m.content FROM messages m WHERE m.account_id=? AND m.id<? "
                + clause
                + " ORDER BY m.id DESC LIMIT ?",
                (self.owner, current[0] if current else 2**63 - 1, *params, limit),
            ).fetchall()
            return [(row["event_id"], row["role"], row["content"]) for row in rows]

    def test_named_round_trip_only_positive_complete_ordinary_same_lane_generation(self):
        self.fixture()
        legacy, _ = self.turn("Legacy unmapped dialogue", mark=True)
        self.assertEqual(self.state()["serial"], 0)
        self.assertEqual(self.fresh()["serial"], 1)  # old fresh focus compatibility
        unmapped, _ = self.turn("Earlier fresh but unnamed dialogue", mark=True)
        self.assertEqual(self.switch("work")["lane_generation"], 1)
        work, marked = self.turn("How does a quiet observatory work?", "A telescope collects light.")
        self.assertTrue(marked)
        played, marked = self.turn(
            "What makes a useful study routine?", "A quiet, regular space.", played=True
        )
        self.assertTrue(marked)
        command, marked = self.turn("Send an email to Alex", "Which recipient did you mean?")
        self.assertFalse(marked)
        unknown, _ = self.turn("An unproved ordinary conversation", mark=False)
        self.switch("personal")
        personal, marked = self.turn("What is a pleasant weekend walk?", "A slow walk in a park.")
        self.assertTrue(marked)
        for n in range(4):
            self.turn(f"Mundane personal topic {n}")
        self.assertEqual(self.switch("work")["lane_generation"], 1)
        current, _ = self.turn("What were we discussing?")
        rows = self.context(current, limit=4)
        self.assertEqual({row[0] for row in rows}, {work, played})  # other-lane rows do not consume LIMIT
        self.assertFalse(any(row[0] in {legacy, unmapped, command, unknown, personal} for row in rows))
        with self.store.read_db() as db:
            self.assertFalse(focus.same_focus(db, self.owner, current, work))
            self.assertFalse(focus.same_focus(db, self.owner, current, command))
            self.assertEqual(focus.event_serial(db, self.owner, current), 4)
        self.assertEqual(self.context(current, allow=False), [])
        self.assertEqual(self.fresh()["lane_generation"], 2)
        fresh, _ = self.turn("A clean work conversation")
        self.assertEqual(self.context(fresh), [])
        self.assertEqual(self.switch("personal")["lane_generation"], 1)
        new_personal, _ = self.turn("Let's resume this personal topic")
        self.assertIn(personal, {row[0] for row in self.context(new_personal)})
        self.assertNotIn(work, {row[0] for row in self.context(new_personal)})

    def test_cross_focus_history_never_authorizes_a_work_proposal(self):
        from imperium.pilot.profiles import render_event

        self.fixture()
        self.switch("work")
        self.turn("My Thursday project is Juniper.", "Juniper is the project name.")
        self.switch("personal")
        self.turn("My hobby is Marigold.", "Marigold is the hobby.")
        self.switch("work")
        session = self.session
        request = f"{session.generation + 1:024x}"
        text = "Could you do that?"
        g, event, token = session.begin(text, browser_request=request)
        scope = {}
        history = self.store.history(self.owner, event_id=event, for_reasoning=True, lane_scope=scope)
        self.assertTrue(scope["cross_focus"])
        self.assertIn("Juniper", str(history))
        self.assertNotIn("Marigold", str(history))
        before = self.f.snapshot()["tasks"]
        self.base.model.plan = {
            "reply": "I will schedule this.",
            "action": {"name": "calendar.create", "arguments": {"summary": "Juniper"}},
        }
        frame = session.generate(text, g, event, token)
        self.assertIsNone(frame["action_id"])
        self.assertEqual(frame["timing"]["planning_path"], "lane-work-details-required")
        self.assertEqual(
            frame["text"],
            render_event(
                "lane_work_details",
                preferences=self.store.account(self.owner)["preferences"],
                channel="voice",
            ),
        )
        self.assertTrue(session.acknowledge_displayed(g, request, len(frame["text"])))
        self.assertEqual(before, self.f.snapshot()["tasks"])
        with self.store.read_db() as db:
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM normal_conversation_lane_dialogue WHERE event_id=?", (event,)
                ).fetchone()
            )
        text = "Schedule a meeting for Friday."
        request = f"{session.generation + 1:024x}"
        g, event, token = session.begin(text, browser_request=request)
        scope = {}
        history = self.store.history(self.owner, event_id=event, for_reasoning=True, lane_scope=scope)
        self.assertFalse(scope["cross_focus"])
        self.assertNotIn("Juniper", str(history))
        self.assertNotIn("Marigold", str(history))

    def test_switch_exact_review_no_authority_legacy_and_replay(self):
        self.fixture()
        self.store.remember(
            self.owner, "fact", "Independent saved global fact", "fixture", owner_explicit=True
        )
        action = self.store.enqueue(
            self.owner,
            "action",
            {"name": "calendar.create", "arguments": {}},
            "future",
            due=self.clock_owner.now + 600,
        )
        before = self.f.snapshot()
        view = lanes.read(self.session, *self.binding())
        self.assertFalse(view["admitted"])
        p, r = self.preview("general")
        self.assertEqual(
            (r["from_lane"], r["to_lane"], r["from_generation"], r["to_generation"]),
            ("general", "general", 0, 1),
        )
        self.assertEqual(self.confirm(p, token="f" * 32), {"status": "unavailable"})
        self.assertEqual(self.f.snapshot(), before)
        self.assertEqual(self.confirm(p)["status"], "switched")
        self.assertIsNone(self.session._repeat_source)
        self.assertEqual(self.f.snapshot(), before)
        self.assertEqual(self.store.task(action)["state"], "waiting")
        self.assertIsNone(self.preview("general"))
        self.assertIsNone(self.preview("arbitrary"))
        self.clock_owner.now += 1
        p, _ = self.preview("work")
        self.assertEqual(self.confirm(p, confirmed=False), {"status": "unavailable"})
        self.assertEqual(self.confirm(p), {"status": "unavailable"})
        stale, _ = self.preview("work")
        self.turn("A different ordinary moment")
        self.assertEqual(self.confirm(stale), {"status": "unavailable"})
        peer = self.f.session(self.base.pilot)
        self.assertIsNone(self.preview("personal"))
        self.assertIsNone(lanes.read(self.session, *self.binding()))
        peer.close()
        self.assertEqual(self.state()["lane"], "general")

    def test_epoch_reselect_no_stale_or_unmapped_history_and_clock_fence(self):
        self.fixture()
        self.switch("work")
        old, marked = self.turn("A work study conversation")
        self.assertTrue(marked)
        self.assertIsNone(self.preview("personal"))  # same wall boundary, no carrier ambiguity
        self.switch("personal")
        self.session.close()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (self.owner,))
        self.session = self.f.session(self.base.pilot)
        view = lanes.read(self.session, *self.binding())
        self.assertTrue(view["requires_reselect"])
        stale, marked = self.turn("A current but unmapped epoch conversation")
        self.assertFalse(marked)
        self.assertEqual(self.context(stale), [])
        self.switch("personal")  # same named lane may be explicitly rebound after epoch change
        self.switch("work")
        current, _ = self.turn("A new epoch work topic")
        self.assertEqual(self.context(current), [])
        self.assertNotEqual(old, current)
        with self.store.db() as db:
            db.execute(
                "DELETE FROM normal_conversation_focus_turns WHERE account_id=? AND event_id=?",
                (self.owner, current),
            )
        self.assertEqual(self.context(current), [])

    def test_offline_never_admits_cross_serial_ordinary_marker_and_private_refused(self):
        self.fixture(offline=True)
        self.switch("work")
        event, marked = self.turn("Offline ordinary dialogue")
        self.assertFalse(marked)
        self.switch("personal")
        self.switch("work")
        current, _ = self.turn("Another local-only topic")
        self.assertEqual(self.context(current, allow=False), [])
        self.assertEqual(self.context(current), [])
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM normal_conversation_lane_dialogue WHERE account_id=?", (self.owner,)
                ).fetchone()[0],
                0,
            )
        s = self.session
        g, e, t = s.begin("Company on habitat", browser_request="e" * 24)
        frame = s.generate("Company on habitat", g, e, t)
        self.assertTrue(s.acknowledge_displayed(g, "e" * 24, len(frame["text"])))
        self.assertIsNone(lanes.read(s, *self.binding()))
        self.assertIsNone(self.preview("personal"))

    def test_partial_playback_and_broken_pair_never_return_in_other_serial(self):
        self.fixture()
        self.switch("work")
        good, marked = self.turn(
            "A genuinely ordinary work conversation", "A quiet telescope measures light."
        )
        self.assertTrue(marked)
        broken, marked = self.turn("Another ordinary work question", "A second ordinary answer.")
        self.assertTrue(marked)
        s = self.session
        text = "An interrupted ordinary work question"
        req = "c" * 24
        g, event, t = s.begin(text, browser_request=req)
        self.base.model.plan = {"reply": "Only this first phrase was played.", "action": None}
        frame = s.generate(text, g, event, t)
        candidate = s._repeat_candidate
        self.assertIsNotNone(candidate)
        self.assertGreater(len(frame["text"]), 5)
        self.assertTrue(s.acknowledge(g, 5, complete=False))
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertFalse(lanes.mark_studio_dialogue(db, s, candidate))
        s.interrupt()
        with self.store.db() as db:
            db.execute(
                "UPDATE messages SET journal_reply=1 WHERE account_id=? AND event_id=? AND role='assistant'",
                (self.owner, broken),
            )
        self.switch("personal")
        self.switch("work")
        current, _ = self.turn("Can we continue our earlier ordinary topic?")
        rows = self.context(current)
        self.assertEqual({r[0] for r in rows}, {good})
        self.assertFalse(any(r[0] in {broken, event} for r in rows))

    def test_signed_bandwidth_timestamp_and_alias_provenance_not_cross_serial_recall(self):
        f = bandwidth_fixture.BandwidthIntegrationTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        store, owner = f.store, "owner"
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (owner,))
            db.executescript(lanes.SCHEMA)

        def switch(target):
            f.now += 10
            with store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                epoch = db.execute("SELECT epoch FROM accounts WHERE id=?", (owner,)).fetchone()[0]
                return lanes._advance(
                    db,
                    owner,
                    focus.current_serial(db, owner),
                    epoch,
                    f.now,
                    operation="switch",
                    target=target,
                )

        def send(event, text, when=None):
            self.assertEqual(f.post([f.event(text, event, created=when)]), "200 OK")

        self.assertEqual(switch("work")["serial"], 1)
        f.now += 1
        send("work-original", "Authenticated earlier work text")
        with store.db() as db:
            self.assertEqual(focus.event_serial(db, owner, "work-original"), 1)
            presence.alias(db, owner, "work-original", "work-alias")
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,'assistant',?,?)",
                (owner, "work-alias", "Earlier reply fixture alias", f.now),
            )
        selected = switch("personal")
        boundary = selected["boundary"]
        f.now += 1
        send("delayed", "Delayed old carrier text", boundary - 1)
        send("equal", "Equal-time ambiguous text", boundary)
        send("personal", "Fresh personal text")
        self.assertEqual(switch("work")["serial"], 3)
        f.now += 1
        send("current", "Current work text")
        with store.read_db() as db:
            self.assertEqual(focus.event_serial(db, owner, "work-alias"), 1)
            self.assertEqual(focus.event_serial(db, owner, "personal"), 2)
            self.assertEqual(focus.event_serial(db, owner, "current"), 3)
            self.assertIsNone(focus.event_serial(db, owner, "delayed"))
            self.assertIsNone(focus.event_serial(db, owner, "equal"))
            self.assertFalse(focus.same_focus(db, owner, "current", "work-original"))
            clause, params = lanes.history_clause(db, owner, "current")
            self.assertEqual(clause, lanes.FOCUS_PREDICATE)
            rows = db.execute(
                "SELECT m.content FROM messages m WHERE m.account_id=? "
                + clause
                + " ORDER BY m.id DESC LIMIT 10",
                (owner, *params),
            ).fetchall()
            self.assertEqual([r[0] for r in rows], ["Current work text"])
            self.assertEqual(
                db.execute("SELECT count(*) FROM normal_conversation_lane_dialogue").fetchone()[0], 0
            )


if __name__ == "__main__":
    unittest.main()
