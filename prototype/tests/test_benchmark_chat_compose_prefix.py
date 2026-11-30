"""Guard synthetic chat/compose prompt-prefix research from broadening scope."""

import copy
import unittest

import benchmark_chat_compose_prefix as study
from imperium.pilot import literal_composition, reasoning


def draft_payload(instruction, version):
    return {
        "model": "local-fixture",
        "messages": [
            {
                "role": "system",
                "content": instruction + "\nInstruction version: " + version + "\nAvailable capabilities: {}",
            },
            {"role": "user", "content": "fixture data only"},
        ],
        "max_tokens": 256,
        "temperature": 0.4,
        "response_format": {"type": "json_schema", "json_schema": {"schema": reasoning._plan_schema({})}},
    }


class ComposeCacheResearchTests(unittest.TestCase):
    def test_both_exact_compose_lanes_keep_data_schema_and_decoding(self):
        for instruction, version in [
            (literal_composition.INSTRUCTION, literal_composition.VERSION),
            (reasoning._COMPOSITION, reasoning.COMPOSITION_INSTRUCTION_VERSION),
        ]:
            with self.subTest(version=version):
                source = draft_payload(instruction, version)
                saved = copy.deepcopy(source)
                changed = study.prefix_payload(source)
                self.assertEqual(source, saved)
                self.assertEqual(
                    changed["messages"][0]["content"], study.PREFIX + "\n\n" + saved["messages"][0]["content"]
                )
                self.assertEqual(changed["messages"][1:], saved["messages"][1:])
                self.assertEqual(
                    {k: v for k, v in changed.items() if k != "messages"},
                    {k: v for k, v in saved.items() if k != "messages"},
                )

    def test_altered_scope_rejected(self):
        source = draft_payload(reasoning._COMPOSITION, reasoning.COMPOSITION_INSTRUCTION_VERSION)
        source["messages"].insert(1, {"role": "user", "content": "historical data"})
        with self.assertRaisesRegex(ValueError, "unexpected-draft-contract"):
            study.prefix_payload(source)
        source = draft_payload(reasoning._COMPOSITION, reasoning.COMPOSITION_INSTRUCTION_VERSION)
        source["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"].append(
            {"type": "object"}
        )
        with self.assertRaisesRegex(ValueError, "unexpected-draft-contract"):
            study.prefix_payload(source)

    def test_unrelated_ordinary_prompt_untouched(self):
        source = draft_payload(reasoning.SYSTEM, reasoning.INSTRUCTION_VERSION)
        self.assertIs(study.prefix_payload(source), source)

    def test_quality_failure_prevents_speed_gate(self):
        states = [
            {
                "phase": phase,
                "mode": mode,
                "case": str(i),
                "reply_text_ms": 100 if mode == "candidate" else 300,
                "pass": not (mode == "candidate" and i == 1),
                "observations": [],
            }
            for phase in study.PHASES
            for mode in ("baseline", "candidate")
            for i in range(3)
        ]
        result = study.summarize({"rows": states})
        self.assertGreater(result["median_reduction_percent"], 60)
        self.assertFalse(result["matched_quality"])
        self.assertFalse(result["research_gate"])
        self.assertFalse(result["promotion"])
