"""Production provenance intake and context-only recall boundary fixtures."""

import unittest

from imperium.pilot import offline_owner, presence, studio_conversation_focus as focus
import test_pilot_bandwidth_integration as bandwidth_fixture
import test_pilot_studio_conversation_focus as studio_fixture
import test_pilot_voice_service as voice_fixture


class ConversationFocusHistoryTests(unittest.TestCase):
    def test_authenticated_text_time_exact_alias_and_before_limit(self):
        f = bandwidth_fixture.BandwidthIntegrationTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        store, owner = f.store, "owner"
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (owner,))

        def send(event, text, when=None):
            self.assertEqual(f.post([f.event(text, event, created=when)]), "200 OK")

        def contents(event=None, *, reasoning=True, limit=24):
            return [
                row["content"]
                for row in store.history(owner, event_id=event, for_reasoning=reasoning, limit=limit)
            ]

        send("old", "Old thread question")
        self.assertIn("Old thread question", contents())
        f.now += 10
        reset_time = f.now
        with store.db() as db:
            db.execute(
                "INSERT INTO normal_conversation_focus VALUES(?,1,(SELECT epoch FROM accounts WHERE id=?),?)",
                (owner, owner, reset_time),
            )
        f.now += 10
        send("delayed", "Delayed prior context", reset_time - 1)
        send("equal", "Ambiguous cutover second", reset_time)
        self.assertEqual(store.receive(owner, "untimed", "No authenticated send time"), "accepted")
        send("fresh", "New thread question")
        with store.db() as db:
            self.assertEqual(focus.event_serial(db, owner, "old"), 0)
            for stale in ("delayed", "equal", "untimed"):
                self.assertIsNone(focus.event_serial(db, owner, stale))
            self.assertEqual(focus.event_serial(db, owner, "fresh"), 1)
            presence.alias(db, owner, "fresh", "fresh-reply-alias")
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,'assistant',?,?)",
                (owner, "fresh-reply-alias", "New thread reply", f.now),
            )
            # More old aliases than the recall limit. Filtering after LIMIT
            # would silently lose the genuinely new reply and question.
            for i in range(30):
                alias = f"late-old-reply-{i}"
                presence.alias(db, owner, "old", alias)
                db.execute(
                    "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,'assistant',?,?)",
                    (owner, alias, f"Old late reply {i}", f.now),
                )
                self.assertEqual(focus.event_serial(db, owner, alias), 0)
            presence.alias(db, owner, "fresh", "untimed")
            self.assertIsNone(focus.event_serial(db, owner, "untimed"))
            with self.assertRaisesRegex(ValueError, "alias-conflict"):
                presence.alias(db, owner, "old", "fresh-reply-alias")
        f.now += 1
        send("next", "Another new thread question")
        self.assertEqual(
            contents("next", limit=3),
            ["New thread question", "New thread reply", "Another new thread question"],
        )
        self.assertEqual(contents("old"), ["Old thread question"])
        self.assertEqual(contents("delayed"), ["Delayed prior context"])
        self.assertEqual(contents("untimed"), ["No authenticated send time"])
        self.assertEqual(contents(), [])
        self.assertEqual(contents("fresh-reply-alias"), [])
        self.assertIn("Old thread question", contents(reasoning=False, limit=100))
        self.assertIn("Old late reply 29", contents(reasoning=False, limit=100))
        self.assertEqual(f.post([f.event("New thread question", "fresh", created=reset_time - 1)]), "200 OK")
        with store.read_db() as db:
            self.assertEqual(focus.event_serial(db, owner, "fresh"), 1)

    def studio(self, offline=False):
        f = studio_fixture.StudioConversationFocusTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        _, session = f.fixture(offline=offline)
        return f, session

    def test_normal_studio_model_recall_and_explicit_saved_memory(self):
        f, session = self.studio()
        earlier = f.turn(session, "Ordinary prior subject")
        f.store.remember(
            f.owner, "independent", "An explicit local fact", "owner-fixture", owner_explicit=True
        )
        pending, _ = f.preview(session)
        self.assertEqual(f.confirm(session, pending)["status"], "started")
        new = f.turn(session, "Ordinary new subject")
        ctx = f.f.model.contexts[-1]
        self.assertEqual([r["content"] for r in ctx["history"]], ["Ordinary new subject"])
        self.assertIn("An explicit local fact", [r["content"] for r in ctx["memories"]])
        later = f.turn(session, "Another ordinary new subject")
        ctx = f.f.model.contexts[-1]
        self.assertEqual(
            [r["content"] for r in ctx["history"]],
            ["Ordinary new subject", "A synthetic ordinary reply.", "Another ordinary new subject"],
        )
        with f.store.read_db() as db:
            self.assertFalse(focus.same_focus(db, f.owner, later, earlier))
            self.assertTrue(focus.same_focus(db, f.owner, later, new))
        self.assertIn("Ordinary prior subject", [r["content"] for r in f.store.history(f.owner)])

    def test_offline_same_session_boundary_and_scope(self):
        f, session = self.studio(offline=True)
        f.store.remember(
            f.owner, "independent", "An explicit offline fact", "owner-fixture", owner_explicit=True
        )
        earlier = f.turn(session, "Prior offline subject")
        pending, _ = f.preview(session)
        self.assertEqual(f.confirm(session, pending)["status"], "started")
        fresh = f.turn(session, "New offline subject")
        ctx = f.f.model.calls[-1]
        self.assertEqual([r["content"] for r in ctx["history"]], ["New offline subject"])
        self.assertIn("An explicit offline fact", [r["content"] for r in ctx["memories"]])
        f.turn(session, "More new offline context")
        ctx = f.f.model.calls[-1]
        self.assertEqual(
            [r["content"] for r in ctx["history"]],
            ["New offline subject", "A synthetic ordinary reply.", "More new offline context"],
        )
        # Old event cannot request prior recall, but retains exact own input.
        history, *_ = offline_owner._scoped_input(session, earlier)
        self.assertEqual([r["content"] for r in history], ["Prior offline subject"])
        with f.store.read_db() as db:
            self.assertEqual(focus.event_serial(db, f.owner, fresh), 1)
        self.assertIn("Prior offline subject", [r["content"] for r in f.store.history(f.owner)])

    def test_carrier_signed_note_precedes_focus_even_if_transcript_arrives_after(self):
        f = voice_fixture.VoiceServiceTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.authenticate()
        old = f.runtime.note_turn(voice_fixture.CALL, 1)
        f.now += 2
        boundary = f.now
        with f.store.db() as db:
            db.execute(
                "INSERT INTO normal_conversation_focus VALUES('owner',1,(SELECT epoch FROM accounts WHERE id='owner'),?)",
                (boundary,),
            )
        equal = f.runtime.note_turn(voice_fixture.CALL, 2)
        f.now += 2
        delayed_provider = f.runtime.note_turn(voice_fixture.CALL, 3, provider_time=boundary - 1)
        fresh = f.runtime.note_turn(voice_fixture.CALL, 4)
        for event, text in (
            (old, "Prior signed carrier question"),
            (equal, "Ambiguous equal carrier question"),
            (delayed_provider, "Old provider carrier question"),
            (fresh, "Fresh carrier question"),
        ):
            f.runtime.handle_turn(text, event, lambda: True)
        with f.store.read_db() as db:
            for event in (old, equal, delayed_provider):
                self.assertIsNone(focus.event_serial(db, "owner", event))
            self.assertEqual(focus.event_serial(db, "owner", fresh), 1)
        self.assertEqual([r["content"] for r in f.model.contexts[-1]["history"]], ["Fresh carrier question"])

    def test_voice_handoff_new_focus_never_reuses_older_origin_or_alias(self):
        f, session = self.studio()

        def queue(request):
            req = f"{request:024x}"
            text = "Text me instead"
            generation, event, token = session.begin(text, browser_request=req)
            self.assertEqual(
                f.store.queue_voice_handoff(f.owner, event, lambda: True, binding=None), "waiting"
            )
            frame = session.generate(text, generation, event, token)
            self.assertTrue(session.acknowledge_displayed(generation, req, len(frame["text"])))
            return event

        queue(1)
        queue(2)
        with f.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_handoff_reuses").fetchone()[0], 1)
            db.execute(
                "INSERT INTO normal_conversation_focus VALUES(?,1,(SELECT epoch FROM accounts WHERE id=?),?)",
                (f.owner, f.owner, f.f.now),
            )
        third = queue(3)
        fourth = queue(4)
        with f.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_handoff_reuses").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0], 2)
            rows = f.store._earlier_voice_handoff_events(db, f.owner, fourth)
            self.assertEqual([r[0] for r in rows], [third])
        with f.store.db() as db:
            # Synthetic inconsistent alias provenance: it must not let an
            # otherwise current source resurrect an old queued text.
            original = db.execute(
                "SELECT task_id FROM voice_handoff_reuses WHERE account_id=? AND event_id=?",
                (f.owner, fourth),
            ).fetchone()[0]
            db.execute(
                "UPDATE normal_conversation_focus_turns SET serial=0 WHERE account_id=? AND event_id=?",
                (f.owner, original),
            )
        queue(5)
        with f.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_handoff_reuses").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0], 3)


if __name__ == "__main__":
    unittest.main()
