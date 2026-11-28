"""Check the standalone listening artifact without any user audio or provider."""

import base64
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import build_stock_voice_listening as listening


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = {}
        self.inside = None
        self.meta = {}
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self.inside = attrs.get("id", "script")
            self.scripts[self.inside] = ""
        if tag == "meta" and "http-equiv" in attrs:
            self.meta[attrs["http-equiv"]] = attrs["content"]
        if tag == "a":
            self.links.append(attrs.get("href"))

    def handle_endtag(self, tag):
        if tag == "script":
            self.inside = None

    def handle_data(self, text):
        if self.inside is not None:
            self.scripts[self.inside] += text


class StockVoiceListeningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "input"
        self.source.mkdir()
        records = []
        sequence = 0
        self.wavs = {}
        for voice in listening.VOICES:
            for p in range(3):
                for r in range(2):
                    sequence += 1
                    pcm = sequence.to_bytes(2, "little", signed=True) * 480
                    name = f"{voice}-{p}-{r}.wav"
                    path = self.source / name
                    with wave.open(str(path), "wb") as wav:
                        wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                        wav.writeframes(pcm)
                    self.wavs[voice, p, r] = path.read_bytes()
                    records.append({"voice": voice, "phrase": p, "repeat": r, "frames": 480,
                                    "file": name, "pcm_sha256": sha256(pcm).hexdigest()})
        self.report = json.dumps({"rows": records}).encode()
        (self.source / "report.json").write_bytes(self.report)
        self.hash = sha256(self.report).hexdigest()

    def test_closed_binding_blinded_listener_and_separate_key(self):
        out = self.root / "comparison"
        order = listening.VOICES[::-1]
        with patch.object(listening, "REPORT_HASH", self.hash):
            result = listening.build(self.source, out, order=order)
        self.assertEqual((result["clips"], result["human_ratings"], result["spend"]), (24, 0, 0))
        page_path = out / "listener/index.html"
        page_text = page_path.read_text(encoding="utf-8")
        self.assertEqual(result["listener_sha256"], sha256(page_path.read_bytes()).hexdigest())
        page = Page()
        page.feed(page_text)
        data = json.loads(page.scripts["clips"])
        self.assertEqual(list(data["audio"]), list("ABCD"))
        for label, voice in zip("ABCD", order):
            self.assertNotIn(voice, page_text)
            for p in range(3):
                for r in range(2):
                    uri = data["audio"][label][p][r]
                    self.assertTrue(uri.startswith("data:audio/wav;base64,"))
                    self.assertEqual(base64.b64decode(uri.split(",")[1]), self.wavs[voice, p, r])
        script_hash = base64.b64encode(sha256(page.scripts["script"].encode()).digest()).decode()
        self.assertIn("'sha256-" + script_hash + "'", page.meta["Content-Security-Policy"])
        self.assertIn("connect-src 'none'", page.meta["Content-Security-Policy"])
        self.assertEqual(page.links, ["../voice-key.html"])
        key = json.loads((out / "private-key.json").read_text())
        self.assertEqual(key["voice_assignment"], dict(zip("ABCD", order)))
        self.assertNotIn("localStorage", page.scripts["script"])
        self.assertNotIn("fetch(", page.scripts["script"])

    def test_unknown_report_and_changed_pcm_never_admitted(self):
        with self.assertRaisesRegex(ValueError, "unknown-stock-probe-report"):
            listening.verified(self.source)
        path = self.source / "pocket-george-0-0.wav"
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
        with patch.object(listening, "REPORT_HASH", self.hash):
            with self.assertRaisesRegex(ValueError, "wrong-stock-probe-pcm"):
                listening.verified(self.source)

    def test_trailing_bytes_and_nonfresh_output_refused(self):
        path = self.source / "pocket-george-0-0.wav"
        path.write_bytes(path.read_bytes() + b"extra")
        with patch.object(listening, "REPORT_HASH", self.hash):
            with self.assertRaisesRegex(ValueError, "wrong-stock-probe-container"):
                listening.verified(self.source)
            path.write_bytes(self.wavs["pocket-george", 0, 0])
            out = self.root / "output"
            listening.build(self.source, out, order=listening.VOICES)
            with self.assertRaises(FileExistsError):
                listening.build(self.source, out, order=listening.VOICES)
            with self.assertRaisesRegex(ValueError, "invalid-voice-assignment"):
                listening.build(self.source, self.root / "other", order=["x"] * 4)


if __name__ == "__main__":
    unittest.main()
