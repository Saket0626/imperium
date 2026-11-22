"""Replay acoustic answers to delivered Calendar clarification texts."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_phone_date_corrections import whisper_decoder
from probe_phone_recognition_repeats import RecordedDecoder
from test_pilot_bandwidth_voice import BandwidthVoiceTests


_PHRASES = {"period": "P M.", "window": "From two P M to two thirty P M."}


def replay(model, alternate, synthesize, kind, voice, delivery):
    phrase = _PHRASES[kind]
    audio = synthesize(
        {"text": phrase, "voice": {"voice_id": f"sapi:Microsoft {voice} Desktop"}}, Cancellation()
    )
    audio += b"\xff" * (-len(audio) % 160)
    decoder = RecordedDecoder(model)
    fixture = BandwidthVoiceTests()
    fixture.setUp(now=datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp())
    try:
        result = fixture.stream_text_clock_answer(
            kind, delivery, native=SimpleNamespace(decoder=decoder, audio=audio, synthesize=synthesize)
        )
    finally:
        fixture.doCleanups()
    capture = b"".join(pcm for operation, pcm, _ in decoder.steps if operation == "feed")
    return {
        "kind": kind,
        "voice": voice,
        "delivery": delivery,
        "phrase": phrase,
        "pcmu_sha256": sha256(audio).hexdigest(),
        "capture_sha256": sha256(capture).hexdigest(),
        "whisper_observation": alternate(capture),
        "real_provider_calls": 0,
        "spending_usd": 0,
        **result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--whisper", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    alternate = whisper_decoder(args.whisper)
    cases = (
        ("period", "David", "before"),
        ("window", "Zira", "before"),
        ("period", "David", "missing"),
        ("window", "Zira", "during"),
    )
    with WindowsPhoneSynthesizer() as synthesize, args.output.open("x", encoding="utf-8") as output:
        synthesize.prepare()
        for kind, voice, delivery in cases:
            result = replay(model, alternate, synthesize, kind, voice, delivery)
            output.write(json.dumps(result) + "\n")
            output.flush()
            print(kind, voice, delivery, result["transcript"], bool(result["review"]), flush=True)


if __name__ == "__main__":
    main()
