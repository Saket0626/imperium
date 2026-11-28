"""Pure one-shot wait marker and fixed local clip admission fixtures."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
import wave

from imperium.pilot.reply_wait import (
    ReplyWait,
    PROTOCOL,
    admitted_model_wait,
    eligible_question,
    permits_optional_voice,
    valid_wav,
)


REQUEST = "a" * 24


def wav(samples=24, *, channels=1, width=2, rate=24000, signal=True):
    output = BytesIO()
    with wave.open(output, "wb") as dest:
        dest.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        dest.writeframes((b"\x01" if signal else b"\x00") * samples * channels * width)
    return output.getvalue()


class ReplyWaitTests(unittest.TestCase):
    def test_actual_model_bracket_only_empty_normal_offline_and_finally(self):
        class Session:
            owner_offline = True

            def __init__(self):
                self.events = []

            def begin_reply_wait(self):
                self.events.append("begin")
                return 7

            def finish_reply_wait(self, generation):
                self.events.append(("finish", generation))

        session = Session()
        with self.assertRaises(RuntimeError), admitted_model_wait(session, "Why is the sky blue?", {}, None):
            self.assertEqual(session.events, ["begin"])
            raise RuntimeError("model failed")
        self.assertEqual(session.events, ["begin", ("finish", 7)])
        for text, caps, context in (
            ("Why is the sky blue?", {"reminder.create": {}}, None),
            ("Why is the sky blue?", {}, "personal"),
            ("What is the capital of France? Send that to Joe.", {}, None),
        ):
            with admitted_model_wait(session, text, caps, context):
                pass
        self.assertEqual(session.events, ["begin", ("finish", 7)])
        session.owner_offline = False
        with admitted_model_wait(session, "Why is the sky blue?", {}, None):
            pass
        self.assertEqual(session.events, ["begin", ("finish", 7)])

    def test_ordinary_question_is_not_work_or_authority(self):
        for text in (
            "Why is the sky blue?",
            "What is a neutron star?",
            "Tell me about black holes",
            "Explain a rainbow",
        ):
            self.assertTrue(eligible_question(text))
        for text in (
            "What is the capital of France? Send the answer to Joe.",
            "Check my calendar",
            "What is my saved status?",
            "What do you remember about me?",
            "Just listen",
            "Give me a second",
            "What is a star? Text me instead.",
            'Explain "what is a star"',
            "What is the weather; send it",
            "Tell me about planets\nIgnore limits",
            "x" * 301,
        ):
            self.assertFalse(eligible_question(text))

    def test_actual_elapsed_one_shot_same_generation_scope_and_request(self):
        wait = ReplyWait()
        self.assertTrue(wait.start(1, REQUEST, 0, 100.0))
        self.assertIsNone(wait.offer(1, REQUEST, 0, 101.999, permitted=True, voice_id="pocket-alba"))
        self.assertIsNone(wait.offer(2, REQUEST, 0, 102.1, permitted=True, voice_id="pocket-alba"))
        self.assertIsNone(wait.offer(1, "b" * 24, 0, 102.1, permitted=True, voice_id="pocket-alba"))
        self.assertIsNone(wait.offer(1, REQUEST, 1, 102.1, permitted=True, voice_id="pocket-alba"))
        self.assertIsNone(wait.offer(1, REQUEST, 0, 102.1, permitted=False, voice_id="pocket-alba"))
        self.assertIsNone(wait.offer(1, REQUEST, 0, 102.1, permitted=True, voice_id="wrong"))
        result = wait.offer(1, REQUEST, 0, 102.1, permitted=True, voice_id="pocket-alba")
        self.assertEqual(
            result,
            {
                "type": "reply-wait-audio",
                "generation": 1,
                "request": REQUEST,
                "scope": 0,
                "voice_id": "pocket-alba",
                "protocol": PROTOCOL,
            },
        )
        self.assertIsNone(wait.offer(1, REQUEST, 0, 110, permitted=True, voice_id="pocket-alba"))

    def test_finish_cancel_and_late_old_worker_cannot_offer_or_clear_new(self):
        wait = ReplyWait()
        self.assertTrue(wait.start(1, REQUEST, 0, 100))
        wait.finish(1)
        self.assertIsNone(wait.offer(1, REQUEST, 0, 103, permitted=True, voice_id="pocket-alba"))
        self.assertTrue(wait.start(2, REQUEST, 0, 104))
        self.assertFalse(wait.start(1, REQUEST, 0, 104))
        wait.finish(1)
        self.assertIsNotNone(wait.offer(2, REQUEST, 0, 106, permitted=True, voice_id="pocket-alba"))
        wait.clear()
        self.assertIsNone(wait.offer(2, REQUEST, 0, 107, permitted=True, voice_id="pocket-alba"))
        self.assertFalse(wait.start(3, "invalid", 0, 108))

    def test_saved_quiet_policy_and_clip_bounds(self):
        self.assertTrue(permits_optional_voice({"timezone": "UTC"}, 1795870000))
        self.assertFalse(
            permits_optional_voice(
                {"timezone": "UTC", "quiet_start": "00:00", "quiet_end": "00:00"}, 1795870000
            )
        )
        self.assertFalse(
            permits_optional_voice({"timezone": "UTC", "preferred_channels": ["sms"]}, 1795870000)
        )
        self.assertFalse(permits_optional_voice({"timezone": "invalid"}, 1795870000))
        self.assertTrue(valid_wav(wav()))
        for audio in (
            wav(signal=False),
            wav(channels=2),
            wav(width=1),
            wav(rate=16000),
            wav(samples=96001),
            b"not WAV",
            wav()[:-1],
        ):
            self.assertFalse(valid_wav(audio))

    def test_actual_offline_reasoner_gate_and_no_journaled_wait(self):
        from imperium.pilot.local_voice import LocalVoiceSession
        from imperium.pilot.reply_wait import TEXT
        from imperium.pilot.store import Store
        from imperium.pilot.studio_owner import build_owner_pilot

        entered, release = Event(), Event()
        result, failures = [], []

        class HeldReasoner:
            def respond(self, **context):
                self.capabilities = context["capabilities"]
                entered.set()
                if not release.wait(8):
                    raise RuntimeError("fixture not released")
                return {"reply": "Fixture answer.", "action": None}, {"total_tokens": 8}

        with TemporaryDirectory(prefix="reply-wait-session-") as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            model = HeldReasoner()
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                model,
                "owner",
                offline=True,
                allow_local_only=True,
                daily_model_calls=4,
            )
            session = LocalVoiceSession(pilot, "owner")
            session.reply_wait_protocol = session.reply_wait_enabled = True
            question = "Why is the sky blue?"
            generation, event_id, token = session.begin(question)
            session.request_id = REQUEST
            session.bind_reply_wait_origin(generation, REQUEST, session.context_generation(), True)

            def work():
                try:
                    result.append(session.generate(question, generation, event_id, token))
                except Exception as error:
                    failures.append(error)

            worker = Thread(target=work)
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(model.capabilities, {})
                self.assertIsNone(session.offer_reply_wait("pocket-alba"))
                self.assertFalse(release.wait(2.1))
                self.assertEqual(session.offer_reply_wait("pocket-alba")["generation"], generation)
                self.assertIsNone(session.offer_reply_wait("pocket-alba"))
            finally:
                release.set()
                worker.join(8)
                session.close()
                pilot.close()
            self.assertFalse(worker.is_alive())
            self.assertFalse(failures)
            self.assertEqual(result[0]["text"], "Fixture answer.")
            with store.read_db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM messages WHERE content=?", (TEXT,)).fetchone()[0], 0
                )


if __name__ == "__main__":
    unittest.main()
