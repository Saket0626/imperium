"""Local voice behavior and real loopback transports; no provider effects."""

from contextlib import contextmanager, nullcontext
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import PLAYBACK_PROTOCOL, BrowserVoiceLab, LocalVoiceSession, _WorkProgress
from imperium.pilot.profiles import preview_profile, render_event
from imperium.pilot.reasoning import Cancellation, ChatReasoner
from imperium.pilot.service import Application
from imperium.pilot.store import STYLE_PREVIEW_REFERENCE, Store, encode, utc
from imperium.pilot.voice_capture import packet


class Model:
    def __init__(self):
        self.contexts = []
        self.plan = {"reply": "Hello Zoë 🚀. This tail was never played.", "action": None}

    def respond(self, **context):
        self.contexts.append(context)
        return self.plan, {"total_tokens": 12}


class LocalVoiceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1794844800.0
        self.store = Store(Path(temp.name) / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.model = Model()
        self.pilot = Pilot(
            self.store,
            reasoner=self.model,
            sms_adapter=None,
            daily_model_calls=20,
            capabilities={
                "calendar.create": {
                    "parameters": {"properties": {"summary": {"type": "string"}}, "required": ["summary"]}
                }
            },
        )
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)

    def test_idle_company_status_reads_proof_and_link_without_turns_or_requests(self):
        from imperium.pilot.model_readiness import TTL, guard
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        state = Path(self.store.path).parent / "separate-model-state"
        proof = state / "runtime" / "model-ready.json"
        proof.parent.mkdir(parents=True)
        key, instance = "local-fixture-key", "a" * 32
        with patch.dict("os.environ", {"VANCE_MANAGED_MODEL_INSTANCE": instance}):
            ready = guard({"state_directory": state}, key)
        reasoner = ChatReasoner("http://127.0.0.1:1/v1/chat/completions", "fixture", readiness=ready)
        self.addCleanup(reasoner.close)
        self.pilot.reasoner = reasoner
        self.assertEqual(self.store.receive("owner", "open-company", "Company on habitat"), "accepted")
        self.assertEqual(self.store.receive("owner", "link-down", "Company offline"), "accepted")

        def publish(age=0, key_value=key, instance_value=instance):
            now = time.time() - age
            next_proof = proof.with_suffix(".next")
            next_proof.write_text(
                json.dumps(
                    {
                        "instance": instance_value,
                        "key_digest": hashlib.sha256(key_value.encode()).hexdigest(),
                        "ready": True,
                        "generation": 1,
                        "updated_at": now,
                        "expires_at": now + TTL,
                    }
                ),
                encoding="utf-8",
            )
            next_proof.replace(proof)

        lab = BrowserVoiceLab(self.pilot, "owner", port=0, lifetime=30)
        with (
            patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as requests,
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:
                    ws.send(
                        json.dumps({"token": lab.token, "company_status_protocol": "vance-company-status-v1"})
                    )

                    def recv():
                        return json.loads(ws.recv(timeout=4))

                    def expect(link, conversation, scope):
                        self.assertEqual(
                            recv(),
                            {
                                "type": "company-availability",
                                "link": link,
                                "conversation": conversation,
                                "scope": scope,
                            },
                        )

                    initial = recv()
                    scope = initial["company"]["scope"]
                    self.assertEqual(
                        initial["company_availability"],
                        {"scope": scope, "link": "offline", "conversation": "unavailable"},
                    )
                    publish()
                    expect("offline", "ready", scope)
                    publish(age=TTL + 2)
                    expect("offline", "unavailable", scope)
                    publish(key_value="wrong-run-key", instance_value="b" * 32)
                    with self.assertRaises(TimeoutError):
                        ws.recv(timeout=1.25)
                    self.assertEqual(self.store.receive("owner", "link-up", "Company online"), "accepted")
                    publish()
                    expect("online", "ready", scope + 1)
                    self.assertEqual(self.store.receive("owner", "analog-off", "Company off"), "accepted")
                    expect(None, None, scope + 2)
                self.assertTrue(lab.idle.wait(3))
                requests.assert_not_called()
                with self.store.db() as db:
                    self.assertEqual(
                        db.execute("SELECT COUNT(*) FROM tasks WHERE kind!='conversation'").fetchone()[0], 0
                    )
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)
            finally:
                server.shutdown()
                thread.join(3)

    def turn(self, text="What do you think?"):
        generation, event_id, token = self.session.begin(text)
        return self.session.generate(text, generation, event_id, token)

    def configured_review_fixture(self):
        # These review/progress fixtures represent a configured connector,
        # but never execute it. Keep genuinely disconnected fixtures separate.
        def never_dispatch(_account):
            raise AssertionError("review presentation must not open a connector")

        self.pilot.connector = never_dispatch

    def test_local_preview_direct_unavailable_request_and_ordinary_dialogue(self):
        answer = self.turn("What is the title of the last email in my inbox?")
        self.assertIn("inbox", answer["text"])
        self.assertEqual(answer["timing"]["planning_path"], "local-capability-unavailable")
        self.assertFalse(self.model.contexts)
        self.assertTrue(self.session.acknowledge(answer["generation"], len(answer["text"]), complete=True))
        self.model.plan = {"reply": "Draft: Hi Sam, I'd love to catch up next week.", "action": None}
        draft = self.turn("Draft an email to Sam about catching up next week")
        self.assertEqual(draft["text"], self.model.plan["reply"])
        self.assertEqual(len(self.model.contexts), 1)

    def test_latest_briefing_binds_and_withdraws_voice_playback_on_preference_change(self):
        self.store.set_preferences("owner", {"briefing_categories": ["completed"]})
        briefing_id = self.store.enqueue("owner", "briefing", {}, "fixture-voice-briefing")
        self.assertTrue(self.pilot.run_once())
        self.model.plan = {"reply": "", "action": {"name": "briefing.latest", "arguments": {}}}
        spoken = "Can you read me the morning report?"
        generation, event_id, token = self.session.begin(spoken)
        pending = self.session.generate(spoken, generation, event_id, token, defer_status_playback=True)
        self.assertEqual(pending["type"], "playback-pending")
        playback = self.session.prepare_playback(generation, None, monitor_browser=True)
        self.assertEqual(playback["timing"]["work_status"]["task_id"], briefing_id)
        self.assertIn("Completed work", playback["text"])
        self.assertIsNone(playback["action_id"])
        self.store.set_preferences("owner", {"briefing_categories": ["meetings"]})
        withdrawn = self.session.withdraw_changed_browser_status()
        self.assertEqual((withdrawn["type"], withdrawn["generation"]), ("status-withdrawn", generation))
        self.assertEqual(len(self.model.contexts), 1)
        self.assertFalse(
            any("Completed work" in row["content"] for row in self.store.history("owner", for_reasoning=True))
        )

    def test_spoken_calendar_read_refreshes_busy_period_at_browser_playback(self):
        self.store.set_preferences("owner", {"communication": {"channel_profiles": {"voice": "robotic"}}})
        args = {"time_min": "2026-11-17T14:00:00Z", "time_max": "2026-11-17T18:00:00Z"}
        target = self.store.enqueue(
            "owner", "action", {"name": "calendar.availability", "arguments": args}, "fixture-availability"
        )
        receipt = {
            "provider": "google",
            "operation": "calendar.availability",
            "external_id": None,
            "verified": True,
            "retrieved_at": utc(self.now),
            "data": {
                **args,
                "provider_window": dict(args),
                "calendars": {"primary": {"busy": []}},
                "coverage": "selected-calendars-only",
            },
        }
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(receipt), target))
        text = "STATUS " + target
        generation, event_id, token = self.session.begin(text)
        pending = self.session.generate(text, generation, event_id, token, defer_status_playback=True)
        self.assertEqual(pending["type"], "playback-pending")
        receipt["data"]["calendars"]["primary"]["busy"].extend(
            {"start": f"2026-11-17T{hour}:00:00Z", "end": f"2026-11-17T{hour}:30:00Z"}
            for hour in (15, 16, 17)
        )
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(receipt), target))
        self.store.set_preferences(
            "owner", {"communication": {"voice": {"speed": 0.5, "speed_explicit": True}}}
        )
        playback = self.session.prepare_playback(generation, None, monitor_browser=True)
        self.assertTrue(playback["text"].startswith("Saved availability check for Tuesday, November 17th"))
        self.assertIn("Busy from 9 to 9:30 a.m.", playback["text"])
        self.assertIn("That's 1 of 3 busy periods. The rest are in activity.", playback["text"])
        self.assertEqual(playback["voice"]["speed"], 0.5)
        self.assertEqual(playback["text"].count("Central Standard Time"), 1)
        self.assertNotIn("No busy time", playback["text"])
        self.assertNotIn("CST", playback["text"])
        self.assertIsNone(playback["action_id"])
        self.assertEqual(playback["timing"]["work_status"]["task_id"], target)
        self.assertEqual(self.store.task(target)["result"], receipt)
        self.assertEqual(self.model.contexts, [])

        del receipt["data"]["provider_window"]
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(receipt), target))
        legacy = self.session.generate(text, *self.session.begin(text))
        self.assertIn("fresh availability check", legacy["text"])
        self.assertNotIn("Busy from", legacy["text"])
        self.assertEqual(legacy["timing"]["work_status"]["resolution"], "calendar-window-unrecorded")
        self.assertIsNone(legacy["action_id"])
        self.assertEqual(self.store.task(target)["result"], receipt)
        self.assertEqual(self.model.contexts, [])

    def test_priority_mute_before_company_blocks_capture_until_explicit_resume(self):
        from imperium.pilot.company_controls import view, voice_capture_policy

        with self.store.db() as db:
            db.execute(
                "UPDATE accounts SET sms_provider='bandwidth',provider_account='1234567' WHERE id='owner'"
            )
        # A route migration invalidates the old authenticated voice session.
        with self.assertRaisesRegex(ProviderError, "voice-session-expired"):
            self.session.begin("Priority mute")
        self.session.close()
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)
        reply = self.turn("Priority mute")
        self.assertIn("human communication", reply["text"])
        self.assertEqual(self.model.contexts, [])
        self.assertFalse(view(self.store, "owner")["active"])
        self.assertTrue(view(self.store, "owner")["muted"])
        self.assertTrue(voice_capture_policy(self.store, "owner")[1])
        self.assertEqual(
            self.store.receive("owner", "old-resume", "Resume company", bandwidth_created_at=self.now - 10),
            "accepted",
        )
        self.assertTrue(voice_capture_policy(self.store, "owner")[1])
        self.turn("Company on habitat")
        self.turn("Company off")
        self.assertTrue(voice_capture_policy(self.store, "owner")[1])
        self.assertEqual(self.store.receive("owner", "resume-media-by-text", "Resume company"), "accepted")
        self.assertFalse(voice_capture_policy(self.store, "owner")[1])
        self.assertFalse(view(self.store, "owner")["active"])
        self.assertEqual(self.model.contexts, [])

    def test_model_timeout_uses_voice_profile_and_waits_for_playback(self):
        self.store.set_preferences(
            "owner",
            {"communication": {"wording_profile": "butler", "channel_profiles": {"voice": "robotic"}}},
        )
        with patch.object(self.model, "respond", side_effect=ProviderError("reasoning-deadline-exceeded")):
            reply = self.turn()
        self.assertEqual(reply["text"], "Reply timed out.")
        self.assertEqual(reply["timing"]["model_error"], "reasoning-deadline-exceeded")
        self.assertIsNone(reply["action_id"])
        self.assertEqual([row["role"] for row in self.store.history("owner")], ["user"])
        heard = "Reply timed"
        self.assertTrue(self.session.acknowledge(reply["generation"], len(heard)))
        self.session.interrupt()
        self.assertFalse(self.session.acknowledge(reply["generation"], len(reply["text"]), complete=True))
        self.assertEqual(self.store.history("owner")[-1]["content"], heard)
        self.assertEqual(self.turn("What name did you choose?")["text"], self.model.plan["reply"])

    def test_late_model_timeout_after_interruption_cannot_be_played(self):
        text = "Tell me about the workshop."
        generation, event_id, token = self.session.begin(text)

        def timeout(**context):
            self.session.interrupt()
            raise ProviderError("reasoning-deadline-exceeded")

        with patch.object(self.model, "respond", side_effect=timeout):
            with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
                self.session.generate(text, generation, event_id, token)
        self.assertFalse(self.session.acknowledge(generation, 0, complete=True))
        self.assertEqual([row["role"] for row in self.store.history("owner")], ["user"])
        self.assertEqual(self.store.status("owner")["tasks"], [])

    def test_pending_google_disconnect_fences_heard_history_and_recovers_for_a_new_session(self):
        from cryptography.fernet import Fernet

        from imperium.pilot.google import EncryptedTokenStore, SCOPES

        tokens = EncryptedTokenStore(
            Path(self.store.path).parent / "local-voice-google", Fernet.generate_key()
        )
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "scopes": list(SCOPES),
                "expires_at": self.now + 3600,
                "email": "owner@example.test",
                "subject": "local-voice-fixture",
            },
        )
        self.pilot.local_token_store = tokens
        reply = self.turn()
        epoch = self.store.account("owner")["epoch"]
        tokens.revoke("owner")
        self.assertEqual(self.store.account("owner")["epoch"], epoch)
        self.assertFalse(self.session.acknowledge(reply["generation"], len(reply["text"]), complete=True))
        self.assertNotIn(reply["text"], json.dumps(self.store.history("owner")))

        fresh = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(fresh.close)
        self.assertEqual(self.store.account("owner")["epoch"], epoch + 1)
        request = "Can we start over?"
        self.model.plan["reply"] = "We can start fresh."
        retried = fresh.generate(request, *fresh.begin(request))
        self.assertEqual(retried["text"], "We can start fresh.")

    def test_unrecoverable_context_limit_asks_for_key_details_without_creating_work(self):
        with patch.object(self.model, "respond", side_effect=ProviderError("reasoning-context-limit")):
            reply = self.turn()
        self.assertIn("repeat just the key details", reply["text"])
        self.assertEqual(reply["timing"]["model_error"], "reasoning-context-limit")
        self.assertIsNone(reply["action_id"])
        self.assertEqual(self.store.status("owner")["tasks"], [])

    def test_only_acknowledged_prefix_enters_shared_context(self):
        reply = self.turn()
        with self.store.db() as db:
            # An abrupt process loss cannot persist the generated unplayed tail.
            self.assertIsNone(db.execute("SELECT reply FROM local_voice_turns").fetchone()[0])
        self.assertEqual([r["role"] for r in self.store.history("owner")], ["user"])
        prefix = "Hello Zoë 🚀."
        self.assertTrue(self.session.acknowledge(reply["generation"], len(prefix)))
        old = reply["generation"]
        self.session.interrupt()
        self.assertFalse(self.session.acknowledge(old, len(reply["text"]), complete=True))
        self.turn("Which name did you just say?")
        history = self.model.contexts[-1]["history"]
        self.assertEqual([r["content"] for r in history if r["role"] == "assistant"], [prefix])
        self.assertFalse(any("tail was never played" in r["content"] for r in history))

    def test_interrupted_style_preview_keeps_heard_prefix_out_of_model_history(self):
        self.assertEqual(self.store.receive("owner", "sms-preview", "Preview style Robotic"), "accepted")
        self.assertTrue(self.pilot.run_once())
        preview = self.turn("Preview style Friend.")
        sample = preview_profile("friend")
        self.assertEqual(preview["text"], sample)
        prefix = sample.split("Do you want", 1)[0].rstrip()
        self.assertTrue(self.session.acknowledge(preview["generation"], len(prefix)))
        self.session.interrupt()
        self.assertFalse(self.session.acknowledge(preview["generation"], len(sample), complete=True))
        self.assertEqual(self.model.contexts, [])
        self.assertIn(prefix, [row["content"] for row in self.store.history("owner")])
        self.turn("Should we send them those times?")
        history = [row["content"] for row in self.model.contexts[-1]["history"] if row["role"] == "assistant"]
        self.assertEqual(history, [STYLE_PREVIEW_REFERENCE, STYLE_PREVIEW_REFERENCE])
        transcript = [row["content"] for row in self.store.history("owner")]
        self.assertIn(preview_profile("robotic"), transcript)
        self.assertIn(prefix, transcript)

    def test_shared_pronunciation_stays_separate_from_text_history_and_work(self):
        self.configured_review_fixture()
        self.assertEqual(
            self.store.receive("owner", "set-pronunciation", "voice pronunciation set Zoë as ZOH ee"),
            "accepted",
        )
        self.assertTrue(self.pilot.run_once())
        preview = self.turn("voice pronunciation preview Zoë")
        self.assertFalse(self.model.contexts)
        self.assertEqual(preview["text"], "Pronunciation preview: Zoë.")
        self.assertEqual(preview["voice"]["pronunciations"], {"Zoë": "ZOH ee"})
        self.assertTrue(preview["apply_pronunciations"])
        self.assertTrue(self.session.acknowledge(preview["generation"], len(preview["text"]), complete=True))
        ordinary = self.turn()
        self.assertTrue(ordinary["apply_pronunciations"])
        self.assertEqual(ordinary["text"], self.model.plan["reply"])
        self.assertTrue(any(row["content"] == preview["text"] for row in self.model.contexts[-1]["history"]))
        self.assertNotIn("ZOH ee", ordinary["text"])
        self.model.plan = {
            "reply": "Done.",
            "action": {"name": "calendar.create", "arguments": {"summary": "Review with Zoë"}},
        }
        proposed = self.turn("Create a calendar event for the review.")
        self.assertFalse(proposed["apply_pronunciations"])
        self.assertEqual(
            self.store.task(proposed["action_id"])["args"]["arguments"]["summary"], "Review with Zoë"
        )
        status = self.turn(f"STATUS {proposed['action_id']}")
        self.assertFalse(status["apply_pronunciations"])
        self.assertEqual(self.store.task(proposed["action_id"])["state"], "proposed")
        self.turn("voice pronunciation reset Zoë")
        self.assertEqual(
            self.store.account("owner")["preferences"]["communication"]["voice"]["pronunciations"], {}
        )

    def test_complete_playback_and_duplicate_out_of_order_acks(self):
        reply = self.turn()
        generation = reply["generation"]
        self.session.acknowledge(generation, 5)
        with self.assertRaises(ValueError):
            self.session.acknowledge(generation, 4)
        with self.assertRaises(ValueError):
            self.session.acknowledge(generation, 5, complete=True)
        with self.assertRaises(ValueError):
            self.session.acknowledge(generation, 5000)
        self.assertTrue(self.session.acknowledge(generation, len(reply["text"]), complete=True))
        self.assertFalse(self.session.acknowledge(generation, len(reply["text"]), complete=True))
        self.assertEqual(self.store.history("owner")[-1]["content"], reply["text"])

    def test_action_is_exact_proposal_not_model_completion_or_dispatch(self):
        self.model.plan = {
            "reply": "I already created it.",
            "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
        }
        reply = self.turn("Propose Thursday")
        self.assertNotIn("already created", reply["text"])
        self.assertEqual(reply["action_state"], "proposed")
        task = self.store.task(reply["action_id"])
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"], {"summary": "Thursday"})
        self.session.interrupt()
        self.assertEqual(self.store.task(task["id"])["state"], "proposed")
        self.assertIsNone(self.pilot.connector)

    def test_listening_only_preserves_review_and_discards_unaddressed_speech(self):
        self.model.plan = {
            "reply": "I'll prepare that.",
            "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
        }
        task_id = self.turn("Propose Thursday")["action_id"]
        start = self.turn("Please just listen.")
        self.assertEqual(start["text"], render_event("listen_only_started", channel="voice"))
        self.assertTrue(self.session.listening_only(self.session.context_generation()))

        ignored = ("Actually, Friday.", "Send my private thought to Joe.")
        for text in ignored:
            self.assertEqual(self.turn(text)["type"], "listening-only")
        self.assertEqual(
            self.turn("Resume conversation.")["text"], render_event("listen_only_resumed", channel="voice")
        )
        self.assertFalse(self.session.listening_only(self.session.context_generation()))
        self.assertEqual(len(self.model.contexts), 1)
        self.assertEqual(self.store.task(task_id)["state"], "proposed")
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM local_voice_turns").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0], 0)
            texts = {row[0] for row in db.execute("SELECT content FROM messages WHERE role='user'")}
            self.assertTrue(texts.isdisjoint(ignored))

        self.model.plan = {"reply": "We can talk about your project.", "action": None}
        self.assertEqual(self.turn()["text"], self.model.plan["reply"])
        self.assertEqual(len(self.model.contexts), 2)

    def test_listening_only_is_scoped_to_the_live_voice_session_and_context(self):
        self.turn("Just listen.")
        context = self.session.context_generation()
        self.assertTrue(self.session.listening_only(context))
        self.assertEqual(self.store.receive("owner", "new-scope", "Company on habitat"), "accepted")
        self.assertNotEqual(self.session.context_generation(), context)
        self.assertFalse(self.session.listening_only(self.session.context_generation()))
        self.assertEqual(self.turn("Just listen.")["type"], "reply")
        self.assertEqual(self.turn("Company off.")["type"], "reply")
        self.assertFalse(self.session.listening_only(self.session.context_generation()))
        self.turn("Just listen.")
        self.session.close()
        reopened = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(reopened.close)
        self.assertFalse(reopened.listening_only(reopened.context_generation()))

    def test_listening_only_browser_omits_turn_and_reply_frames(self):
        self._assert_listening_only_browser(force_waiting=False)

    def test_listening_only_browser_suppresses_private_turn_during_worker_retirement(self):
        self._assert_listening_only_browser(force_waiting=True)

    def _assert_listening_only_browser(self, *, force_waiting):
        from websockets.sync.client import connect
        from websockets.sync.server import ServerConnection, serve

        # Force the real race: publication sends the completed listening
        # acknowledgement while the old worker has not yet retired its queue.
        # Pause the worker's next validity check, after publication's lock is
        # released, until the incoming private turn gets its waiting frame.
        released, reply_sent, retiring = threading.Event(), threading.Event(), threading.Event()
        original_send, original_valid = ServerConnection.send, LocalVoiceSession._valid

        def send(connection, message, *args, **kwargs):
            original_send(connection, message, *args, **kwargs)
            if threading.current_thread().name == "vance-local-reasoning" and isinstance(message, str):
                value = json.loads(message)
                if value.get("type") == "reply" and value.get("text") == render_event(
                    "listen_only_started", channel="voice"
                ):
                    reply_sent.set()

        def valid(session, *args, **kwargs):
            if threading.current_thread().name == "vance-local-reasoning" and reply_sent.is_set():
                retiring.set()
                if not released.wait(3):
                    raise AssertionError("test did not release waiting worker")
            return original_valid(session, *args, **kwargs)

        lab = BrowserVoiceLab(self.pilot, "owner", port=0, lifetime=30)
        with (
            patch.object(ServerConnection, "send", send) if force_waiting else nullcontext(),
            patch.object(LocalVoiceSession, "_valid", valid) if force_waiting else nullcontext(),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:

                    def recv():
                        return json.loads(ws.recv(timeout=3))

                    ws.send(json.dumps({"token": lab.token}))
                    self.assertEqual(recv()["type"], "ready")
                    ws.send(json.dumps({"type": "text", "text": "Just listen"}))
                    self.assertEqual(recv()["type"], "turn")
                    self.assertEqual(recv()["text"], render_event("listen_only_started", channel="voice"))
                    if force_waiting:
                        self.assertTrue(retiring.wait(2))
                    private = "A private thought"
                    ws.send(json.dumps({"type": "text", "text": private, "request": "b" * 24}))
                    withheld = recv()
                    if force_waiting or withheld["type"] == "waiting":
                        self.assertEqual(withheld, {
                            "type": "waiting", "request": "b" * 24,
                            "message": "Stopping the previous reply before your correction.",
                        })
                        released.set()
                        withheld = recv()
                    self.assertEqual(withheld["type"], "listening-only")
                    self.assertEqual(withheld["request"], "b" * 24)
                    self.assertEqual(set(withheld), {"generation", "request", "type"})
                    ws.send(json.dumps({"type": "text", "text": "You can answer now"}))
                    resumed = recv()
                    if resumed["type"] == "waiting":
                        self.assertEqual(resumed, {
                            "type": "waiting", "request": None,
                            "message": "Stopping the previous reply before your correction.",
                        })
                        resumed = recv()
                    self.assertEqual(resumed["type"], "turn")
                    self.assertEqual(resumed["text"], "You can answer now")
                    self.assertEqual(recv()["text"], render_event("listen_only_resumed", channel="voice"))
                    self.assertEqual(self.model.contexts, [])
                    with self.store.read_db() as db:
                        self.assertEqual(db.execute("SELECT count(*) FROM local_voice_turns").fetchone()[0], 2)
                        self.assertEqual(db.execute("SELECT count(*) FROM action_revisions").fetchone()[0], 0)
                        self.assertEqual(db.execute("SELECT count(*) FROM tasks").fetchone()[0], 0)
                        self.assertFalse(any(private in row[0] for row in db.execute("SELECT content FROM messages")))
            finally:
                released.set()
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))

    def test_late_model_result_cannot_propose_or_enter_history(self):
        entered, released = threading.Event(), threading.Event()
        original = self.model.respond

        def blocked(**context):
            entered.set()
            released.wait(3)
            return original(**context)

        self.model.respond = blocked
        self.model.plan["action"] = {"name": "calendar.create", "arguments": {"summary": "Thursday"}}
        result = []

        def run():
            try:
                self.turn()
            except ProviderError as error:
                result.append(error.code)

        worker = threading.Thread(target=run)
        worker.start()
        self.assertTrue(entered.wait(2))
        self.session.interrupt()
        released.set()
        worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, ["voice-turn-interrupted"])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
        self.assertFalse(any(r["role"] == "assistant" for r in self.store.history("owner")))

    def test_forget_erases_pending_reply_and_invalidates_session(self):
        reply = self.turn()
        self.store.remember("owner", "name", "Zoë", "owner")
        self.store.forget("owner", "name")
        self.assertFalse(self.session.acknowledge(reply["generation"], len(reply["text"]), complete=True))
        self.assertEqual(self.store.history("owner"), [])
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT reply FROM local_voice_turns").fetchone()[0])

    def test_revoke_expiry_and_disabled_accounts_fence_playback(self):
        reply = self.turn()
        self.store.revoke("owner", "google")
        self.assertFalse(self.session.acknowledge(reply["generation"], 4))
        with self.assertRaises(ProviderError):
            self.session.begin("hello")
        self.session.close()
        self.session = LocalVoiceSession(self.pilot, "owner", lifetime=1)
        self.now += 2
        with self.assertRaises(ProviderError):
            self.session.begin("hello")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
        with self.assertRaises(ValueError):
            LocalVoiceSession(self.pilot, "owner")

    def test_model_greeting_and_separate_voice_profile_preferences(self):
        self.assertEqual(self.turn("hello")["text"], self.model.plan["reply"])
        self.turn("style butler")
        self.assertEqual(self.turn("hello")["text"], self.model.plan["reply"])
        self.turn("talk slower")
        reply = self.turn("hello")
        self.assertLess(reply["voice"]["speed"], 1)
        self.assertEqual(
            [context["wording_profile"] for context in self.model.contexts], ["friend", "butler", "butler"]
        )

    def test_selected_voice_persists_separately_from_style_and_revocation(self):
        self.session.select_voice("Microsoft local fixture", "en-GB")
        self.turn("style robotic")
        voice = self.turn("hello")["voice"]
        self.assertEqual(voice["voice_id"], "Microsoft local fixture")
        self.assertEqual(voice["language"], "en-GB")
        with self.assertRaises(ValueError):
            self.session.select_voice("x" * 1000, "en-GB")
        self.store.revoke("owner", "google")
        with self.assertRaises(ProviderError):
            self.session.select_voice("other", "en-US")

    def test_failed_reply_has_terminal_state_and_no_assistant_history(self):
        self.model.plan = {"reply": "", "action": None}
        with self.assertRaises(ProviderError):
            self.turn()
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT state FROM local_voice_turns").fetchone()[0], "failed")
        self.assertEqual([row["role"] for row in self.store.history("owner")], ["user"])

    def test_foreground_progress_requires_this_turn_and_a_current_worker_lease(self):
        self.configured_review_fixture()
        self.model.plan = {
            "reply": "",
            "action": {"name": "calendar.create", "arguments": {"summary": "Fixture review"}},
        }
        reply = self.turn("Create a calendar event for the review.")
        target = reply["action_id"]
        work = _WorkProgress(reply["generation"], None, self.session.event_id, target)
        self.assertEqual(self.session.work_progress(work), (True, None))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running', lease='fixture-lease', lease_until=? WHERE id=?",
                (self.now + 5, target),
            )
        watching, progress = self.session.work_progress(work)
        self.assertTrue(watching)
        self.assertEqual(
            progress,
            ("fixture-lease", "I'm still working on it. I don't have a verified result yet.", utc(self.now)),
        )
        other = _WorkProgress(work.generation, None, work.event_id, "a" * 32)
        self.assertEqual(self.session.work_progress(other), (False, None))
        self.now += 5
        self.assertEqual(self.session.work_progress(work), (True, None))
        with self.store.db() as db:
            db.execute("UPDATE tasks SET lease_until=? WHERE id=?", (self.now + 5, target))
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                ("owner", target, "cancellation-requested", "{}", self.now),
            )
        self.assertEqual(self.session.work_progress(work), (True, None))
        self.session.interrupt()
        self.assertEqual(self.session.work_progress(work), (False, None))
        self.assertEqual(self.store.task(target)["state"], "running")

    def save_calendar_result(self, action, **changes):
        arguments = self.store.task(action)["args"]["arguments"]
        receipt = {
            "provider": "google",
            "operation": "calendar.availability",
            "external_id": None,
            "verified": True,
            "retrieved_at": utc(self.now),
            "data": {
                "time_min": arguments["time_min"],
                "time_max": arguments["time_max"],
                "coverage": "selected-calendars-only",
                "provider_window": {key: arguments[key] for key in ("time_min", "time_max")},
                "calendars": {"primary": {"busy": []}},
            },
        }
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(receipt | changes), action)
            )

    def test_foreground_calendar_result_rejects_unusable_receipts_and_cancelled_work(self):
        from imperium.pilot.google import CAPABILITIES

        self.configured_review_fixture()
        self.pilot.capabilities = CAPABILITIES
        reply = self.turn("When am I free tomorrow from 9 AM to 10 AM?")
        action = reply["action_id"]
        work = _WorkProgress(reply["generation"], None, self.session.event_id, action)
        for changes in (
            {"verified": False},
            {"retrieved_at": utc(self.now - 1)},
            {"data": {"coverage": "selected-calendars-only"}},
        ):
            with self.subTest(changes=changes):
                self.save_calendar_result(action, **changes)
                self.assertEqual(self.session.work_progress(work, include_result=True), (False, None))
        self.save_calendar_result(action)
        watching, offered = self.session.work_progress(work, include_result=True)
        self.assertTrue(watching)
        self.assertTrue(offered.message.startswith("The calendars I checked show no busy time."))
        with self.store.db() as db:
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                ("owner", action, "cancellation-requested", "{}", self.now),
            )
        self.assertEqual(self.session.work_progress(work, include_result=True), (False, None))

    def test_loopback_calendar_result_follows_progress_and_rechecks_the_saved_receipt(self):
        from imperium.pilot.google import CAPABILITIES
        from imperium.pilot.local_voice import WORK_PROGRESS_PROTOCOL, WORK_RESULT_PROTOCOL

        try:
            from websockets.sync.client import connect
            from websockets.sync.server import serve
        except ImportError:
            self.skipTest("optional voice-lab dependency not installed")

        self.configured_review_fixture()
        self.pilot.capabilities = CAPABILITIES
        lab = BrowserVoiceLab(self.pilot, "owner", port=0)
        with (
            patch("imperium.pilot.local_voice.WORK_PROGRESS_SECONDS", 0),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            port = server.socket.getsockname()[1]
            lab.port, lab.origin = port, f"http://127.0.0.1:{port}"
            serving = threading.Thread(target=server.serve_forever)
            serving.start()
            try:
                with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as wire:

                    def send(**frame):
                        wire.send(json.dumps(frame))

                    def receive(expected):
                        frame = json.loads(wire.recv(timeout=3))
                        self.assertEqual(frame["type"], expected, frame)
                        return frame

                    def turn(text, request):
                        send(type="text", text=text, request=request)
                        receive("turn")
                        return receive("reply")

                    send(
                        token=lab.token,
                        work_progress_protocol=WORK_PROGRESS_PROTOCOL,
                        work_result_protocol=WORK_RESULT_PROTOCOL,
                    )
                    self.assertTrue(receive("ready")["work_results"])
                    original = turn("When am I free tomorrow from 9 AM to 10 AM?", "1" * 24)
                    action = original["action_id"]
                    with self.store.db() as db:
                        db.execute(
                            "UPDATE tasks SET state='running',lease='fixture',lease_until=? WHERE id=?",
                            (self.now + 60, action),
                        )
                    self.assertEqual(receive("work-progress")["action_id"], action)
                    side = turn("What is a workshop?", "2" * 24)
                    self.assertEqual(side["work_action_id"], action)
                    self.save_calendar_result(action)
                    outcome = receive("work-result")
                    binding = {key: outcome[key] for key in ("generation", "request", "action_id")}
                    self.assertEqual(
                        binding,
                        {"generation": side["generation"], "request": side["request"], "action_id": action},
                    )
                    self.assertTrue(
                        outcome["message"].startswith("The calendars I checked show no busy time.")
                    )
                    send(type="prepare-work-result", **(binding | {"generation": original["generation"]}))
                    send(type="prepare-work-result", **binding)
                    self.assertEqual(receive("work-result-playback")["message"], outcome["message"])
                    send(type="prepare-work-result", **binding)
                    self.now += 1
                    self.save_calendar_result(action)
                    self.assertIsNone(receive("work-result")["message"])
                    self.assertFalse(
                        any(outcome["message"] == row["content"] for row in self.store.history("owner"))
                    )
            finally:
                server.shutdown()
                serving.join(3)
                self.assertTrue(lab.idle.wait(3))

    def test_loopback_work_update_follows_side_question_after_playback_interruption(self):
        self.configured_review_fixture()
        from imperium.pilot.local_voice import WORK_PROGRESS_PROTOCOL

        try:
            from websockets.sync.client import connect
            from websockets.sync.server import serve
        except ImportError:
            self.skipTest("optional voice-lab dependency not installed")

        class Recognizer:
            def __init__(self, model):
                pass

            def reset(self):
                pass

            def feed(self, pcm):
                return True, "What is a planning meeting?"

            def flush(self):
                return ""

        lab = BrowserVoiceLab(self.pilot, "owner", port=0, model=object())
        self.model.plan = {
            "reply": "",
            "action": {"name": "calendar.create", "arguments": {"summary": "Fixture review"}},
        }
        with (
            patch("imperium.pilot.local_voice.WORK_PROGRESS_SECONDS", 0),
            patch("imperium.pilot.local_voice.OfflineRecognizer", Recognizer),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            port = server.socket.getsockname()[1]
            lab.port, lab.origin = port, f"http://127.0.0.1:{port}"
            serving = threading.Thread(target=server.serve_forever)
            serving.start()
            try:
                with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as wire:

                    def send(**value):
                        wire.send(json.dumps(value))

                    def receive(kind):
                        value = json.loads(wire.recv(timeout=3))
                        while value["type"] == "recognition-state":
                            value = json.loads(wire.recv(timeout=3))
                        self.assertEqual(value["type"], kind, value)
                        return value

                    def turn(message, request):
                        send(type="text", text=message, request=request)
                        return receive("turn"), receive("reply")

                    send(token=lab.token, work_progress_protocol=WORK_PROGRESS_PROTOCOL)
                    receive("ready")
                    first_request, side_request = "1" * 24, "2" * 24
                    original, proposed = turn("Create a Calendar event for the review.", first_request)
                    action = proposed["action_id"]
                    send(type="interrupt", generation=original["generation"], heard=0, next_turn=True)
                    self.assertFalse(receive("interrupted")["external_work_cancelled"])
                    self.model.plan = {"reply": "A workshop is a hands-on session.", "action": None}
                    _, reply = turn("What is a workshop?", side_request)
                    self.assertIn("hands-on session", reply["text"])
                    self.assertIsNone(reply["action_id"])
                    self.assertEqual(reply["work_action_id"], action)
                    capture = "3" * 24
                    send(type="mic-start", auto=True, capture=capture, format="pcm16")
                    wire.send(packet(capture, 0, 0, bytes(3200)))
                    receive("transcript")
                    with self.store.db() as db:
                        db.execute(
                            "UPDATE tasks SET state='running', lease='fixture', lease_until=? WHERE id=?",
                            (self.now + 60, action),
                        )
                    with self.assertRaises(TimeoutError):
                        wire.recv(timeout=1.15)
                    send(type="mic-finish", capture=capture)
                    receive("transcript")
                    receive("mic-stop")
                    newer = receive("turn")
                    self.assertEqual(newer["text"], "What is a planning meeting?")
                    self.assertEqual(receive("reply")["work_action_id"], action)
                    progress = receive("work-progress")
                    binding = {
                        "action_id": action,
                        "generation": newer["generation"],
                        "request": capture,
                    }
                    self.assertEqual({key: progress[key] for key in binding}, binding)
                    self.assertIn("Calendar request", progress["message"])
                    send(type="prepare-work-playback", **(binding | {"request": first_request}))
                    send(type="prepare-work-playback", **binding)
                    playback = receive("work-playback")
                    self.assertEqual({key: playback[key] for key in binding}, binding)
                    send(type="prepare-work-playback", **binding)
                    send(type="interrupt", generation=newer["generation"], heard=0)
                    self.assertFalse(receive("interrupted")["external_work_cancelled"])
                    self.assertEqual(self.store.task(action)["state"], "running")
            finally:
                server.shutdown()
                serving.join(3)
                self.assertTrue(lab.idle.wait(3))

    def test_loopback_status_waits_for_playback_and_drops_revoked_offer(self):
        try:
            from websockets.exceptions import ConnectionClosed
            from websockets.sync.client import connect
            from websockets.sync.server import serve
        except ImportError:
            self.skipTest("optional voice-lab dependency not installed")

        args = {
            "summary": "Fixture practice",
            "start": "2026-12-04T14:00:00-06:00",
            "end": "2026-12-04T14:30:00-06:00",
            "timezone": "America/Chicago",
        }
        target = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": args},
            "local-playback-status",
            state="proposed",
        )
        receipt = {
            "provider": "google",
            "operation": "calendar.create",
            "external_id": "calendar-fixture",
            "verified": True,
            "retrieved_at": utc(self.now),
            "data": {
                "calendar_id": "primary",
                "event_id": "calendar-fixture",
                "etag": "fixture-version",
                "summary": args["summary"],
                "start": {"dateTime": args["start"], "timeZone": args["timezone"]},
                "end": {"dateTime": args["end"], "timeZone": args["timezone"]},
                "attendees": [],
                "status": "verified-current-event",
            },
        }
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        lab = BrowserVoiceLab(self.pilot, "owner", port=port)
        with serve(lab.handle, "127.0.0.1", port, process_request=lab.request, close_timeout=0.2) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as ws:

                    def send(value):
                        ws.send(json.dumps(value))

                    def receive():
                        return json.loads(ws.recv(timeout=2))

                    def offer(request):
                        send({"type": "text", "text": "STATUS " + target, "request": request})
                        turn = receive()
                        if turn["type"] == "waiting":
                            self.assertEqual(turn["request"], request)
                            turn = receive()
                        self.assertEqual((turn["type"], turn["request"]), ("turn", request))
                        generation = turn["generation"]
                        self.assertEqual(
                            receive(),
                            {"type": "playback-pending", "generation": generation, "request": request},
                        )
                        return {"type": "prepare-playback", "generation": generation, "request": request}

                    send({"token": lab.token, "playback_protocol": PLAYBACK_PROTOCOL})
                    self.assertEqual(receive()["playback_protocol"], PLAYBACK_PROTOCOL)
                    first = offer("a" * 24)
                    generation = first["generation"]
                    send({"type": "played", "generation": generation, "heard": 5, "complete": False})
                    send(first | {"request": "b" * 24})
                    with self.assertRaises(TimeoutError):
                        ws.recv(timeout=0.08)
                    self.assertFalse(any(row["role"] == "assistant" for row in self.store.history("owner")))
                    with self.store.db() as db:
                        db.execute(
                            "UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(receipt), target)
                        )
                    self.store.set_preferences(
                        "owner", {"communication": {"voice": {"speed": 1.1, "speed_explicit": True}}}
                    )
                    send(first)
                    reply = receive()
                    self.assertEqual((reply["type"], reply["generation"]), ("reply", generation))
                    self.assertIn("Google Calendar last confirmed", reply["text"])
                    self.assertIn("Friday, December 4th", reply["text"])
                    self.assertNotIn("waiting for exact approval", reply["text"])
                    self.assertEqual(reply["timing"]["work_status"]["state"], "verified")
                    self.assertEqual(reply["voice"]["speed"], 1.1)
                    self.assertTrue(reply["voice"]["speed_explicit"])
                    self.assertGreaterEqual(reply["timing"]["playback_refresh_ms"], 0)
                    send(first)
                    prefix = reply["text"][:18]
                    send(
                        {"type": "played", "generation": generation, "heard": len(prefix), "complete": False}
                    )
                    send({"type": "interrupt", "generation": generation, "heard": len(prefix)})
                    self.assertEqual(receive()["type"], "interrupted")
                    heard = [
                        row["content"] for row in self.store.history("owner") if row["role"] == "assistant"
                    ]
                    self.assertEqual(heard, [prefix])

                    second = offer("c" * 24)
                    send(first)  # An old playback request cannot consume the new offer.
                    with self.store.db() as db:
                        db.execute(
                            "UPDATE tasks SET state='uncertain',stage='issuing',result=NULL WHERE id=?",
                            (target,),
                        )
                    send(second)
                    uncertain = receive()
                    self.assertIn("An attempt may have reached", uncertain["text"])
                    self.assertNotIn(args["summary"], uncertain["text"])
                    self.assertEqual(uncertain["timing"]["work_status"]["state"], "uncertain")
                    second_generation = second["generation"]
                    second_prefix = uncertain["text"][:8]
                    self.now += 1  # A later observation time alone must not interrupt speech.
                    send({"type": "played", "generation": second_generation, "heard": 8, "complete": False})
                    with self.assertRaises(TimeoutError):
                        ws.recv(timeout=0.25)
                    with self.store.db() as db:
                        db.execute(
                            "UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(receipt), target)
                        )
                    retired = receive()
                    self.assertEqual(
                        (retired["type"], retired["generation"], retired["request"]),
                        ("status-withdrawn", second_generation, second["request"]),
                    )
                    self.assertGreater(retired["next_generation"], second_generation)
                    send(
                        {
                            "type": "played",
                            "generation": second_generation,
                            "heard": len(uncertain["text"]),
                            "complete": True,
                        }
                    )

                    fresh = offer("d" * 24)
                    self.assertEqual(
                        [row["content"] for row in self.store.history("owner") if row["role"] == "assistant"],
                        [prefix, second_prefix],
                    )
                    send(fresh)
                    confirmed = receive()
                    self.assertIn(args["summary"], confirmed["text"])
                    self.assertEqual(confirmed["timing"]["work_status"]["state"], "verified")
                    final = offer("e" * 24)
                    self.store.revoke("owner", "google")
                    try:
                        send(final)
                    except ConnectionClosed:
                        pass
                    with self.assertRaises(ConnectionClosed):
                        receive()
            finally:
                server.shutdown()
                worker.join(3)
                self.assertTrue(lab.idle.wait(3))
        self.assertEqual(self.model.contexts, [])

    def test_single_correction_replaces_inflight_turn_without_old_effect(self):
        try:
            from websockets.sync.client import connect
            from websockets.sync.server import serve
        except ImportError:
            self.skipTest("optional voice-lab dependency not installed")
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def model(**context):
            text = context["history"][-1]["content"]
            if "Thursday" in text:
                entered.set()
                release.wait(3)
            return {
                "reply": "This must not bypass review.",
                "action": {"name": "calendar.create", "arguments": {"summary": text}},
            }, {}

        self.model.respond = model
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        lab = BrowserVoiceLab(self.pilot, "owner", port=port)
        with serve(lab.handle, "127.0.0.1", port, process_request=lab.request, close_timeout=0.2) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as ws:

                    def send(value):
                        ws.send(json.dumps(value))

                    send({"token": lab.token})
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "ready")
                    send({"type": "text", "text": "Thursday"})
                    old = json.loads(ws.recv(timeout=2))
                    self.assertTrue(entered.wait(2))
                    send({"type": "interrupt", "generation": old["generation"], "heard": 0})
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "interrupted")
                    send({"type": "text", "text": "actually, Friday"})
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "waiting")
                    release.set()
                    repaired = json.loads(ws.recv(timeout=2))
                    reply = json.loads(ws.recv(timeout=2))
                    self.assertEqual(repaired["text"], "actually, Friday")
                    self.assertEqual(reply["type"], "reply")
                    task = self.store.task(reply["action_id"])
                    self.assertEqual(task["args"]["arguments"], {"summary": "actually, Friday"})
                    self.assertEqual(task["state"], "proposed")
                    with self.store.db() as db:
                        self.assertEqual(
                            db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 1
                        )
                    # An old interrupt cannot cancel the repaired generation.
                    send({"type": "interrupt", "generation": old["generation"], "heard": 0})
                    send(
                        {
                            "type": "played",
                            "generation": reply["generation"],
                            "heard": len(reply["text"]),
                            "complete": True,
                        }
                    )
                    send(
                        {"type": "interrupt", "generation": reply["generation"], "heard": len(reply["text"])}
                    )
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "interrupted")
            finally:
                release.set()
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))

    def test_loopback_websocket_auth_origin_host_and_history(self):
        try:
            from websockets.sync.client import connect
            from websockets.sync.server import serve
            from websockets.exceptions import InvalidStatus, ConnectionClosed
        except ImportError:
            self.skipTest("optional voice-lab websockets dependency not installed")
        import requests

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        lab = BrowserVoiceLab(self.pilot, "owner", port=port, lifetime=30)
        invite = lab.token

        class Recognizer:
            def __init__(self, model):
                pass

            def reset(self):
                pass

            def feed(self, pcm):
                return True, "hello"

            def flush(self):
                return ""

        lab.model = object()
        with (
            patch("imperium.pilot.local_voice.OfflineRecognizer", Recognizer),
            serve(
                lab.handle,
                "127.0.0.1",
                port,
                process_request=lab.request,
                max_size=16384,
                max_queue=8,
                close_timeout=0.2,
            ) as server,
        ):
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{port}"
                response = requests.get(url, timeout=2)
                self.assertEqual(response.status_code, 200)
                self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
                self.assertEqual(requests.get(url, headers={"Host": "evil.test"}, timeout=2).status_code, 403)
                with self.assertRaises(InvalidStatus):
                    connect(f"ws://127.0.0.1:{port}/session", origin="https://evil.test", proxy=None)
                with connect(f"ws://127.0.0.1:{port}/session", origin=url, proxy=None) as ws:
                    ws.send(json.dumps({"token": "wrong"}))
                    with self.assertRaises(ConnectionClosed):
                        ws.recv(timeout=2)
                with connect(f"ws://127.0.0.1:{port}/session", origin=url, proxy=None) as ws:
                    ws.send(json.dumps({"token": invite}))
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "ready")
                    ws.send(json.dumps({"type": "text", "text": "hello"}))
                    turn = json.loads(ws.recv(timeout=2))
                    reply = json.loads(ws.recv(timeout=2))
                    self.assertEqual(reply["type"], "reply")
                    self.assertEqual(reply["generation"], turn["generation"])
                    ws.send(
                        json.dumps(
                            {
                                "type": "played",
                                "generation": reply["generation"],
                                "heard": len(reply["text"]),
                                "complete": True,
                            }
                        )
                    )
                    ws.send(
                        json.dumps(
                            {
                                "type": "interrupt",
                                "generation": reply["generation"],
                                "heard": len(reply["text"]),
                            }
                        )
                    )
                    self.assertEqual(json.loads(ws.recv(timeout=2))["external_work_cancelled"], False)
                    capture = "a" * 24
                    ws.send(
                        json.dumps({"type": "mic-start", "auto": True, "capture": capture, "format": "pcm16"})
                    )
                    ws.send(packet(capture, 0, 0, bytes(3200)))
                    ws.send(json.dumps({"type": "mic-finish", "capture": capture}))
                    ws.send(packet(capture, 1, 1600, bytes(3200)))  # Late packet after finalization.
                    events = []
                    while not events or events[-1]["type"] != "reply":
                        events.append(json.loads(ws.recv(timeout=2)))
                    self.assertEqual(
                        [e["type"] for e in events if e["type"] != "waiting"],
                        ["transcript", "transcript", "mic-stop", "turn", "reply"],
                    )
                    reply = events[-1]
                    ws.send(
                        json.dumps(
                            {
                                "type": "played",
                                "generation": reply["generation"],
                                "heard": len(reply["text"]),
                                "complete": True,
                            }
                        )
                    )
                    ws.send(
                        json.dumps(
                            {
                                "type": "interrupt",
                                "generation": reply["generation"],
                                "heard": len(reply["text"]),
                            }
                        )
                    )
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "interrupted")
                self.assertEqual(self.store.history("owner")[-1]["content"], reply["text"])
                self.assertTrue(lab.idle.wait(3))
                with self.store.db() as db:
                    sessions = db.execute("SELECT COUNT(*) FROM local_voice_sessions").fetchone()[0]
                with connect(f"ws://127.0.0.1:{port}/session", origin=url, proxy=None) as reopened:
                    reopened.send(json.dumps({"token": invite}))
                    with self.assertRaises(ConnectionClosed) as closed:
                        reopened.recv(timeout=2)
                    self.assertEqual(closed.exception.rcvd.code, 1008)
                with self.store.db() as db:
                    self.assertEqual(
                        db.execute("SELECT COUNT(*) FROM local_voice_sessions").fetchone()[0],
                        sessions,
                    )
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(
                    lab.idle.wait(3), "WebSocket handler cleanup must finish before database removal"
                )


class LocalCrewTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "pilot.sqlite3"
        self.store = Store(self.path)
        self.store.register_local("crew-habitat", "America/Chicago")

    @contextmanager
    def crew_voice_process(self, state=None, account="crew-habitat"):
        from imperium.pilot.supervision import python_child

        state = self.path.parent if state is None else state
        with TemporaryDirectory(dir=self.path.parent) as runtime:
            config, launch = Path(runtime) / "lab.json", Path(runtime) / "launch.txt"
            config.write_text(json.dumps({"version": 1, "state_directory": str(state)}), encoding="utf-8")
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            executable, environment = python_child()
            process = subprocess.Popen(
                [
                    executable,
                    "-m",
                    "imperium.pilot.local_voice",
                    "--config",
                    str(config),
                    "--account",
                    account,
                    "--port",
                    str(port),
                    "--minutes",
                    "1",
                    "--no-model",
                    "--url-file",
                    str(launch),
                ],
                env=environment,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline and process.poll() is None:
                    if launch.exists():
                        origin, _, token = launch.read_text(encoding="utf-8").partition("#")
                        if len(token) >= 24:
                            yield process, origin.rstrip("/"), token
                            return
                    time.sleep(0.025)
                self.fail("The crew voice process did not publish a private link")
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)

    @staticmethod
    def crew_message(ws, *, request=None, **command):
        request = request or secrets.token_hex(12)
        ws.send(json.dumps(command | {"request": request}))
        for _ in range(12):
            message = json.loads(ws.recv(timeout=4))
            if message.get("request") == request and message["type"] in {
                "reply",
                "home-drafts",
                "home-drafts-error",
                "error",
            }:
                return message
        raise AssertionError("The crew session did not answer the matched request")

    def test_private_crew_process_restart_revalidates_the_link_and_keeps_draft(self):
        from imperium.pilot.company_controls import settle_local_crew_mute, view
        from imperium.pilot.crew_mute import publish_request, request_path
        from imperium.pilot.presence import inspect
        from websockets.exceptions import ConnectionClosedError
        from websockets.sync.client import connect

        payload = {"to": "home@example.test", "subject": "Check in", "body": "One line.\nAnd another."}
        with self.crew_voice_process() as (process, origin, token):
            old_token = token
            with connect(origin.replace("http:", "ws:") + "/session", origin=origin, proxy=None) as ws:
                ws.send(json.dumps({"token": token}))
                self.assertEqual(json.loads(ws.recv(timeout=3))["type"], "ready")
                self.crew_message(ws, type="text", text="Company on habitat")
                online = self.crew_message(ws, type="text", text="Company online")
                self.assertEqual(online["company"]["link"], "online")
                saved = self.crew_message(
                    ws,
                    type="home-drafts",
                    operation="save",
                    scope=online["company"]["scope"],
                    payload=payload,
                )["draft"]
                publish_request(request_path(self.path))
                self.assertTrue(settle_local_crew_mute(self.store, "crew-habitat")[1]["muted"])
                process.kill()
                process.wait(timeout=5)

        reopened = Store(self.path)
        self.assertEqual(inspect(reopened, "crew-habitat", "habitat")["drafts"][0]["payload"], payload)
        with self.crew_voice_process() as (_, origin, token):
            with connect(origin.replace("http:", "ws:") + "/session", origin=origin, proxy=None) as stale:
                stale.send(json.dumps({"token": old_token}))
                with self.assertRaises(ConnectionClosedError) as refused:
                    stale.recv(timeout=3)
                self.assertEqual(refused.exception.rcvd.code, 1008)
            self.assertEqual(view(reopened, "crew-habitat")["link"], "online")
            with connect(origin.replace("http:", "ws:") + "/session", origin=origin, proxy=None) as ws:
                ws.send(json.dumps({"token": token}))
                ready = json.loads(ws.recv(timeout=3))
                self.assertEqual(ready["company"]["link"], "unknown")
                self.assertTrue(ready["company"]["muted"])
                self.assertFalse(ready["external_execution"])
                resumed = self.crew_message(ws, type="text", text="Resume company")
                restored = self.crew_message(
                    ws,
                    type="home-drafts",
                    operation="read",
                    scope=resumed["company"]["scope"],
                    id=saved["id"],
                )
                self.assertEqual(restored["draft"], saved)
                matched = self.crew_message(ws, type="text", text="Company online")
                self.assertEqual(matched["company"]["link"], "online")
                refusal = self.crew_message(ws, type="text", text="HOME REVIEW " + saved["id"])
                self.assertIn("remains local", refusal["text"])
                self.assertIsNone(refusal["action_id"])
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM tasks").fetchone())

    def test_competing_private_crew_link_preserves_the_active_session(self):
        from websockets.exceptions import ConnectionClosedError
        from websockets.sync.client import connect

        with self.crew_voice_process() as (_, origin, token):
            with connect(origin.replace("http:", "ws:") + "/session", origin=origin, proxy=None) as ws:
                ws.send(json.dumps({"token": token}))
                self.assertEqual(json.loads(ws.recv(timeout=3))["type"], "ready")
                self.crew_message(ws, type="text", text="Company on habitat")
                online = self.crew_message(ws, type="text", text="Company online")
                private = self.crew_message(
                    ws,
                    type="home-drafts",
                    operation="save",
                    scope=online["company"]["scope"],
                    payload={"to": "home@example.test", "subject": "First profile", "body": "Private draft."},
                )["draft"]
                with self.crew_voice_process() as (_, second_origin, second_token):
                    with connect(
                        second_origin.replace("http:", "ws:") + "/session", origin=second_origin, proxy=None
                    ) as second:
                        second.send(json.dumps({"token": second_token}))
                        with self.assertRaises(ConnectionClosedError) as occupied:
                            second.recv(timeout=3)
                        self.assertEqual(occupied.exception.rcvd.code, 1013)
                other_path = self.path.parent / "other"
                other = Store(other_path / "pilot.sqlite3")
                other.register_local("crew-other", "UTC")
                with self.crew_voice_process(other_path, "crew-other") as (_, other_origin, other_token):
                    with connect(
                        other_origin.replace("http:", "ws:") + "/session", origin=other_origin, proxy=None
                    ) as second:
                        second.send(json.dumps({"token": other_token}))
                        self.assertEqual(json.loads(second.recv(timeout=3))["type"], "ready")
                        active = self.crew_message(second, type="text", text="Company on habitat")
                        rejected = self.crew_message(
                            second,
                            type="home-drafts",
                            operation="read",
                            scope=active["company"]["scope"],
                            id=private["id"],
                        )
                        self.assertEqual(rejected["code"], "home-draft-unavailable")
                        self.assertNotIn("draft", rejected)
                status = self.crew_message(ws, type="text", text="Company status")
                self.assertEqual(status["company"]["link"], "online")
                self.assertEqual(status["company"]["scope"], online["company"]["scope"])

    def test_crew_torn_wal_recovers_last_committed_draft_and_pending_mute(self):
        from imperium.pilot.crew_mute import publish_request, read_request, request_path
        from websockets.sync.client import connect

        wal_path = self.path.with_name(self.path.name + "-wal")
        original = {"to": "home@example.test", "subject": "Habitat", "body": "We can write again soon."}
        edited = {**original, "body": "We can write again tomorrow.\nTalk then."}
        edit_request = secrets.token_hex(12)
        with self.crew_voice_process() as (process, origin, token):
            with connect(origin.replace("http:", "ws:") + "/session", origin=origin, proxy=None) as ws:
                ws.send(json.dumps({"token": token}))
                self.assertEqual(json.loads(ws.recv(timeout=3))["type"], "ready")
                self.crew_message(ws, type="text", text="Company on habitat")
                online = self.crew_message(ws, type="text", text="Company online")
                scope = online["company"]["scope"]
                with self.store.read_db() as reader:
                    # Pin the WAL lineage before either edit. SQLite can otherwise
                    # checkpoint and reset the file between browser requests.
                    reader.execute("SELECT COUNT(*) FROM home_drafts").fetchone()
                    saved = self.crew_message(
                        ws, type="home-drafts", operation="save", scope=scope, payload=original
                    )["draft"]
                    original_wal = wal_path.read_bytes()
                    update = {
                        "request": edit_request,
                        "type": "home-drafts",
                        "operation": "update",
                        "id": saved["id"],
                        "version": saved["version"],
                        "payload": edited,
                    }
                    changed = self.crew_message(
                        ws,
                        scope=scope,
                        **update,
                    )["draft"]
                    self.assertNotEqual(saved["version"], changed["version"])
                    with self.store.db() as writer:
                        writer.execute("BEGIN IMMEDIATE")
                        self.assertEqual(writer.execute("PRAGMA synchronous").fetchone()[0], 2)
                        database = self.path.read_bytes()
                        wal = wal_path.read_bytes()
                        self.assertGreater(len(wal), len(original_wal))
                        self.assertTrue(wal.startswith(original_wal))
                        page_size = int.from_bytes(wal[8:12], "big")
                        frame_size = page_size + 24
                        self.assertEqual((len(wal) - 32) % frame_size, 0)
                        commit_frame = len(wal) - frame_size
                        self.assertGreaterEqual(commit_frame, len(original_wal))
                        self.assertGreater(int.from_bytes(wal[commit_frame + 4 : commit_frame + 8], "big"), 0)
                        publish_request(request_path(self.path))
                        control = read_request(request_path(self.path))
                        self.assertIsNotNone(control)
                        stopped = json.loads(ws.recv(timeout=3))
                        self.assertEqual(stopped, {"type": "priority-stop", "control": control})
                        # Preserve the pending signal without letting the live
                        # browser journal it or finish its normal shutdown.
                        process.kill()
                        process.wait(timeout=5)

        for image, frames, expected in (
            ("full", wal, changed),
            ("torn", wal[: commit_frame + 24 + page_size // 2], saved),
        ):
            with self.subTest(image=image):
                profile = self.path.parent / image
                profile.mkdir()
                restored_db = profile / self.path.name
                restored_db.write_bytes(database)
                (profile / wal_path.name).write_bytes(frames)
                request_path(restored_db).write_bytes(control.encode("ascii"))
                with self.crew_voice_process(profile) as (_, origin, token):
                    with connect(
                        origin.replace("http:", "ws:") + "/session", origin=origin, proxy=None
                    ) as ws:
                        ws.send(json.dumps({"token": token}))
                        ready = json.loads(ws.recv(timeout=3))
                        self.assertEqual(ready["type"], "ready")
                        self.assertEqual(ready["company"]["link"], "unknown")
                        self.assertEqual(ready["priority_pending"], control)
                        ws.send(json.dumps({"type": "text", "text": "Resume company"}))
                        muted = json.loads(ws.recv(timeout=3))
                        self.assertEqual(muted["type"], "context-changed")
                        self.assertEqual(muted["control"], control)
                        self.assertTrue(muted["company"]["muted"])
                        ws.send(json.dumps({"type": "priority-received", "control": control}))
                        status = self.crew_message(ws, type="text", text="Company status")
                        self.assertTrue(status["company"]["muted"])
                        resumed = self.crew_message(ws, type="text", text="Resume company")
                        self.assertFalse(resumed["company"]["muted"])
                        draft = self.crew_message(
                            ws,
                            type="home-drafts",
                            operation="read",
                            scope=resumed["company"]["scope"],
                            id=saved["id"],
                        )
                        self.assertEqual(draft["draft"], expected)
                        retried = self.crew_message(ws, scope=resumed["company"]["scope"], **update)
                        self.assertEqual(retried["draft"], changed)
                        reconnected = self.crew_message(ws, type="text", text="Company online")
                        self.assertEqual(reconnected["company"]["link"], "online")
                with Store(restored_db).db() as db:
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM home_drafts").fetchone()[0], 1)
                    self.assertIsNone(db.execute("SELECT 1 FROM tasks").fetchone())

    def test_local_identity_has_no_carrier_routes_or_dispatch_permission(self):
        account_id = "crew-habitat"
        self.store.register_local(account_id, "UTC")
        account = self.store.account(account_id)
        self.assertEqual((account["enabled"], account["provisioned"], account["owner"]), (1, 0, ""))
        self.assertEqual(account["timezone"], "America/Chicago")
        self.store.set_provisioned(account_id, verified=True)
        self.assertFalse(self.store.account(account_id)["provisioned"])
        self.assertEqual(self.store.receive(account_id, "sms", "hello"), "refused")
        self.assertEqual(self.store.history(account_id), [])
        with self.assertRaisesRegex(ValueError, "phone-profile-required"):
            self.store.begin_link(account_id)
        with self.assertRaisesRegex(ValueError, "crew-profile-has-no-dispatch"):
            self.store.grant(account_id, "gmail.send", {}, self.store.clock() + 900)
        with self.assertRaisesRegex(ValueError, "crew-profile-has-no-dispatch"):
            self.store.enqueue(account_id, "sms", {"body": "local text"}, "invalid")
        with self.assertRaisesRegex(ValueError, "crew-profile-database-mismatch"):
            self.store.register_local("crew-other", "UTC")
        with self.assertRaisesRegex(ValueError, "crew-profile-database-mismatch"):
            self.store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "UTC")
        pilot = Pilot(self.store, reasoner=None, sms_adapter=None)
        self.assertEqual(Application(pilot).routes, {})
        self.assertIsNone(self.store.claim())

    def test_local_crew_can_resume_a_home_draft_without_enabling_send(self):
        from imperium.pilot.google import CAPABILITIES
        from imperium.pilot.presence import inspect

        model = Model()
        # Even a misconfigured model and connected capability catalogue
        # cannot grant this profile a messaging or action route.
        model.plan = {"reply": "Sent it.", "action": {"name": "gmail.send", "arguments": {}}}
        pilot = Pilot(
            self.store, reasoner=model, sms_adapter=None, capabilities=CAPABILITIES, daily_model_calls=20
        )
        account_id = "crew-habitat"
        voice = LocalVoiceSession(pilot, account_id)
        self.addCleanup(voice.close)

        def turn(text):
            return voice.generate(text, *voice.begin(text))

        self.assertIsNone(turn("Could you send a note?")["action_id"])
        self.assertEqual(model.contexts[-1]["capabilities"], {})
        turn("Company on habitat")
        turn("Company offline")
        draft = {"to": "home@example.test", "subject": "Home", "body": "Thinking of you."}
        queued = turn("HOME QUEUE " + json.dumps(draft))
        self.assertIn("Saved home draft", queued["text"])
        self.assertNotIn("HOME REVIEW", queued["text"])
        voice.close()
        pilot.store = Store(self.path)
        voice = LocalVoiceSession(pilot, account_id)
        self.addCleanup(voice.close)
        turn("Company online")
        (saved,) = inspect(pilot.store, account_id, "habitat")["drafts"]
        self.assertEqual(saved["payload"], draft)
        refused = turn("HOME REVIEW " + saved["id"])
        self.assertIn("remains local", refused["text"])
        self.assertIsNone(refused["action_id"])
        self.assertIn("stay on this device", turn("Company status")["text"])
        with pilot.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM tasks").fetchone())

    def test_local_operator_mute_survives_reopen_without_creating_work_or_text(self):
        from imperium.pilot.cli import main
        from imperium.pilot.company_controls import acknowledged_request, view
        from imperium.pilot.crew_mute import read_request, request_path
        from imperium.pilot.presence import inspect

        account = "crew-habitat"
        session = LocalVoiceSession(Pilot(self.store, reasoner=None, sms_adapter=None), account)
        self.addCleanup(session.close)
        session.generate("Company on habitat", *session.begin("Company on habitat"))
        draft = "HOME QUEUE " + json.dumps(
            {"to": "home@example.test", "subject": "Home", "body": "Thinking of you."}
        )
        session.generate(draft, *session.begin(draft))
        saved = inspect(self.store, account, "habitat")["drafts"]
        self.assertEqual(len(saved), 1)
        before = self.store.history(account)
        original_scope = session.context_generation()
        config = self.path.parent / "crew-config.json"
        config.write_text(
            json.dumps({"version": 1, "state_directory": str(self.path.parent)}), encoding="utf-8"
        )
        command = ["--config", str(config), "company-priority-mute", account]
        for _ in range(2):
            output = io.StringIO()
            with patch("sys.stdout", output):
                self.assertEqual(main(command), 0)
            self.assertEqual(json.loads(output.getvalue()), {"muted": True, "scope": original_scope + 1})
        persisted = Store(self.path)
        request = read_request(request_path(self.path))
        self.assertIsNotNone(request)
        with persisted.db() as db:
            self.assertEqual(acknowledged_request(db, account), request)
        self.assertTrue(view(persisted, account)["muted"])
        self.assertEqual(persisted.history(account), before)
        self.assertEqual(inspect(persisted, account, "habitat")["drafts"], saved)
        self.assertIsNone(persisted.claim())

        session.generate("Company off", *session.begin("Company off"))
        self.assertTrue(view(persisted, account)["muted"])
        session.generate("Company on habitat", *session.begin("Company on habitat"))
        self.assertTrue(view(persisted, account)["muted"])
        session.generate("Resume company", *session.begin("Resume company"))
        with persisted.db() as db:
            self.assertEqual(acknowledged_request(db, account), request)
        self.assertFalse(view(persisted, account)["muted"])

    def test_pending_operator_mute_blocks_private_draft_reads_and_writes(self):
        from imperium.pilot.company_controls import settle_local_crew_mute, view
        from imperium.pilot.crew_mute import publish_request, request_path
        from imperium.pilot.presence import browser_home_drafts

        account = "crew-habitat"
        session = LocalVoiceSession(Pilot(self.store, reasoner=None, sms_adapter=None), account)
        self.addCleanup(session.close)
        session.generate("Company on habitat", *session.begin("Company on habitat"))
        payload = {"to": "home@example.test", "subject": "Home", "body": "Thinking of you."}

        def draft_operation(name, request, **fields):
            command = {
                "type": "home-drafts",
                "operation": name,
                "scope": session.context_generation(),
                "request": request * 24,
            } | fields
            return browser_home_drafts(self.store, account, command, session._valid)

        saved = draft_operation("save", "a", payload=payload)["draft"]
        revised = payload | {"body": "We are all thinking of you."}
        publish_request(request_path(self.path))
        self.assertFalse(view(self.store, account)["muted"])
        operations = (
            ("list", "b", {"offset": 0}),
            ("read", "c", {"id": saved["id"]}),
            ("save", "d", {"payload": revised}),
            ("update", "e", {"id": saved["id"], "version": saved["version"], "payload": revised}),
        )
        for operation, request, fields in operations:
            with self.subTest(operation=operation):
                with self.assertRaisesRegex(ValueError, "home-priority-mute-pending"):
                    draft_operation(operation, request, **fields)
        settle_local_crew_mute(self.store, account)
        with self.assertRaisesRegex(ValueError, "home-context-changed"):
            draft_operation("read", "f", id=saved["id"])
        session.generate("Resume company", *session.begin("Resume company"))
        self.assertEqual(draft_operation("read", "f", id=saved["id"])["draft"], saved)
        self.assertEqual(len(draft_operation("list", "b", offset=0)["drafts"]), 1)
        update = draft_operation("update", "e", id=saved["id"], version=saved["version"], payload=revised)
        self.assertEqual(update["draft"]["payload"], revised)
        self.assertIsNone(self.store.claim())

    def test_browser_withholds_a_draft_snapshot_when_an_operator_mutes_mid_request(self):
        from imperium.pilot import presence
        from imperium.pilot.crew_mute import publish_request, read_request, request_path
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        account = "crew-habitat"
        pilot = Pilot(self.store, reasoner=None, sms_adapter=None)
        session = LocalVoiceSession(pilot, account)
        self.addCleanup(session.close)
        session.generate("Company on habitat", *session.begin("Company on habitat"))
        payload = {"to": "home@example.test", "subject": "Private", "body": "Thinking of you."}
        draft_command = {
            "type": "home-drafts",
            "scope": session.context_generation(),
            "request": "a" * 24,
        }
        operation = presence.browser_home_drafts
        saved = operation(
            self.store, account, draft_command | {"operation": "save", "payload": payload}, session._valid
        )["draft"]
        session.close()
        signal = request_path(self.path)

        def publish_after_read(*args):
            snapshot = operation(*args)
            publish_request(signal)
            return snapshot

        lab = BrowserVoiceLab(pilot, account, port=0, lifetime=30)
        with (
            patch.object(presence, "browser_home_drafts", publish_after_read),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:
                    ws.send(json.dumps({"token": lab.token}))
                    self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "ready")
                    ws.send(json.dumps(draft_command | {"operation": "read", "id": saved["id"]}))
                    notices = {}
                    for _ in range(4):
                        message = json.loads(ws.recv(timeout=2))
                        self.assertNotIn("draft", message)
                        self.assertNotIn(payload["body"], json.dumps(message))
                        notices[message["type"]] = message
                        if {"priority-stop", "context-changed"} <= notices.keys():
                            break
                    self.assertTrue(notices["context-changed"]["company"]["muted"])
                    self.assertEqual(notices["context-changed"]["control"], read_request(signal))
                    self.assertEqual(notices["priority-stop"]["control"], read_request(signal))
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))
        self.assertEqual(presence.inspect(self.store, account, "habitat")["drafts"][0]["payload"], payload)
        self.assertIsNone(self.store.claim())

    def test_armed_operator_command_requires_enter(self):
        from imperium.pilot.cli import main
        from imperium.pilot.company_controls import view

        account = "crew-habitat"
        session = LocalVoiceSession(Pilot(self.store, reasoner=None, sms_adapter=None), account)
        self.addCleanup(session.close)
        session.generate("Company on habitat", *session.begin("Company on habitat"))
        config = self.path.parent / "crew-config.json"
        config.write_text(
            json.dumps({"version": 1, "state_directory": str(self.path.parent)}), encoding="utf-8"
        )
        command = ["--config", str(config), "company-priority-mute", account, "--arm"]
        for closed_input in ("", "stop\n"):
            output = io.StringIO()
            with (
                patch("sys.stdout", output),
                patch("sys.stderr", io.StringIO()),
                patch("sys.stdin", io.StringIO(closed_input)),
            ):
                self.assertEqual(main(command), 2)
            self.assertEqual(json.loads(output.getvalue()), {"armed": True})
            self.assertFalse(view(self.store, account)["muted"])

        output = io.StringIO()
        with patch("sys.stdout", output), patch("sys.stdin", io.StringIO("\n")):
            self.assertEqual(main(command), 0)
        ready, result = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(ready, {"armed": True})
        self.assertTrue(result["muted"])
        self.assertTrue(view(self.store, account)["muted"])

    def test_operator_can_mute_a_fresh_local_crew_profile(self):
        from imperium.pilot.cli import main
        from imperium.pilot.company_controls import view

        account = "crew-habitat"
        config = self.path.parent / "crew-config.json"
        config.write_text(
            json.dumps({"version": 1, "state_directory": str(self.path.parent)}), encoding="utf-8"
        )
        command = ["--config", str(config), "company-priority-mute", account]
        for _ in range(2):
            output = io.StringIO()
            with patch("sys.stdout", output):
                self.assertEqual(main(command), 0)
            self.assertEqual(json.loads(output.getvalue()), {"muted": True, "scope": 1})
        reopened = Store(self.path)
        company = view(reopened, account)
        self.assertFalse(company["active"])
        self.assertTrue(company["muted"])
        self.assertEqual(reopened.history(account), [])
        self.assertIsNone(reopened.claim())
        session = LocalVoiceSession(Pilot(reopened, reasoner=None, sms_adapter=None), account)
        self.addCleanup(session.close)
        text = "Resume company"
        reply = session.generate(text, *session.begin(text))
        self.assertIn("Media controls are available again", reply["text"])
        self.assertFalse(view(reopened, account)["active"])
        self.assertFalse(view(reopened, account).get("muted", False))

    def test_operator_control_requires_an_enabled_local_crew_profile(self):
        from imperium.pilot.company_controls import validate_local_crew

        validate_local_crew(self.store, "crew-habitat")
        with self.assertRaisesRegex(ValueError, "crew-profile-required"):
            validate_local_crew(self.store, "missing")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id='crew-habitat'")
        with self.assertRaisesRegex(ValueError, "crew-profile-required"):
            validate_local_crew(self.store, "crew-habitat")
        connected = Store(self.path.parent / "connected.sqlite3")
        connected.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "UTC")
        connected.set_provisioned("owner", verified=True)
        with connected.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        with self.assertRaisesRegex(ValueError, "crew-profile-required"):
            validate_local_crew(connected, "owner")

    def test_idle_browser_observes_request_before_a_blocked_journal_can_commit(self):
        from imperium.pilot.company_controls import view
        from imperium.pilot import crew_mute
        from imperium.pilot.crew_mute import publish_request, request_path
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        account = "crew-habitat"
        pilot = Pilot(self.store, reasoner=None, sms_adapter=None)
        lab = BrowserVoiceLab(pilot, account, port=0, lifetime=30)
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:
                    ws.send(json.dumps({"token": lab.token}))
                    ready = json.loads(ws.recv(timeout=2))
                    self.assertEqual(ready["type"], "ready")
                    self.assertFalse(ready["company"]["active"])
                    original = view(self.store, account)
                    with self.store.db() as writer:
                        writer.execute("BEGIN IMMEDIATE")
                        publish_request(request_path(self.path))
                        stopped = json.loads(ws.recv(timeout=2))
                        self.assertEqual(stopped["type"], "priority-stop")
                        self.assertEqual(view(self.store, account), original)
                        ws.send(json.dumps({"type": "text", "text": "Resume company"}))
                        signal = request_path(self.path)
                        held_reader = (
                            crew_mute._signal_handle(signal, crew_mute._GENERIC_READ)
                            if sys.platform == "win32"
                            else nullcontext()
                        )
                        with held_reader:
                            publish_request(signal)
                            latest = json.loads(ws.recv(timeout=2))
                        self.assertEqual(latest["type"], "priority-stop")
                        self.assertNotEqual(stopped["control"], latest["control"])
                    message = json.loads(ws.recv(timeout=2))
                    self.assertEqual(message["type"], "context-changed")
                    self.assertFalse(message["company"]["active"])
                    self.assertTrue(message["company"]["muted"])
                    self.assertEqual(message["company"]["scope"], original["scope"] + 1)
                    self.assertEqual(message["control"], latest["control"])
                    ws.send(json.dumps({"type": "priority-received", "control": stopped["control"]}))
                    ws.send(json.dumps({"type": "text", "text": "Resume company"}))
                    ws.send(json.dumps({"type": "priority-received", "control": latest["control"]}))
                    ws.send(json.dumps({"type": "text", "text": "Company status"}))
                    self.assertEqual(json.loads(ws.recv(timeout=2))["text"], "Company status")
                    self.assertTrue(json.loads(ws.recv(timeout=2))["company"]["muted"])
                    self.assertIsNone(self.store.claim())
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))

    def test_crew_repeated_operator_mute_rejects_resume_before_its_browser_receipt(self):
        from imperium.pilot import local_voice
        from imperium.pilot.company_controls import settle_local_crew_mute, view
        from imperium.pilot.crew_mute import publish_request, read_request, request_path
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        account = "crew-habitat"
        signal = request_path(self.path)
        publish_request(signal)
        first, initial = settle_local_crew_mute(self.store, account)
        hold_watcher = threading.Event()

        def read_with_delay(path):
            if hold_watcher.is_set() and threading.current_thread().name == "vance-crew-priority":
                return first
            return read_request(path)

        lab = BrowserVoiceLab(
            Pilot(self.store, reasoner=None, sms_adapter=None), account, port=0, lifetime=30
        )
        with (
            patch.object(local_voice, "read_request", read_with_delay),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:
                    ws.send(json.dumps({"token": lab.token}))
                    ready = json.loads(ws.recv(timeout=2))
                    self.assertTrue(ready["company"]["muted"])
                    self.assertNotIn("priority_pending", ready)
                    hold_watcher.set()
                    publish_request(signal)
                    latest, repeated = settle_local_crew_mute(self.store, account)
                    self.assertNotEqual(latest, first)
                    self.assertEqual(repeated, initial)

                    ws.send(json.dumps({"type": "text", "text": "Resume company", "request": "1" * 24}))
                    refused = json.loads(ws.recv(timeout=2))
                    if refused["type"] == "turn":
                        refused = json.loads(ws.recv(timeout=2))
                    self.assertTrue(view(self.store, account).get("muted", False))
                    self.assertEqual(refused["type"], "error")
                    self.assertEqual(refused["code"], "voice-priority-mute-pending")
                    self.assertEqual(self.store.history(account), [])

                    hold_watcher.clear()
                    stopped, saved = (json.loads(ws.recv(timeout=2)) for _ in range(2))
                    self.assertEqual(stopped, {"type": "priority-stop", "control": latest})
                    self.assertEqual(saved["type"], "context-changed")
                    self.assertEqual(saved["control"], latest)
                    self.assertTrue(saved["company"]["muted"])
                    ws.send(json.dumps({"type": "priority-received", "control": latest}))
                    ws.send(json.dumps({"type": "text", "text": "Resume company", "request": "2" * 24}))
                    resumed, reply = (json.loads(ws.recv(timeout=2)) for _ in range(2))
                    self.assertEqual(resumed["type"], "turn")
                    self.assertEqual(reply["type"], "reply")
                    self.assertFalse(reply["company"].get("muted", False))
                    self.assertIsNone(self.store.claim())
            finally:
                hold_watcher.clear()
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))

    def test_crew_mute_published_during_resume_rolls_back_the_turn(self):
        from imperium.pilot import revisions
        from imperium.pilot.company_controls import settle_local_crew_mute, view
        from imperium.pilot.crew_mute import publish_request, request_path

        account = "crew-habitat"
        signal = request_path(self.path)
        publish_request(signal)
        _, first = settle_local_crew_mute(self.store, account)
        session = LocalVoiceSession(Pilot(self.store, reasoner=None, sms_adapter=None), account)
        self.addCleanup(session.close)
        prepare = revisions.prepare

        def publish_during_resume(*args, **kwargs):
            result = prepare(*args, **kwargs)
            publish_request(signal)
            return result

        with patch.object(revisions, "prepare", publish_during_resume):
            with self.assertRaisesRegex(ProviderError, "voice-priority-mute-pending"):
                session.begin("Resume company")
        self.assertTrue(view(self.store, account)["muted"])
        self.assertEqual(view(self.store, account)["scope"], first["scope"])
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM local_voice_turns").fetchone()[0], 0)
        settle_local_crew_mute(self.store, account)
        fresh = session.generate("Resume company", *session.begin("Resume company"))
        self.assertFalse(fresh["company"].get("muted", False))

    def test_crew_heartbeat_and_priority_notice_survive_a_locked_journal(self):
        from imperium.pilot.company_controls import view
        from imperium.pilot.crew_mute import publish_request, request_path
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        account = "crew-habitat"
        lab = BrowserVoiceLab(
            Pilot(self.store, reasoner=None, sms_adapter=None), account, port=0, lifetime=30
        )
        protocol = "vance-crew-heartbeat-v1"
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:
                    ws.send(json.dumps({"token": lab.token, "crew_heartbeat_protocol": protocol}))
                    ready = json.loads(ws.recv(timeout=2))
                    self.assertEqual(ready["type"], "ready")
                    self.assertEqual(ready["crew_heartbeat_protocol"], protocol)
                    original = view(self.store, account)
                    with self.store.db() as writer:
                        writer.execute("BEGIN IMMEDIATE")
                        publish_request(request_path(self.path))
                        notice = json.loads(ws.recv(timeout=2))
                        if notice == {"type": "crew-keepalive"}:
                            notice = json.loads(ws.recv(timeout=2))
                        self.assertEqual(notice["type"], "priority-stop")
                        self.assertEqual(json.loads(ws.recv(timeout=3)), {"type": "crew-keepalive"})
                        self.assertEqual(view(self.store, account), original)
                    receipt = json.loads(ws.recv(timeout=2))
                    if receipt == {"type": "crew-keepalive"}:
                        receipt = json.loads(ws.recv(timeout=2))
                    self.assertEqual(receipt["type"], "context-changed")
                    self.assertEqual(receipt["control"], notice["control"])
                    self.assertTrue(receipt["company"]["muted"])
                    self.assertIsNone(self.store.claim())
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))

    def test_browser_priority_mute_survives_disconnect_with_a_locked_journal(self):
        from imperium.pilot.company_controls import view
        from imperium.pilot.crew_mute import read_request, request_path
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        account = "crew-habitat"

        @contextmanager
        def browser(store):
            lab = BrowserVoiceLab(Pilot(store, reasoner=None, sms_adapter=None), account, port=0, lifetime=30)
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:
                        ws.send(json.dumps({"token": lab.token}))
                        yield lab, ws, json.loads(ws.recv(timeout=2))
                finally:
                    server.shutdown()
                    thread.join(3)
                    self.assertTrue(lab.idle.wait(3))

        original = view(self.store, account)
        with browser(self.store) as (lab, ws, ready):
            self.assertEqual(ready["type"], "ready")
            with self.store.db() as writer:
                writer.execute("BEGIN IMMEDIATE")
                control = (
                    {"type": "priority-mute"}
                    if ready.get("priority_control")
                    else {"type": "text", "text": "Priority mute"}
                )
                ws.send(json.dumps({**control, "request": "a" * 24}))
                stopped = json.loads(ws.recv(timeout=2))
                self.assertEqual(stopped["type"], "priority-stop", stopped)
                self.assertEqual(read_request(request_path(self.path)), stopped["control"])
                self.assertEqual(view(self.store, account), original)
                ws.send(json.dumps({"type": "text", "text": "Resume company"}))
                ws.close()
                self.assertTrue(lab.idle.wait(3))
                # A second journal request cannot finish while this transaction holds the writer.
                self.assertEqual(view(self.store, account), original)

        reopened = Store(self.path)
        with browser(reopened) as (_, ws, ready):
            self.assertEqual(ready["priority_pending"], stopped["control"])
            settled = json.loads(ws.recv(timeout=2))
            self.assertEqual(settled["type"], "context-changed")
            self.assertEqual(settled["control"], stopped["control"])
            self.assertTrue(settled["company"]["muted"])
            self.assertEqual(settled["company"]["scope"], original["scope"] + 1)
            ws.send(json.dumps({"type": "priority-received", "control": stopped["control"]}))
            ws.send(json.dumps({"type": "text", "text": "Company status"}))
            self.assertEqual(json.loads(ws.recv(timeout=2))["text"], "Company status")
            self.assertTrue(json.loads(ws.recv(timeout=2))["company"]["muted"])
        with reopened.db() as db:
            turns = db.execute("SELECT content FROM messages WHERE role='user'").fetchall()
            self.assertEqual([row[0] for row in turns], ["Company status"])
        self.assertIsNone(reopened.claim())


