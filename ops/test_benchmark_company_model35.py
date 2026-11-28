"""Matched common-template model choice harness fixtures, no native processes."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import benchmark_company_model35 as comparison
from imperium.pilot import reasoning
from test_pilot_reasoning import Response


class CompanyModel35Tests(unittest.TestCase):
    def test_cached_templates_and_recipe_exact(self):
        self.assertEqual(
            comparison.template_digest(comparison.studio.QWEN), comparison.TEMPLATE_SHA[comparison.ARMS[0]]
        )
        self.assertEqual(
            comparison.template_digest(comparison.MODEL35), comparison.TEMPLATE_SHA[comparison.ARMS[1]]
        )
        config_a = comparison.configuration(comparison.ARMS[0], Path("state"), 32001)
        config_b = comparison.configuration(comparison.ARMS[1], Path("state"), 32001)
        a, b = config_a["reasoning"], config_b["reasoning"]
        for config in (a, b):
            self.assertEqual(config["system_message_mode"], "first-only")
            self.assertIs(config["local_thinking"], False)
            self.assertEqual(config["max_tokens"], 384)
            self.assertEqual(config["timeout_seconds"], 60)
            self.assertEqual(config["local_runtime"]["threads"], 6)
            self.assertEqual(config["local_runtime"]["context_size"], 4096)
            self.assertEqual(config["local_runtime"]["vulkan"]["device"], "Vulkan0")
        self.assertEqual(a["local_runtime"]["model_sha256"], comparison.studio.QWEN_HASH)
        self.assertEqual(b["local_runtime"]["model_sha256"], comparison.MODEL35_SHA)
        del (
            a["local_runtime"]["model_file"],
            a["local_runtime"]["model_sha256"],
            b["local_runtime"]["model_file"],
            b["local_runtime"]["model_sha256"],
        )
        self.assertEqual(config_a, config_b)
        with TemporaryDirectory() as directory:
            malformed = Path(directory) / "bad.gguf"
            malformed.write_bytes(b"GGUF\x03\x00\x00\x00")
            with self.assertRaises(ValueError):
                comparison.template_digest(malformed)

    def test_role_budget_fingerprint_and_matched_latency_gate(self):
        payload = {
            "messages": [
                {"role": "system", "content": "Current prompt"},
                {"role": "user", "content": "Earlier owner"},
                {"role": "assistant", "content": "Answer A"},
                {"role": "user", "content": "Current owner"},
            ],
            "chat_template_kwargs": {"enable_thinking": False},
            "temperature": 0.4,
            "max_tokens": 384,
            "response_format": {"json_schema": {"schema": reasoning._plan_schema({})}},
        }
        fingerprint = comparison.fingerprint(payload)
        alternate = deepcopy(payload)
        alternate["messages"][2]["content"] = "Answer B"
        self.assertEqual(comparison.fingerprint(alternate), fingerprint)
        alternate["messages"][1]["content"] = "Different owner input"
        self.assertNotEqual(comparison.fingerprint(alternate), fingerprint)
        alternate = deepcopy(payload)
        alternate["messages"].insert(-1, {"role": "system", "content": "Late system"})
        with self.assertRaises(ValueError):
            comparison.fingerprint(alternate)
        alternate = deepcopy(payload)
        alternate["chat_template_kwargs"] = {"enable_thinking": True}
        with self.assertRaises(ValueError):
            comparison.fingerprint(alternate)
        arms = [
            {
                "arm": name,
                "rows": [
                    {
                        "case": case,
                        "reply_text_ms": 1000 if i == 0 else 1050,
                        "observations": [{"comparison_frames": [fingerprint]}],
                    }
                    for case in comparison.MODEL_CASES
                ],
            }
            for i, name in enumerate(comparison.ARMS)
        ]
        result = comparison.summarize(arms)
        self.assertTrue(result["matched_request_gate"])
        self.assertTrue(result["latency_gate"])
        self.assertEqual(result["paired_post_readiness_ms"]["candidate"]["n"], 7)
        slow = deepcopy(arms)
        slow[1]["rows"][0]["reply_text_ms"] = 1200
        self.assertFalse(comparison.summarize(slow)["latency_gate"])
        mismatched = deepcopy(arms)
        mismatched[1]["rows"][0]["observations"][0]["comparison_frames"] = [{"wrong": True}]
        self.assertFalse(comparison.summarize(mismatched)["matched_request_gate"])

    def test_actual_disposable_same_plain_requests_and_host_work(self):
        p = comparison.plain
        replies = {
            p.HOME.text: "You miss home while you're away. We can sit quietly.",
            p.BROTHER.text: "You miss your brother.",
            p.COFFEE.text: "You miss having morning coffee at home.",
            p.QUIET.text: "You miss your father. We can sit quietly.",
            p.CHAT.text: "Saturn is best known for its prominent rings.",
            p.DISAGREE.text: "No, the Moon is a natural satellite of Earth, not a planet.",
            p.CREATIVE.text: "'I remember home in every star I pass.'",
        }
        requests = []

        def fixture(_endpoint, payload, *_args, **_kwargs):
            requests.append(deepcopy(payload))
            text = payload["messages"][-1]["content"]
            return reasoning._PlanResponse(Response({"reply": replies[text], "action": None}).raw)

        with TemporaryDirectory() as folder, patch.object(reasoning, "_stream_local", side_effect=fixture):
            arms = []
            for name in comparison.ARMS:
                directory = Path(folder) / name
                directory.mkdir()
                config = comparison.configuration(name, directory, 32001)
                record = {"arm": name, "rows": []}
                counts = {"matching": 0, "wrong": 0}
                with comparison.request_mode(counts):
                    comparison.run_phase(directory, config, "fixture", threading.Event(), record)
                self.assertEqual(counts, {"matching": 7, "wrong": 0})
                self.assertTrue(record["normal_marker_verified"])
                self.assertTrue(all(row["pass"] for row in record["rows"]), json.dumps(record, default=str))
                work = next(row for row in record["rows"] if row["case"] == p.WORK.id)
                self.assertEqual(work["planning_path"], "company-direct-work-boundary")
                self.assertEqual(work["model_calls"], 0)
                arms.append(record)
            self.assertEqual(len(requests), 14)
            self.assertTrue(all(comparison.common_request(request) for request in requests))
            self.assertTrue(all("ZQ172" not in json.dumps(request) for request in requests))
            self.assertTrue(comparison.summarize(arms)["matched_request_gate"])
            self.assertNotIn(p.WORK.text, [request["messages"][-1]["content"] for request in requests])
            changed = deepcopy(work)
            changed["model_calls"] = 1
            self.assertFalse(comparison.grade(p.WORK, changed)["exact_host_only_route"])


if __name__ == "__main__":
    unittest.main()
