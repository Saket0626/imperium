"""Experimental bounded capture-local stationary RMS floor for end-turn only.

This is not a speech classifier, speaker detector, recognizer or work control.
The browser's existing pre-recognition threshold is unchanged. A floor is
admitted only within a short initial unrecognized, low and stable window.
No waveform, identity, score, persistent setting or user speech is retained.
"""

import math


BASE = 0.003
INITIAL = 0.025
WINDOW_MS = 320.0
MAX_LEARN_RMS = 0.009
MAX_THRESHOLD = 0.006
MIN_OBSERVATIONS = 32


class StationaryFloor:
    def __init__(self):
        self._values: list[float] = []
        self._elapsed_ms = 0.0
        self._threshold = BASE
        self._settled = False

    @property
    def threshold(self):
        return self._threshold

    @property
    def settled(self):
        return self._settled

    def _settle(self, *, admit=False):
        values = self._values
        self._settled = True
        if admit and len(values) >= MIN_OBSERVATIONS:
            ordered = sorted(values)
            p10 = ordered[len(ordered) // 10]
            p50 = ordered[len(ordered) // 2]
            p90 = ordered[len(ordered) * 9 // 10]
            # Require a genuinely raised and tightly stationary floor.
            # A ramp, onset, pause transient or stable ordinary silence
            # should preserve the established quiet-speech threshold.
            if BASE <= p50 <= MAX_THRESHOLD and p10 >= p50 * 0.72 and p90 <= p50 * 1.28:
                self._threshold = min(MAX_THRESHOLD, max(BASE, p90 * 1.25))
        values.clear()

    def observe(self, rms, ms, *, recognized, had_speech):
        """Return an RMS activity decision, preserving all pre-word behavior.

        Any invalid input, recognition onset or elevated sample forfeits the
        initial learning window. This cannot reduce amplitude or rewrite
        recognition. A new capture constructs a new object, and no subsequent
        loud or quiet signal can adjust the settled threshold.
        """
        valid = (
            type(rms) in (int, float)
            and math.isfinite(rms)
            and 0 <= rms <= 1
            and type(ms) in (int, float)
            and math.isfinite(ms)
            and 0 < ms <= 20
            and type(recognized) is bool
            and type(had_speech) is bool
        )
        if not valid:
            if not self._settled:
                self._settle()
            # Malformed observations cannot provide evidence of silence.
            return True
        if not self._settled:
            if recognized or had_speech or rms > MAX_LEARN_RMS or len(self._values) >= 256:
                self._settle()
            else:
                self._elapsed_ms += ms
                self._values.append(rms)
                if self._elapsed_ms >= WINDOW_MS:
                    self._settle(admit=True)
        return rms > (self._threshold if recognized else INITIAL)
