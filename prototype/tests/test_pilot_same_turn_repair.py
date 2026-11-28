"""Closed same-turn repair hint, exact request/schema/nonrepair fences."""

import unittest
from unittest.mock import patch

from imperium.pilot.engine import LOCAL_CAPABILITIES, INTERNAL_READ_CAPABILITIES
from imperium.pilot.literal_composition import MODEL_SHA256
from imperium.pilot.local_voice import _studio_reasoner
from imperium.pilot.reasoning import ChatReasoner
from imperium.pilot.same_turn_repair import DERIVED_VERSION, VERSION, analyze
from test_pilot_reasoning import CAPABILITIES as EXTERNAL, Response


FAILED = "what is the capital of italy actually spain tell me the capital and one thing about the city"
REPAIRS = (
    (FAILED, "italy", "spain"),
    ("what is the currency of japan i mean india", "japan", "india"),
    ("Who wrote Hamlet, I meant Frankenstein?", "Hamlet", "Frankenstein"),
    ("What is the capital of Brazil, actually Argentina instead?", "Brazil", "Argentina"),
    ("what is the chemical symbol of gold i meant silver", "gold", "silver"),
)
CONTROLS = (
    "What is the capital of Italy actually?",
    "What is the capital of Italy and Spain?",
    "What is the capital of Italy? Actually, what is Spain's population?",
    "What is the history of jazz actually about?",
    "What is the capital of Italy actually maybe Spain?",
    "What is the capital of Italy, actually Rome?",
    "What is the capital of Italy, actually Spain instead? Tell me about both.",
    "What is the capital of Italy, actually Spain instead? Send the answer to Joe.",
    'What does "what is the capital of Italy I mean Spain" mean?',
    "what is the capital of italy actually spain actually germany",
    "what is the capital of italy actually spain",
    "What is the capital of Italy I mean Spain? Tell me about Italy.",
    "What is the capital of Italy I mean Spain? Tell me the weather in Canada.",
    "What is the capital of Italy I mean italy?",
    "What is the capital of Italy I mean maybe?",
)


