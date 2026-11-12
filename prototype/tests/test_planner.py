"""Planner admission tests for the closed synthetic profile."""

from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.planner import plan_fixture


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _plan(content: bytes, start: int, end: int, **kwargs):
    payload = {
        "source_id": "src-1",
        "revision": "rev-1",
        "expected_sha256": _digest(content),
    }
    payload.update(kwargs)
    return plan_fixture(content, start=start, end=end, **payload)


class PlannerTests(unittest.TestCase):
    def test_apply_override_and_keep_baseline_copy_source_tokens(self):
        override = _record("base_a", "apply-override", "over_b", final=b"\n")
        kept = _record("base_a", "keep-baseline", "over_b", final=b"")
        applied = _plan(override, 0, len(override))
        baseline = _plan(kept, 0, len(kept))
        self.assertEqual(applied["status"], "supported")
        self.assertEqual(applied["value"], "over_b")
        self.assertEqual(applied["reason"], "apply-override")
        self.assertEqual(baseline["status"], "supported")
        self.assertEqual(baseline["value"], "base_a")
        self.assertEqual(baseline["reason"], "keep-baseline")

    def test_identity_metadata_is_the_exact_bytes(self):
        content = _record("slot_a", "apply-override", "slot_b", final=b"\n")
        result = _plan(content, 0, len(content), source_id="source-alpha", revision="r7")
        self.assertEqual(
            result["citation"],
            {
                "source_id": "source-alpha",
                "revision": "r7",
                "sha256": _digest(content),
                "start": 0,
                "end": len(content),
                "offset_basis": "utf8-bytes",
            },
        )

    def test_changed_hash_does_not_read_the_span(self):
        content = _record("slot_a", "apply-override", "slot_b")
        result = _plan(content, 0, len(content), expected_sha256="0" * 64)
        self.assertEqual(result["status"], "invalid-citation")
        self.assertEqual(result["reason"], "hash-mismatch")
        self.assertIsNone(result["value"])
        self.assertEqual(result["citation"]["sha256"], _digest(content))

    def test_changed_source_byte_outside_the_span(self):
        body = _record("slot_a", "apply-override", "slot_b")
        content = body + "🙂".encode()
        flipped = bytearray(content)
        flipped[-1] ^= 0x01
        result = plan_fixture(
            content,
            source_id="src-1",
            revision="rev-1",
            expected_sha256=_digest(bytes(flipped)),
            start=0,
            end=len(body),
        )
        self.assertEqual(result["status"], "invalid-citation")
        self.assertEqual(result["reason"], "hash-mismatch")
        self.assertIsNone(result["value"])

    def test_final_bare_cr_is_unparsed_and_still_hashed(self):
        content = b"baseline:A\ncondition:keep-baseline\noverride:B\r"
        result = _plan(content, 0, len(content))
        self.assertEqual(result["status"], "unparsed")
        self.assertEqual(result["reason"], "unrecognized-wording")
        self.assertIsNone(result["value"])
        self.assertEqual(result["citation"]["sha256"], _digest(content))

    def test_crlf_is_a_declared_ending_and_stays_in_the_hash(self):
        content = _record("slot_a", "apply-override", "slot_b", sep=b"\r\n", final=b"\r\n")
        normalized = content.replace(b"\r\n", b"\n")
        result = _plan(content, 0, len(content))
        self.assertEqual(result["status"], "supported")
        self.assertEqual(result["value"], "slot_b")
        self.assertEqual(result["citation"]["sha256"], _digest(content))
        self.assertNotEqual(result["citation"]["sha256"], _digest(normalized))

    def test_bom_is_not_stripped(self):
        body = _record("slot_a", "apply-override", "slot_b")
        content = b"\xef\xbb\xbf" + body
        whole = _plan(content, 0, len(content))
        shifted = _plan(content, 3, len(content))
        self.assertEqual(whole["status"], "unparsed")
        self.assertEqual(shifted["status"], "supported")
        self.assertEqual(shifted["value"], "slot_b")
        self.assertEqual(shifted["citation"]["sha256"], _digest(content))

    def test_empty_source_and_empty_selection(self):
        empty = _plan(b"", 0, 0)
        self.assertEqual(empty["status"], "unparsed")
        self.assertEqual(empty["reason"], "empty-source")
        content = _record("slot_a", "apply-override", "slot_b")
        selection = _plan(content, 0, 0)
        self.assertEqual(selection["status"], "unparsed")
        self.assertEqual(selection["reason"], "empty-selection")
        self.assertIsNone(selection["value"])

    def test_utf8_boundary_and_emoji_span(self):
        mark = "🙂".encode()
        content = b"abc" + mark + b"xyz"
        split = _plan(content, 3, 5)
        self.assertEqual(split["status"], "invalid-citation")
        self.assertEqual(split["reason"], "utf8-boundary")
        whole = _plan(content, 3, 3 + len(mark))
        self.assertEqual(whole["status"], "unparsed")
        self.assertEqual(whole["reason"], "unrecognized-wording")

    def test_unknown_basis_and_inverted_bounds(self):
        content = _record("slot_a", "apply-override", "slot_b")
        unknown = _plan(content, 0, len(content), offset_basis="unicode-codepoint")
        self.assertEqual(unknown["status"], "invalid-citation")
        self.assertEqual(unknown["reason"], "unknown-basis")
        self.assertEqual(unknown["citation"]["sha256"], "")
        bounds = _plan(content, 4, 2)
        self.assertEqual(bounds["reason"], "bad-bounds")

    def test_unknown_and_missing_condition(self):
        unknown = _record("slot_a", "later", "slot_b")
        missing = b"baseline:slot_a\noverride:slot_b\n"
        unknown_result = _plan(unknown, 0, len(unknown))
        missing_result = _plan(missing, 0, len(missing))
        self.assertEqual(unknown_result["status"], "conditional-incomplete")
        self.assertEqual(unknown_result["reason"], "unknown-condition")
        self.assertIsNone(unknown_result["value"])
        self.assertEqual(missing_result["status"], "conditional-incomplete")
        self.assertEqual(missing_result["reason"], "missing-condition")
        self.assertIsNone(missing_result["value"])

    def test_other_wording_is_unparsed(self):
        prose = b"Bring the closed fixture record.\n"
        result = _plan(prose, 0, len(prose))
        self.assertEqual(result["status"], "unparsed")
        self.assertEqual(result["reason"], "unrecognized-wording")
        self.assertIsNone(result["value"])

    def test_caps_reject_before_a_matching_hash_is_required(self):
        huge = b"a" * 65537
        source = plan_fixture(
            huge,
            source_id="src-1",
            revision="rev-1",
            expected_sha256="not-a-digest",
            start=0,
            end=1,
        )
        self.assertEqual(source["reason"], "source-too-large")
        self.assertEqual(source["citation"]["sha256"], "")
        span = _plan(b"abc", 0, 4097)
        self.assertEqual(span["status"], "invalid-citation")
        self.assertEqual(span["reason"], "span-too-large")
        self.assertEqual(span["citation"]["sha256"], "")


def _record(
    baseline: str,
    condition: str,
    override: str,
    *,
    sep: bytes = b"\n",
    final: bytes = b"\n",
) -> bytes:
    body = sep.join(
        (
            f"baseline:{baseline}".encode("ascii"),
            f"condition:{condition}".encode("ascii"),
            f"override:{override}".encode("ascii"),
        )
    )
    return body + final


if __name__ == "__main__":
    unittest.main()
