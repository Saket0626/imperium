"""Boundary, cancellation and single-slot checks for experimental Flash adapter."""
import unittest
from contextlib import closing
from importlib.util import find_spec
from io import BytesIO
import wave

from flash_lab_speech import FlashLabSpeech, HOLD_SAMPLES
from imperium.pilot.local_speech import LocalSpeechError


@unittest.skipUnless(find_spec('numpy'), 'requires isolated native activity environment')
class FlashLabSpeechTest(unittest.TestCase):
    def engine(self, rows):
        import numpy as np

        class Engine:
            sample_rate = 24000
            closed = 0
            boundaries = []

            def stream(self, text, *, seed, boundary):
                try:
                    for offset, samples in rows:
                        self.boundaries.append(boundary())
                        yield offset, np.full(samples, .25, dtype=np.float32)
                finally:
                    self.closed += 1
        return Engine()

    def test_append_replace_tail_and_completion(self):
        engine = self.engine([(0, 9600), (3200, 4000), (7200, 3200)])
        stream = FlashLabSpeech(engine)
        result = stream.render('Hello.', current=lambda: True)
        with wave.open(BytesIO(result), 'rb') as wav:
            self.assertEqual((wav.getframerate(), wav.getnframes()), (24000, 10400))
        self.assertEqual(engine.boundaries, [0, 3200, 3200])
        self.assertEqual(engine.closed, 1)

    def test_reject_native_replace_behind_boundary_and_gap(self):
        for offset in (3199, 9601):
            with self.subTest(offset=offset):
                engine = self.engine([(0, 9600), (offset, 3200)])
                with self.assertRaisesRegex(LocalSpeechError, 'nonreplaceable-boundary'):
                    list(FlashLabSpeech(engine).stream('Hello.', current=lambda: True))
                self.assertEqual(engine.closed, 1)

    def test_cancel_discard_tail_slot_recovery_and_competing_request(self):
        engine = self.engine([(0, HOLD_SAMPLES + 3200), (9600, 3200)])
        renderer = FlashLabSpeech(engine)
        current = [True]
        with closing(renderer.stream('Hello.', current=lambda: current[0])) as stream:
            self.assertEqual(len(next(stream)), 4096)
            with self.assertRaisesRegex(LocalSpeechError, 'busy'):
                list(renderer.stream('Another.', current=lambda: True))
            current[0] = False
            with self.assertRaisesRegex(LocalSpeechError, 'stale'):
                next(stream)
        self.assertEqual(engine.closed, 1)
        self.assertEqual(sum(map(len, renderer.stream('Again.', current=lambda: True))), 25600)
        self.assertEqual(engine.closed, 2)

    def test_invalid_and_empty(self):
        for rows in ([], [(0, 0)], [(0, 72001)]):
            with self.subTest(rows=rows):
                with self.assertRaises(LocalSpeechError):
                    list(FlashLabSpeech(self.engine(rows)).stream('Hello.', current=lambda: True))


if __name__ == '__main__':
    unittest.main()