class StreamingReasonerTests(unittest.TestCase):
    def test_real_sse_and_cancellation_close_owned_socket(self):
        accepted, disconnected = threading.Event(), threading.Event()
        requests_seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                value = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests_seen.append(value)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if "block" in value["messages"][-1]["content"]:
                    self.wfile.write(b": ready\n\n")
                    self.wfile.flush()
                    accepted.set()
                    try:
                        while True:
                            self.wfile.write(b": heartbeat\n\n")
                            self.wfile.flush()
                            time.sleep(0.01)
                    except OSError:
                        disconnected.set()
                    return
                plan = json.dumps({"action": None, "reply": "Local reply."})
                for part in (plan[:16], plan[16:]):
                    self.wfile.write(
                        ("data: " + json.dumps({"choices": [{"delta": {"content": part}}]}) + "\n\n").encode()
                    )
                self.wfile.write(
                    b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"total_tokens":9}}\n\n'
                )
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        reasoner = ChatReasoner(f"http://127.0.0.1:{server.server_port}/v1/chat/completions", "test")
        self.addCleanup(reasoner.close)
        context = dict(memories=[], capabilities={}, now="2026-11-16T00:00:00Z", timezone="America/Chicago")
        plan, usage = reasoner.respond(
            history=[{"role": "user", "content": "hi"}], cancellation=Cancellation(), **context
        )
        self.assertEqual(plan["reply"], "Local reply.")
        self.assertEqual(usage["total_tokens"], 9)
        token, errors = Cancellation(), []

        def run():
            try:
                reasoner.respond(
                    history=[{"role": "user", "content": "block"}], cancellation=token, **context
                )
            except ProviderError as error:
                errors.append(error.code)

        worker = threading.Thread(target=run)
        worker.start()
        self.assertTrue(accepted.wait(2))
        started = time.perf_counter()
        token.cancel()
        worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertLess(time.perf_counter() - started, 1)
        self.assertTrue(disconnected.wait(2))
        self.assertEqual(errors, ["voice-turn-interrupted"])
        self.assertEqual(len(requests_seen), 2)
        self.assertTrue(all(r["stream"] for r in requests_seen))


if __name__ == "__main__":
    unittest.main()
