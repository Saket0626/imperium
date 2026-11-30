"""Exact partial-download recovery without live network."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import requests

from resume_tontaube_flash_assets import exact_digest, resume_file, segment


def response(data, start, end, total, *, status=206):
    reply = MagicMock(
        status_code=status,
        is_redirect=False,
        headers={
            "Content-Range": f"bytes {start}-{end}/{total}",
            "Content-Length": str(len(data)),
        },
    )
    reply.__enter__.return_value = reply
    reply.iter_content.return_value = [data]
    return reply


class FlashResumeTests(unittest.TestCase):
    def test_exact_range_and_bytes_only(self):
        session = MagicMock()
        session.get.return_value = response(b"def", 3, 5, 6)
        self.assertEqual(segment(session, "web/fixture.bin", 3, 5, 6), b"def")
        self.assertEqual(session.get.call_args.kwargs["headers"]["Range"], "bytes=3-5")
        session.get.return_value = response(b"def", 0, 2, 6)
        with self.assertRaisesRegex(ValueError, "range-not-exact"):
            segment(session, "web/fixture.bin", 3, 5, 6)
        short = response(b"d", 3, 5, 6)
        short.headers["Content-Length"] = "3"
        session.get.return_value = short
        with self.assertRaisesRegex(requests.ConnectionError, "range-truncated"):
            segment(session, "web/fixture.bin", 3, 5, 6)
        session.get.return_value = response(b"abcde", 3, 5, 6, status=200)
        with self.assertRaisesRegex(ValueError, "range-not-exact"):
            segment(session, "web/fixture.bin", 3, 5, 6)

    def test_resume_literal_prefix_and_verify_final_hash(self):
        with tempfile.TemporaryDirectory() as folder, patch("resume_tontaube_flash_assets.requests.Session"):
            root = Path(folder)
            partial = root / "fixture.bin.partial"
            partial.write_bytes(b"abc")
            expected = (6, "sha256", sha256(b"abcdef").hexdigest())
            with patch("resume_tontaube_flash_assets.segment", return_value=b"def") as transfer:
                report = resume_file(root, "fixture.bin", expected)
            self.assertEqual(report["initial_partial_bytes"], 3)
            self.assertEqual(transfer.call_args.args[2:], (3, 5, 6))
            self.assertTrue(exact_digest(root / "fixture.bin", expected))
            self.assertFalse(partial.exists())
            self.assertTrue(resume_file(root, "fixture.bin", expected)["reused_exact"])

    def test_never_publish_wrong_partial_or_append_wrong_range(self):
        with tempfile.TemporaryDirectory() as folder, patch("resume_tontaube_flash_assets.requests.Session"):
            root = Path(folder)
            partial = root / "fixture.bin.partial"
            partial.write_bytes(b"bad")
            expected = (6, "sha256", sha256(b"abcdef").hexdigest())
            with patch("resume_tontaube_flash_assets.segment", side_effect=ValueError("bad range")):
                with self.assertRaisesRegex(ValueError, "bad range"):
                    resume_file(root, "fixture.bin", expected)
            self.assertEqual(partial.read_bytes(), b"bad")
            with patch("resume_tontaube_flash_assets.segment", return_value=b"def"):
                with self.assertRaisesRegex(ValueError, "digest-mismatch"):
                    resume_file(root, "fixture.bin", expected)
            self.assertFalse((root / "fixture.bin").exists())
            self.assertEqual(partial.read_bytes(), b"baddef")

    def test_transfer_failure_reduces_window_at_same_offset(self):
        payload = b"abcdefghijk"
        expected = (len(payload), "sha256", sha256(payload).hexdigest())
        calls = []

        def transfer(_session, _name, start, end, total):
            calls.append((start, end, total))
            if len(calls) == 1:
                raise requests.exceptions.ChunkedEncodingError("fixture interruption")
            return payload[start : end + 1]

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("resume_tontaube_flash_assets.requests.Session"),
            patch("resume_tontaube_flash_assets.START_SEGMENT", 4),
            patch("resume_tontaube_flash_assets.MIN_SEGMENT", 1),
            patch("resume_tontaube_flash_assets.segment", side_effect=transfer),
        ):
            root = Path(folder)
            (root / "fixture.bin.partial").write_bytes(b"abc")
            report = resume_file(root, "fixture.bin", expected)
            self.assertEqual(calls[:3], [(3, 6, 11), (3, 4, 11), (5, 6, 11)])
            self.assertEqual(report["range_reductions"], 1)
            self.assertEqual(report["range_attempts"], 5)
            self.assertTrue(exact_digest(root / "fixture.bin", expected))

    def test_persistent_transfer_failure_keeps_prefix_and_stops(self):
        expected = (8, "sha256", sha256(b"abcdefgh").hexdigest())
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("resume_tontaube_flash_assets.requests.Session"),
            patch("resume_tontaube_flash_assets.START_SEGMENT", 4),
            patch("resume_tontaube_flash_assets.MIN_SEGMENT", 1),
            patch("resume_tontaube_flash_assets.segment", side_effect=requests.ConnectionError) as transfer,
        ):
            root = Path(folder)
            partial = root / "fixture.bin.partial"
            partial.write_bytes(b"ab")
            with self.assertRaises(requests.ConnectionError):
                resume_file(root, "fixture.bin", expected)
            self.assertEqual(
                [call.args[2:] for call in transfer.call_args_list],
                [(2, 5, 8), (2, 3, 8), (2, 2, 8), (2, 2, 8)],
            )
            self.assertEqual(partial.read_bytes(), b"ab")
            self.assertFalse((root / "fixture.bin").exists())
