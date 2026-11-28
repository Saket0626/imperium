"""Exact current complete reply-copy eligibility; metadata only, no clipboard IO."""

import json
import threading
import unittest

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.local_voice import BrowserVoiceLab, COPY_PROTOCOL
from test_pilot_voice_repeat import QUESTION, TEXT, snapshot
import test_pilot_local_voice as local_fixture
import test_pilot_offline_owner as offline_fixture
import test_pilot_local_review as review_fixture


REQUEST = "1" * 24


class VoiceCopyTests(unittest.TestCase):
    def setUp(self):
        self.fixture = local_fixture.LocalVoiceTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.session, self.store = self.fixture.session, self.fixture.store
        self.fixture.model.plan = {"reply": TEXT, "action": None}

    def turn(self, text=QUESTION):
        reply = self.session.generate(text, *self.session.begin(text))
        self.session.request_id = REQUEST
        return reply

    def copy_scope(self, reply, request=REQUEST):
        return self.session.copy_source_scope(reply["generation"], request)

    def test_exact_display_and_full_played_only(self):
        reply = self.turn()
        self.assertIsNone(self.copy_scope(reply))
        self.assertFalse(self.session.acknowledge_displayed(reply["generation"], REQUEST, len(TEXT) - 1))
        self.assertIsNone(self.copy_scope(reply))
        self.assertTrue(self.session.acknowledge_displayed(reply["generation"], REQUEST, len(TEXT)))
        prior = snapshot(self.store)
        self.assertEqual(self.copy_scope(reply), 0)
        self.assertIsNone(self.copy_scope(reply, "2" * 24))
        self.assertEqual(snapshot(self.store), prior)
        reply = self.turn()
        self.assertTrue(self.session.acknowledge(reply["generation"], 5))
        self.assertIsNone(self.copy_scope(reply))
        self.assertTrue(self.session.acknowledge(reply["generation"], len(TEXT), complete=True))
        self.assertEqual(self.copy_scope(reply), 0)
        self.session.interrupt()
        self.assertIsNone(self.copy_scope(reply))

    def test_ordinary_composition_and_stale_scope_newer_turn_revocation(self):
        self.fixture.model.plan = {"reply": "Hello Sam, I hope your day goes smoothly.\n— Me", "action": None}
        reply = self.turn("Compose a friendly note to Sam wishing him a smooth day.")
        self.assertTrue(self.session.acknowledge_displayed(reply["generation"], REQUEST, len(reply["text"])))
        self.assertEqual(self.copy_scope(reply), 0)
        self.assertEqual(self.store.receive("owner", "another-channel", "One newer input"), "accepted")
        self.assertIsNone(self.copy_scope(reply))
        self.fixture.model.plan = {"reply": TEXT, "action": None}
        reply = self.turn()
        self.session.acknowledge_displayed(reply["generation"], REQUEST, len(TEXT))
        self.assertEqual(self.copy_scope(reply), 0)
        self.store.receive("owner", "private-switch", "Company on habitat")
        self.assertIsNone(self.copy_scope(reply))
        self.store.receive("owner", "normal-switch", "Company off")
        self.assertIsNone(self.copy_scope(reply))
        reply = self.turn()
        self.session.acknowledge_displayed(reply["generation"], REQUEST, len(TEXT))
        self.assertIsNotNone(self.copy_scope(reply))
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        self.assertIsNone(self.copy_scope(reply))

    def test_no_work_attachment_repeat_controls_private_or_erased_source(self):
        attached = self.turn()
        self.session.disqualify_repeat(attached["generation"])
        self.session.acknowledge_displayed(attached["generation"], REQUEST, len(TEXT))
        self.assertIsNone(self.copy_scope(attached))
        reply = self.turn("Talk slower")
        self.session.acknowledge_displayed(reply["generation"], REQUEST, len(reply["text"]))
        self.assertIsNone(self.copy_scope(reply))
        reply = self.turn()
        self.session.acknowledge_displayed(reply["generation"], REQUEST, len(TEXT))
        replay = self.session.repeat("2" * 24, expected_context=0, received_at=self.store.clock())
        self.session.acknowledge_displayed(replay["generation"], "2" * 24, len(TEXT))
        self.assertIsNone(self.copy_scope(replay, "2" * 24))
        reply = self.turn()
        self.session.acknowledge_displayed(reply["generation"], REQUEST, len(TEXT))
        with self.store.db() as db:
            db.execute("DELETE FROM messages WHERE event_id=? AND role='assistant'", (self.session.event_id,))
        self.assertIsNone(self.copy_scope(reply))

    def test_exact_action_review_does_not_become_copy_source(self):
        fixture = review_fixture.LocalReviewTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        action = fixture.propose()
        session = fixture.session
        session.request_id = REQUEST
        self.assertTrue(session.acknowledge(session.generation, len(session.reply), complete=True))
        self.assertIsNone(session.copy_source_scope(session.generation, REQUEST))
        self.assertEqual(fixture.store.task(action)["state"], "proposed")
        self.assertEqual(fixture.http.calls, [])

    def test_explicit_offline_owner_supported_not_company(self):
        fixture = offline_fixture.OfflineOwnerTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.build_offline()
        fixture.model.plan = {"reply": TEXT, "action": None}
        session = fixture.session
        original = fixture.turn(QUESTION)
        session.request_id = REQUEST
        self.assertEqual(session.copy_source_scope(original["generation"], REQUEST), 0)
        fixture.turn("Company on habitat")
        private = fixture.turn("Let's have a private conversation.")
        session.request_id = REQUEST
        self.assertIsNone(session.copy_source_scope(private["generation"], REQUEST))

    def test_actual_negotiated_wire_copy_prepare_is_metadata_only(self):
        self.session.close()
        lab = BrowserVoiceLab(self.fixture.pilot, "owner", port=0, lifetime=90)
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                    def send(**value):
                        wire.send(json.dumps(value))

                    def receive(kind):
                        for _ in range(12):
                            value = json.loads(wire.recv(timeout=3))
                            if value["type"] == kind:
                                return value
                        self.fail(f"missing {kind}")

                    send(token=lab.token, studio_protocol="vance-studio-v1", copy_protocol=COPY_PROTOCOL)
                    self.assertEqual(receive("ready")["copy_protocol"], COPY_PROTOCOL)
                    send(type="text", text=QUESTION, request=REQUEST)
                    first = receive("turn")
                    self.assertEqual(receive("reply")["text"], TEXT)
                    generation = first["generation"]
                    fields = dict(generation=generation, request=REQUEST, scope=0, nonce="a" * 24)
                    send(type="reply-copy-prepare", **fields)
                    self.assertEqual(
                        receive("reply-copy-ready"),
                        {"type": "reply-copy-ready", **fields, "available": False},
                    )
                    send(type="reply-presentation", generation=generation, request=REQUEST, mode="text")
                    send(type="reply-displayed", generation=generation, request=REQUEST, characters=len(TEXT))
                    self.assertEqual(
                        receive("reply-copy-available"),
                        {
                            "type": "reply-copy-available",
                            "generation": generation,
                            "request": REQUEST,
                            "scope": 0,
                        },
                    )
                    prior = snapshot(self.store)
                    send(type="reply-copy-prepare", **fields)
                    self.assertEqual(
                        receive("reply-copy-ready"), {"type": "reply-copy-ready", **fields, "available": True}
                    )
                    self.assertEqual(snapshot(self.store), prior)
                    self.assertEqual(len(self.fixture.model.contexts), 1)
                    self.store.receive("owner", "new-other-channel", "Another input")
                    send(type="reply-copy-prepare", **fields)
                    self.assertFalse(receive("reply-copy-ready")["available"])
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))
