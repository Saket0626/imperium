"""Replay acoustic answers to delivered Calendar clarification texts."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from websockets.exceptions import ConnectionClosed

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_interruption import words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_phone_date_corrections import whisper_decoder
from probe_phone_recognition_repeats import RecordedDecoder
from test_pilot_bandwidth_voice import BandwidthVoiceTests


_PHRASES = {"period": "P M.", "window": "From two P M to two thirty P M."}
_DAYPARTS = (
    ("A M.", "am", "initials"),
    ("In the morning.", "am", "phrase"),
    ("P M.", "pm", "initials"),
    ("In the afternoon.", "pm", "phrase"),
)
_PERIOD_WORDS = {
    "am": {"a m", "am", "in the morning"},
    "pm": {"p m", "pm", "in the afternoon", "in the evening"},
}


def replay(model, alternate, synthesize, kind, voice, delivery, *, phrase=None, period="pm"):
    phrase = phrase or _PHRASES[kind]
    audio = synthesize(
        {"text": phrase, "voice": {"voice_id": f"sapi:Microsoft {voice} Desktop"}}, Cancellation()
    )
    audio += b"\xff" * (-len(audio) % 160)
    decoder = RecordedDecoder(model)
    fixture = BandwidthVoiceTests()
    fixture.setUp(now=datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp())
    try:
        result = fixture.stream_text_clock_answer(
            kind,
            delivery,
            native=SimpleNamespace(decoder=decoder, audio=audio, synthesize=synthesize),
            period=period,
        )
    except (AssertionError, TimeoutError, ConnectionClosed) as error:
        segments = []
        for operation, _, result in decoder.steps:
            if operation == "feed" and result[0][0] and result[0][1]:
                segments.append(result[0][1])
            elif operation == "flush" and result[0]:
                segments.append(result[0])
        result = {"error": type(error).__name__, "transcript": " ".join(segments), "review": None}
    finally:
        fixture.doCleanups()
    capture = b"".join(pcm for operation, pcm, _ in decoder.steps if operation == "feed")
    return {
        "kind": kind,
        "voice": voice,
        "delivery": delivery,
        "phrase": phrase,
        "period": period,
        "pcmu_sha256": sha256(audio).hexdigest(),
        "capture_sha256": sha256(capture).hexdigest(),
        "whisper_observation": alternate(capture) if capture else "",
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
    parser.add_argument("--compare-dayparts", action="store_true")
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    alternate = whisper_decoder(args.whisper)
    cases = (
        ("period", "David", "before", None, "pm", None),
        ("window", "Zira", "before", None, "pm", None),
        ("period", "David", "missing", None, "pm", None),
        ("window", "Zira", "during", None, "pm", None),
    )
    if args.compare_dayparts:
        cases = tuple(
            ("period", voice, "before", phrase, period, form)
            for voice in ("David", "Zira")
            for phrase, period, form in _DAYPARTS
        ) + (
            ("period", "Zira", "before", "In the evening.", "pm", "phrase"),
            ("period", "David", "missing", "In the afternoon.", "pm", "phrase"),
            ("period", "Zira", "during", "In the afternoon.", "pm", "phrase"),
        )
    failed = False
    with WindowsPhoneSynthesizer() as synthesize, args.output.open("x", encoding="utf-8") as output:
        synthesize.prepare()
        for kind, voice, delivery, phrase, period, form in cases:
            result = replay(model, alternate, synthesize, kind, voice, delivery, phrase=phrase, period=period)
            if form:
                accepted = _PERIOD_WORDS[period]
                result["form"] = form
                result["primary_exact_period"] = " ".join(words(result["transcript"])) in accepted
                result["shadow_exact_period"] = (
                    " ".join(words(result["whisper_observation"] or "")) in accepted
                )
            failed |= "error" in result and (form != "initials" or result["primary_exact_period"])
            output.write(json.dumps(result) + "\n")
            output.flush()
            print(
                kind,
                voice,
                delivery,
                result["transcript"],
                bool(result["review"]),
                result.get("error", ""),
                flush=True,
            )
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
