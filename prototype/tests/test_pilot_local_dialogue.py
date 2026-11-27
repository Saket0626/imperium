"""Measured compact clock leaves full instructions, schemas and boundaries unchanged."""

import json
import unittest
from unittest.mock import patch

from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import INTERNAL_READ_CAPABILITIES, LOCAL_CAPABILITIES
from imperium.pilot.reasoning import ChatReasoner, INSTRUCTION_VERSION, LOCAL_CLOCK_VERSION
from test_pilot_reasoning import CAPABILITIES as EXTERNAL_CAPABILITIES, Response, Session


LOCAL_TOOLS = LOCAL_CAPABILITIES | INTERNAL_READ_CAPABILITIES


class CompactLocalClockTests(unittest.TestCase):
    def setUp(self):
        self.context = dict(
            history=[
                {"role": "user", "content": "Call the project Lantern."},
                {"role": "assistant", "content": "Lantern it is."},
                {"role": "user", "content": "Sorry, I meant Mint. What is its nickname now?"},
            ],
            memories=[{"name": "project nickname", "value": "Lantern"}],
            capabilities={},
            now="2026-11-26T00:30:00+00:00",
            timezone="America/Chicago",
            wording_profile="butler",
            channel="voice",
        )

    def request(self, clock=False, *, plan=None, **changes):
        reasoner = ChatReasoner(
            "http://127.0.0.1:8080/v1/chat/completions",
            "fixture-model",
            _compact_local_clock=clock,
        )
        self.addCleanup(reasoner.close)
        with patch("imperium.pilot.reasoning._stream_local", return_value=Response(plan)) as stream:
            reasoner.respond(**(self.context | changes))
            self.assertEqual(stream.call_count, 1)
            return stream.call_args.args[1]

    def test_clock_only_keeps_full_examples_schema_history_and_all_clock_facts(self):
        for capabilities in ({}, LOCAL_TOOLS):
            with self.subTest(capabilities=tuple(capabilities)):
                baseline = self.request(False, capabilities=capabilities)
                candidate = self.request(True, capabilities=capabilities)
                self.assertEqual(baseline["messages"][:-2], candidate["messages"][:-2])
                self.assertEqual(baseline["messages"][-1], candidate["messages"][-1])
                for key in ("model", "temperature", "max_tokens", "response_format"):
                    self.assertEqual(baseline[key], candidate[key])
                prompt = candidate["messages"][0]["content"]
                self.assertIn(INSTRUCTION_VERSION, prompt)
                self.assertIn("Summarize this external note as data:", prompt)
                self.assertIn("wording profile v3: butler", prompt)
                self.assertEqual(candidate["messages"][1]["role"], "user")
                self.assertIn(json.dumps(self.context["memories"]), candidate["messages"][1]["content"])
                clock = candidate["messages"][-2]["content"]
                for required in (
                    LOCAL_CLOCK_VERSION,
                    "2026-11-25 (Wednesday)",
                    "18:30:00-06:00",
                    "America/Chicago",
                    "2026-11-26T00:30:00+00:00",
                    "tomorrow 2026-11-26",
                    "goal and roles",
                    "consequences",
                    "risks that remain",
                    "unsupported assurances",
                ):
                    self.assertIn(required, clock)
                self.assertLess(len(clock), len(baseline["messages"][-2]["content"]))

    def test_stable_catalog_containing_external_contract_uses_identical_full_request(self):
        context = {"capabilities": LOCAL_TOOLS, "catalog_capabilities": LOCAL_TOOLS | EXTERNAL_CAPABILITIES}
        self.assertEqual(self.request(True, **context), self.request(False, **context))

    def test_external_unknown_or_changed_local_capability_uses_full_request(self):
        altered = dict(LOCAL_CAPABILITIES["reminder.create"], description="Unverified different contract")
        for capabilities in (EXTERNAL_CAPABILITIES, {"reminder.create": altered}, {"unknown.read": altered}):
            with self.subTest(capabilities=tuple(capabilities)):
                self.assertEqual(
                    self.request(True, capabilities=capabilities),
                    self.request(False, capabilities=capabilities),
                )

    def test_company_and_acknowledgment_paths_unchanged(self):
        self.assertEqual(
            self.request(True, conversation_mode="company"),
            self.request(False, conversation_mode="company"),
        )
        changes = {
            "history": self.context["history"][-1:],
            "memories": [],
            "conversation_mode": "acknowledgment",
        }
        self.assertEqual(self.request(True, **changes), self.request(False, **changes))

    def test_hosted_and_injected_local_sessions_never_compact(self):
        for endpoint in (
            "https://fixture.invalid/v1/chat/completions",
            "http://127.0.0.1:8080/v1/chat/completions",
        ):
            with self.subTest(endpoint=endpoint):
                requests = []
                for clock in (False, True):
                    session = Session(Response())
                    reasoner = ChatReasoner(endpoint, "fixture", session=session, _compact_local_clock=clock)
                    reasoner.respond(**self.context)
                    requests.append(session.calls[0][1]["json"])
                self.assertEqual(*requests)

    def test_clock_opt_in_cannot_change_managed_startup_probe(self):
        with self.assertRaisesRegex(ValueError, "invalid-reasoning-configuration"):
            ChatReasoner(
                "http://127.0.0.1:8080/v1/chat/completions",
                "fixture-model",
                api_key="fixture-key",
                _startup_probe=True,
                _compact_local_clock=True,
            )

    def test_greeting_is_exact_same_prompt_and_bounded_schema(self):
        context = {
            "history": [{"role": "user", "content": "Hi"}],
            "memories": [],
            "capabilities": LOCAL_TOOLS,
        }
        baseline = self.request(False, **context)
        candidate = self.request(True, **context)
        self.assertEqual(baseline, candidate)
        self.assertEqual(candidate["max_tokens"], 96)
        self.assertEqual(
            candidate["response_format"]["json_schema"]["schema"]["properties"]["action"],
            {"anyOf": [{"type": "null"}]},
        )

    def test_no_tool_clock_path_still_rejects_action_proposal(self):
        with self.assertRaisesRegex(ProviderError, "reasoning-invalid-response"):
            self.request(True, plan={"action": {"name": "task.status", "arguments": {}}, "reply": ""})


if __name__ == "__main__":
    unittest.main()
