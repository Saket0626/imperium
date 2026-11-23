"""Compare local phone decoders on identical synthetic overlapping speech."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import time

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_interruption import words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import trial, voiced_extent
from probe_phone_echo import mixed
from probe_voice_faults import phone
from probe_voice_interruptions import REPLY, load_cases
from websockets.exceptions import ConnectionClosed


_SILENCE = b"\xff"
_OPENING = "how are you today"
_PRIMARY = "sapi:Microsoft Zira Desktop"
_SECONDARY = "sapi:Microsoft David Desktop"


@dataclass(frozen=True)
class Holdout:
    name: str
    pcmu: bytes
    expected: str | None
    reply: str = REPLY
    echo: tuple[int, float, str] = (640, 0.29, "lag-then-catch-up")


def _overlay(primary, secondary, *, delay_ms, gain):
    background = _SILENCE * (delay_ms * 8) + secondary
    length = max(len(primary), len(background))
    return mixed(background.ljust(length, _SILENCE), primary, gain)


def inputs(synthesize, waveforms):
    def say(text, voice):
        return synthesize({"text": text, "voice": {"voice_id": voice}}, Cancellation())

    backchannel = next(phone(data) for case, data in load_cases(waveforms) if case["case"] == "backchannel")
    backchannel = backchannel[: voiced_extent(backchannel)[1]]
    hesitation = say("Uh.", _SECONDARY)
    aside = say("I think so.", _SECONDARY)
    weather = say("It might rain later today.", _SECONDARY)
    quiet = "Could you hold that thought for a second?"
    friday = "Wait, make that this Friday after lunch."
    quiet_clip = _overlay(b"", say(quiet, _PRIMARY), delay_ms=0, gain=0.50)
    friday_clip = say(friday, _PRIMARY)
    click = (b"\x4f\xcf" * 25).ljust(160, _SILENCE)
    return [
        Holdout("two-acknowledgments", _overlay(backchannel, hesitation, delay_ms=160, gain=0.35), None),
        Holdout("keys-after-acknowledgment", backchannel + _SILENCE * 1760 + click * 2, None),
        Holdout("quiet-request-with-aside", _overlay(quiet_clip, aside, delay_ms=330, gain=0.20), quiet),
        Holdout(
            "friday-correction-with-aside", _overlay(friday_clip, weather, delay_ms=245, gain=0.25), friday
        ),
        Holdout(
            "friday-correction-with-equal-overlap",
            _overlay(friday_clip, weather, delay_ms=245, gain=1),
            friday,
        ),
    ]


def grade(report, expected):
    """Grade what entered the conversation separately from reversible playback."""
    turns = report["fixture_transcripts"]
    if not turns or words(turns[0]) != words(_OPENING):
        return "opening-mismatch"
    heard = turns[1:]
    if expected is None:
        return (
            "preserved"
            if not heard and not report["observed_interrupt"] and report["first_reply_complete"]
            else "false-interruption"
        )
    if not report["observed_interrupt"]:
        return "missed"
    if report["clear_events"] != 1:
        return "extra-interruption"
    edge = report.get("continuation_send_to_clear_received_ms")
    if edge is None:
        return "missing-onset-marker"
    if edge < 0:
        return "premature-interruption"
    if heard:
        return "exact" if len(heard) == 1 and words(heard[0]) == words(expected) else "different-transcript"
    if report["transcript_readbacks"]:
        return "repeat-requested" if report["readback_audio_complete"] else "partial-repeat-request"
    return "interrupted-without-repair"


def stimulus(case):
    return _SILENCE * 1280 + case.pcmu + _SILENCE * 2400


def run_case(model, synthesize, opening, case, *, before_stimulus=None, playback_observer=None):
    pcmu = stimulus(case)
    digest = sha256(pcmu).hexdigest()
    descriptor = {
        "case": case.name,
        "expected_interrupt": case.expected is not None,
        "sha256": None,
        "resume_byte": voiced_extent(pcmu)[0] if case.expected is not None else None,
    }
    try:
        result = trial(
            model,
            synthesize,
            opening,
            descriptor,
            pcmu,
            fixed_echo=case.echo,
            jitter=True,
            finish_reply=True,
            capture_followup=True,
            before_stimulus=before_stimulus,
            playback_observer=playback_observer,
            reply_text=case.reply,
        )
    except (AssertionError, TimeoutError, ConnectionClosed) as error:
        return {
            "case": case.name,
            "input_sha256": digest,
            "grade": "fixture-failure",
            "error": str(error)[:360],
        }
    return {
        "input_sha256": digest,
        "grade": grade(result, case.expected),
        "expected": case.expected,
        **result,
    }


def main():
    from vosk import Model, SetLogLevel

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, action="append", required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=2)
    args = parser.parse_args()
    if len({model.name for model in args.model}) != len(args.model):
        parser.error("give each model directory a distinct name")
    SetLogLevel(-1)
    fixture_failures = 0
    with args.output.open("x", encoding="utf-8") as output, WindowsPhoneSynthesizer() as synthesize:
        fixtures = inputs(synthesize, args.waveforms)
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for attempt in range(args.repeat):
            order = args.model if attempt % 2 == 0 else reversed(args.model)
            for path in order:
                model = Model(str(path))
                for case in fixtures:
                    start = time.monotonic()
                    result = run_case(model, synthesize, opening, case)
                    fixture_failures += result["grade"] == "fixture-failure"
                    output.write(
                        json.dumps(
                            {
                                "run": attempt + 1,
                                "model": path.name,
                                "implementation": "wheel"
                                if ".whl" in bandwidth_speech_host.__file__
                                else "source",
                                "trial_seconds": time.monotonic() - start,
                                "live_requests": 0,
                                "spending_usd": 0,
                                **result,
                            }
                        )
                        + "\n"
                    )
                    output.flush()
                    print(f"{attempt + 1} {path.name} {case.name} {result['grade']}", flush=True)
                del model
    if fixture_failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
