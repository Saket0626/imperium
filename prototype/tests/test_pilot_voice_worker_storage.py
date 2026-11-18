"""Synthetic worker, durable-start and context races; no live model/provider IO."""

from copy import deepcopy
import json
import threading
import unittest
from unittest.mock import patch

from imperium.pilot import local_voice
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CAPABILITIES
import test_pilot_voice_contention as contention


class VoiceWorkerStorageTests(unittest.TestCase):
    setUp = contention.VoiceContentionTests.setUp
    lab = contention.VoiceContentionTests.lab
    writer = contention.VoiceContentionTests.writer
    send = contention.VoiceContentionTests.send
    until = contention.VoiceContentionTests.until

    def blocked_model(self, *, action=False):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        calls = []
        self.worker_histories = []
        plan = {
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "fixture@example.test", "subject": "Fixture", "body": "Approved draft"},
            }
            if action
            else None,
            "reply": "Private fixture answer.",
        }

        def respond(**context):
            calls.append(context["history"][-1]["content"])
            self.worker_histories.append(deepcopy(context["history"]))
            entered.set()
            release.wait(4)
            return deepcopy(plan), {"total_tokens": 11}

        self.pilot.reasoner.respond = respond
        self.pilot.capabilities.update(CAPABILITIES)
        return entered, release, calls

    def test_busy_start_reports_failure_without_inference_or_delayed_replay(self):
        with self.lab(None) as (_, ws):
            with self.writer():
                self.send(ws, {"type": "text", "text": "Fixture question", "request": "a" * 24})
                error = json.loads(ws.recv(timeout=1))
                self.assertEqual(error["type"], "error")
                self.assertEqual(error["code"], "voice-journal-busy")
                self.assertEqual(error["request"], "a" * 24)
                self.assertNotIn("generation", error)  # No unpublished generation can hide the failure.
            self.assertEqual(self.fixture_model.calls, [])
            self.assertEqual(self.store.history("owner"), [])
            self.send(ws, {"type": "text", "text": "12 + 5", "request": "b" * 24})
            self.assertEqual(self.until(ws, "reply")["request"], "b" * 24)
            self.assertEqual(self.fixture_model.calls, [])
            with self.store.db() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM usage WHERE provider='reasoning'").fetchone()[0], 0
                )

    def test_queued_text_cannot_rebind_after_a_committed_context_change(self):
        entered, release, calls = self.blocked_model()
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "First fixture question", "request": "a" * 24})
            self.assertTrue(entered.wait(2))
            self.send(ws, {"type": "text", "text": "QUEUED-PRIVATE followup", "request": "b" * 24})
            self.until(ws, "waiting")
            self.assertEqual(self.store.receive("owner", "switch", "Company on personal"), "accepted")
            with self.writer():
                self.until(ws, "context-changed")
                release.set()
            lab.worker.join(2)
            self.assertFalse(lab.worker.is_alive())
            self.assertEqual(calls, ["First fixture question"])
            with self.store.db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM messages WHERE content LIKE '%QUEUED-PRIVATE%'"
                    ).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                )
            self.assertFalse(any(e["type"] == "reply" for e in self.events))

    def test_start_rechecks_intake_context_inside_its_write_transaction(self):
        with self.lab(None) as (lab, _):
            before = lab.session.context_generation()
            self.store.receive("owner", "switch", "Company on personal")
            with self.assertRaises(ProviderError) as error:
                lab.session.begin("QUEUED-PRIVATE followup", expected_context=before)
            self.assertEqual(error.exception.code, "voice-context-changed")
            with self.store.db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM messages WHERE content LIKE '%QUEUED-PRIVATE%'"
                    ).fetchone()[0],
                    0,
                )

    def test_queued_text_cannot_cross_context_when_worker_finishes_before_poll(self):
        entered, release, calls = self.blocked_model()
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "First fixture question", "request": "a" * 24})
            self.assertTrue(entered.wait(2))
            self.send(ws, {"type": "text", "text": "QUEUED-PRIVATE followup", "request": "b" * 24})
            self.until(ws, "waiting")
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            self.until(ws, "voice-selected")
            self.store.receive("owner", "switch", "Company on personal")
            release.set()
            lab.worker.join(2)
            self.assertFalse(lab.worker.is_alive())
            with self.store.db() as db:
                rebound = db.execute(
                    "SELECT c.context,c.generation FROM messages m JOIN company_turns c "
                    "ON c.account_id=m.account_id AND c.event_id=m.event_id "
                    "WHERE m.content LIKE '%QUEUED-PRIVATE%'"
                ).fetchall()
            self.assertEqual([tuple(r) for r in rebound], [])
            self.assertEqual(calls, ["First fixture question"])

    def test_stop_during_busy_usage_recording_rejects_late_model_proposal(self):
        entered, release, calls = self.blocked_model(action=True)
        recording = threading.Event()
        record_usage = self.store.record_usage

        def observed(*args, **kwargs):
            if args[1] == "reasoning-tokens":
                recording.set()
            return record_usage(*args, **kwargs)

        with patch.object(self.store, "record_usage", observed), self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "Draft a fixture email", "request": "a" * 24})
            self.assertTrue(entered.wait(2))
            generation = self.until(ws, "turn")["generation"]
            with self.writer():
                release.set()
                self.assertTrue(recording.wait(1))
                self.send(ws, {"type": "interrupt", "generation": generation, "heard": 0})
                self.assertEqual(self.until(ws, "interrupted")["external_work_cancelled"], False)
            lab.worker.join(2)
            self.assertFalse(lab.worker.is_alive())
            self.assertEqual(calls, ["Draft a fixture email"])
            with self.store.db() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM usage WHERE provider='reasoning'").fetchone()[0], 1
                )
                self.assertEqual(
                    db.execute("SELECT units FROM usage WHERE provider='reasoning-tokens'").fetchone()[0], 11
                )
            self.assertFalse(any(m["role"] == "assistant" for m in self.store.history("owner")))

    def test_message_received_in_the_new_context_still_runs_once(self):
        entered, release, calls = self.blocked_model()
        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "text", "text": "First fixture question", "request": "a" * 24})
            self.assertTrue(entered.wait(2))
            self.store.receive("owner", "switch", "Company on personal")
            self.send(ws, {"type": "text", "text": "Fresh personal question", "request": "b" * 24})
            self.until(ws, "waiting")
            release.set()
            reply = self.until(ws, "reply")
            self.assertEqual(reply["request"], "b" * 24)
            self.assertEqual(reply["company"]["context"], "personal")
            self.assertEqual(calls, ["First fixture question", "Fresh personal question"])
            self.assertFalse(any("First fixture question" in m["content"] for m in self.worker_histories[-1]))

    def test_queued_context_isolation_across_work_personal_normal_and_return_switches(self):
        cases = (
            ("Company on work", ("Company on personal",)),
            ("Company on personal", ("Company off",)),
            ("Company off", ("Company on crew",)),
            ("Company off", ("Company on personal", "Company off")),
        )
        for index, (initial, changes) in enumerate(cases):
            with self.subTest(initial=initial, changes=changes):
                self.store.receive("owner", f"initial-{index}", initial)
                entered, release, calls = self.blocked_model()
                with self.lab(None) as (lab, ws):
                    self.send(ws, {"type": "text", "text": "First fixture question", "request": "a" * 24})
                    self.assertTrue(entered.wait(2))
                    self.send(ws, {"type": "text", "text": "QUEUED-PRIVATE followup", "request": "b" * 24})
                    self.until(ws, "waiting")
                    self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
                    self.until(ws, "voice-selected")
                    for sequence, text in enumerate(changes):
                        self.store.receive("owner", f"switch-{index}-{sequence}", text)
                    release.set()
                    lab.worker.join(2)
                    self.assertFalse(lab.worker.is_alive())
                    self.assertEqual(calls, ["First fixture question"])
                    with self.store.db() as db:
                        self.assertEqual(
                            db.execute(
                                "SELECT COUNT(*) FROM messages WHERE content LIKE '%QUEUED-PRIVATE%'"
                            ).fetchone()[0],
                            0,
                        )

    def publication_fault(self, text):
        reached, finish = threading.Event(), threading.Event()
        self.addCleanup(finish.set)
        original = local_voice.respond

        def finalized(*args, **kwargs):
            result = original(*args, **kwargs)
            reached.set()
            finish.wait(4)
            return result

        with patch.object(local_voice, "respond", finalized), self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": text, "request": "a" * 24})
            self.assertTrue(reached.wait(2))
            generation = self.until(ws, "turn")["generation"]
            with self.writer():
                finish.set()
                error = json.loads(ws.recv(timeout=1))
                self.assertEqual(error["type"], "error")
                self.assertEqual(error["code"], "voice-journal-busy")
                self.send(ws, {"type": "interrupt", "generation": generation, "heard": 0})
                self.assertEqual(self.until(ws, "interrupted")["external_work_cancelled"], False)
            lab.worker.join(2)
            self.assertFalse(lab.worker.is_alive())
            self.assertIsNone(lab.session.reply)
            self.assertFalse(any(e["type"] == "reply" for e in self.events))

    def test_busy_ready_journal_does_not_hold_the_control_lock(self):
        self.publication_fault("Fixture question")
        _, release, _ = self.blocked_model(action=True)
        release.set()
        self.publication_fault(
            "Prepare an email to fixture@example.test, subject Fixture, body Approved draft, for review."
        )
        with self.store.db() as db:
            actions = db.execute("SELECT * FROM tasks WHERE kind='action'").fetchall()
            self.assertEqual(len(actions), 1)
            action = actions[0]
            self.assertEqual(action["state"], "proposed")
            self.assertEqual(action["attempts"], 0)
            payload = json.loads(action["args"])
            self.assertTrue(payload["approval_required"])
            self.assertEqual(
                payload["arguments"],
                {"to": "fixture@example.test", "subject": "Fixture", "body": "Approved draft"},
            )
            review = db.execute("SELECT state FROM tasks WHERE parent=?", (action["id"],)).fetchall()
            self.assertEqual([r[0] for r in review], ["waiting"])