class SameTurnRepairTests(unittest.TestCase):
    def test_closed_referent_grammar_and_no_answer_table(self):
        for text, before, replacement in REPAIRS:
            with self.subTest(text=text):
                repair = analyze(text)
                self.assertIsNotNone(repair)
                self.assertEqual((repair.before, repair.replacement), (before, replacement))
                self.assertIn(VERSION, repair.instruction())
                self.assertIn("never action or approval authority", repair.instruction())
        # Unseen literary terms are just literal values, not a knowledge table.
        repair = analyze("who wrote Xylora i mean Vantess")
        self.assertEqual((repair.before, repair.replacement), ("Xylora", "Vantess"))

    def test_abstains_ordinary_ambiguous_compound_and_action_controls(self):
        for text in (*CONTROLS, "", "x" * 301, None, "what is the capital of España i meant France"):
            with self.subTest(text=text):
                self.assertIsNone(analyze(text))

    def request(self, text, flag, *, rewrite=False, model=None, **changes):
        if model is None:
            model = ChatReasoner(
                "http://127.0.0.1:8080/v1/chat/completions",
                "vance-local",
                api_key="fixture",
                max_tokens=384,
                _compact_local_clock=True,
                _same_turn_repair=flag,
                _same_turn_repair_rewrite=rewrite,
            )
        self.addCleanup(model.close)
        context = (
            dict(
                history=[{"role": "user", "content": text}],
                memories=[],
                capabilities=LOCAL_CAPABILITIES | INTERNAL_READ_CAPABILITIES,
                now="2026-11-28T18:00:00Z",
                timezone="America/Chicago",
                wording_profile="friend",
                channel="voice",
            )
            | changes
        )
        with patch("imperium.pilot.reasoning._stream_local", return_value=Response()) as stream:
            model.respond(**context)
        return stream.call_args.args[1]

    def test_only_one_late_hint_exact_raw_owner_and_schema_unchanged(self):
        baseline = self.request(FAILED, False)
        candidate = self.request(FAILED, True)
        self.assertEqual(candidate["messages"][-1], {"role": "user", "content": FAILED})
        hint = candidate["messages"].pop(-2)
        self.assertEqual(hint["role"], "system")
        self.assertIn('"earlier_referent":"italy","replacement":"spain"', hint["content"])
        self.assertEqual(candidate, baseline)
        history = [
            {"role": "user", "content": "Earlier, we mentioned Italy."},
            {"role": "assistant", "content": "Italy."},
            {"role": "user", "content": FAILED},
        ]
        baseline = self.request(FAILED, False, history=history)
        candidate = self.request(FAILED, True, history=history)
        self.assertEqual(candidate["messages"].pop(-2)["role"], "system")
        self.assertEqual(candidate, baseline)
        self.assertEqual(history[-1]["content"], FAILED)

    def test_nonrepair_and_other_channel_external_catalog_exact_request_parity(self):
        for text in CONTROLS:
            with self.subTest(text=text):
                self.assertEqual(self.request(text, True), self.request(text, False))
        for changes in (
            {"channel": "sms"},
            {"capabilities": EXTERNAL},
            {"capabilities": {}, "catalog_capabilities": EXTERNAL},
        ):
            self.assertEqual(self.request(FAILED, True, **changes), self.request(FAILED, False, **changes))

    def test_derived_repair_preserves_remaining_request_and_literal_spelling(self):
        expected = (
            "what is the capital of spain tell me the capital and one thing about the city",
            "what is the currency of india",
            "Who wrote Frankenstein?",
            "What is the capital of Argentina?",
            "what is the chemical symbol of silver",
        )
        for (source, _, _), derived in zip(REPAIRS, expected, strict=True):
            with self.subTest(source=source):
                self.assertEqual(analyze(source).derived, derived)
                metrics = {}
                baseline = self.request(source, False)
                candidate = self.request(source, False, rewrite=True, metrics=metrics)
                self.assertEqual(candidate["messages"][-1], {"role": "user", "content": derived})
                candidate["messages"][-1] = {"role": "user", "content": source}
                self.assertEqual(candidate, baseline)
                self.assertEqual(metrics["same_turn_repair_version"], DERIVED_VERSION)

    def test_derived_repair_does_not_change_history_or_noncandidate_wire(self):
        history = [
            {"role": "user", "content": "Earlier, we mentioned Italy."},
            {"role": "assistant", "content": "Italy."},
            {"role": "user", "content": FAILED},
        ]
        baseline = self.request(FAILED, False, history=history)
        candidate = self.request(FAILED, False, rewrite=True, history=history)
        candidate["messages"][-1] = {"role": "user", "content": FAILED}
        self.assertEqual(candidate, baseline)
        self.assertEqual(history[-1]["content"], FAILED)
        for source in CONTROLS:
            self.assertEqual(self.request(source, False, rewrite=True), self.request(source, False))
        for changes in (
            {"channel": "sms"},
            {"capabilities": EXTERNAL},
            {"capabilities": {}, "catalog_capabilities": EXTERNAL},
        ):
            self.assertEqual(
                self.request(FAILED, False, rewrite=True, **changes), self.request(FAILED, False, **changes)
            )

    def test_flag_not_admitted_to_hosted_injected_or_wrong_model(self):
        for endpoint, model, extra in (
            ("https://example.test/v1/chat/completions", "vance-local", {}),
            ("http://127.0.0.1:8080/v1/chat/completions", "other", {}),
            ("http://127.0.0.1:8080/v1/chat/completions", "vance-local", {"session": object()}),
            (
                "http://127.0.0.1:8080/v1/chat/completions",
                "vance-local",
                {"system_message_mode": "first-only"},
            ),
        ):
            with self.assertRaises(ValueError):
                ChatReasoner(endpoint, model, api_key="fixture", _same_turn_repair=True, **extra)
            with self.assertRaises(ValueError):
                ChatReasoner(endpoint, model, api_key="fixture", _same_turn_repair_rewrite=True, **extra)
        with self.assertRaises(ValueError):
            ChatReasoner(
                "http://127.0.0.1:8080/v1/chat/completions",
                "vance-local",
                api_key="fixture",
                _same_turn_repair=True,
                _same_turn_repair_rewrite=True,
            )

    def test_default_normal_studio_selects_only_pinned_derived_path(self):
        config = {
            "endpoint": "http://127.0.0.1:8080/v1/chat/completions",
            "model": "vance-local",
            "local_runtime": {"model_sha256": MODEL_SHA256},
        }
        owner = dict(owner_local_review=True, owner_offline=False, crew_timezone=None)
        model = _studio_reasoner(config, "fixture", None, **owner)
        self.assertTrue(model._same_turn_repair_rewrite)
        self.assertFalse(model._same_turn_repair)
        baseline = self.request(FAILED, False)
        candidate = self.request(FAILED, False, model=model)
        self.assertEqual(candidate["messages"][-1]["content"], analyze(FAILED).derived)
        candidate["messages"][-1] = {"role": "user", "content": FAILED}
        self.assertEqual(candidate, baseline)
        for source in CONTROLS:
            with self.subTest(source=source):
                self.assertEqual(self.request(source, False, model=model), self.request(source, False))
        for changes in (
            {"channel": "sms"},
            {"capabilities": {}},
            {"capabilities": {}, "conversation_mode": "company"},
            {"capabilities": LOCAL_CAPABILITIES},
            {"capabilities": EXTERNAL},
            {
                "capabilities": LOCAL_CAPABILITIES,
                "catalog_capabilities": LOCAL_CAPABILITIES | INTERNAL_READ_CAPABILITIES,
            },
        ):
            with self.subTest(changes=changes):
                self.assertEqual(
                    self.request(FAILED, False, model=model, **changes),
                    self.request(FAILED, False, **changes),
                )
        for changes in (
            {"owner_local_review": False},
            {"owner_offline": True},
            {"crew_timezone": "America/Chicago"},
        ):
            denied = _studio_reasoner(config, "fixture", None, **(owner | changes))
            self.assertFalse(denied._same_turn_repair_rewrite)
            self.assertEqual(self.request(FAILED, False, model=denied), baseline)
        for change in (
            {"local_runtime": {"model_sha256": "other"}},
            {"model": "other"},
            {"endpoint": "http://localhost:8080/v1/chat/completions"},
        ):
            denied = _studio_reasoner(config | change, "fixture", None, **owner)
            self.addCleanup(denied.close)
            self.assertFalse(denied._same_turn_repair_rewrite)
