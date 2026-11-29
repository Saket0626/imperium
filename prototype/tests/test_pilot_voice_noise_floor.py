import unittest

from imperium.pilot.voice_noise_floor import BASE, INITIAL, MAX_THRESHOLD, StationaryFloor


class StationaryFloorTests(unittest.TestCase):
    def observe_initial(self, floor, values):
        for rms in values:
            self.assertEqual(floor.observe(rms, 8, recognized=False, had_speech=False), rms > INITIAL)

    def test_tightly_stationary_raised_floor_and_frozen_after_words(self):
        floor = StationaryFloor()
        self.observe_initial(floor, [0.0032, 0.0035, 0.0038, 0.0036] * 10)
        self.assertTrue(floor.settled)
        self.assertAlmostEqual(floor.threshold, 0.0038 * 1.25)
        self.assertFalse(floor.observe(0.0038, 8, recognized=True, had_speech=True))
        self.assertTrue(floor.observe(0.006, 8, recognized=True, had_speech=True))
        self.assertTrue(floor.observe(0.0251, 8, recognized=False, had_speech=False))
        for _ in range(500):
            floor.observe(0.008, 8, recognized=True, had_speech=True)
        self.assertAlmostEqual(floor.threshold, 0.0038 * 1.25)

    def test_noisy_floor_bounded_and_nonstationary_or_silent_abstain(self):
        for values, expected in (
            ([0.005] * 40, MAX_THRESHOLD),
            ([0.001] * 40, BASE),
            ([0.002, 0.005] * 20, BASE),
            ([0.007] * 40, BASE),
            ([0.0035] * 20 + [0.0091] + [0.0035] * 19, BASE),
        ):
            with self.subTest(values=values[:2]):
                floor = StationaryFloor()
                self.observe_initial(floor, values)
                self.assertEqual(floor.threshold, expected)

    def test_forefeit_on_recognition_or_activity_and_fresh_capture(self):
        for recognized, had_speech in ((True, False), (False, True), (True, True)):
            floor = StationaryFloor()
            self.observe_initial(floor, [0.0035] * 30)
            floor.observe(0.0035, 8, recognized=recognized, had_speech=had_speech)
            self.assertTrue(floor.settled)
            self.observe_initial(floor, [0.0035] * 40)
            self.assertEqual(floor.threshold, BASE)
        self.assertFalse(StationaryFloor().settled)

    def test_invalid_cannot_trigger_silence_adaptation(self):
        for rms, ms in ((float("nan"), 8), (0.0035, -1), (-0.01, 8), (0.0035, 1000)):
            floor = StationaryFloor()
            self.assertTrue(floor.observe(rms, ms, recognized=False, had_speech=False))
            self.assertEqual(floor.threshold, BASE)
            self.assertTrue(floor.settled)


if __name__ == "__main__":
    unittest.main()
