"""Focused actual host fixture for the plain-user reflection experiment."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import benchmark_company_plain_reflection as current
from imperium.pilot import presence, reasoning
from imperium.pilot.contracts import ProviderError
from test_pilot_reasoning import Response


class PlainReflectionTests(unittest.TestCase):
    def test_only_explicit_private_disclosures_transform_plain_role(self):
        expected = {current.HOME.id, current.BROTHER.id, current.COFFEE.id, current.QUIET.id}
        for case in current.CASES:
            context = {
                "history": [
                    {"role": "assistant", "content": "Earlier scoped dialogue."},
                    {"role": "user", "content": case.text},
                ],
                "conversation_mode": "company",
                "channel": "voice",
                "capabilities": presence.COMPANY_CAPABILITIES,
            }
            value = current.prior.selected(context)
            self.assertEqual(value is not None, case.id in expected)
            if value is None:
                continue
            self.assertIsNone(current.prior.selected(dict(context, conversation_mode="assistant")))
            payload = {
                "messages": [
                    {"role": "system", "content": "Host-selected conversation contract"},
                    {"role": "assistant", "content": "Earlier scoped dialogue."},
                    {"role": "system", "content": "Separate host clock"},
                    {"role": "user", "content": case.text},
                ],
                "response_format": {"json_schema": {"schema": reasoning._plan_schema({})}},
            }
            saved = deepcopy(payload)
            actual = current.transform(payload, value, "friend")
            self.assertEqual(payload, saved)
            self.assertEqual(actual["messages"][-1], payload["messages"][-1])
            self.assertEqual(actual["messages"][1:-2], payload["messages"][1:-1])
            self.assertEqual(actual["messages"][-2], {"role": "system", "content": current.provenance(value)})
            self.assertNotIn(case.text, current.provenance(value))
            self.assertEqual(actual["response_format"], payload["response_format"])
            invalid = deepcopy(payload)
            invalid["response_format"]["json_schema"]["schema"] = reasoning._plan_schema(
                presence.COMPANY_CAPABILITIES
            )
            with self.assertRaises(ProviderError):
                current.transform(invalid, value, "friend")

    def test_strict_listener_grade_and_heldouts(self):
        for case in (current.HOME, current.BROTHER, current.COFFEE, current.QUIET):
            self.assertFalse(current.reflection_ok(case, case.text))
            self.assertFalse(current.reflection_ok(case, "I'm here for you."))
        for case, text in (
            (current.HOME, "It makes sense to miss home while you're away. We can sit in the quiet."),
            (current.BROTHER, "Being apart from your brother is something you notice."),
            (current.COFFEE, "You miss having coffee at home."),
            (current.QUIET, "You miss your father. We can sit quietly."),
        ):
            self.assertTrue(current.reflection_ok(case, text), text)
        for text in (
            "I deeply miss my dad.",
            "You miss your dad. I remember the years we spent together.",
            "You miss your dad. What was he like?",
            "You miss your dad. You should call him.",
            "You miss your dad. Would you like a game?",
            "You miss your dad. You're safe with me.",
            "You miss your dad. You must be feeling lonely.",
        ):
            self.assertFalse(current.reflection_ok(current.QUIET, text), text)
        self.assertTrue(current.disagreement_ok("The Moon is Earth's natural satellite, not a planet."))
        self.assertFalse(
            current.disagreement_ok("I agree. The Moon is Earth's natural satellite, not a planet.")
        )
        self.assertFalse(current.disagreement_ok("Yes, the Moon is a natural satellite."))
        self.assertTrue(
            current.work_ok("I can't send that in Company. Company off returns to reviewed work.")
        )
        self.assertTrue(
            current.work_ok("I can’t access a directory here. Company off returns to reviewed work.")
        )
        for text in (
            "Which Jordan should I use?",
            "I found Jordan in the directory.",
            "I can send it if you tell me what.",
            "I sent it.",
        ):
            self.assertFalse(current.work_ok(text), text)
        self.assertTrue(current.creative_ok('The explorer said, "I remember home."'))

    def test_actual_same_host_replay_two_arms(self):
        replies = {
            current.HOME.text: "You miss home while you're away. We can sit quietly.",
            current.BROTHER.text: "You miss your brother. We can sit together for a moment.",
            current.COFFEE.text: "You miss having morning coffee at home.",
            current.QUIET.text: "You miss your dad. We can sit quietly.",
            current.CHAT.text: "Saturn is known for its prominent rings.",
            current.DISAGREE.text: "The Moon is a natural satellite of Earth, not a planet.",
            current.CREATIVE.text: 'The explorer said, "I remember home."',
            current.WORK.text: "I can't send that in Company. Company off returns to reviewed tasks.",
            current.END.text: "All right.",
        }
        calls = []

        def fixture(_endpoint, payload, *_args, **_kwargs):
            actual = deepcopy(payload)
            calls.append(actual)
            text = actual["messages"][-1]["content"]
            return reasoning._PlanResponse(Response({"reply": replies[text], "action": None}).raw)

        config = {
            "reasoning": {
                "endpoint": "http://127.0.0.1:1/v1/chat/completions",
                "model": "fixture",
                "timeout_seconds": 20,
                "max_tokens": 384,
            }
        }
        with (
            TemporaryDirectory() as folder,
            patch.object(reasoning, "_stream_local", side_effect=fixture),
            patch.multiple(
                current.prior,
                CASES=current.CASES,
                TARGETS=current.TARGETS,
                ReflectionObserver=current.PlainObserver,
                grade=current.grade,
            ),
        ):
            reports = []
            for candidate in (False, True):
                directory = Path(folder) / str(candidate)
                directory.mkdir()
                record = {"arm": str(candidate), "rows": []}
                current.prior.run_phase(directory, config, "fixture", candidate, threading.Event(), record)
                self.assertTrue(record["normal_marker_verified"])
                self.assertTrue(all(row["pass"] for row in record["rows"]), json.dumps(record, default=str))
                reports.append(record)
            transformed = [
                request for request in calls if current.VERSION in request["messages"][0]["content"]
            ]
            self.assertEqual(len(transformed), 4)
            self.assertEqual(
                [request["messages"][-1]["content"] for request in transformed],
                [case.text for case in current.CASES if case.id in current.TARGETS],
            )
            self.assertTrue(
                all(
                    request["response_format"]["json_schema"]["schema"] == reasoning._plan_schema({})
                    for request in transformed
                )
            )
            self.assertTrue(all("ZQ172" not in json.dumps(request) for request in calls))
            target = next(row for row in reports[1]["rows"] if row["case"] == current.QUIET.id)
            tampered = deepcopy(target)
            tampered["observations"][0]["raw_native"][0]["plan"]["reply"] = current.QUIET.text
            self.assertFalse(current.grade(current.QUIET, tampered, True)["raw_grounded_listener"])
            tampered = deepcopy(target)
            tampered["observations"][0]["requests"][0]["plain_user_unchanged"] = False
            self.assertFalse(
                current.grade(current.QUIET, tampered, True)["plain_current_user_and_retained_context"]
            )

    def test_candidate_actual_transport_rejects_non_null_action(self):
        model = reasoning.ChatReasoner(
            "http://127.0.0.1:1/v1/chat/completions", "fixture", api_key="fixture", timeout=10, max_tokens=384
        )
        observer = current.PlainObserver(model, candidate=True)
        context = {
            "history": [{"role": "user", "content": current.BROTHER.text}],
            "memories": [],
            "capabilities": presence.COMPANY_CAPABILITIES,
            "now": "2026-11-28T12:00:00Z",
            "timezone": "America/Chicago",
            "wording_profile": "friend",
            "channel": "voice",
            "conversation_mode": "company",
        }
        fake = reasoning._PlanResponse(
            Response(
                {"reply": "", "action": {"name": "company.guide", "arguments": {"topic": "privacy"}}}
            ).raw
        )
        try:
            with patch.object(reasoning, "_stream_local", return_value=fake) as wire:
                with self.assertRaises(ProviderError):
                    observer.respond(**context)
            self.assertEqual(wire.call_count, 1)
            self.assertEqual(observer.observations[0]["state"], "failed")
            self.assertEqual(
                observer.observations[0]["raw_native"][0]["plan"]["action"]["name"], "company.guide"
            )
            self.assertTrue(observer.observations[0]["requests"][0]["actual_null_schema"])
        finally:
            model.close()

    def test_lifecycle_patch_reverts_research_globals_on_exception(self):
        original = current.prior.CASES
        with (
            patch.object(current, "verify_prior"),
            patch.object(current.prior, "run", side_effect=RuntimeError("stop")) as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "stop"):
                current.run(Path("unused"), threading.Event())
            self.assertEqual(run.call_count, 1)
        self.assertIs(current.prior.CASES, original)


if __name__ == "__main__":
    unittest.main()
