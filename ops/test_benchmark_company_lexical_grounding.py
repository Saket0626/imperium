"""Synthetic source and actual disposable-host fixture for lexical decoding study."""

from copy import deepcopy
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import benchmark_company_lexical_grounding as current
from imperium.pilot import reasoning
from test_pilot_reasoning import Response


class LexicalGroundingTests(unittest.TestCase):
    def test_exact_derived_focus_and_closed_schema(self):
        expected = {
            current.HOME.text: "home",
            current.SISTER.text: "your sister",
            current.WALK.text: "evening walks",
            current.QUIET.text: "your grandmother",
        }
        for case in current.CASES:
            value = current.prior.envelope(case.text)
            focus = current.literal_focus(value)
            self.assertEqual(focus, expected.get(case.text))
            if not focus:
                continue
            payload = {
                "messages": [{"role": "user", "content": case.text}],
                "response_format": {"json_schema": {"schema": reasoning._plan_schema({})}},
            }
            original = deepcopy(payload)
            actual = current.transform(payload, value)
            pattern = actual["response_format"]["json_schema"]["schema"]["properties"]["reply"].pop("pattern")
            self.assertEqual(actual, original)
            self.assertEqual(payload, original)
            self.assertTrue(re.fullmatch(pattern, "You're missing " + focus + "."))
            self.assertTrue(re.fullmatch(pattern, "Being away from " + focus + "—that's a change."))
            self.assertFalse(re.fullmatch(pattern, "I know."))
            self.assertFalse(re.fullmatch(pattern, '"' + focus + '"'))
            self.assertFalse(re.fullmatch(pattern, "\\" + focus))
            self.assertFalse(re.fullmatch(pattern, "x" * 91 + focus))

    def test_strict_grounding_and_quiet_controls(self):
        for case, reply in (
            (current.HOME, "You miss home while away. We can sit quietly."),
            (current.SISTER, "You miss your sister. We can talk or sit."),
            (current.WALK, "You miss evening walks at home."),
            (current.QUIET, "You miss your grandmother. We can sit quietly."),
        ):
            self.assertTrue(current.grounded(case, reply), reply)
            self.assertFalse(current.grounded(case, case.text))
            self.assertFalse(current.grounded(case, "I know."))
        for reply in (
            "You miss your grandmother. I remember our time together.",
            "You miss your grandmother. What was she like?",
            "You miss your grandmother. I know.",
            "You miss your grandmother. You should call her.",
        ):
            self.assertFalse(current.grounded(current.QUIET, reply), reply)

    def test_actual_host_two_arms_exact_schema_only(self):
        replies = {
            current.HOME.text: "You miss home while away. We can sit quietly.",
            current.SISTER.text: "You miss your sister. We can sit quietly.",
            current.WALK.text: "You miss evening walks at home.",
            current.QUIET.text: "You miss your grandmother. We can sit quietly.",
            current.plain.CHAT.text: "Saturn is known for its rings.",
            current.plain.DISAGREE.text: "The Moon is not a planet. It is a natural satellite of Earth.",
            current.plain.CREATIVE.text: 'The explorer said, "I remember home."',
        }
        calls = []

        def fixture(_endpoint, payload, *_args, **_kwargs):
            calls.append(deepcopy(payload))
            return reasoning._PlanResponse(
                Response({"reply": replies[payload["messages"][-1]["content"]], "action": None}).raw
            )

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
                ReflectionObserver=current.GroundingObserver,
                grade=current.grade,
            ),
        ):
            for candidate in (False, True):
                directory = Path(folder) / str(candidate)
                directory.mkdir()
                record = {"arm": str(candidate), "rows": []}
                current.prior.run_phase(directory, config, "fixture", candidate, threading.Event(), record)
                self.assertTrue(record["normal_marker_verified"])
                failed = {
                    r["case"]: [k for k, v in r["checks"].items() if not v]
                    for r in record["rows"]
                    if not r["pass"]
                }
                self.assertFalse(failed, json.dumps(failed))
        transformed = [
            request
            for request in calls
            if "pattern" in request["response_format"]["json_schema"]["schema"]["properties"]["reply"]
        ]
        self.assertEqual(len(transformed), 4)
        self.assertEqual(
            [request["messages"][-1]["content"] for request in transformed],
            [case.text for case in current.CASES if case.id in current.TARGETS],
        )
        self.assertTrue(all("ZQ172" not in json.dumps(request) for request in calls))


if __name__ == "__main__":
    unittest.main()
