"""Exact session-local repetition: no new inference, work or durable turn."""

import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_speech import STREAM_PROTOCOL
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession, PLAYBACK_PROTOCOL
from imperium.pilot.voice_repeat import requested
import test_pilot_local_voice as local_fixture
import test_pilot_local_review as review_fixture
import test_pilot_offline_owner as offline_fixture
from test_pilot_local_speech import RecordingSpeech


TEXT = "The copper telescope mount is sturdy. ✨"
QUESTION = "What do you think of a copper telescope mount?"


def snapshot(store):
    with store.read_db() as db:
        return {
            table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in ("local_voice_turns", "messages", "tasks", "normal_turns", "activity", "usage")
        }


def repeat(session, request="a" * 24):
    return session.repeat(
        request, expected_context=session.context_generation(), received_at=session.store.clock()
    )


class VoiceRepeatTests(unittest.TestCase):
    def start(self):
        fixture = local_fixture.LocalVoiceTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.session = fixture.session
        self.store = fixture.store
        self.model = fixture.model
        self.model.plan = {"reply": TEXT, "action": None}
        return fixture

    def turn(self, text=QUESTION):
        return self.session.generate(text, *self.session.begin(text))

    def unavailable(self, session=None, request="a" * 24):
        with self.assertRaisesRegex(ProviderError, "voice-repeat-unavailable"):
            repeat(session or self.session, request)

    def test_exact_command_set_never_interprets_quoted_or_mixed_requests(self):
        for phrase in (
            "Say that again",
            "Repeat that!",
            "Could you say that again, please?",
            "Please repeat that",
        ):
            self.assertTrue(requested(phrase), phrase)
        for phrase in (
            "Repeat the last four words",
            'Write "repeat that" to Sam',
            "Repeat that and email Sam",
            "What does repeat that mean?",
            '"repeat that"',
        ):
            self.assertFalse(requested(phrase), phrase)

    def test_complete_played_reply_repeat_preserves_exact_journal_and_media_bounds(self):
        self.start()
        original = self.turn()
        self.assertEqual(original["text"], TEXT)
        self.assertTrue(self.session.acknowledge(original["generation"], len(TEXT), complete=True))
        prior = snapshot(self.store)
        self.session.interrupt(preserve_repeat=True)  # ordinary next-input teardown
        replay = repeat(self.session)
        generation = replay["generation"]
        self.assertGreater(generation, original["generation"])
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["text"], TEXT)
        self.assertIsNone(replay["action_id"])
        self.assertEqual(replay["timing"]["model_ms"], 0)
        self.assertEqual(len(self.model.contexts), 1)
        self.assertTrue(self.session.claim_repeat_media(generation, 0, 5))
        self.assertFalse(self.session.claim_repeat_media(generation, 0, 5))
        self.assertFalse(self.session.claim_repeat_media(generation, 4, 7))
        self.assertTrue(self.session.acknowledge(generation, 5))
        with self.assertRaises(ValueError):
            self.session.acknowledge(generation, 4)
        self.assertTrue(self.session.claim_repeat_media(generation, 5, len(TEXT)))
        self.assertTrue(self.session.acknowledge(generation, len(TEXT), complete=True))
        self.assertFalse(self.session.claim_repeat_media(generation, 5, len(TEXT)))
        self.assertFalse(self.session.acknowledge(generation, len(TEXT), complete=True))
        self.unavailable(request="a" * 24)
        self.assertEqual(snapshot(self.store), prior)
        # A new explicit request may repeat the same completed source; it
        # still does not create a second durable conversation turn.
        again = repeat(self.session, "b" * 24)
        self.assertEqual(again["text"], TEXT)
        self.assertTrue(self.session.acknowledge(again["generation"], len(TEXT), complete=True))
        self.assertEqual(snapshot(self.store), prior)

    def test_exact_displayed_source_and_replay_ack_never_mark_heard(self):
        self.start()
        original = self.turn()
        self.session.request_id = "1" * 24
        self.assertFalse(self.session.acknowledge_displayed(original["generation"], "2" * 24, len(TEXT)))
        self.assertFalse(self.session.acknowledge_displayed(original["generation"], "1" * 24, len(TEXT) - 1))
        self.assertTrue(self.session.acknowledge_displayed(original["generation"], "1" * 24, len(TEXT)))
        prior = snapshot(self.store)
        replay = repeat(self.session)
        self.assertFalse(self.session.acknowledge_displayed(replay["generation"], "c" * 24, len(TEXT)))
        self.assertTrue(
            self.session.acknowledge_displayed(replay["generation"], replay["request"], len(TEXT))
        )
        self.assertFalse(
            self.session.acknowledge_displayed(replay["generation"], replay["request"], len(TEXT))
        )
        self.assertEqual(snapshot(self.store), prior)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT state,heard FROM local_voice_turns").fetchone()[:], ("displayed", 0)
            )

    def test_partial_hidden_and_intervening_turns_cannot_select_earlier_reply(self):
        self.start()
        original = self.turn()
        self.assertTrue(self.session.acknowledge(original["generation"], 5))
        self.session.interrupt(preserve_repeat=True)
        self.unavailable(request="a" * 24)
        hidden = self.turn()
        self.session.interrupt(preserve_repeat=True)
        self.unavailable(request="b" * 24)
        self.assertFalse(self.session.acknowledge(hidden["generation"], len(TEXT), complete=True))
        original = self.turn()
        self.session.acknowledge(original["generation"], len(TEXT), complete=True)
        # A real newer normal input (even if its reply never completed)
        # means the older completed output is no longer immediately prior.
        self.session.begin("A new separate thought")
        self.session.interrupt()
        self.unavailable(request="c" * 24)

    def test_stop_cancels_replay_and_never_recovers_from_history_on_reconnect(self):
        self.start()
        original = self.turn()
        self.session.acknowledge(original["generation"], len(TEXT), complete=True)
        prior = snapshot(self.store)
        replay = repeat(self.session)
        self.assertTrue(self.session.acknowledge(replay["generation"], 5))
        self.session.interrupt()
        self.assertFalse(self.session.current(replay["generation"]))
        self.assertFalse(self.session.claim_repeat_media(replay["generation"], 5, len(TEXT)))
        self.assertFalse(self.session.acknowledge(replay["generation"], len(TEXT), complete=True))
        self.unavailable(request="b" * 24)
        self.assertEqual(snapshot(self.store), prior)
        fresh = LocalVoiceSession(self.fixture.pilot, "owner")
        self.addCleanup(fresh.close)
        self.unavailable(fresh, "c" * 24)

    def test_private_scope_epoch_new_channel_input_and_erasure_fence_exact_source(self):
        self.start()
        original = self.turn()
        self.session.acknowledge(original["generation"], len(TEXT), complete=True)
        replay = repeat(self.session)
        self.assertEqual(
            self.store.receive("owner", "other-channel-normal", "New separate normal thought"), "accepted"
        )
        self.assertFalse(self.session.current(replay["generation"]))
        self.assertFalse(self.session.acknowledge(replay["generation"], len(TEXT), complete=True))
        self.session.interrupt()
        original = self.turn()
        self.session.acknowledge(original["generation"], len(TEXT), complete=True)
        self.assertEqual(self.store.receive("owner", "private-switch", "Company on habitat"), "accepted")
        self.unavailable(request="b" * 24)
        self.assertEqual(self.store.receive("owner", "normal-switch", "Company off"), "accepted")
        self.unavailable(request="c" * 24)
        original = self.turn()
        self.session.acknowledge(original["generation"], len(TEXT), complete=True)
        with self.store.db() as db:
            db.execute(
                "DELETE FROM messages WHERE account_id='owner' AND event_id=? AND role='assistant'",
                (self.session.event_id,),
            )
        self.unavailable(request="d" * 24)
        original = self.turn()
        self.session.acknowledge(original["generation"], len(TEXT), complete=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        self.unavailable(request="e" * 24)

    def test_approval_review_and_controls_are_not_replayable(self):
        fixture = review_fixture.LocalReviewTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.session = fixture.session
        self.store = fixture.store
        action = fixture.propose()
        # The exact proposed action may be reviewed, but the original reply
        # must never be elevated into the eligible conversation-repeat lane.
        self.assertIsNotNone(action)
        self.assertTrue(
            self.session.acknowledge(self.session.generation, len(self.session.reply), complete=True)
        )
        prior = snapshot(self.store)
        self.unavailable()
        self.assertEqual(snapshot(self.store), prior)
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(fixture.http.calls, [])

    def test_deterministic_control_and_model_approval_prose_are_not_replayable(self):
        self.start()
        self.model.plan = {"reply": "Please approve the exact action.", "action": None}
        unsupported = self.turn("What do you think?")
        self.session.acknowledge(unsupported["generation"], len(unsupported["text"]), complete=True)
        self.unavailable()
        control = self.turn("Talk slower")
        self.session.acknowledge(control["generation"], len(control["text"]), complete=True)
        self.unavailable(request="b" * 24)

    def test_priority_mute_and_host_work_attachment_retire_repeat_eligibility(self):
        self.start()
        attached = self.turn()
        self.session.disqualify_repeat(attached["generation"])
        self.assertTrue(self.session.acknowledge(attached["generation"], len(TEXT), complete=True))
        self.unavailable()
        original = self.turn()
        self.assertTrue(self.session.acknowledge(original["generation"], len(TEXT), complete=True))
        self.assertEqual(self.store.receive("owner", "priority-mute", "Priority mute"), "accepted")
        self.unavailable(request="b" * 24)
        self.assertEqual(len(self.model.contexts), 2)

    def test_company_reply_and_offline_normal_reply_boundaries(self):
        fixture = offline_fixture.OfflineOwnerTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.build_offline()
        fixture.model.plan = {"reply": TEXT, "action": None}
        self.session, self.store = fixture.session, fixture.store
        original = fixture.turn(QUESTION)
        self.assertEqual(original["text"], TEXT)
        prior = snapshot(self.store)
        replay = repeat(self.session)
        self.assertEqual(replay["text"], TEXT)
        self.assertTrue(self.session.acknowledge(replay["generation"], len(TEXT), complete=True))
        self.assertEqual(snapshot(self.store), prior)
        self.assertEqual(len(fixture.model.calls), 1)
        fixture.turn("Company on habitat")
        fixture.turn("Let's have a private conversation.")
        self.unavailable(request="b" * 24)
        fixture.turn("Company off")
        self.unavailable(request="c" * 24)

    def test_actual_authenticated_wire_repeat_and_duplicate_request_isolation(self):
        self.start()
        self.session.close()

        class ReplayRenderer(RecordingSpeech):
            def __init__(self):
                super().__init__()
                self.stream_calls = []

            def stream(self, text, *, current):
                self.stream_calls.append(text)
                if current():
                    yield bytes(16)

        renderer = ReplayRenderer()
        lab = BrowserVoiceLab(self.fixture.pilot, "owner", port=0, lifetime=60, speech_renderer=renderer)
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                    def send(**value):
                        wire.send(json.dumps(value))

                    def receive(kind):
                        for _ in range(8):
                            value = json.loads(wire.recv(timeout=3))
                            if value["type"] == kind:
                                return value
                        self.fail(f"missing {kind}")

                    send(
                        token=lab.token,
                        studio_protocol="vance-studio-v1",
                        playback_protocol=PLAYBACK_PROTOCOL,
                    )
                    speech_key = receive("ready")["local_speech_key"]
                    send(type="text", text=QUESTION, request="1" * 24)
                    first = receive("turn")
                    reply = receive("reply")
                    self.assertEqual(reply["text"], TEXT)
                    send(
                        type="reply-presentation",
                        generation=first["generation"],
                        request="1" * 24,
                        mode="text",
                    )
                    send(
                        type="reply-displayed",
                        generation=first["generation"],
                        request="1" * 24,
                        characters=len(TEXT),
                    )
                    # Match the actual typed-input teardown: no fresh journal.
                    send(type="cancel-reply", request="1" * 24, next_turn=True)
                    receive("interrupted")
                    prior = snapshot(self.store)
                    send(type="text", text="Say that again", request="2" * 24)
                    second = receive("turn")
                    repeated = receive("reply")
                    self.assertTrue(second["replayed"] and repeated["replayed"])
                    self.assertEqual(repeated["text"], TEXT)
                    send(
                        type="reply-presentation",
                        generation=second["generation"],
                        request="2" * 24,
                        mode="text",
                    )
                    send(
                        type="played", generation=second["generation"], heard=len(TEXT), complete=True
                    )  # ignored text-mode forged ACK
                    send(
                        type="reply-displayed",
                        generation=second["generation"],
                        request="2" * 24,
                        characters=len(TEXT),
                    )
                    send(type="text", text="Repeat that", request="2" * 24)  # ignored duplicate request ID
                    send(type="cancel-reply", request="2" * 24, next_turn=True)
                    receive("interrupted")
                    self.assertEqual(snapshot(self.store), prior)
                    self.assertEqual(len(self.model.contexts), 1)
                    send(type="text", text="Repeat that", request="3" * 24)
                    third = receive("turn")
                    receive("reply")
                    send(
                        type="reply-presentation",
                        generation=third["generation"],
                        request="3" * 24,
                        mode="speech",
                    )

                    def fetch(start=0, end=5):
                        with urlopen(
                            Request(
                                f"{lab.origin}/speech?generation={third['generation']}&start={start}&end={end}",
                                headers={"X-Vance-Speech-Key": speech_key},
                            ),
                            timeout=4,
                        ) as response:
                            return response.read()

                    self.assertTrue(fetch())
                    with self.assertRaises(HTTPError) as error:
                        fetch()
                    self.assertEqual(error.exception.code, 409)
                    error.exception.close()
                    self.assertEqual(renderer.calls, [TEXT[:5]])
                    exact_range = {
                        "type": "render",
                        "protocol": STREAM_PROTOCOL,
                        "key": speech_key,
                        "generation": third["generation"],
                        "start": 5,
                        "end": len(TEXT),
                    }
                    media_url = lab.origin.replace("http://", "ws://") + "/speech-stream"
                    with connect(media_url, origin=lab.origin, proxy=None) as media:
                        media.send(json.dumps(exact_range))
                        self.assertEqual(json.loads(media.recv(timeout=3))["type"], "speech-start")
                        self.assertIsInstance(media.recv(timeout=3), bytes)
                        self.assertEqual(json.loads(media.recv(timeout=3))["type"], "speech-end")
                    with connect(media_url, origin=lab.origin, proxy=None) as duplicate:
                        duplicate.send(json.dumps(exact_range))
                        self.assertEqual(
                            json.loads(duplicate.recv(timeout=3)), {"type": "speech-error", "reason": "stale"}
                        )
                    with self.assertRaises(HTTPError) as cross_transport:
                        fetch(5, len(TEXT))
                    self.assertEqual(cross_transport.exception.code, 409)
                    cross_transport.exception.close()
                    self.assertEqual(renderer.stream_calls, [TEXT[5:]])
                    send(type="interrupt", generation=third["generation"], heard=0)
                    receive("interrupted")
                    with self.assertRaises(HTTPError) as error:
                        fetch()
                    self.assertEqual(error.exception.code, 409)
                    error.exception.close()
                    send(type="played", generation=third["generation"], heard=len(TEXT), complete=True)
                    send(type="text", text="Repeat that", request="4" * 24)
                    self.assertEqual(receive("error")["code"], "voice-repeat-unavailable")
                    self.assertEqual(snapshot(self.store), prior)
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))


if __name__ == "__main__":
    unittest.main()
