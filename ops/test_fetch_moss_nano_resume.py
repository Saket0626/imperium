"""No-network tests for exact bounded acquisition and crash recovery."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fetch_moss_nano_resume as runner


BODY = b"0123456789abcdef"
NAME = "models/fixture.data"
URL = "https://huggingface.co/fixture"


class ResumeTests(unittest.TestCase):
    def test_exact_final_range_and_origin(self):
        headers = "HTTP/1.1 302 Found\r\nLocation: not-recorded\r\n\r\nHTTP/2 206\r\nContent-Range: bytes 4-7/16\r\n\r\n"
        self.assertTrue(runner.final_content_range(headers, 4, 7, 16))
        self.assertFalse(runner.final_content_range(headers, 0, 3, 16))
        self.assertFalse(runner.final_content_range(headers.replace("206", "200"), 4, 7, 16))
        self.assertFalse(runner.final_content_range(headers.replace("/16", "/17"), 4, 7, 16))
        self.assertFalse(runner.allowed_url("https://unrelated.example/file"))
        self.assertFalse(runner.allowed_url("http://huggingface.co/file"))
        self.assertTrue(runner.allowed_url("https://cas-bridge.xethub.hf.co/file"))

    def scenario(self, initial_failure=False, *, bad_digest=False, tamper=False, crash_tail=False):
        calls = []
        expected = [(NAME, URL, len(BODY), sha256(BODY).hexdigest() if not bad_digest else "0" * 64)]
        with TemporaryDirectory() as folder:
            output = Path(folder)
            final = output / NAME
            part = final.with_suffix(".data.part")

            def first(_curl, _url, destination, start, end, size):
                calls.append((start, end, size))
                if initial_failure and start >= 4:
                    destination.write_bytes(b"unverified")
                    return "curl-28"
                destination.write_bytes(BODY[start : end + 1])
                return None

            def second(_curl, _url, destination, start, end, size):
                calls.append((start, end, size))
                destination.write_bytes(BODY[start : end + 1])
                return None

            with (
                patch.object(runner, "assets", return_value=expected),
                patch.object(runner, "CHUNK", 4),
                patch.object(runner, "MAX_ATTEMPTS", 2),
                patch.object(runner.shutil, "which", return_value="fixture-curl"),
                patch.object(runner.time, "sleep"),
            ):
                with patch.object(runner, "get_chunk", side_effect=first):
                    if bad_digest:
                        with self.assertRaisesRegex(ValueError, "asset-hash-mismatch"):
                            runner.run(output, 60)
                        self.assertFalse(final.exists())
                        self.assertFalse((output / "acquisition.json").exists())
                        return
                    self.assertEqual(runner.run(output, 60), 1 if initial_failure else 0)
                if initial_failure:
                    self.assertEqual(part.read_bytes(), BODY[:4])
                    self.assertFalse(final.exists())
                    recorded = json.loads((output / "progress.json").read_text())
                    self.assertEqual(recorded["status"], "range-blocked")
                    self.assertEqual(recorded["checkpoint_range_bytes"], 4)
                    self.assertEqual(calls, [(0, 3, 16), (4, 7, 16), (4, 7, 16)])
                    if crash_tail:
                        with part.open("ab") as stream:
                            stream.write(b"crash")
                    if tamper:
                        part.write_bytes(b"abcd")
                    calls.clear()
                    with patch.object(runner, "get_chunk", side_effect=second):
                        if tamper:
                            with self.assertRaisesRegex(ValueError, "partial-chunk-changed"):
                                runner.run(output, 60)
                            self.assertFalse(calls)
                            self.assertFalse(final.exists())
                            return
                        self.assertEqual(runner.run(output, 60), 0)
                        self.assertEqual(calls, [(4, 7, 16), (8, 11, 16), (12, 15, 16)])
                self.assertEqual(final.read_bytes(), BODY)
                self.assertFalse(part.exists())
                self.assertTrue(json.loads((output / "acquisition.json").read_text())["complete"])

    def test_final_digest_before_publication(self):
        self.scenario(bad_digest=True)

    def test_resume_preserves_checkpoint_and_excludes_uncommitted_tail(self):
        self.scenario(initial_failure=True, crash_tail=True)

    def test_tampered_partial_stops_without_request(self):
        self.scenario(initial_failure=True, tamper=True)

    def test_complete_publication(self):
        self.scenario()

    def test_explicit_stop_never_dispatches(self):
        with TemporaryDirectory() as folder:
            output = Path(folder)
            (output / "stop-acquisition").touch()
            with (
                patch.object(runner.shutil, "which", return_value="fixture-curl"),
                patch.object(runner, "get_chunk") as network,
            ):
                self.assertEqual(runner.run(output, 60), 1)
                network.assert_not_called()
            self.assertEqual(json.loads((output / "progress.json").read_text())["status"], "stopped")


if __name__ == "__main__":
    unittest.main()
