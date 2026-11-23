"""Inference proof generations, expiry and shared-channel queue behavior; no real model."""

import hashlib
from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.model_readiness import InferenceReadiness, guard, synthetic_probe
from imperium.pilot.reasoning import STARTUP_PROBE_SECONDS, ChatReasoner
from imperium.pilot.store import Store


class ProofTests(unittest.TestCase):
    def test_application_build_preserves_explicit_template_settings_without_network(self):
        from imperium.pilot.config import build

        for mode, thinking in (("separate", None), ("first-only", False)):
            with (
                self.subTest(mode=mode),
                TemporaryDirectory() as directory,
                patch("requests.Session.send", side_effect=AssertionError("unexpected network")),
            ):
                pilot = build(
                    {
                        "state_directory": directory,
                        "reasoning": {
                            "endpoint": "http://127.0.0.1:8089/v1/chat/completions",
                            "model": "fixture",
                            "system_message_mode": mode,
                            "local_thinking": thinking,
                        },
                    }
                )
                try:
                    self.assertEqual(pilot.reasoner.system_message_mode, mode)
                    self.assertIs(pilot.reasoner.local_thinking, thinking)
                finally:
                    pilot.reasoner.close()

    def test_inference_probe_uses_the_configured_template_mode(self):
        config = {
            "reasoning": {
                "endpoint": "http://127.0.0.1:8089/v1/chat/completions",
                "model": "fixture",
                "system_message_mode": "first-only",
                "local_thinking": False,
            }
        }
        with patch("imperium.pilot.model_readiness.ChatReasoner") as adapter:
            adapter.return_value.respond.return_value = (
                {"action": None, "reply": "Fixture acknowledgment."},
                {"total_tokens": 7},
            )
            from imperium.pilot.reasoning import Cancellation

            result = synthetic_probe(config, "fixture-key", Cancellation())
            self.assertEqual(adapter.call_args.kwargs["system_message_mode"], "first-only")
            self.assertIs(adapter.call_args.kwargs["local_thinking"], False)
            self.assertEqual(adapter.call_args.kwargs["timeout"], STARTUP_PROBE_SECONDS)
            self.assertIs(adapter.call_args.kwargs["_startup_probe"], True)
            self.assertEqual(result["tokens"], 7)
            adapter.return_value.close.assert_called_once()

    def test_managed_catalog_matches_startup_and_fences_disconnected_provider_on_wire(self):
        from cryptography.fernet import Fernet

        from imperium.pilot.config import build
        from test_pilot_reasoning import Response, Session

        for google_configured in (False, True):
            with (
                self.subTest(google_configured=google_configured),
                TemporaryDirectory() as directory,
                patch.dict(
                    os.environ,
                    {
                        "VANCE_MANAGED_MODEL_INSTANCE": "a" * 32,
                        "VANCE_LOCAL_MODEL_KEY": "b" * 32,
                        "VANCE_TEST_CATALOG_KEY": Fernet.generate_key().decode(),
                    },
                ),
            ):
                config = {
                    "state_directory": directory,
                    "reasoning": {
                        "endpoint": "http://127.0.0.1:8089/v1/chat/completions",
                        "model": "fixture",
                        "api_key_env": "VANCE_LOCAL_MODEL_KEY",
                        "local_runtime": {"executable": "fixture-owned-runtime"},
                    },
                }
                if google_configured:
                    config["google"] = {"encryption_key_env": "VANCE_TEST_CATALOG_KEY"}
                pilot = build(config)
                self.addCleanup(pilot.close)
                with patch("imperium.pilot.model_readiness.ChatReasoner") as startup_adapter:
                    startup_adapter.return_value.respond.return_value = (
                        {"action": None, "reply": "Ready."},
                        {},
                    )
                    from imperium.pilot.reasoning import Cancellation

                    synthetic_probe(config, "b" * 32, Cancellation())
                startup = startup_adapter.return_value.respond.call_args.kwargs["capabilities"]
                actual = pilot.reasoning_context("disconnected-owner")
                self.assertEqual(actual["catalog_capabilities"], startup)
                self.assertEqual("gmail.send" in startup, google_configured)
                self.assertNotIn("gmail.send", actual["capabilities"])

                adapter = Session(Response())
                reasoner = ChatReasoner(
                    "http://127.0.0.1:8089/v1/chat/completions", "fixture", session=adapter
                )
                args = {
                    "history": [{"role": "user", "content": "Please remind me later."}],
                    "memories": [],
                    "now": "2026-11-19T12:00:00Z",
                    "timezone": "America/Chicago",
                }
                reasoner.respond(**args, capabilities=startup)
                reasoner.respond(**args, **actual)
                before, after = [call[1]["json"] for call in adapter.calls]
                self.assertEqual(before["messages"][0], after["messages"][0])
                self.assertNotIn("gmail.send", json.dumps(after["response_format"]))
                self.assertNotIn("calendar.plan", json.dumps(after["response_format"]))
                self.assertEqual(before == after, not google_configured)
                reasoner.respond(**args, capabilities=actual["capabilities"])
                previous = adapter.calls[-1][1]["json"]
                self.assertEqual(after["response_format"], previous["response_format"])
                if google_configured:
                    self.assertTrue(
                        any("Host planning constraints" in msg["content"] for msg in after["messages"])
                    )
                    adapter.response = Response(
                        {"action": {"name": "gmail.send", "arguments": {}}, "reply": ""}
                    )
                    with self.assertRaises(ProviderError):
                        reasoner.respond(**args, **actual)

    def test_startup_budget_requires_authenticated_owned_loopback(self):
        endpoint = "http://127.0.0.1:8089/v1/chat/completions"
        with self.assertRaisesRegex(ValueError, "invalid-reasoning-configuration"):
            ChatReasoner(endpoint, "fixture", api_key="fixture-key", timeout=61)
        for candidate, key in (
            ("https://provider.example.test/v1/chat/completions", "fixture-key"),
            ("http://localhost:8089/v1/chat/completions", "fixture-key"),
            (endpoint, None),
        ):
            with self.subTest(endpoint=candidate, authenticated=bool(key)):
                with self.assertRaisesRegex(ValueError, "startup-probe-requires-owned-loopback"):
                    ChatReasoner(candidate, "fixture", api_key=key, timeout=170, _startup_probe=True)
        reasoner = ChatReasoner(endpoint, "fixture", api_key="fixture-key", timeout=170, _startup_probe=True)
        self.addCleanup(reasoner.close)
        self.assertEqual(reasoner.timeout, 170)

    def test_managed_stop_before_first_health_tick_clears_proof_and_services(self):
        from imperium.pilot.supervision import supervise, runtime_status
        from test_pilot_model_runtime import configuration

        @contextmanager
        def stopped():
            event = threading.Event()
            event.set()
            yield event

        with TemporaryDirectory() as directory:
            config = configuration()
            config["state_directory"] = directory
            with (
                patch("imperium.pilot.supervision.read_config", return_value=config),
                patch("imperium.pilot.supervision.stop_event", stopped),
                patch.dict(os.environ, {"VANCE_LOCAL_MODEL_KEY": "a" * 32}),
            ):
                self.assertEqual(supervise(str(Path(directory) / "fixture.json")), 0)
            status = runtime_status(Path(directory) / "runtime")
            self.assertEqual(status["state"], "stopped")
            self.assertFalse(status["health"]["model"])
            proof = json.loads((Path(directory) / "runtime/model-ready.json").read_text(encoding="utf-8"))
            self.assertFalse(proof["ready"])

    def test_probe_must_complete_before_ready_and_old_identity_cannot_publish(self):
        entered, release = threading.Event(), threading.Event()
        calls = []

        def probe(token):
            calls.append(token)
            if len(calls) == 1:
                entered.set()
                release.wait(2)
            return {"latency_ms": 1.0}

        gate = InferenceReadiness(probe)
        self.addCleanup(gate.close)
        first, second = object(), object()
        self.assertFalse(gate.tick(first, True)["ready"])
        self.assertTrue(entered.wait(1))
        old_thread = gate.thread
        self.assertFalse(gate.tick(second, True)["ready"])
        self.assertEqual(len(calls), 1)  # A stuck old probe cannot grow a queue.
        release.set()
        old_thread.join(2)
        self.assertFalse(gate.tick(second, True)["ready"])
        gate.thread.join(2)
        self.assertTrue(gate.tick(second, True)["ready"])
        self.assertEqual(len(calls), 2)

    def test_resume_and_transport_loss_invalidate_completed_proof(self):
        mono, wall = [0.0], [100.0]
        gate = InferenceReadiness(lambda token: {}, clock=lambda: mono[0], wall=lambda: wall[0])
        self.addCleanup(gate.close)
        child = object()
        gate.tick(child, True)
        gate.thread.join(2)
        before = gate.tick(child, True)
        self.assertTrue(before["ready"])
        wall[0] += 30
        self.assertFalse(gate.tick(child, True)["ready"])
        gate.thread.join(2)
        resumed = gate.tick(child, True)
        self.assertTrue(resumed["ready"])
        self.assertGreater(resumed["generation"], before["generation"])
        lost = gate.tick(child, False)
        self.assertFalse(lost["ready"])
        self.assertGreater(lost["generation"], resumed["generation"])

    def test_failures_are_bounded_and_close_drops_late_success(self):
        def failed(token):
            raise ProviderError("readiness-unavailable")

        gate = InferenceReadiness(failed)
        child = object()
        gate.tick(child, True)
        gate.thread.join(2)
        result = gate.tick(child, True)
        self.assertEqual((result["state"], result["attempts"]), ("failed", 1))
        old_thread = gate.thread
        gate.tick(child, True)
        self.assertIs(gate.thread, old_thread)
        gate.close()
        self.assertFalse(gate.tick(child, True)["ready"])

    def test_completed_reply_requires_the_same_verified_inference_generation(self):
        from test_pilot_reasoning import CAPABILITIES, Response, Session

        for transition in ("heartbeat", "transport-loss", "replacement"):
            with (
                self.subTest(transition=transition),
                TemporaryDirectory() as directory,
                patch.dict(os.environ, {"VANCE_MANAGED_MODEL_INSTANCE": "a" * 32}),
            ):
                path = Path(directory) / "runtime/model-ready.json"
                path.parent.mkdir()
                gate = InferenceReadiness(lambda token: {})
                self.addCleanup(gate.close)
                child = object()
                key = "fixture-key"

                def publish_ready(identity):
                    gate.tick(identity, True)
                    gate.thread.join(2)
                    snapshot = gate.tick(identity, True)
                    self.assertTrue(snapshot["ready"])
                    proof = gate.proof("a" * 32, key, snapshot)
                    path.write_text(json.dumps(proof), encoding="utf-8")

                publish_ready(child)
                plan = {
                    "reply": "I'll check your calendar.",
                    "action": {"name": "calendar.availability", "arguments": {"start": "Friday"}},
                }
                response = Response(plan)
                session = Session(response)
                reasoner = ChatReasoner(
                    "http://127.0.0.1:8089/v1/chat/completions",
                    "fixture",
                    session=session,
                    readiness=guard({"state_directory": directory}, key),
                )

                def finish_response(chunk_size):
                    yield response.raw[:10]
                    if transition == "transport-loss":
                        self.assertFalse(gate.tick(child, False)["ready"])
                    publish_ready(object() if transition == "replacement" else child)
                    self.assertTrue(reasoner.ready())
                    yield response.raw[10:]

                context = dict(
                    history=[{"role": "user", "content": "Check Friday for me."}],
                    memories=[],
                    capabilities=CAPABILITIES,
                    now="2026-11-19T12:00:00Z",
                    timezone="UTC",
                )
                with patch.object(response, "iter_content", side_effect=finish_response):
                    if transition == "heartbeat":
                        self.assertEqual(reasoner.respond(**context)[0], plan)
                    else:
                        with self.assertRaises(ProviderError) as error:
                            reasoner.respond(**context)
                        self.assertEqual(error.exception.code, "reasoning-not-ready")
                        self.assertTrue(error.exception.retryable)
                self.assertTrue(response.closed)
                self.assertEqual(len(session.calls), 1)
                self.assertEqual(reasoner.respond(**context)[0], plan)
                self.assertEqual(len(session.calls), 2)

    def test_same_model_after_health_loss_waits_for_idle_before_new_probe(self):
        checked, idle = threading.Event(), threading.Event()
        calls = []

        def probe(token):
            calls.append(idle.is_set())
            return {"tokens": 7}

        def slot_idle():
            checked.set()
            return idle.is_set()

        gate = InferenceReadiness(probe, slot_idle=slot_idle)
        self.addCleanup(gate.close)
        child = object()
        gate.tick(child, True)
        gate.thread.join(2)
        self.assertTrue(gate.tick(child, True)["ready"])
        self.assertFalse(checked.is_set())
        self.assertFalse(gate.tick(child, False)["ready"])
        gate.tick(child, True)
        self.assertTrue(checked.wait(2))
        result = gate.tick(child, True)
        self.assertEqual((result["state"], result["attempts"]), ("waiting-for-model-slot", 0))
        self.assertEqual(calls, [False])
        idle.set()
        gate.thread.join(2)
        self.assertTrue(gate.tick(child, True)["ready"])
        self.assertEqual(calls, [False, True])

    def test_unproven_slot_fails_without_new_inference(self):
        calls = []
        gate = InferenceReadiness(lambda token: calls.append(token) or {}, slot_idle=lambda: False)
        self.addCleanup(gate.close)
        child = object()
        gate.tick(child, True)
        gate.thread.join(2)
        gate.tick(child, False)
        with patch("imperium.pilot.model_readiness.SLOT_WAIT_SECONDS", 0.05):
            gate.tick(child, True)
            gate.thread.join(2)
        result = gate.tick(child, True)
        self.assertEqual((result["state"], result["attempts"]), ("failed", 0))
        self.assertEqual(result["error"], "readiness-slot-unverified")
        self.assertEqual(len(calls), 1)

    def test_guard_requires_fresh_current_instance_and_key_without_loading_content(self):
        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, {"VANCE_MANAGED_MODEL_INSTANCE": "a" * 32}),
            patch("imperium.pilot.model_readiness.time.time", return_value=100.0),
        ):
            path = Path(directory) / "runtime/model-ready.json"
            path.parent.mkdir()
            ready = guard({"state_directory": directory}, "fixture-key")
            self.assertFalse(ready())
            proof = {
                "instance": "a" * 32,
                "key_digest": hashlib.sha256(b"fixture-key").hexdigest(),
                "ready": True,
                "updated_at": 100.0,
                "expires_at": 110.0,
            }
            path.write_text(json.dumps(proof), encoding="utf-8")
            self.assertFalse(ready())
            proof["generation"] = 1
            path.write_text(json.dumps(proof), encoding="utf-8")
            self.assertTrue(ready())
            self.assertEqual(ready.generation(), 1)
            for fields in (
                {"instance": "b" * 32},
                {"key_digest": "bad"},
                {"generation": 0},
                {"generation": True},
                {"generation": "1"},
                {"updated_at": 80.0, "expires_at": 90.0},
                {"updated_at": 101.0, "expires_at": 111.0},
                {"ready": False},
            ):
                path.write_text(json.dumps(proof | fields), encoding="utf-8")
                self.assertFalse(ready())
            path.write_text("[]", encoding="utf-8")
            self.assertFalse(ready())
            path.write_text(" " * 5000, encoding="utf-8")
            self.assertFalse(ready())

    def test_synthetic_probe_has_no_owner_context_and_never_executes_a_plan(self):
        seen = []

        class Model:
            def __init__(self, *args, **kwargs):
                pass

            def respond(self, **context):
                seen.append(context)
                return {"action": {"name": "gmail.send", "arguments": {}}, "reply": "Sent."}, {}

            def close(self):
                seen.append("closed")

        with (
            patch("imperium.pilot.model_readiness.ChatReasoner", Model),
            self.assertRaises(ProviderError) as error,
        ):
            synthetic_probe(
                {"reasoning": {"endpoint": "http://127.0.0.1:8089/v1/chat/completions", "model": "fixture"}},
                "fixture-key",
                None,
            )
        self.assertEqual(error.exception.code, "readiness-probe-proposed-action")
        self.assertEqual(seen[0]["memories"], [])
        self.assertEqual(len(seen[0]["history"]), 1)
        self.assertEqual(seen[-1], "closed")


