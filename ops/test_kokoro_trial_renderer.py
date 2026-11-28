"""Synthetic callback contract tests; do not load an ONNX model or audio."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import struct
import sys
from threading import Event
from types import SimpleNamespace
import unittest
import wave

from imperium.pilot.local_speech import LocalSpeechError, SAMPLE_RATE
from kokoro_trial_renderer import KokoroTrialRenderer, MAX_SAMPLES, numpy_pcm


def encode(values):
    return struct.pack(f"<{len(values)}h", *values)


class Engine:
    sample_rate = SAMPLE_RATE

    def __init__(self, parts, *, returned=None, gate=None):
        self.parts = parts
        self.returned = returned
        self.gate = gate
        self.started = Event()
        self.results = []
        self.calls = 0

    def generate(self, text, *, sid, speed, callback):
        assert text and sid == 9 and speed == 1
        self.calls += 1
        self.started.set()
        if self.gate is not None:
            assert self.gate.wait(3)
        output = []
        for part in self.parts:
            accepted = callback(part, 0.5)
            self.results.append(accepted)
            if not accepted:
                break
            output += list(part)
        return SimpleNamespace(
            samples=self.returned if self.returned is not None else output,
            sample_rate=SAMPLE_RATE,
        )


class KokoroTrialTests(unittest.TestCase):
    def test_numpy_pcm_canonicalizes_native_ndarray_and_python_float_vector(self):
        deps = Path(__file__).resolve().parents[1] / ".vance/kokoro-voice-env/Lib/site-packages"
        if deps.is_dir():
            sys.path.insert(0, str(deps))
        try:
            import numpy as np
        except ImportError:
            self.skipTest("optional installed NumPy not available")
        finally:
            if deps.is_dir():
                sys.path.remove(str(deps))
        # These values straddle quantization half-steps: dtype-inferred
        # float64 multiplication previously returned different PCM words.
        native = np.asarray([0.42281869053840637, -0.9642781019210815], dtype=np.float32)
        python_vector = native.tolist()
        old_callback = np.rint(np.clip(native, -1, 1) * 32767).astype("<i2").tobytes()
        old_return = np.rint(np.clip(np.asarray(python_vector), -1, 1) * 32767).astype("<i2").tobytes()
        self.assertNotEqual(old_callback, old_return)
        self.assertEqual(numpy_pcm(native), numpy_pcm(python_vector))
        self.assertEqual(numpy_pcm(native), old_callback)

    def test_exact_incremental_order_bounded_frames_and_terminal_parity(self):
        parts = [list(range(1, 2501)), list(range(2501, 6001))]
        renderer = KokoroTrialRenderer(Engine(parts), encoder=encode)
        frames = list(renderer.stream("A synthetic sentence.", current=lambda: True))
        self.assertTrue(renderer.wait_idle(1))
        self.assertTrue(all(0 < len(frame) <= 4096 and len(frame) % 2 == 0 for frame in frames))
        self.assertEqual(b"".join(frames), encode(list(range(1, 6001))))
        record = renderer.records[-1]
        self.assertTrue(record["worker_complete"] and record["consumer_complete"])
        self.assertTrue(record["callback_return_parity"])
        self.assertEqual([row["samples"] for row in record["callbacks"]], [2500, 3500])
        self.assertEqual(sum(row["samples"] for row in record["frames"]), 6000)
        with wave.open(BytesIO(renderer.render("Another sentence.", current=lambda: True))) as wav:
            self.assertEqual(wav.getparams()[:4], (1, 2, SAMPLE_RATE, 6000))
            self.assertEqual(wav.readframes(6000), encode(list(range(1, 6001))))

    def test_mismatched_full_return_never_acks_terminal_completion(self):
        for returned in ([6, 8], [6, 7, 8]):
            with self.subTest(returned=returned):
                renderer = KokoroTrialRenderer(Engine([[6, 7]], returned=returned), encoder=encode)
                stream = renderer.stream("Synthetic.", current=lambda: True)
                self.assertEqual(next(stream), encode([6, 7]))
                with self.assertRaisesRegex(LocalSpeechError, "trial-return-callback-mismatch"):
                    next(stream)
                self.assertTrue(renderer.wait_idle(1))
                record = renderer.records[-1]
                self.assertFalse(record["worker_complete"] or record["consumer_complete"])

    def test_cancel_before_first_callback_retires_consumer_holds_native_slot_and_recovers(self):
        gate, active = Event(), Event()
        active.set()
        engine = Engine([[1, 2, 3]], gate=gate)
        renderer = KokoroTrialRenderer(engine, encoder=encode)

        def consume():
            with self.assertRaisesRegex(LocalSpeechError, "stale-local-speech"):
                list(renderer.stream("Synthetic.", current=active.is_set))

        with ThreadPoolExecutor(1) as pool:
            task = pool.submit(consume)
            try:
                self.assertTrue(engine.started.wait(1))
                active.clear()
                task.result(timeout=1)
                self.assertFalse(renderer.wait_idle(0))
                with self.assertRaisesRegex(LocalSpeechError, "local-speech-busy"):
                    list(renderer.stream("Do not overlap.", current=lambda: True))
                self.assertEqual(engine.calls, 1)
            finally:
                gate.set()
        self.assertTrue(renderer.wait_idle(2))
        record = renderer.records[-1]
        self.assertFalse(record["consumer_complete"] or record["worker_complete"])
        self.assertEqual(record["frames"], [])
        self.assertEqual(engine.results, [0])
        self.assertEqual(b"".join(renderer.stream("Replacement.", current=lambda: True)), encode([1, 2, 3]))
        self.assertTrue(renderer.wait_idle(1))

    def test_stop_after_first_drops_queued_and_late_pcm_no_terminal_ack(self):
        active = Event()
        active.set()
        engine = Engine([[3] * 16000, [5] * 8000])
        renderer = KokoroTrialRenderer(engine, encoder=encode)
        stream = renderer.stream("Synthetic.", current=active.is_set)
        self.assertEqual(next(stream), encode([3] * 2048))
        active.clear()
        with self.assertRaisesRegex(LocalSpeechError, "stale-local-speech"):
            next(stream)
        self.assertTrue(renderer.wait_idle(2))
        record = renderer.records[-1]
        self.assertFalse(record["consumer_complete"])
        self.assertEqual(len(record["frames"]), 1)
        self.assertEqual(engine.results, [0])

    def test_callback_failure_and_bounds_fail_closed(self):
        class TooBig:
            def __len__(self):
                return MAX_SAMPLES + 1

        renderer = KokoroTrialRenderer(Engine([TooBig()]), encoder=encode)
        with self.assertRaisesRegex(LocalSpeechError, "invalid-trial-callback"):
            list(renderer.stream("Synthetic.", current=lambda: True))
        self.assertTrue(renderer.wait_idle(1))
        self.assertFalse(renderer.records[-1]["consumer_complete"])
        with self.assertRaisesRegex(LocalSpeechError, "invalid-local-speech-text"):
            list(renderer.stream("x" * 181, current=lambda: True))
        with self.assertRaisesRegex(LocalSpeechError, "stale-local-speech"):
            list(renderer.stream("Synthetic.", current=lambda: False))
        self.assertEqual(renderer.engine.calls, 1)

    def test_invalid_sample_rate_refused_before_request(self):
        engine = Engine([[1]])
        engine.sample_rate = 22050
        with self.assertRaisesRegex(LocalSpeechError, "invalid-trial-sample-rate"):
            KokoroTrialRenderer(engine, encoder=encode)
        self.assertEqual(engine.calls, 0)


if __name__ == "__main__":
    unittest.main()
