"""Trace repeatability of the signed phone host on preserved synthetic clips."""

import argparse
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from websockets.exceptions import ConnectionClosed

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.phone_echo import PhoneEcho
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_evaluation import CASES
from imperium.pilot.voice_interruption import echo_prefix, uncertain_transcript, words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
import probe_bandwidth_interruptions as phone_lab
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases


_EXPECTED = {case["id"]: words(case["task"]) for case in CASES if case["id"] in {"quiet", "correction"}}
_CONTROLS = {"backchannel", "injected-assistant-echo", "continuous-noise"}


class RecordedDecoder(OfflineRecognizer):
    """Keep only synthetic decoder inputs in RAM for byte-identical replay."""

    def __init__(self, model):
        super().__init__(model, include_word_confidence=True)
        self.steps = []

    def reset(self):
        super().reset()
        self.steps.append(("reset", None, None))

    def feed(self, pcm):
        result = super().feed(pcm)
        self.steps.append(("feed", pcm, (result, self.word_confidences)))
        return result

    def flush(self):
        result = super().flush()
        self.steps.append(("flush", None, (result, self.word_confidences)))
        return result


def replay(model, steps):
    decoder = OfflineRecognizer(model, include_word_confidence=True)
    mismatches = []
    for index, (method, pcm, expected) in enumerate(steps):
        result = getattr(decoder, method)(pcm) if method == "feed" else getattr(decoder, method)()
        if method != "reset" and (result, decoder.word_confidences) != expected:
            mismatches.append(
                {
                    "step": index,
                    "operation": method,
                    "result_matches": result == expected[0],
                    "expected": expected,
                    "replay": (result, decoder.word_confidences),
                }
            )
    return mismatches


def trace_call(model, synthesize, opening, case, stimulus, *, return_echo, fixed_echo=None, attenuation=True):
    decoder = RecordedDecoder(model)
    wire = sha256()
    watch_feeds = []
    original_frame = phone_lab.media_frame
    original_decode = bandwidth_speech_host._Call._decode

    def frame(sequence, packet):
        wire.update(packet)
        return original_frame(sequence, packet)

    def decode(call, result):
        capture = call.capture
        watched = capture is not None and capture.watch and call.recognition.current(result)
        original_decode(call, result)
        if not watched or not (result.text or result.kind == "flush" or result.error):
            return
        row = {
            "kind": result.kind,
            "source_end_ms": (capture.start + result.source_end_sample - capture.first_voice_sample) / 16
            if result.source_end_sample
            else None,
            "ready_after_onset_ms": (result.ready_at - capture.first_voice_at) * 1000
            if result.ready_at is not None
            else None,
            "text": result.text,
            "final": result.final,
            "error": result.error,
            "confirmed": capture.gate.confirmed,
            "mixed": capture.playback_mixed,
            "filtered": capture.playback_filtered,
            "timing": result.timing,
        }
        if result.kind == "flush":
            scores = capture.segment_scores or ()
            tokens = words(" ".join(capture.segments))
            row.update(
                scores=scores,
                final_text=" ".join(capture.segments),
                readback_reasons={
                    "mixed_echo": capture.needs_repeat,
                    "reply_prefix": echo_prefix(tokens, words(capture.reference)),
                    "low_word_confidence": uncertain_transcript(tokens, scores),
                },
            )
        watch_feeds.append(row)

    with (
        patch.object(phone_lab, "media_frame", frame),
        patch.object(bandwidth_speech_host._Call, "_decode", decode),
        nullcontext() if attenuation else patch.object(PhoneEcho, "reduce", lambda _, frame, now: frame),
    ):
        began = perf_counter()
        result = phone_lab.trial(
            model,
            synthesize,
            opening,
            case,
            stimulus,
            return_echo=return_echo,
            fixed_echo=fixed_echo,
            finish_reply=True,
            jitter=True,
            decoder_factory=lambda: decoder,
        )
        wall_ms = (perf_counter() - began) * 1000
    steps = tuple(decoder.steps)
    # Include each native packet's boundary and all reset/flush fences.
    native = sha256()
    for method, pcm, _ in steps:
        native.update(method.encode("ascii") + b"\x00")
        if pcm is not None:
            native.update(len(pcm).to_bytes(2, "big") + pcm)
    expected = _EXPECTED.get(case["case"])
    turns = result["fixture_transcripts"][1:]
    return result | {
        "trial_ms": wall_ms,
        "whole_wire_sha256": wire.hexdigest(),
        "native_stream_sha256": native.hexdigest(),
        "native_steps": len(steps),
        "native_replay_mismatches": replay(model, steps),
        "expected_transcript": " ".join(expected) if expected else None,
        "exact_one_turn": len(turns) == 1 and words(turns[0]) == expected if expected else None,
        "control_complete": not (turns or result["clear_events"]) and result["first_reply_complete"]
        if expected is None
        else None,
        "watch": watch_feeds,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--repeat", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--echo", choices=("returned", "caller-only", "fixed"), default="returned")
    parser.add_argument("--echo-ms", type=int, choices=(480, 640, 800), default=640)
    parser.add_argument("--echo-gain", type=float, choices=(0.25, 0.29, 0.35, 0.46, 0.55), default=0.35)
    parser.add_argument(
        "--echo-schedule", choices=("steady", "lag-then-catch-up", "jump-then-hold"), default="steady"
    )
    parser.add_argument("--case", action="append", choices=sorted(_EXPECTED.keys() | _CONTROLS))
    parser.add_argument("--bypass-attenuation", action="store_true")
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    if args.output.exists():
        parser.error("use a new output path")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    selected = set(args.case or _EXPECTED)
    fixtures = [(case, phone(pcm)) for case, pcm in load_cases(args.waveforms) if case["case"] in selected]
    assert {case["case"] for case, _ in fixtures} == selected
    fixed_echo = (args.echo_ms, args.echo_gain, args.echo_schedule) if args.echo == "fixed" else None
    failures = 0
    with args.output.open("x", encoding="utf-8") as report, WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for run in range(args.repeat):
            for case, stimulus in fixtures if run % 2 == 0 else reversed(fixtures):
                case = case | {"resume_byte": phone_lab.voiced_extent(stimulus)[0]}
                try:
                    result = trace_call(
                        model,
                        synthesize,
                        opening,
                        case,
                        stimulus,
                        return_echo=args.echo == "returned",
                        fixed_echo=fixed_echo,
                        attenuation=not args.bypass_attenuation,
                    )
                except (AssertionError, TimeoutError, ConnectionClosed) as error:
                    failures += 1
                    result = {"case": case["case"], "fixture_failure": str(error)}
                report.write(
                    json.dumps(
                        {
                            "source": args.source,
                            "run": run + 1,
                            "echo_mode": args.echo,
                            "fixed_echo": fixed_echo,
                            "attenuation": not args.bypass_attenuation,
                            **result,
                        }
                    )
                    + "\n"
                )
                report.flush()
                print(
                    f"{case['case']} run {run + 1}: "
                    f"exact turn={result.get('exact_one_turn')}, "
                    f"control={result.get('control_complete')}, "
                    f"repeat prompts={result.get('transcript_readbacks')}, "
                    f"fixture failure={result.get('fixture_failure')}",
                    flush=True,
                )
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
