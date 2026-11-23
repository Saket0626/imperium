"""Optional local Smart Turn end-of-speech model for the browser voice lab."""

import json
import math
import re


RATE = 16000
WINDOW_SAMPLES = 8 * RATE


class SmartTurn:
    def __init__(self, model_path, asr_path=None):
        import numpy as np
        import onnxruntime as ort
        from transformers import WhisperFeatureExtractor

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.extractor = WhisperFeatureExtractor(chunk_length=8)
        self.np = np
        self.asr = None
        if asr_path is not None:
            from vosk import KaldiRecognizer, Model, SetLogLevel
            from imperium.pilot.voice_endpoint import PAUSING, TRAILING

            SetLogLevel(-1)
            self.asr = Model(str(asr_path))
            self.recognizer = KaldiRecognizer
            self.pausing = PAUSING
            self.trailing = TRAILING | {"of"}

    def probability(self, pcm):
        """Return the checkpoint's completion score for bounded 16 kHz PCM."""
        if not 0 < len(pcm) <= 2 * WINDOW_SAMPLES or len(pcm) % 2:
            raise ValueError("invalid-smart-turn-pcm")
        np = self.np
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        samples *= 1 / 32768
        padded = np.pad(samples, (WINDOW_SAMPLES - samples.size, 0))
        features = self.extractor(
            padded, sampling_rate=RATE, return_tensors="np", do_normalize=True
        ).input_features
        (output,) = self.session.run(None, {"input_features": features})
        probability = float(output.item())
        if not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("invalid-smart-turn-probability")
        return probability

    def complete(self, pcm):
        """Suggest an early close only when audio and local English text agree."""
        if self.asr is None or self.probability(pcm) < 0.8:
            return False
        recognizer = self.recognizer(self.asr, RATE)
        pieces = []
        for offset in range(0, len(pcm), 3200):
            if recognizer.AcceptWaveform(pcm[offset : offset + 3200]):
                pieces.append(json.loads(recognizer.Result())["text"])
        pieces.append(json.loads(recognizer.FinalResult())["text"])
        tokens = re.findall(r"[^\W_]+", " ".join(pieces).casefold())
        return bool(
            tokens and tokens[-1] not in self.trailing and not " ".join(tokens).endswith(self.pausing)
        )
