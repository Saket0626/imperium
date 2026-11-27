from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fetch_pocket_stock_voices import fetch
from imperium.pilot.pocket_voice_catalog import StockVoice


class Response:
    url = "https://example.invalid/pinned-public-fixture"
    status_code = 200

    def __init__(self, chunks):
        self.chunks = chunks

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def iter_content(self, **_kwargs):
        yield from self.chunks


class HTTP:
    def __init__(self, chunks):
        self.response = Response(chunks)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


class StockFetchTests(unittest.TestCase):
    def test_verified_install_then_no_network_and_no_overwrite(self):
        data = b"synthetic stock voice"
        voice = StockVoice(
            "pocket-fixture", "Fixture", "fixture.safetensors", len(data), sha256(data).hexdigest()
        )
        with TemporaryDirectory() as folder:
            root = Path(folder)
            http = HTTP([data[:3], b"", data[3:]])
            self.assertEqual(fetch(voice, root, http=http), "downloaded-verified")
            self.assertEqual((root / voice.filename).read_bytes(), data)
            self.assertEqual(len(http.calls), 1)
            self.assertEqual(fetch(voice, root, http=http), "already-verified")
            self.assertEqual(len(http.calls), 1)
            (root / voice.filename).write_bytes(data[::-1])
            with self.assertRaisesRegex(ValueError, "existing-stock-voice-digest-mismatch"):
                fetch(voice, root, http=http)
            self.assertEqual(len(http.calls), 1)
            self.assertEqual((root / voice.filename).read_bytes(), data[::-1])

    def test_bounded_invalid_payload_leaves_no_asset_or_temporary_file(self):
        data = b"synthetic stock voice"
        voice = StockVoice(
            "pocket-fixture", "Fixture", "fixture.safetensors", len(data), sha256(data).hexdigest()
        )
        for chunks in ([data + b"extra"], [data[::-1]], [b"short"]):
            with self.subTest(chunks=chunks), TemporaryDirectory() as folder:
                root = Path(folder)
                with self.assertRaisesRegex(ValueError, "stock-voice-(size|digest)-mismatch"):
                    fetch(voice, root, http=HTTP(chunks))
                self.assertEqual(list(root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
