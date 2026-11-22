"""Measure a reversible pause or volume reduction on synthetic signed phone calls."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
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
from probe_phone_echo import mixed
from probe_phone_recognition_repeats import _CONTROLS, _EXPECTED, trace_call
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases
from websockets.exceptions import ConnectionClosed


_HOLD_SECONDS = 0.30
_FRESH_ACTIVITY_SECONDS = 0.16
_REDUCED_GAIN_ENVELOPE = (0.65, 0.35, 0.25, 0.25, 0.35, 0.65)


@cache
def _gain_table(gain):
    return mixed(bytes(range(256)), b"", gain)


@dataclass
class TimedPause:
    paused_at: float
    duration: float = _HOLD_SECONDS

    @property
    def armed_until(self):
        return self.paused_at + self.duration

    def observe(self, voiced, samples, now):
        # Speech does not extend this experiment's fixed deadline.
        return False

    def holding(self, now):
        return now < self.armed_until


@contextmanager
def observe_first_reply(activity, condition, *, hold_seconds=_HOLD_SECONDS, reductions=None):
    """Intervene only on unsent first-reply packets in the signed fixture."""
    if condition == "attenuate" and reductions is None:
        raise ValueError("attenuation-needs-playback-verification")
    stream = activity.stream()
    buffer = bytearray()
    streak = 0
    windows_required = 8 if condition == "sustained" else 3
    activity_at = None
    observed = {}
    first_reply_generation = None
    residual = None
    attenuation_onset = None
    original_receive = bandwidth_speech_host._Call.receive
    original_reduce = PhoneEcho.reduce
    original_submit = bandwidth_speech_host._Call._submit_audio
    submitted = []
    reduced = [] if reductions is None else reductions

    def reduce(echo, frame, now):
        nonlocal residual
        residual = original_reduce(echo, frame, now)
        return residual

    def receive(call, frame):
        nonlocal activity_at, attenuation_onset, streak, residual
        residual = None
        original_receive(call, frame)
        if (
            not call.playback
            or first_reply_generation != call.generation
            or residual is None
            or "pause" in observed
            or "attenuation" in observed
        ):
            return
        now = time.monotonic()
        buffer.extend(residual.pcm)
        while len(buffer) >= WINDOW_SAMPLES * 2:
            window = bytes(buffer[: WINDOW_SAMPLES * 2])
            del buffer[: WINDOW_SAMPLES * 2]
            streak = streak + 1 if stream.probability(window) >= 0.65 else 0
            if streak >= windows_required:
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
        if condition == "attenuate":
            attenuation_onset = capture.first_voice_at
            observed["attenuation"] = {
                "armed_ms": (now - capture.first_voice_at) * 1000,
                "estimated_pending_audio_ms": max(0, call.stream.estimated_playback_end - now) * 1000,
            }
            return
        observed["pause"] = {
            "detected_onset_to_hold_ms": (now - capture.first_voice_at) * 1000,
            "estimated_pending_audio_ms": max(0, call.stream.estimated_playback_end - now) * 1000,
            "reply_samples_submitted": call.metrics["submitted_samples"],
            "hold_ms": hold_seconds * 1000,
            "activity_windows": windows_required,
            "applied": condition != "shadow",
        }
        if observed["pause"]["applied"]:
            call.playback_yield = TimedPause(now, hold_seconds)

    def submit(call, now):
        nonlocal first_reply_generation
        # Read the metrics from the particular reply being submitted.
        metrics = call.metrics
        samples = metrics.get("submitted_samples", 0)
        adjustment = observed.get("attenuation")
        if (
            adjustment is None
            or first_reply_generation != call.generation
            or len(reduced) >= len(_REDUCED_GAIN_ENVELOPE)
        ):
            original_submit(call, now)
        else:
            original = call.playback
            chunk = original[: bandwidth_speech_host._PLAY_CHUNK]
            gain = _REDUCED_GAIN_ENVELOPE[len(reduced)]
            call.playback = chunk.translate(_gain_table(gain)) + original[len(chunk) :]
            try:
                original_submit(call, now)
            finally:
                sent = metrics.get("submitted_samples", 0) - samples
                if sent:
                    assert sent == len(chunk)
                    reduced.append((samples, sent, gain))
                    if len(reduced) == 1:
                        assert attenuation_onset is not None
                        adjustment["first_reduced_submission_ms"] = (
                            time.monotonic() - attenuation_onset
                        ) * 1000
                        adjustment["estimated_reduced_playback_ms"] = (
                            call.stream.estimated_playback_end - sent / 8000 - attenuation_onset
                        ) * 1000
                elif len(call.playback) == len(original):
                    call.playback = original
        if metrics.get("submitted_samples", 0) <= samples:
            return
        if first_reply_generation is None:
            first_reply_generation = call.generation
        if first_reply_generation == call.generation:
            submitted.append(time.monotonic())

    try:
        with (
            patch.object(PhoneEcho, "reduce", reduce),
            patch.object(bandwidth_speech_host._Call, "receive", receive),
            patch.object(bandwidth_speech_host._Call, "_submit_audio", submit),
        ):
            yield observed
    finally:
        stream.close()
        gaps = [(right - left) * 1000 for left, right in zip(submitted, submitted[1:])]
        observed["first_reply_max_submission_gap_ms"] = max(gaps, default=None)
        observed.setdefault("pause", None)
        if "attenuation" in observed:
            observed["attenuation"]["sample_windows"] = reduced


def _expect_reduced(audio, reductions):
    """Independently transform the expected byte ranges of the original render."""
    result = bytearray(audio)
    for offset, samples, gain in reductions:
        result[offset : offset + samples] = mixed(audio[offset : offset + samples], b"", gain)
    return bytes(result)


def pause_trial(
    activity,
    model,
    synthesize,
    opening,
    case,
    stimulus,
    fixed_echo,
    condition,
    *,
    hold_seconds,
    return_echo=False,
):
    reductions = []
    with observe_first_reply(
        activity, condition, hold_seconds=hold_seconds, reductions=reductions
    ) as observed:
        result = trace_call(
            model,
            synthesize,
            opening,
            case,
            stimulus,
            return_echo=return_echo,
            fixed_echo=fixed_echo,
            expected_first_reply=(lambda audio: _expect_reduced(audio, reductions))
            if condition == "attenuate"
            else None,
        )
    return result | observed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activity-model", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument(
        "--condition", choices=("shadow", "activity", "sustained", "words", "attenuate"), required=True
    )
    parser.add_argument("--hold-ms", type=int, choices=(240, 300), default=300)
    parser.add_argument("--echo-gain", type=float, choices=(0.29, 0.46), default=0.46)
    parser.add_argument(
        "--return-echo", action="store_true", help="Feed back received reply packets continuously"
    )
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
    fixed_echo = None if args.return_echo else (640, args.echo_gain, schedule)
    failures = 0
    with args.output.open("x", encoding="utf-8") as report, WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for case, stimulus in fixtures:
            case = case | {"resume_byte": voiced_extent(stimulus)[0]}
            try:
                result = pause_trial(
                    activity,
                    model,
                    synthesize,
                    opening,
                    case,
                    stimulus,
                    fixed_echo,
                    args.condition,
                    hold_seconds=args.hold_ms / 1000,
                    return_echo=args.return_echo,
                )
            except (AssertionError, TimeoutError, ConnectionClosed) as error:
                failures += 1
                result = {"case": case["case"], "fixture_failure": str(error)}
            report.write(json.dumps({"condition": args.condition, "fixed_echo": fixed_echo, **result}) + "\n")
            report.flush()
            print(
                case["case"],
                args.condition,
                result.get("attenuation", result.get("pause")),
                result.get("fixture_failure"),
                flush=True,
            )
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
