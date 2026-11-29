"""Actual loopback Pocket adapter requests during bounded reader retirement."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
import threading
import time
import unittest
from urllib.parse import parse_qs

from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech, RETIRED_READER_GRACE
from test_pilot_local_speech import loopback, wav


@contextmanager
def delayed_reader_retirement():
    records = []
    retiring, release = threading.Event(), threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            return

        def do_POST(self):
            fields = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode("ascii"))
            records.append((self.path, fields))
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(wav())))
            self.end_headers()
            self.wfile.write(wav())

    class DelayedRetirement(PocketSpeech):
        def _read_pcm(self, text, **kwargs):
            try:
                yield from super()._read_pcm(text, **kwargs)
            finally:
                if text == "Original.":
                    # Actual loopback reader finished its PCM/HTTP transport,
                    # but the owned reader is delayed before releasing its slot.
                    # This models a scheduler delay, not another native render.
                    retiring.set()
                    if not release.wait(2):
                        raise AssertionError("fixture failed to release retirement")

    with loopback(Handler) as port:
        renderer = DelayedRetirement(port)
        original = renderer.stream("Original.", current=lambda: True)
        try:
            first = next(original)
            assert first and len(first) % 2 == 0
            # Drain the second bounded frame, not EOF; the reader is held in
            # cleanup and cannot publish terminal success yet.
            next(original)
            assert retiring.wait(1)
            yield renderer, original, release, records
        finally:
            release.set()
            original.close()
            assert renderer._reader_slot.acquire(timeout=1)
            renderer._reader_slot.release()


class PocketHandoffTests(unittest.TestCase):
    def test_active_reader_busy_then_retired_reader_exact_handoff(self):
        with delayed_reader_retirement() as (renderer, original, release, records):
            start = time.monotonic()
            with self.assertRaisesRegex(LocalSpeechError, "local-speech-busy"):
                renderer.render("Live overlap.", current=lambda: True)
            self.assertLess(time.monotonic() - start, 0.1)
            self.assertEqual(len(records), 1)
            original.close()
            self.assertFalse(release.is_set())
            timer = threading.Timer(0.05, release.set)
            timer.start()
            try:
                start = time.monotonic()
                result = renderer.render("Corrected.", current=lambda: True)
                elapsed = time.monotonic() - start
            finally:
                release.set()
                timer.join()
            self.assertEqual(result, wav())
            self.assertGreaterEqual(elapsed, 0.025)
            self.assertLess(elapsed, 0.4)
            self.assertEqual(records, [("/tts", {"text": ["Original."]}), ("/tts", {"text": ["Corrected."]})])

    def test_never_dispatch_after_grace_expiry(self):
        with delayed_reader_retirement() as (renderer, original, release, records):
            original.close()
            start = time.monotonic()
            with self.assertRaisesRegex(LocalSpeechError, "local-speech-busy"):
                renderer.render("Never dispatch.", current=lambda: True)
            elapsed = time.monotonic() - start
            self.assertGreaterEqual(elapsed, RETIRED_READER_GRACE - 0.015)
            self.assertLess(elapsed, RETIRED_READER_GRACE + 0.15)
            self.assertEqual(len(records), 1)
            release.set()
            self.assertTrue(renderer._reader_slot.acquire(timeout=1))
            renderer._reader_slot.release()
            self.assertEqual(renderer.render("Later.", current=lambda: True), wav())
            self.assertEqual(records[-1], ("/tts", {"text": ["Later."]}))

    def test_stale_waiting_request_never_dispatches(self):
        with delayed_reader_retirement() as (renderer, original, release, records):
            original.close()
            stale = threading.Event()
            timer = threading.Timer(0.04, stale.set)
            timer.start()
            try:
                with self.assertRaisesRegex(LocalSpeechError, "stale-local-speech"):
                    renderer.render("Retired while waiting.", current=lambda: not stale.is_set())
            finally:
                timer.join()
            self.assertEqual(len(records), 1)
            release.set()
            self.assertTrue(renderer._reader_slot.acquire(timeout=1))
            renderer._reader_slot.release()
            self.assertEqual(renderer.render("Next current turn.", current=lambda: True), wav())
            self.assertEqual(len(records), 2)

    def test_current_changes_after_slot_acquired_no_post_or_leak(self):
        with delayed_reader_retirement() as (renderer, original, release, records):
            original.close()
            release.set()
            self.assertTrue(renderer._reader_slot.acquire(timeout=1))
            renderer._reader_slot.release()
            calls = 0

            def current():
                nonlocal calls
                calls += 1
                return calls < 3

            with self.assertRaisesRegex(LocalSpeechError, "stale-local-speech"):
                renderer.render("Stale after reserve.", current=current)
            self.assertEqual(len(records), 1)
            self.assertEqual(renderer.render("Fresh.", current=lambda: True), wav())
            self.assertEqual(len(records), 2)


if __name__ == "__main__":
    unittest.main()
