import hashlib
import http.client
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from imperium.pilot import pocket_voice_catalog as catalog
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech


class StockVoiceBankTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.directory = Path(self.root.name)
        self.data = b"public synthetic embedding fixture"
        self.voice = catalog.StockVoice(
            "pocket-test",
            "Fixture",
            "fixture.safetensors",
            len(self.data),
            hashlib.sha256(self.data).hexdigest(),
        )
        self.path = self.directory / self.voice.filename
        self.path.write_bytes(self.data)
        self.mapping = patch.dict(catalog.STOCK_VOICES, {self.voice.id: self.voice}, clear=True)
        self.mapping.start()
        self.addCleanup(self.mapping.stop)

    def request(self, url, *, route=None, method="GET", headers=None):
        parsed = urlsplit(url)
        client = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=3)
        try:
            client.request(method, route or parsed.path, headers=headers or {})
            with client.getresponse() as response:
                return response.status, response.read()
        finally:
            client.close()

    def test_exact_verified_asset_only_and_closed_on_exit(self):
        bank = catalog.StockVoiceBank({self.voice.id: self.path})
        with bank:
            self.assertEqual(bank.available, (self.voice.id,))
            url = bank.url_for(self.voice.id)
            # Admission snapshots the verified bytes, not any later file contents.
            self.path.write_bytes(b"not the admitted asset")
            self.assertEqual(self.request(url), (200, self.data))
            self.assertEqual(self.request(url, route="/" + self.voice.filename)[0], 404)
            self.assertEqual(self.request(url, route=urlsplit(url).path + "?x=1")[0], 404)
            self.assertEqual(self.request(url, headers={"Host": "example.test"})[0], 404)
            self.assertEqual(self.request(url, headers={"Range": "bytes=0-1"})[0], 404)
            self.assertNotEqual(self.request(url, method="POST")[0], 200)
            with self.assertRaisesRegex(ValueError, "stock-voice-unavailable"):
                bank.url_for("https://example.test/other.safetensors")
        self.assertEqual(bank.available, ())
        with self.assertRaises(OSError):
            self.request(url)

    def test_unknown_asset_rejected_and_tampered_asset_not_admitted(self):
        with self.assertRaisesRegex(ValueError, "unknown-stock-voice"):
            catalog.StockVoiceBank({"unknown": self.path})
        self.path.write_bytes(self.data[::-1])
        self.assertFalse(catalog.verified_asset(self.path, self.voice))
        with catalog.StockVoiceBank({self.voice.id: self.path}) as bank:
            self.assertEqual(bank.available, ())
            with self.assertRaisesRegex(ValueError, "stock-voice-unavailable"):
                bank.url_for(self.voice.id)

    def test_discovery_and_cancellation(self):
        root = self.directory / catalog.STOCK_DIRECTORY
        root.mkdir()
        path = root / self.voice.filename
        path.write_bytes(self.data)
        self.assertEqual(
            catalog.installed_voices(self.directory, self.directory / "absent"),
            {self.voice.id: path.resolve()},
        )
        self.assertEqual(
            catalog.installed_voices(self.directory, self.directory / "absent", current=lambda: False), {}
        )

    def test_renderer_selects_only_admitted_stock_identifiers(self):
        with catalog.StockVoiceBank({self.voice.id: self.path}) as bank:
            speech = PocketSpeech(12345, stock_bank=bank)
            self.assertEqual(speech.stock_voice, "pocket-george")
            with self.assertRaisesRegex(LocalSpeechError, "stock-voice-unavailable"):
                speech.select_stock_voice("http://127.0.0.1:9/unknown")
            with self.assertRaisesRegex(LocalSpeechError, "stock-voice-unavailable"):
                speech.preview("file:///secret.safetensors", current=lambda: True)
            speech.select_stock_voice(self.voice.id)
            self.assertEqual(speech.stock_voice, self.voice.id)
            self.assertEqual(bank.served_counts(), {self.voice.id: 0})


if __name__ == "__main__":
    unittest.main()
