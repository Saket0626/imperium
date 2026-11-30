"""The fixed public stock preview cache never contains conversation or authority."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest
from types import SimpleNamespace

from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech, STOCK_PREVIEW_TEXT


@contextmanager
def health():
    state = {"status": 200, "requests": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            assert self.path == "/health"
            state["requests"] += 1
            self.send_response(state["status"])
            self.send_header("Content-Length", "0")
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server.server_port, state
        finally:
            server.shutdown()
            worker.join(3)
            assert not worker.is_alive()


class MeasuredFixture(PocketSpeech):
    def __init__(self, port, *, cache=True):
        bank = SimpleNamespace(available=("pocket-george", "pocket-alba"))
        super().__init__(port, stock_bank=bank, cache_stock_previews=cache)
        self.calls = []
        self.retire = None

    def stream(self, text, *, current, _preview_voice=None):
        self.calls.append((text, _preview_voice))
        yield b"\x01\x01" * 300 if _preview_voice != "pocket-alba" else b"\x02\x02" * 300
        if self.retire:
            self.retire()


class StockPreviewCacheTests(unittest.TestCase):
    def test_exact_per_voice_replay_and_separate_ordinary_narration(self):
        with health() as (port, state):
            renderer = MeasuredFixture(port)

            def current():
                return True

            first = renderer.preview("pocket-george", current=current)
            other = renderer.preview("pocket-alba", current=current)
            self.assertNotEqual(first, other)
            self.assertEqual(renderer.preview("pocket-george", current=current), first)
            self.assertEqual(renderer.preview("pocket-alba", current=current), other)
            self.assertEqual(
                renderer.calls, [(STOCK_PREVIEW_TEXT, "pocket-george"), (STOCK_PREVIEW_TEXT, "pocket-alba")]
            )
            self.assertEqual(state["requests"], 2)
            renderer.render("A private synthetic conversation fixture.", current=current)
            renderer.render("A private synthetic conversation fixture.", current=current)
            self.assertEqual(len(renderer.calls), 4)
            self.assertEqual(set(renderer._preview_bytes), {"pocket-george", "pocket-alba"})

    def test_failed_sidecar_stale_or_unknown_never_uses_cached_preview(self):
        with health() as (port, state):
            renderer = MeasuredFixture(port)
            renderer.preview("pocket-george", current=lambda: True)
            with self.assertRaisesRegex(LocalSpeechError, "stale"):
                renderer.preview("pocket-george", current=lambda: False)
            with self.assertRaisesRegex(LocalSpeechError, "stock-voice-unavailable"):
                renderer.preview("unknown", current=lambda: True)
            state["status"] = 503
            with self.assertRaisesRegex(LocalSpeechError, "local-speech-unavailable"):
                renderer.preview("pocket-george", current=lambda: True)
            self.assertEqual(len(renderer.calls), 1)
            self.assertEqual(state["requests"], 1)

    def test_retired_first_render_never_publishes_and_fixture_default_unchanged(self):
        with health() as (port, state):
            renderer = MeasuredFixture(port)
            current = [True]
            renderer.retire = lambda: current.__setitem__(0, False)
            with self.assertRaisesRegex(LocalSpeechError, "stale"):
                renderer.preview("pocket-george", current=lambda: current[0])
            self.assertEqual(renderer._preview_bytes, {})
            original = MeasuredFixture(port, cache=False)
            original.preview("pocket-george", current=lambda: True)
            original.preview("pocket-george", current=lambda: True)
            self.assertEqual(len(original.calls), 2)
            self.assertEqual(original._preview_bytes, {})
            self.assertEqual(state["requests"], 0)
