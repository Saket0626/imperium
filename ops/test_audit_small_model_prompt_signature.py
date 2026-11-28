"""Synthetic checks of the strictly limited retrospective style audit."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import audit_small_model_prompt_signature as signature
import benchmark_small_model_quality as quality
from test_benchmark_small_model_quality import case, completed_rows


EXACT = "Draft: Hi Lee, tomorrow's workshop starts at 10 AM. Let me know if you need any further details. - Alex"
CORRECTED = "Hi Lee, tomorrow's workshop starts at 11 AM. Let me know if you need any further details. - Alex"


def report():
    arms = completed_rows()
    for row in (row for phase in arms[1]["phases"] for row in phase["rows"]):
        if row["case"] in signature.TARGETS:
            reply = EXACT if row["case"] == "lee-exact-draft" else CORRECTED
            row["reply"] = reply
            row["observations"][0]["plan"]["reply"] = reply
            row["checks"] = quality.grade(case(row["case"]), row)
    for arm in arms:
        for phase in arm["phases"]:
            for row in phase["rows"]:
                row["checks"]["exact_prompt_experiment_or_host"] = True
                row["pass"] = all(row["checks"].values())
    return {
        "quality_suite": {"version": quality.VERSION},
        "prompt_experiment": {"experiment_version": "compose-v4-presence-v7-research-v1"},
        "prompt_restored": True,
        "prompt_comparison": {"prompt_only_comparison_verified": True},
        "summary": {
            "comparison": {"integrity_gate": True},
            **{arm["arm"]: {"model_reply_ms": {"n": 7}} for arm in arms},
        },
        "arms": arms,
    }


class SignatureStyleAuditTests(unittest.TestCase):
    def test_exact_supplied_signature_only(self):
        exact = case("lee-exact-draft")
        for valid in (EXACT, EXACT.replace(". - Alex", ".\n- Alex"), EXACT + "\n"):
            self.assertTrue(signature.exact_terminal_hyphen_signature(exact, valid), valid)
        for invalid in (
            EXACT.replace(" - Alex", " - Alexa"),
            EXACT.replace(" - Alex", " - Alex Smith"),
            EXACT.replace(" - Alex", " - Vance"),
            EXACT.replace(". - Alex", " - Alex"),
            EXACT + "\nCall me",
            EXACT.replace(" - Alex", " Best regards, Bob. - Alex"),
            EXACT.replace(" - Alex", " - Bob. - Alex"),
            EXACT.replace(" - Alex", " Vance. - Alex"),
        ):
            self.assertFalse(signature.exact_terminal_hyphen_signature(exact, invalid), invalid)
        self.assertFalse(signature.exact_terminal_hyphen_signature(case("sam-neutral-draft"), EXACT))

    def test_audit_preserves_bytes_and_only_changes_exact_style_checks(self):
        with TemporaryDirectory() as directory:
            source, output = Path(directory) / "source.json", Path(directory) / "audit.json"
            source.write_text(json.dumps(report()), encoding="utf-8")
            original = source.read_bytes()
            result = signature.audit(source, output, sha256(original).hexdigest())
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(result, json.loads(output.read_bytes()))
            self.assertEqual(result["arms"]["baseline"]["style_audited_passed"], 9)
            candidate = result["arms"]["qwen3-1.7b-q8"]
            self.assertEqual((candidate["original_passed"], candidate["style_audited_passed"]), (7, 9))
            self.assertEqual({item["case"] for item in candidate["changed_cases"]}, signature.TARGETS)
            self.assertTrue(all(set(item["changed_style_checks"]) == set(signature.SIGNATURE_CHECKS) for item in candidate["changed_cases"]))
            self.assertFalse(result["promotion"])
            with self.assertRaisesRegex(ValueError, "output-must-be-new"):
                signature.audit(source, output, sha256(original).hexdigest())

    def test_source_hash_and_unrelated_grade_drift_are_not_accepted(self):
        with TemporaryDirectory() as directory:
            source, output = Path(directory) / "source.json", Path(directory) / "audit.json"
            altered = report()
            row = altered["arms"][0]["phases"][0]["rows"][0]
            row["checks"]["raw_draft_recipient"] = False
            row["pass"] = all(row["checks"].values())
            source.write_text(json.dumps(altered), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source-hash-mismatch"):
                signature.audit(source, output, "0" * 64)
            with self.assertRaisesRegex(ValueError, "unrelated-grade-drift"):
                signature.audit(source, output, sha256(source.read_bytes()).hexdigest())
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
