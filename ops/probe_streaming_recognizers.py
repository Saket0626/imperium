"""Compare local recognizers on hashed synthetic speech with the VANCE playback gate."""

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter
import wave

from imperium.pilot.audio import PhoneMulawFrames, TurnBinding
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.voice_interruption import InterruptionGate, words
from probe_voice_faults import phone
from probe_voice_interruptions import REPLY, load_cases, stats


PHONE_CASES = {"quiet", "correction", "backchannel", "injected-assistant-echo"}
CALENDAR_CASES = ("calendar-lookup", "calendar-repair", "calendar-status")


class Zipformer:
    def __init__(self, model, *, final_context_ms=500):
        import numpy

        self.numpy = numpy
        self.model = model
        self.final_context_ms = final_context_ms
        self.reset()

    def reset(self):
        self.stream = self.model.create_stream()
        self._timing = {"asr_feed_ms": 0.0, "asr_feed_calls": 0, "asr_flush_ms": 0.0}

    def _decode(self):
        while self.model.is_ready(self.stream):
            self.model.decode_stream(self.stream)
        return self.model.get_result(self.stream)

    def feed(self, pcm):
        started = perf_counter()
        samples = self.numpy.frombuffer(pcm, dtype="<i2").astype(self.numpy.float32) / 32768.0
        self.stream.accept_waveform(16000, samples)
        text = self._decode()
        self._timing["asr_feed_ms"] += (perf_counter() - started) * 1000
        self._timing["asr_feed_calls"] += 1
        return False, text

    def flush(self):
        started = perf_counter()
        # Optional right context is used only after the host commits the end of input.
        if self.final_context_ms:
            padding = self.numpy.zeros(self.final_context_ms * 16, dtype=self.numpy.float32)
            self.stream.accept_waveform(16000, padding)
        self.stream.input_finished()
        text = self._decode()
        self._timing["asr_flush_ms"] = (perf_counter() - started) * 1000
        return text

    def timing(self):
        return dict(self._timing)


def transducer(directory):
    import sherpa_onnx

    assets = {}
    for part in ("encoder", "decoder", "joiner"):
        matches = list(directory.glob(f"{part}-*.int8.onnx"))
        if len(matches) != 1:
            raise ValueError(f"Expected one quantized {part} in {directory}")
        assets[part] = str(matches[0])
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(directory / "tokens.txt"),
        provider="cpu",
        num_threads=1,
        enable_endpoint_detection=False,
        **assets,
    )


def phone_fixture(pcm):
    encoded = phone(pcm)
    decoder = PhoneMulawFrames(TurnBinding("synthetic", "speaker", "fixture", 1), 0.0)
    decoded = []
    for start in range(0, len(encoded), 160):
        frame = decoder.feed(encoded[start : start + 160], source_start=start)
        if frame:
            decoded.append(frame.pcm)
    tail = decoder.flush()
    if tail:
        decoded.append(tail.pcm)
    return b"".join(decoded), hashlib.sha256(encoded).hexdigest()


def calendar_cases(directory):
    jobs = json.loads((directory / "input-plan.json").read_text(encoding="utf-8"))["jobs"]
    for name, job in zip(CALENDAR_CASES, jobs, strict=True):
        path = Path(job["file"])
        if path.name != job["file"] or path.suffix != ".wav":
            raise ValueError("Expected a synthetic WAV in the fixture directory")
        with wave.open(str(directory / path), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000):
                raise ValueError("Synthetic Calendar clips must be mono 16 kHz PCM")
            frames = wav.getnframes()
            if not 0 < frames <= 16000 * 12:
                raise ValueError("Synthetic Calendar clip exceeds the replay bound")
            audio = wav.readframes(frames)
            if len(audio) != frames * 2:
                raise ValueError("Synthetic Calendar clip is truncated")
        yield (
            {
                "case": name,
                "format": "pcm16",
                "expected_interrupt": True,
                "source_text": job["parts"][0]["text"],
            },
            audio,
        )


