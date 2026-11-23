"""Grade an exact opening phrase in bounded synthetic speech render audio."""

import argparse
from bisect import bisect_left, bisect_right
import json
import math
from pathlib import Path
import re
import wave


RATE = 16000
MAX_SECONDS = 8
WORD = re.compile(r"[a-z]+(?:'[a-z]+)?\Z")


def grade_prefix(words, expected, duration):
    """Return signal-relative word positions. Never return decoded text."""
    if not 0 < duration <= MAX_SECONDS:
        raise ValueError("bounded-render-duration-required")
    prefix = expected.lower().split()
    if not 2 <= len(prefix) <= 6 or any(not WORD.fullmatch(word) for word in prefix):
        raise ValueError("use-an-exact-opening-phrase-of-two-to-six-words")
    if len(words) < len(prefix):
        return {"verified": False, "reason": "too-few-recognized-words"}
    begin = first_end = end = 0.0
    for index, (word, target) in enumerate(zip(words, prefix)):
        if not isinstance(word, dict) or word.get("word") != target:
            return {"verified": False, "reason": "opening-phrase-mismatch"}
        start, stop = word.get("start"), word.get("end")
        if (
            (type(start) is not int and type(start) is not float)
            or (type(stop) is not int and type(stop) is not float)
            or not end <= start < stop <= duration
        ):
            return {"verified": False, "reason": "invalid-alignment"}
        if index == 0:
            begin = start
            first_end = stop
        end = stop
    return {
        "verified": True,
        "opening_start_ms": round(begin * 1000, 1),
        "first_word_end_ms": round(first_end * 1000, 1),
        "opening_end_ms": round(end * 1000, 1),
        "matched_word_count": len(prefix),
    }


def grade_render(model, pcm, expected):
    from vosk import KaldiRecognizer

    if type(pcm) is not bytes or len(pcm) % 2 or not 0 < len(pcm) <= RATE * 2 * MAX_SECONDS:
        raise ValueError("bounded-mono16k-render-required")
    decoder = KaldiRecognizer(model, RATE)
    decoder.SetWords(True)
    words = []
    for offset in range(0, len(pcm), 3200):
        if decoder.AcceptWaveform(pcm[offset : offset + 3200]):
            words.extend(json.loads(decoder.Result()).get("result", []))
    words.extend(json.loads(decoder.FinalResult()).get("result", []))
    return grade_prefix(words, expected, len(pcm) / (RATE * 2))


def grade_phone_packets(model, packets, expected, origin):
    """Measure source-aligned words at the local receive boundary of a synthetic PCMU reply."""
    from imperium.pilot.audio import Mulaw16k

    if type(origin) not in (int, float) or not math.isfinite(origin):
        raise ValueError("invalid-phone-render-origin")
    decoder = Mulaw16k()
    pcm, ends, arrived = [], [], []
    previous = origin
    for timestamp, chunk in packets:
        if (
            type(timestamp) not in (int, float)
            or not math.isfinite(timestamp)
            or timestamp < previous
            or type(chunk) is not bytes
            or not 1 <= len(chunk) <= 8000
        ):
            raise ValueError("invalid-phone-render-packet")
        remaining = 8000 * MAX_SECONDS - decoder.input_samples
        pcm.append(decoder.feed(chunk[:remaining], source_start=decoder.input_samples))
        ends.append(decoder.input_samples)
        arrived.append(round((timestamp - origin) * 1000, 1))
        previous = timestamp
        if decoder.input_samples == 8000 * MAX_SECONDS:
            break
    if not ends:
        return {"verified": False, "reason": "no-audio-received"}
    pcm.append(decoder.flush())
    result = grade_render(model, b"".join(pcm), expected)
    if result["verified"]:
        # The opening starts at a sample index. An exclusive word end is a sample count.
        start_sample = min(ends[-1] - 1, math.floor(result["opening_start_ms"] * 8))
        result["opening_start_packet_ms"] = arrived[bisect_right(ends, start_sample)]
        for source_key, transport_key in (
            ("first_word_end_ms", "first_word_packet_ms"),
            ("opening_end_ms", "opening_packet_ms"),
        ):
            end_sample = min(ends[-1], math.ceil(result[source_key] * 8))
            result[transport_key] = arrived[bisect_left(ends, end_sample)]
    return {"first_packet_ms": arrived[0], "graded_samples": ends[-1], **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--synthetic-wav", type=Path, required=True)
    parser.add_argument("--opening", required=True)
    args = parser.parse_args()
    with wave.open(str(args.synthetic_wav), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE):
            raise ValueError("mono-s16le-16k-required")
        if not 0 < wav.getnframes() <= RATE * MAX_SECONDS:
            raise ValueError("bounded-mono16k-render-required")
        pcm = wav.readframes(wav.getnframes())

    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    result = grade_render(Model(str(args.model)), pcm, args.opening)
    print(json.dumps({"evidence": "offline recognition of a synthetic digital render", **result}))
    return 0 if result["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
