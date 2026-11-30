"""Experimental bounded native Flash PCM adapter; no default runtime admission.

Only the isolated lab constructs the verified native engine. This adapter never
loads weights, downloads assets, handles credentials or selects a production voice.
"""
from contextlib import closing
from io import BytesIO
import threading
import wave

from imperium.pilot.local_speech import (
    LocalSpeechError, MAX_SECONDS, MAX_TEXT, PCM_FRAME_BYTES, SAMPLE_RATE,
)

HOLD_SAMPLES = 6400
MAX_SAMPLES = SAMPLE_RATE * MAX_SECONDS


class FlashLabSpeech:
    def __init__(self, engine):
        if engine.sample_rate != SAMPLE_RATE:
            raise ValueError('flash-lab-rate')
        self.engine = engine
        self._slot = threading.Lock()

    def stream(self, text, *, current):
        """Expose only irreversible bounded PCM, retaining the redrawable tail."""
        import numpy as np

        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise LocalSpeechError('invalid-local-speech-text')
        if not current():
            raise LocalSpeechError('stale-local-speech')
        if not self._slot.acquire(blocking=False):
            raise LocalSpeechError('local-speech-busy')
        committed = 0
        tail = np.zeros(0, dtype=np.float32)

        def flush(count):
            nonlocal tail, committed
            while count:
                if not current():
                    raise LocalSpeechError('stale-local-speech')
                size = min(count, PCM_FRAME_BYTES // 2)
                pcm = (np.clip(tail[:size], -1, 1) * 32767).astype('<i2').tobytes()
                tail = tail[size:]
                committed += size
                count -= size
                yield pcm

        try:
            if not current():
                raise LocalSpeechError('stale-local-speech')
            with closing(self.engine.stream(text, seed=0, boundary=lambda: committed)) as pieces:
                for start, raw in pieces:
                    if not current():
                        raise LocalSpeechError('stale-local-speech')
                    if type(start) is not int or not committed <= start <= committed + len(tail):
                        raise LocalSpeechError('flash-lab-nonreplaceable-boundary')
                    raw = np.asarray(raw, dtype=np.float32)
                    if raw.ndim != 1 or not 0 < len(raw) <= SAMPLE_RATE * 3 or not np.isfinite(raw).all():
                        raise LocalSpeechError('flash-lab-invalid-audio')
                    if start + len(raw) > MAX_SAMPLES:
                        raise LocalSpeechError('flash-lab-output-bound')
                    tail = np.concatenate((tail[:start-committed], raw))
                    yield from flush(max(0, len(tail) - HOLD_SAMPLES))
            if not current():
                raise LocalSpeechError('stale-local-speech')
            if not committed and not len(tail):
                raise LocalSpeechError('flash-lab-empty-audio')
            yield from flush(len(tail))
        except LocalSpeechError:
            raise
        except Exception:
            raise LocalSpeechError('flash-lab-native-error') from None
        finally:
            self._slot.release()

    def render(self, text, *, current):
        output = BytesIO()
        with wave.open(output, 'wb') as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, 'NONE', 'not compressed'))
            with closing(self.stream(text, current=current)) as chunks:
                for chunk in chunks:
                    wav.writeframesraw(chunk)
        return output.getvalue()