def replay(decoder, row, pcm):
    gate = InterruptionGate()
    hypotheses, compute_ms, segments = [], [], []
    decision = None
    previous = None
    for offset in range(0, len(pcm), 3200):
        frame = pcm[offset : offset + 3200]
        started = perf_counter()
        final, text = decoder.feed(frame)
        elapsed = (perf_counter() - started) * 1000
        compute_ms.append(elapsed)
        media_ms = (offset + len(frame)) / 32
        if (text, final) != previous:
            hypotheses.append({"text": text, "media_ms": media_ms, "segment_final": final})
            previous = (text, final)
        if final and text:
            segments.append(text)
        result = gate.offer(text, final=final, reply=REPLY)
        if result:
            decision = {"media_ms": media_ms, "feed_compute_ms": elapsed, "partial": text, **result}

    started = perf_counter()
    final_text = decoder.flush()
    flush_ms = (perf_counter() - started) * 1000
    if final_text:
        segments.append(final_text)
    transcript = " ".join(segments)
    expected = row.get("source_text")
    return {
        "watch": decision,
        "watch_matches": bool(decision) == row["expected_interrupt"],
        "hypotheses": hypotheses,
        "final_transcript": transcript,
        "exact_utterance": words(transcript) == words(expected) if expected else None,
        "feed_compute_ms": stats(compute_ms),
        "flush_compute_ms": flush_ms,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vosk-model", type=Path, required=True)
    parser.add_argument("--compare-vosk-model", type=Path, action="append", default=[])
    parser.add_argument("--zipformer-model", type=Path, action="append", default=[])
    parser.add_argument("--synthetic-waveforms", type=Path, required=True)
    parser.add_argument("--synthetic-calendar-fixtures", type=Path)
    parser.add_argument("--phone-all", action="store_true", help="Also replay every original clip as PCMU")
    parser.add_argument("--repeat", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Select a fresh output path to preserve prior evidence")
    labels = [directory.name for directory in (*args.compare_vosk_model, *args.zipformer_model)]
    if len(set(labels + ["vosk"])) != len(labels) + 1:
        parser.error("Use distinct model directory names")

    from vosk import Model, SetLogLevel

    original = load_cases(args.synthetic_waveforms)
    cases = [(dict(row, format="pcm16"), pcm) for row, pcm in original]
    for row, pcm in original:
        if args.phone_all or row["case"] in PHONE_CASES:
            decoded, encoded_hash = phone_fixture(pcm)
            cases.append(
                (
                    dict(row, case="phone-" + row["case"], format="mulaw8", encoded_sha256=encoded_hash),
                    decoded,
                )
            )
    if args.synthetic_calendar_fixtures:
        cases.extend(calendar_cases(args.synthetic_calendar_fixtures))

    SetLogLevel(-1)
    initialize_ms, factories, vosk_config_sha256 = {}, {}, {}
    vosk_paths = [("vosk", args.vosk_model)] + [(path.name, path) for path in args.compare_vosk_model]
    for label, directory in vosk_paths:
        started = perf_counter()
        model = Model(str(directory))
        initialize_ms[label] = (perf_counter() - started) * 1000
        factories[label] = lambda model=model: OfflineRecognizer(model)
        config = directory / "conf" / "model.conf"
        vosk_config_sha256[label] = (
            hashlib.sha256(config.read_bytes()).hexdigest() if config.is_file() else None
        )
    for directory in args.zipformer_model:
        started = perf_counter()
        model = transducer(directory)
        initialize_ms[directory.name] = (perf_counter() - started) * 1000
        factories[directory.name] = lambda model=model: Zipformer(model)

    runs = []
    engines = list(factories)
    for repeat in range(1, args.repeat + 1):
        order = engines if repeat % 2 == 1 else engines[::-1]
        for row, pcm in cases:
            for engine in order:
                decoder = factories[engine]()
                runs.append(
                    {
                        **row,
                        "engine": engine,
                        "repetition": repeat,
                        "decoded_pcm_sha256": hashlib.sha256(pcm).hexdigest(),
                        **replay(decoder, row, pcm),
                    }
                )
    distributions = ["vosk"]
    if args.zipformer_model:
        distributions += ["sherpa-onnx", "sherpa-onnx-core", "numpy"]
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(
            {
                "scope": "synthetic offline replay with no playback, microphone or provider",
                "versions": {name: version(name) for name in distributions},
                "vosk_config_sha256": vosk_config_sha256,
                "initialize_wall_ms": initialize_ms,
                "runs": runs,
            },
            handle,
            indent=2,
        )
    for engine in engines:
        scored = [
            row["watch_matches"] for row in runs if row["engine"] == engine and not row.get("diagnostic")
        ]
        print(f"{engine}: {sum(scored)}/{len(scored)} gate decisions matched")


if __name__ == "__main__":
    main()
