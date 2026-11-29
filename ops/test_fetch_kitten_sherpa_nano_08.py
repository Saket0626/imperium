"""Closed 0.8 asset/dependency archive contract, no network or native import."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

import fetch_kitten_sherpa_nano as previous
from fetch_kitten_sherpa_nano_08 import (
    ASSETS,
    TOTAL,
    Asset,
    archive_contract,
    endpoint,
    headers_valid,
    wheel_entries,
)


class Kitten08AcquisitionTests(unittest.TestCase):
    def test_pins_and_ranges(self):
        self.assertEqual(TOTAL, 49069462)
        for asset in ASSETS:
            final = f"HTTP/1.1 206 Partial Content\r\nContent-Length: 10\r\nContent-Range: bytes 0-9/{asset.size}\r\nETag: {asset.etag}\r\n\r\n"
            self.assertTrue(headers_valid(asset, final, 0, 9))
            self.assertFalse(headers_valid(asset, final.replace("0-9", "1-10"), 0, 9))
            self.assertFalse(headers_valid(asset, final.replace(asset.etag, '"changed"'), 0, 9))
            self.assertTrue(endpoint(asset, asset.url))
            self.assertFalse(endpoint(asset, "https://evil.test/a"))
        self.assertFalse(endpoint(ASSETS[1], "https://github.com/a"))
        before = (previous.NAME, previous.DIGEST, previous.REQUIRED)
        with archive_contract():
            self.assertEqual(previous.REQUIRED, {"model.int8.onnx", "voices.bin", "tokens.txt"})
        self.assertEqual((previous.NAME, previous.DIGEST, previous.REQUIRED), before)

    def wheel(self, folder, *, bad=None):
        path = Path(folder) / ASSETS[1].name
        dist = "sherpa_onnx-1.13.2.dist-info"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(
                f"{dist}/METADATA",
                "Name: sherpa_onnx\nVersion: 1.13.2\nRequires-Dist: sherpa-onnx-core==1.13.2\n",
            )
            z.writestr(f"{dist}/WHEEL", "Tag: cp311-cp311-win_amd64\n")
            z.writestr("sherpa_onnx/__init__.py", "# fixture")
            if bad:
                z.writestr(bad, "fixture")
        asset = Asset(
            path.name,
            ASSETS[1].url,
            path.stat().st_size,
            sha256(path.read_bytes()).hexdigest(),
            ASSETS[1].etag,
        )
        return path, asset

    def test_explicit_private_wheel_layout(self):
        with TemporaryDirectory() as folder:
            path, asset = self.wheel(folder)
            entries, expanded = wheel_entries(path, asset)
            self.assertEqual(len(entries), 3)
            self.assertGreater(expanded, 0)
        for bad in (
            "../escape",
            "sherpa_onnx/../escape",
            "extra.pth",
            "sherpa_onnx/evil.pth",
            "sherpa_onnx/new.exe",
            "sherpa_onnx/__INIT__.py",
        ):
            with self.subTest(bad=bad), TemporaryDirectory() as folder:
                path, asset = self.wheel(folder, bad=bad)
                with self.assertRaises(ValueError):
                    wheel_entries(path, asset)


if __name__ == "__main__":
    unittest.main()