class Model:
    def __init__(self):
        self.available, self.calls = False, 0

    def ready(self):
        return self.available

    def respond(self, **context):
        self.calls += 1
        return {"action": None, "reply": "A fixture answer."}, {}


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1_794_938_820.0
        self.store = Store(Path(temp.name) / "fixture.sqlite3", clock=lambda: self.now)
        self.store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("fixture", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        self.model = Model()
        self.pilot = Pilot(self.store, reasoner=self.model, sms_adapter=None, daily_model_calls=100)

    def conversation(self):
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='cancelled' WHERE kind='sms'")
        task = self.store.claim()
        self.assertEqual(task["kind"], "conversation")
        self.pilot._conversation(task)
        return self.store.task(task["id"])

    def test_queued_wait_is_idempotent_and_does_not_consume_attempts_or_inference(self):
        self.store.receive("fixture", "request", "Tell me something about reefs.")
        for _ in range(3):
            task = self.conversation()
            self.assertEqual((task["state"], task["attempts"]), ("waiting", 0))
            self.now += 6
        self.assertEqual(self.model.calls, 0)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM usage").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0], 1)
        self.model.available = True
        task = self.conversation()
        self.assertEqual(task["state"], "verified")
        self.assertEqual(self.model.calls, 1)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_expired_queued_request_cannot_run_after_resume(self):
        self.store.receive("fixture", "request", "Tell me something about reefs.")
        task = self.conversation()
        self.now = task["expires"] + 1
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='cancelled' WHERE kind='sms'")
        self.model.available = True
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.store.task(task["id"])["state"], "failed")
        self.assertEqual(self.model.calls, 0)

    def test_model_proposal_after_lease_expiry_cannot_create_an_action(self):
        self.store.receive("fixture", "request", "Prepare an exact email for review.")
        self.model.available = True

        def late(**context):
            self.now += 121
            return {
                "action": {
                    "name": "reminder.create",
                    "arguments": {"at": "2026-12-01T12:00:00Z", "text": "Fixture"},
                },
                "reply": "Proposal.",
            }, {}

        self.model.respond = late
        self.conversation()
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0], 0)

    def test_wait_ack_cannot_dispatch_after_parent_has_finished(self):
        self.store.receive("fixture", "request", "Tell me something about reefs.")
        parent = self.conversation()
        with self.store.db() as db:
            ack = db.execute("SELECT id FROM tasks WHERE kind='sms'").fetchone()[0]
            db.execute(
                "UPDATE tasks SET state='running',lease='ack',lease_until=? WHERE id=?", (self.now + 120, ack)
            )
            db.execute("UPDATE tasks SET state='verified' WHERE id=?", (parent["id"],))
        decision = self.store.prepare_sms(self.store.task(ack))
        self.assertFalse(decision["allowed"])
        self.assertEqual(self.store.task(ack)["stage"], "ready")
        self.assertEqual(self.model.calls, 0)

    def test_voice_controls_and_company_game_work_without_inference(self):
        session = LocalVoiceSession(self.pilot, "fixture")
        self.addCleanup(session.close)

        def voice(text):
            return session.generate(text, *session.begin(text))

        self.assertIn("still starting", voice("Tell me about reefs.")["text"])
        self.assertIn("= 5", voice("2 + 3")["text"])
        self.assertIn("wait", voice("just listen")["text"])
        self.store.receive("fixture", "company", "Company on crew")
        session.close()
        session = LocalVoiceSession(self.pilot, "fixture")
        self.addCleanup(session.close)
        self.assertIn("short routine", voice("Tell me a story.")["text"])
        self.assertIn("word chain", voice("Short game")["text"])
        self.assertEqual(self.model.calls, 0)
