"""Measure a reversible playback pause on synthetic signed phone calls."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.phone_echo import PhoneEcho
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_activity import SileroActivity, WINDOW_SAMPLES
from imperium.pilot.voice_interruption import _distinct_mixed_tail, words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import voiced_extent
from probe_phone_recognition_repeats import _CONTROLS, _EXPECTED, trace_call
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases
from websockets.exceptions import ConnectionClosed


_HOLD_SECONDS = 0.30
_FRESH_ACTIVITY_SECONDS = 0.16


@dataclass
class TimedPause:
    paused_at: float

    @property
    def armed_until(self):
        return self.paused_at + _HOLD_SECONDS

    def observe(self, voiced, samples, now):
        # Speech does not extend this experiment's fixed deadline.
        return False

    def holding(self, now):
        return now < self.armed_until


def pause_trial(activity, model, synthesize, opening, case, stimulus, fixed_echo, condition):
    stream = activity.stream()
    buffer = bytearray()
    streak = 0
    activity_at = None
    observation = None
    first_reply_generation = None
    residual = None
    original_receive = bandwidth_speech_host._Call.receive
    original_reduce = PhoneEcho.reduce

    def reduce(echo, frame, now):
        nonlocal residual
        residual = original_reduce(echo, frame, now)
        return residual

    def receive(call, frame):
        nonlocal first_reply_generation, activity_at, streak, observation, residual
        residual = None
        original_receive(call, frame)
        if not call.playback or call.playback_started_at is None or observation is not None:
            return
        if first_reply_generation is None:
            first_reply_generation = call.generation
        if call.generation != first_reply_generation or residual is None:
            return
        now = time.monotonic()
        buffer.extend(residual.pcm)
        while len(buffer) >= WINDOW_SAMPLES * 2:
            window = bytes(buffer[: WINDOW_SAMPLES * 2])
            del buffer[: WINDOW_SAMPLES * 2]
            streak = streak + 1 if stream.probability(window) >= 0.65 else 0
            if streak >= 3:
                activity_at = now
        capture = call.capture
        if capture is None or not capture.watch or activity_at is None:
            return
        if now - activity_at > _FRESH_ACTIVITY_SECONDS or call.playback_yield is not None:
            return
        if condition == "words" and not (
            capture.playback_mixed
            and _distinct_mixed_tail(words(capture.endpoint.text), (words(capture.reference),))
        ):
            return
        observation = {
            "detected_onset_to_hold_ms": (now - capture.first_voice_at) * 1000,
            "estimated_pending_audio_ms": max(0, call.stream.estimated_playback_end - now) * 1000,
            "reply_samples_submitted": call.metrics["submitted_samples"],
            "hold_ms": _HOLD_SECONDS * 1000,
            "applied": condition != "shadow",
        }
        if observation["applied"]:
            call.playback_yield = TimedPause(now)

    try:
        with (
            patch.object(PhoneEcho, "reduce", reduce),
            patch.object(bandwidth_speech_host._Call, "receive", receive),
        ):
            result = trace_call(
                model, synthesize, opening, case, stimulus, return_echo=False, fixed_echo=fixed_echo
            )
        return result | {"pause": observation}
    finally:
        stream.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activity-model", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--condition", choices=("shadow", "activity", "words"), required=True)
    parser.add_argument("--echo-gain", type=float, choices=(0.29, 0.46), default=0.46)
    parser.add_argument("--case", action="append", choices=sorted(_EXPECTED.keys() | _CONTROLS))
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    if args.output.exists():
        parser.error("use a new output path")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    activity = SileroActivity(args.activity_model)
    selected = set(args.case) if args.case else _EXPECTED.keys() | _CONTROLS
    fixtures = [(case, phone(pcm)) for case, pcm in load_cases(args.waveforms) if case["case"] in selected]
    assert {case["case"] for case, _ in fixtures} == selected
    schedule = "jump-then-hold" if args.echo_gain == 0.46 else "lag-then-catch-up"
    fixed_echo = (640, args.echo_gain, schedule)
    failures = 0
    with args.output.open("x", encoding="utf-8") as report, WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for case, stimulus in fixtures:
            case = case | {"resume_byte": voiced_extent(stimulus)[0]}
            try:
                result = pause_trial(
                    activity, model, synthesize, opening, case, stimulus, fixed_echo, args.condition
                )
            except (AssertionError, TimeoutError, ConnectionClosed) as error:
                failures += 1
                result = {"case": case["case"], "fixture_failure": str(error)}
            report.write(json.dumps({"condition": args.condition, "fixed_echo": fixed_echo, **result}) + "\n")
            report.flush()
            print(
                case["case"], args.condition, result.get("pause"), result.get("fixture_failure"), flush=True
            )
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
