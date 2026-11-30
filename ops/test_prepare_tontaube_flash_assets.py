"""Public asset acquisition boundaries; no network or native load."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from prepare_tontaube_flash_assets import fetch, public_origin


class FlashAssetTests(unittest.TestCase):
    def test_public_origin_is_not_arbitrary_redirect_or_credentials(self):
        self.assertTrue(public_origin("https://huggingface.co/x"))
        self.assertTrue(public_origin("https://cas-bridge.xethub.hf.co/x"))
        for value in (
            "http://huggingface.co/x",
            "https://huggingface.co.evil.test/x",
            "https://evil.test/x",
            "https://user@huggingface.co/x",
            "https://huggingface.co:444/x",
        ):
            self.assertFalse(public_origin(value))

    def test_digest_and_exact_size_before_publishing(self):
        raw = b"synthetic fixture"
        expected = (len(raw), "sha256", sha256(raw).hexdigest())
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("prepare_tontaube_flash_assets.requests.Session") as factory,
        ):
            root = Path(folder)
            response = MagicMock(
                status_code=200, is_redirect=False, headers={"Content-Length": str(len(raw))}
            )
            response.__enter__.return_value = response
            response.iter_content.return_value = [raw]
            session = factory.return_value.__enter__.return_value
            session.get.return_value = response
            row = fetch(root, "web/example.bin", expected)
            self.assertTrue(row["verified_pinned_digest"])
            self.assertEqual((root / "web/example.bin").read_bytes(), raw)
            with self.assertRaisesRegex(ValueError, "preserve-existing"):
                fetch(root, "web/example.bin", expected)

            with self.assertRaisesRegex(ValueError, "digest-mismatch"):
                fetch(root, "web/wrong.bin", (len(raw), "sha256", "0" * 64))
            self.assertFalse((root / "web/wrong.bin").exists())
            self.assertTrue((root / "web/wrong.bin.partial").exists())

    def test_unapproved_redirect_is_never_followed(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("prepare_tontaube_flash_assets.requests.Session") as factory,
        ):
            session = factory.return_value.__enter__.return_value
            session.get.return_value = MagicMock(
                is_redirect=True, headers={"Location": "https://evil.test/asset"}
            )
            with self.assertRaisesRegex(ValueError, "unapproved-public-download-origin"):
                fetch(Path(folder), "web/example.bin", (1, "sha256", "0" * 64))
            self.assertEqual(session.get.call_count, 1)
