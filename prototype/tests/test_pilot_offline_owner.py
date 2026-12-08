"""Credential-free owner Studio with currently admitted connected providers."""

import json
from datetime import datetime
import unittest
import threading
from unittest.mock import patch

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot import github_provider as gh, local_review, studio_activity, studio_memory, studio_state
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.store import utc
from test_pilot_reasoning import Response
import test_pilot_github_workflow as github_workflow


class LocalModel:
    def __init__(self):
        self.calls = []
        self.plan = {"reply": "A local model reply.", "action": None}
        self.after = None

    def respond(self, **kwargs):
        self.calls.append(kwargs)
        if self.after:
            self.after()
        return self.plan, {"total_tokens": 5}


class OfflineOwnerTests(unittest.TestCase):
    def setUp(self):
        self.g = github_workflow.GitHubWorkflowTests()
        self.g.setUp()
        self.addCleanup(self.g.doCleanups)
        self.f = self.g.f
        self.store, self.owner = self.f.store, self.f.account
        self.model = LocalModel()

    def remember(self, name, content):
        self.assertEqual(self.f.ingest(f"Remember {name}: {content}"), "accepted")
        self.f.drain()

    def build_offline(self):
        # Failing these constructors proves offline launch does not even open
        # protected managers or read their credential stores.
        with (
            patch(
                "imperium.pilot.studio_owner.build_read_services",
                side_effect=AssertionError("Independent provider key opened"),
            ),
            patch(
                "imperium.pilot.studio_owner.EncryptedTokenStore",
                side_effect=AssertionError("Google key opened"),
            ),
        ):
            self.pilot = build_owner_pilot(
                {"state_directory": str(self.f.path)},
                self.store,
                self.model,
                self.owner,
                daily_model_calls=30,
                allow_local_only=True,
                offline=True,
            )
        self.addCleanup(self.pilot.close)
        self.session = LocalVoiceSession(self.pilot, self.owner)
        self.addCleanup(self.session.close)
        self.session.local_review_enabled = True
        self.session.local_reminders_enabled = True

    def turn(self, text, *, hear=True):
        answer = self.session.generate(text, *self.session.begin(text))
        if hear and answer.get("text"):
            self.assertTrue(
                self.session.acknowledge(answer["generation"], len(answer["text"]), complete=True)
            )
        return answer

    def old_provider_receipt(self):
        args = {"repository": "example/widget", "number": 42}
        self.store.grant(self.owner, gh.ISSUE_GET, args, self.f.now + 600)
        with self.g.server(self.g.issue_responses(body="Provider body must stay online")) as http:
            task = self.f.plan("Read GitHub issue #42 in example/widget", gh.ISSUE_GET, args)
            self.f.drain()
            self.assertEqual(self.store.task(task["id"])["state"], "verified")
            self.assertEqual(len(http.calls), 5)
        return task["id"]

    def test_private_human_contact_works_without_model_or_connection(self):
        self.build_offline()
        self.turn("Company on personal")
        self.pilot.reasoner = None
        for request, expected in (("Could I speak to my therapist?", "your therapist"),
                                  ("I want to talk to a real person", "someone you trust")):
            answer = self.turn(request)
            self.assertIn(expected, answer["text"])
            self.assertNotIn("crew", answer["text"])
            self.assertIsNone(answer["action_id"])
        self.assertFalse(self.model.calls)

    def test_change_one_input_in_a_completed_offline_calculation(self):
        self.build_offline()
        self.pilot.reasoner = None
        for prompt, expected in (
            ("Split $64.51 with an 18% tip between 3 people.", "$76.12 total"),
            ("What if there are four of us instead?", "$19.03 per person"),
            ("Actually, make the tip twenty percent.", "$77.41 total. 1 at $19.36 and 3 at $19.35"),
            ("A5 gear speeds at 60 sun rpm", "planet spins at -30 rpm"),
            ("And if I reverse the sun at the same speed?", "carrier turns at -15 rpm"),
            ("Now reverse the sun.", "planet spins at -30 rpm"),
            ("What if the sun spins at 96 rpm instead?", "carrier turns at 24 rpm"),
            ("What is eight plus three?", "is 11."),
            ("Now double that.", "= 22."),
            ("Then halve it.", "= 11."),
            ("1 divided by 3", "= 1/3."),
            ("Triple the result", "= 1."),
        ):
            result = self.turn(prompt)
            self.assertIn(expected, result["text"], prompt)
            self.assertIsNone(result["action_id"])
        self.assertFalse(self.model.calls)

    def test_calculation_continuation_requires_the_immediate_complete_same_scope_answer(self):
        self.build_offline()
        self.pilot.reasoner = None
        bill = "Split $64.51 with an 18% tip between 3 people."
        revise = "What if there are four of us instead?"
        self.turn(bill, hear=False)
        self.assertNotIn("$19.03", self.turn(revise)["text"])
        self.turn(bill)
        self.turn("What time is it?")
        self.assertNotIn("$19.03", self.turn(revise)["text"])
        self.turn(bill)
        self.assertNotIn("$19.03", self.turn(revise.rstrip("?") + " and send them money")["text"])
        self.turn(bill)
        with self.store.db() as db:
            db.execute(
                "UPDATE messages SET content='A different displayed answer' "
                "WHERE account_id=? AND event_id=? AND role='assistant'",
                (self.owner, self.session.event_id),
            )
        self.assertNotIn("$19.03", self.turn(revise)["text"])
        self.turn(bill)
        self.turn("Company on personal")
        self.assertNotIn("$19.03", self.turn(revise)["text"])
        self.assertFalse(self.model.calls)

    def old_local_approved(self):
        online = LocalVoiceSession(self.f.pilot, self.owner)
        self.addCleanup(online.close)
        online.local_review_enabled = True
        self.f.reasoning.response = Response(
            {
                "reply": "",
                "action": {"name": gh.ISSUE_GET, "arguments": {"repository": "example/widget", "number": 42}},
            }
        )

        def transport(endpoint, request, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return self.f.reasoning.post(endpoint, json=request, headers=headers, timeout=timeout)

        with patch("imperium.pilot.reasoning._stream_local", side_effect=transport):
            text = "Read GitHub issue #42 in example/widget"
            answer = online.generate(text, *online.begin(text))
        review = local_review.prepare(online, answer["action_id"])
        self.assertEqual(local_review.approve(online, review["action_id"], review["digest"]), "approved")
        return online, review["action_id"]

    def peer_epochs(self):
        return (
            self.store.canvas_owner_epoch(self.owner),
            self.store.workspace_owner_epoch(self.owner),
            self.store.github_owner_epoch(self.owner),
            self.store.account(self.owner)["epoch"],
        )

    def test_current_saved_grants_neither_opened_nor_retired_and_no_old_provider_context(self):
        old = self.old_provider_receipt()
        # A prior connected conversation may contain paraphrases without any
        # provider source prefix. All previous-session text must be excluded.
        self.f.reasoning.response = Response({"reply": "Private online result paraphrase", "action": None})
        self.assertEqual(self.f.ingest("Earlier connected topic"), "accepted")
        self.f.drain()
        self.remember("Project", "Cedar")
        self.store.remember(self.owner, "Unknown", "Unknown provenance data", "unknown-source")
        self.store.remember(self.owner, "Imported", "Provider memory data", "github:fixture")
        prior = self.peer_epochs()
        google_before = (
            self.f.google_tokens.path.read_bytes()
            if hasattr(self.f.google_tokens.path, "read_bytes")
            else self.f.google_raw
        )
        self.build_offline()
        self.assertTrue(self.session.owner_offline)
        self.assertTrue(self.session.current(0))
        snapshot = studio_state.snapshot(self.session, external_execution=True)
        self.assertTrue(snapshot["offline"])
        self.assertFalse(snapshot["external_execution"])
        self.assertEqual(snapshot["tasks"], [])
        self.assertEqual(snapshot["removable_read_connections"], [])
        self.assertNotIn("github", snapshot)
        self.assertNotIn("canvas", snapshot)
        self.assertNotIn("workspace", snapshot)
        self.assertEqual(self.turn("A new local topic")["text"], "A local model reply.")
        model_context = self.model.calls[-1]
        self.assertEqual([row["content"] for row in model_context["history"]], ["A new local topic"])
        self.assertEqual([row["content"] for row in model_context["memories"]], ["Cedar"])
        self.assertEqual(model_context["capabilities"], {})
        self.turn("A second local topic")
        previous = [row["content"] for row in self.model.calls[-1]["history"]]
        self.assertEqual(previous, ["A new local topic", "A local model reply.", "A second local topic"])
        self.assertNotIn("Private online result", json.dumps(self.model.calls, default=str))
        self.assertNotIn("Provider body", json.dumps(self.model.calls, default=str))
        self.assertNotIn("Unknown provenance", json.dumps(self.model.calls, default=str))
        page = studio_memory.read(self.session, self.session.context_generation())
        self.assertEqual([(fact["name"], fact["content"]) for fact in page["facts"]], [("Project", "Cedar")])
        self.assertEqual(self.peer_epochs(), prior)
        self.assertIsNotNone(self.g.canvas.load(self.owner))
        self.assertIsNotNone(self.f.manager.load(self.owner))
        self.assertIsNotNone(self.g.manager.load(self.owner))
        self.assertIsNotNone(self.store.task(old)["result"])
        self.assertIsNone(studio_activity.detail(self.session, old, self.session.context_generation()))
        from pathlib import Path

        self.assertEqual(Path(self.f.google_tokens.path).read_bytes(), google_before)
        self.session.close()
        restored = LocalVoiceSession(self.f.pilot, self.owner)
        self.addCleanup(restored.close)
        restored.local_review_enabled = True
        status = studio_state.snapshot(restored, external_execution=True)
        self.assertEqual(
            {name: status[name]["state"] for name in ("canvas", "workspace", "github")},
            {"canvas": "connected", "workspace": "connected", "github": "connected"},
        )
        self.assertEqual(self.peer_epochs(), prior)

    def test_old_pending_exact_review_not_claimed_and_old_status_hidden(self):
        online, old = self.old_local_approved()
        prior_task = self.store.task(old)
        self.assertEqual(prior_task["state"], "waiting")
        self.build_offline()
        self.assertFalse(self.pilot.run_once())
        self.assertFalse(local_review.run_approved(self.pilot, self.owner, old))
        self.pilot._run_task(prior_task)
        self.assertEqual(self.store.task(old), prior_task)
        self.assertIsNone(local_review.prepare(self.session, old))
        self.assertIsNone(local_review.status(self.session, old))
        self.assertEqual(
            studio_activity.recover(self.pilot, self.owner), {"retired": 0, "uncertain": 0, "restored": 0}
        )
        self.assertIsNone(studio_activity.detail(self.session, old, self.session.context_generation()))
        self.assertEqual(studio_state.snapshot(self.session, external_execution=True)["tasks"], [])
        self.assertIn("aren't available", self.turn("STATUS " + old)["text"])
        self.assertIn("aren't available", self.turn("RECHECK " + old)["text"])
        self.assertIn(
            "can't access connected apps", self.turn("Check my GitHub issue #42 in example/widget")["text"]
        )
        self.assertEqual(self.model.calls, [])
        self.assertTrue(online.current(online.generation))

    def test_direct_disconnected_requests_do_not_invoke_model_but_drafts_and_questions_do(self):
        self.build_offline()
        for request, expected in (
            ("What is the title of the last email in my inbox?", "access your inbox"),
            ("Email sam@example.test saying hello", "send emails"),
            ("Am I free Thursday at noon?", "calendar"),
            ("Read 5 Slack messages", "connected apps"),
        ):
            with self.subTest(request=request):
                answer = self.turn(request)
                self.assertIn(expected, answer["text"])
                self.assertEqual(answer["timing"]["planning_path"], "local-capability-unavailable")
        self.assertFalse(self.model.calls)
        self.model.plan = {"reply": "Draft: Hi Sam, let's catch up next week.", "action": None}
        self.assertEqual(
            self.turn("Draft an email to Sam about catching up next week")["text"], self.model.plan["reply"]
        )
        self.model.plan = {"reply": "A local model reply.", "action": None}
        for request in ("How do I check my email?", "What is a calendar invite?"):
            self.assertEqual(self.turn(request)["text"], "A local model reply.")
        self.assertEqual(len(self.model.calls), 3)

    def test_local_reminder_and_briefing_still_exact_without_external_worker(self):
        self.build_offline()
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "reminder.create",
                "arguments": {"at": utc(self.f.now + 900), "text": "Review notes"},
            },
        }
        answer = self.turn("Remind me in five minutes to review notes.", hear=False)
        self.assertEqual(answer["timing"]["planning_path"], "exact-offline-local-reminder")
        action = answer["action_id"]
        review = local_review.prepare(self.session, action)
        self.assertEqual(datetime.fromisoformat(review["arguments"]["at"]).timestamp(), self.f.now + 300)
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.pilot, self.owner, action))
        saved = self.store.task(action)
        self.assertEqual(saved["state"], "verified")
        self.assertEqual(saved["result"]["provider"], "local-studio")
        self.assertFalse(self.pilot.run_once())
        calls = len(self.model.calls)
        listing = self.turn("List my active local reminders")
        self.assertIn("Review notes", listing["text"])
        brief = self.turn("My morning briefing")
        self.assertIn("Local-only briefing", brief["text"])
        self.assertIn("Review notes", brief["text"])
        self.assertIn("aren't included", brief["text"])
        self.assertEqual(len(self.model.calls), calls)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)

    def test_offline_explicit_fact_edit_and_private_scope_dont_bleed(self):
        self.remember("Normal", "Normal explicit fact")
        self.store.remember(self.owner, "Hidden", "Unknown local record", "unknown")
        self.build_offline()
        scope = self.session.context_generation()
        self.assertEqual(
            studio_memory.mutate(
                self.session,
                scope=scope,
                operation="save",
                name="New",
                content="A new explicit fact",
                expected_digest=None,
                request="a" * 24,
            ),
            {"status": "saved", "scope": scope + 1},
        )
        self.assertEqual(
            studio_memory.mutate(
                self.session,
                scope=scope + 1,
                operation="save",
                name="Hidden",
                content="Replace unknown",
                expected_digest=None,
                request="b" * 24,
            ),
            {"status": "changed"},
        )
        page = studio_memory.read(self.session, scope + 1)
        self.assertEqual(
            {fact["content"] for fact in page["facts"]}, {"Normal explicit fact", "A new explicit fact"}
        )
        self.turn("Normal offline topic")
        self.turn("Company on personal")
        self.turn("Remember Private: This is a private saved fact")
        self.turn("Just a private conversation")
        context = self.model.calls[-1]
        self.assertEqual(context["conversation_mode"], "company")
        self.assertEqual([fact["content"] for fact in context["memories"]], ["This is a private saved fact"])
        self.assertNotIn("Normal offline topic", json.dumps(context, default=str))
        self.assertNotIn("Normal explicit fact", json.dumps(context, default=str))
        self.assertNotIn("Review notes", self.turn("List my local reminders")["text"])
        self.turn("Company off")
        self.turn("Back to my normal chat")
        normal = self.model.calls[-1]
        self.assertNotIn("private saved fact", json.dumps(normal, default=str))
        self.assertEqual(
            {fact["content"] for fact in normal["memories"]}, {"Normal explicit fact", "A new explicit fact"}
        )

    def test_real_connection_epoch_change_interrupts_offline_result_and_online_rejoin(self):
        self.build_offline()
        self.model.after = self.g.revoke
        text = "Continue this conversation"
        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
            self.session.generate(text, *self.session.begin(text))
        self.assertIsNone(studio_state.snapshot(self.session))
        self.assertIsNone(studio_memory.read(self.session, self.session.context_generation()))
        self.assertIsNotNone(self.g.canvas.load(self.owner))
        self.assertIsNotNone(self.f.manager.load(self.owner))
        self.assertIsNone(self.g.manager.load(self.owner))
        restored = LocalVoiceSession(self.f.pilot, self.owner)
        self.addCleanup(restored.close)
        restored.local_review_enabled = True
        status = studio_state.snapshot(restored, external_execution=True)
        self.assertEqual(status["canvas"]["state"], "connected")
        self.assertEqual(status["workspace"]["state"], "connected")
        self.assertEqual(status["github"]["state"], "disconnected")

    def test_deliberately_model_free_offline_reports_unavailable_not_starting(self):
        self.model = None
        self.build_offline()
        answer = self.turn("Tell me an original story about a blue piano.")
        self.assertIn("not loaded in this session", answer["text"])
        self.assertNotIn("still starting", answer["text"])
        self.assertIsNone(answer.get("action_id"))
        self.assertIsNone(self.pilot.connector)
        lab = BrowserVoiceLab(self.pilot, self.owner, port=0, local_reviews=True, local_essentials=True)
        self.assertTrue(lab.local_essentials)
        with self.assertRaisesRegex(ValueError, "local-essentials-mode-invalid"):
            BrowserVoiceLab(self.pilot, self.owner, port=0, local_reviews=True, model=object(), local_essentials=True)
        with self.assertRaisesRegex(ValueError, "local-essentials-mode-invalid"):
            BrowserVoiceLab(self.pilot, self.owner, port=0, local_reviews=False, local_essentials=True)

    def test_explicit_offline_requires_provider_free_profile(self):
        with self.assertRaisesRegex(ValueError, "offline-owner-requires-provider-free-configuration"):
            build_owner_pilot(
                {"state_directory": str(self.f.path), "github": {"enabled": True}},
                self.store,
                self.model,
                self.owner,
                offline=True,
                allow_local_only=True,
            )

    def test_pending_protected_revocation_is_not_consulted_but_callback_epoch_fences_offline(self):
        self.remember("Local", "An explicitly saved local fact")
        self.build_offline()
        prior = self.peer_epochs()
        with patch.object(self.g.manager, "_on_change", return_value=None):
            with self.assertRaises(ProviderError):
                self.g.revoke()
        self.assertEqual(self.g.manager.status(self.owner)["reason"], "pending-revoke")
        self.assertEqual(self.peer_epochs(), prior)
        self.turn("Continue offline")
        self.assertEqual(
            [row["content"] for row in self.model.calls[-1]["memories"]], ["An explicitly saved local fact"]
        )
        self.g.manager.recover(self.owner)
        self.assertFalse(self.session.current(self.session.generation))
        self.assertIsNone(studio_state.snapshot(self.session))

    def test_proven_legacy_facts_and_new_provenance_survive_separate_rules(self):
        self.remember("Legacy", "Recognized earlier explicit memory")
        with self.store.db() as db:
            db.execute(
                "DELETE FROM explicit_owner_memories WHERE account_id=? AND name='Legacy'", (self.owner,)
            )
        self.remember("Modern", "Durable explicitly saved memory")
        self.build_offline()
        self.turn("Local recovery check")
        self.assertEqual({row["name"] for row in self.model.calls[-1]["memories"]}, {"Legacy", "Modern"})
        self.session.close()
        # A later genuine connected publication clears old ordinary message
        # copies. The new explicit provenance survives; an old unprovable
        # fact is retained in storage but withheld from offline model/UI.
        self.g.publish()
        self.build_offline()
        self.turn("Local recovery check again")
        self.assertEqual([row["name"] for row in self.model.calls[-1]["memories"]], ["Modern"])
        self.assertEqual({row["name"] for row in self.store.memories(self.owner)}, {"Legacy", "Modern"})

    def test_offline_pending_heard_prefix_recovery_stays_same_session(self):
        self.build_offline()
        self.model.plan = {"reply": "A local reply with several words.", "action": None}
        answer = self.turn("A local utterance", hear=False)
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertFalse(self.session.acknowledge(answer["generation"], len("A local reply")))
        self.session.interrupt()
        self.turn("Continue the local topic")
        text = [row["content"] for row in self.model.calls[-1]["history"]]
        self.assertIn("A local reply", text)
        self.assertNotIn("A local reply with several words.", text)

    def test_offline_wire_rejects_home_draft_and_stale_activity_before_provider_reads(self):
        old = self.old_provider_receipt()
        self.build_offline()
        self.turn("Company on personal")
        self.session.close()
        lab = BrowserVoiceLab(self.pilot, self.owner, port=0, local_reviews=True)
        with (
            patch(
                "imperium.pilot.presence.browser_home_drafts",
                side_effect=AssertionError("offline draft read"),
            ) as drafts,
            patch(
                "requests.Session.send", side_effect=AssertionError("offline provider request")
            ) as provider,
        ):
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:
                        wire.send(json.dumps({"token": lab.token, "studio_protocol": "vance-studio-v1"}))

                        def expect(kind):
                            for _ in range(20):
                                value = json.loads(wire.recv(timeout=4))
                                if value["type"] == kind:
                                    return value
                            self.fail(kind)

                        ready = expect("ready")
                        self.assertTrue(ready["studio"]["offline"])
                        self.assertFalse(ready["studio_read_connection_controls"])
                        self.assertEqual(ready["studio"]["tasks"], [])
                        scope = ready["studio"]["scope"]
                        wire.send(
                            json.dumps(
                                {
                                    "type": "home-drafts",
                                    "request": "a" * 24,
                                    "scope": scope,
                                    "operation": "list",
                                    "offset": 0,
                                }
                            )
                        )
                        self.assertEqual(expect("home-drafts-error")["code"], "home-draft-unavailable")
                        wire.send(
                            json.dumps({"type": "studio-action-detail", "scope": scope, "action_id": old})
                        )
                        self.assertIsNone(expect("studio-action-detail")["detail"])
                    self.assertTrue(lab.idle.wait(3))
                finally:
                    server.shutdown()
                    thread.join(3)
            drafts.assert_not_called()
            provider.assert_not_called()
