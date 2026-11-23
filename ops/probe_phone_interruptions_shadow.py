"""Score passive activity and lexical cues on the signed synthetic phone holdout."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.phone_echo import PhoneEcho
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_activity import SileroActivity, WINDOW_SAMPLES
from imperium.pilot.voice_interruption import CONTROLS, FILLER, echo_prefix, is_backchannel, words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import voiced_extent
from probe_phone_decoder_holdout import Holdout, inputs, run_case, stimulus
from probe_streaming_recognizers import Zipformer, transducer
from probe_voice_faults import phone
from probe_voice_interruptions import REPLY, load_cases, stats


_CAPTURE_SAMPLES = 6 * 16000
_ACTIVITY_THRESHOLD = 0.65
_LEXICAL_ACTIVITY_LOOKBACK = 8  # 256 ms of source audio.


class ShadowCapture:
    """Bounded, aligned in-memory copies for this synthetic call only."""

    def __init__(self):
        self.start = None
        self.playback_binding: tuple[int, int, int] | None = None
        self.raw = bytearray()
        self.residual = bytearray()

    def begin(self, pcmu_start):
        self.start = 2 * pcmu_start

    def observe(self, frame, residual):
        assert self.start is not None
        position = self.start + len(self.raw) // 2
        finish = min(frame.start_sample + frame.samples, self.start + _CAPTURE_SAMPLES)
        if position >= finish:
            return
        assert (
            frame.start_sample <= position
            and frame.start_sample == residual.start_sample
            and frame.samples == residual.samples
            and frame.binding == residual.binding
        ), "shadow-audio-alignment"
        left, right = (position - frame.start_sample) * 2, (finish - frame.start_sample) * 2
        self.raw.extend(frame.pcm[left:right])
        self.residual.extend(residual.pcm[left:right])


@contextmanager
def shadow_capture(capture):
    """Tap incoming audio while the original reply has unsent packets."""
    receive, reduce = bandwidth_speech_host._Call.receive, PhoneEcho.reduce
    enabled = False

    def receive_frame(call, frame):
        nonlocal enabled
        if capture.start is not None and call.playback and call.playback_started_at is not None:
            binding = (call.generation, call.carrier_generation, call.context)
            if capture.playback_binding is None:
                capture.playback_binding = binding
            enabled = capture.playback_binding == binding
        try:
            receive(call, frame)
        finally:
            enabled = False

    def reduce_frame(echo, frame, now):
        residual = reduce(echo, frame, now)
        if enabled:
            capture.observe(frame, residual)
        return residual

    with (
        patch.object(bandwidth_speech_host._Call, "receive", receive_frame),
        patch.object(PhoneEcho, "reduce", reduce_frame),
    ):
        yield


def activity_windows(model, pcm):
    stream = model.stream()
    windows, work_ms = [], []
    try:
        for start in range(0, len(pcm) - WINDOW_SAMPLES * 2 + 1, WINDOW_SAMPLES * 2):
            began = perf_counter()
            windows.append(stream.probability(bytes(pcm[start : start + WINDOW_SAMPLES * 2])))
            work_ms.append((perf_counter() - began) * 1000)
    finally:
        stream.close()
    return windows, stats(work_ms)


def first_streak(probabilities, count):
    streak = 0
    for index, probability in enumerate(probabilities, 1):
        streak = streak + 1 if probability >= _ACTIVITY_THRESHOLD else 0
        if streak >= count:
            return index
    return None


def lexical_key(text, reference):
    tokens = words(text)
    if not tokens or is_backchannel(tokens) or echo_prefix(tokens, reference):
        return ()
    if tokens[0] in CONTROLS and tokens[0] not in reference:
        return ("control", tokens[0])
    distinct = tuple(
        dict.fromkeys(
            token
            for token in tokens
            if len(token) > 2 and token not in FILLER and not echo_prefix([token], reference)
        )
    )
    return ("words", *distinct[:2]) if len(distinct) >= 2 else ()


def lexical_replay(model, pcm, probabilities):
    decoder = Zipformer(model)
    reference = words(REPLY)
    work_ms = []
    last_key = ()
    matches: dict[str, int | None] = {"stable-control": None, "stable-words": None}
    for index in range(len(probabilities)):
        start = index * WINDOW_SAMPLES * 2
        began = perf_counter()
        _, text = decoder.feed(bytes(pcm[start : start + WINDOW_SAMPLES * 2]))
        work_ms.append((perf_counter() - began) * 1000)
        key = lexical_key(text, reference)
        recent = probabilities[max(0, index + 1 - _LEXICAL_ACTIVITY_LOOKBACK) : index + 1]
        # Allow the lexical result to lag the activity; never use future windows.
        if key and key == last_key and first_streak(recent, 3) is not None:
            if matches["stable-words"] is None:
                matches["stable-words"] = index + 1
            if key[0] == "control" and matches["stable-control"] is None:
                matches["stable-control"] = index + 1
        last_key = key
    return matches, stats(work_ms)


def compare(activity, alternates, capture, case):
    assert len(capture.raw) == len(capture.residual) >= WINDOW_SAMPLES * 2, "shadow-pcm-window-mismatch"
    raw, raw_compute = activity_windows(activity, capture.raw)
    residual, residual_compute = activity_windows(activity, capture.residual)
    arms = {
        "raw-96ms": first_streak(raw, 3),
        "residual-96ms": first_streak(residual, 3),
        "residual-256ms": first_streak(residual, 8),
    }
    costs = {"raw-activity": raw_compute, "residual-activity": residual_compute}
    for label, model in alternates.items():
        matches, costs[label] = lexical_replay(model, capture.residual, residual)
        arms.update({f"{label}-{name}": match for name, match in matches.items()})
    onset = voiced_extent(stimulus(case))[0] / 8 if case.expected is not None else None
    cues = {name: edge * 32 - (onset or 0) if edge is not None else None for name, edge in arms.items()}
    return {
        "input_onset_ms": onset,
        "shadow_cue_ms": cues,
        "window_work_ms": costs,
        "raw_pcm_sha256": sha256(capture.raw).hexdigest(),
        "residual_pcm_sha256": sha256(capture.residual).hexdigest(),
        "source_windows": len(raw),
    }


def summarize(rows):
    positives = [row for row in rows if row["expected"] is not None]
    negatives = [row for row in rows if row["expected"] is None]
    summary = {}
    for arm in rows[0]["shadow_cue_ms"]:
        positive_cues = [row["shadow_cue_ms"][arm] for row in positives]
        # The activity streak must begin after the annotation. For lexical
        # arms the earlier matching partial is one 32 ms poll before the cue.
        lead = {"raw-96ms": 96, "residual-96ms": 96, "residual-256ms": 256}.get(arm, 32)
        valid = [cue for cue in positive_cues if cue is not None and cue >= lead]
        summary[arm] = {
            "positive_inputs": len(positives),
            "valid_cues": len(valid),
            "cues_by_300ms": sum(cue <= 300 for cue in valid),
            "evidence_started_before_onset": sum(cue is not None and cue < lead for cue in positive_cues),
            "negative_inputs": len(negatives),
            "false_cues": sum(row["shadow_cue_ms"][arm] is not None for row in negatives),
            "valid_cue_source_ms": stats(valid) if valid else None,
        }
    return summary


def main():
    from vosk import Model, SetLogLevel

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--activity-model", type=Path, required=True)
    parser.add_argument("--zipformer", type=Path, action="append", required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=2)
    args = parser.parse_args()
    if len({path.name for path in args.zipformer}) != len(args.zipformer):
        parser.error("give each Zipformer model a distinct directory name")
    SetLogLevel(-1)
    model, activity = Model(str(args.model)), SileroActivity(args.activity_model)
    alternates = {path.name: transducer(path) for path in args.zipformer}
    noise = next(phone(pcm) for row, pcm in load_cases(args.waveforms) if row["case"] == "continuous-noise")
    fixture_failures = 0
    results = []
    with args.output.open("x", encoding="utf-8") as output, WindowsPhoneSynthesizer() as synthesize:
        fixtures = inputs(synthesize, args.waveforms) + [
            Holdout("returned-audio-only", b"\xff" * 8000, None),
            Holdout("continuous-noise", noise, None),
        ]
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for attempt in range(1, args.repeat + 1):
            for case in fixtures if attempt % 2 else reversed(fixtures):
                capture = ShadowCapture()
                with shadow_capture(capture):
                    result = run_case(model, synthesize, opening, case, before_stimulus=capture.begin)
                if result["grade"] == "fixture-failure":
                    fixture_failures += 1
                else:
                    result.update(compare(activity, alternates, capture, case))
                    results.append(result)
                output.write(
                    json.dumps(
                        {
                            "run": attempt,
                            "live_requests": 0,
                            "spending_usd": 0,
                            "implementation": "wheel"
                            if ".whl" in bandwidth_speech_host.__file__
                            else "source",
                            **result,
                        }
                    )
                    + "\n"
                )
                output.flush()
                print(attempt, case.name, result["grade"], result.get("shadow_cue_ms"), flush=True)
    if fixture_failures:
        raise SystemExit(1)
    print(json.dumps({"summary": summarize(results)}))


if __name__ == "__main__":
    main()
