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
from probe_phone_echo import mixed
from probe_phone_recognition_repeats import RecordedDecoder
from test_pilot_bandwidth_voice import BandwidthVoiceTests


_PHRASES = {"period": "P M.", "window": "From two P M to two thirty P M."}
_CORRECTION = "Actually, Saturday of that week, same time."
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


def replay(
    model,
    alternate,
    synthesize,
    kind,
    voice,
    delivery,
    *,
    phrase=None,
    period="pm",
    correction_gain=None,
    race=None,
    refresh_stale=None,
):
    phrase = phrase or _PHRASES[kind]
    audio = synthesize(
        {"text": phrase, "voice": {"voice_id": f"sapi:Microsoft {voice} Desktop"}}, Cancellation()
    )
    audio += b"\xff" * (-len(audio) % 160)
    correction_audio = restatement_audio = status_audio = b""
    if correction_gain is not None:
        correction_audio = synthesize(
            {"text": _CORRECTION, "voice": {"voice_id": f"sapi:Microsoft {voice} Desktop"}}, Cancellation()
        )
        restatement_audio = correction_audio + b"\xff" * (-len(correction_audio) % 160)
        if correction_gain < 1:
            correction_audio = mixed(correction_audio, b"", correction_gain)
        correction_audio += b"\xff" * (-len(correction_audio) % 160)
    if race in {"before-repeat", "stale-review"}:
        status_audio = synthesize(
            {"text": "Any update on that?", "voice": {"voice_id": f"sapi:Microsoft {voice} Desktop"}},
            Cancellation(),
        )
        status_audio += b"\xff" * (-len(status_audio) % 160)
    decoder = RecordedDecoder(model)
    fixture = BandwidthVoiceTests()
    fixture.setUp(now=datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp())
    try:
        result = fixture.stream_text_clock_answer(
            kind,
            delivery,
            native=SimpleNamespace(
                decoder=decoder,
                audio=audio,
                synthesize=synthesize,
                correction_audio=correction_audio,
                restatement_audio=restatement_audio,
                status_audio=status_audio,
            ),
            period=period,
            correct=bool(correction_audio),
            race=race,
            refresh_stale=refresh_stale,
        )
    except (AssertionError, TimeoutError, ConnectionClosed) as error:
        segments = []
        for operation, _, result in decoder.steps:
            if operation == "feed" and result[0][0] and result[0][1]:
                segments.append(result[0][1])
            elif operation == "flush" and result[0]:
                segments.append(result[0])
        result = {
            "error": type(error).__name__,
            "failure_detail": str(error),
            "transcript": " ".join(segments),
            "review": None,
        }
    finally:
        fixture.doCleanups()
    capture = b"".join(pcm for operation, pcm, _ in decoder.steps if operation == "feed")
    transcript_observation = alternate(capture) if capture and alternate is not None else None
    return {
        "kind": kind,
        "voice": voice,
        "delivery": delivery,
        "phrase": phrase,
        "period": period,
        "pcmu_sha256": sha256(audio).hexdigest(),
        "capture_sha256": sha256(capture).hexdigest(),
        "whisper_observation": transcript_observation,
        "real_provider_calls": 0,
        "spending_usd": 0,
        "race": race,
        "refresh_stale": refresh_stale,
        **result,
        **(
            {
                "correction_phrase": _CORRECTION,
                "correction_gain": correction_gain,
                "correction_pcmu_sha256": sha256(correction_audio).hexdigest(),
            }
            if correction_audio
            else {}
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--whisper", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compare-dayparts", action="store_true")
    mode.add_argument("--correct-reviewed", action="store_true")
    mode.add_argument("--race-reviewed", action="store_true")
    mode.add_argument("--finish-during-repeat", action="store_true")
    mode.add_argument("--refresh-stale", action="store_true")
    args = parser.parse_args()
    refresh_scenarios = ()
    worker_scenarios = ()
    if args.race_reviewed:
        worker_scenarios = ("before-issue", "after-issue", "after-acceptance", "after-rate-limit") * 2
    elif args.finish_during_repeat:
        worker_scenarios = ("before-repeat", "stale-review") * 2
    elif args.refresh_stale:
        refresh_scenarios = (
            "approve",
            "clock-changed",
            "disconnected",
            "disconnect-after-review",
            "plain-approve",
        )
        worker_scenarios = ("stale-review",) * len(refresh_scenarios)
    reviewed = args.correct_reviewed or bool(worker_scenarios)
    if args.whisper is None and not reviewed:
        parser.error("--whisper is required for the Calendar answer comparisons")
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    alternate = None if reviewed else whisper_decoder(args.whisper)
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
    if args.correct_reviewed:
        cases = (
            tuple(("period", voice, "before", "In the afternoon.", "pm", None) for voice in ("David", "Zira"))
            * 2
        )
    if worker_scenarios:
        cases = (("period", "Zira", "before", "In the afternoon.", "pm", None),) * len(worker_scenarios)
    failed = False
    with WindowsPhoneSynthesizer() as synthesize, args.output.open("x", encoding="utf-8") as output:
        synthesize.prepare()
        for index, (kind, voice, delivery, phrase, period, form) in enumerate(cases):
            gain = (1.0 if index < 2 else 0.53) if args.correct_reviewed else None
            race = None
            if worker_scenarios:
                gain = 0.53
                race = worker_scenarios[index]
            result = replay(
                model,
                alternate,
                synthesize,
                kind,
                voice,
                delivery,
                phrase=phrase,
                period=period,
                correction_gain=gain,
                race=race,
                refresh_stale=refresh_scenarios[index] if refresh_scenarios else None,
            )
            if form:
                accepted = _PERIOD_WORDS[period]
                result["form"] = form
                result["primary_exact_period"] = " ".join(words(result["transcript"])) in accepted
                result["shadow_exact_period"] = (
                    " ".join(words(result["whisper_observation"] or "")) in accepted
                )
            failed |= "error" in result and (form != "initials" or result["primary_exact_period"])
            failed |= bool(race and not result.get("requested_restatement"))
            output.write(json.dumps(result) + "\n")
            output.flush()
            print(
                kind,
                voice,
                delivery,
                race or "",
                result.get("transcripts", result.get("transcript")),
                bool(result.get("review") or result.get("fixture_writes")),
                result.get("error", ""),
                flush=True,
            )
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
