"""Trace repeatability of the signed phone host on preserved synthetic clips."""

import argparse
from contextlib import nullcontext
from functools import partial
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
from imperium.pilot.voice_interruption import CONTROLS, FILLER, echo_prefix, uncertain_transcript, words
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


def provisional_cue(text, reference):
    tokens = words(text)
    if len(tokens) == 1 and tokens[0] in CONTROLS and tokens[0] not in reference:
        return True
    new_words = {
        token
        for token in tokens
        if len(token) >= 3 and token not in FILLER and not any(word.startswith(token) for word in reference)
    }
    return len(new_words) >= 2


def provisional_replay(factory, pcm, reference, expected, preroll_samples, batch_ms):
    decoder = factory()
    first_words = cue = None
    elapsed = 0.0
    segments = []
    for start in range(0, len(pcm), batch_ms * 32):
        batch = pcm[start : start + batch_ms * 32]
        began = perf_counter()
        final, text = decoder.feed(batch)
        elapsed += (perf_counter() - began) * 1000
        if not text:
            continue
        tokens = words(text)
        observation = {
            "source_ms_from_detected_onset": ((start + len(batch)) // 2 - preroll_samples) / 16,
            "cumulative_decode_ms": elapsed,
            "text": text,
            "exact_caller_prefix": bool(expected and tokens == expected[: len(tokens)]),
        }
        if first_words is None:
            first_words = observation
        if cue is None and provisional_cue(text, reference):
            cue = observation
        if final:
            segments.append(text)
    began = perf_counter()
    tail = decoder.flush()
    flush_ms = (perf_counter() - began) * 1000
    if tail:
        segments.append(tail)
    transcript = " ".join(segments)
    return {
        "batch_ms": batch_ms,
        "first_words": first_words,
        "cue": cue,
        "final_transcript": transcript,
        "exact_utterance": words(transcript) == expected if expected is not None else None,
        "total_decode_ms": elapsed + flush_ms,
    }


def final_replay(decode, pcm, expected):
    began = perf_counter()
    transcript = decode(pcm)
    elapsed = (perf_counter() - began) * 1000
    return {
        "final_transcript": transcript,
        "exact_utterance": words(transcript) == expected if expected is not None else None,
        "decode_ms": elapsed,
    }


def final_comparison(pcm, text, expected, decoders):
    return {
        "pcm_sha256": sha256(pcm).hexdigest() if pcm else None,
        "samples": len(pcm) // 2,
        "capture_finished": text is not None,
        "primary_transcript": text,
        "primary_exact": words(text) == expected if text is not None and expected is not None else None,
        "alternates": {name: final_replay(decode, pcm, expected) for name, decode in decoders}
        if text is not None and 0 < len(pcm) <= 12 * 32000
        else {},
    }


def trace_call(
    model,
    synthesize,
    opening,
    case,
    stimulus,
    *,
    return_echo,
    fixed_echo=None,
    attenuation=True,
    provisional_decoders=(),
    final_decoders=(),
    restatement_decoders=(),
    readback_decoder=None,
    compare_readback_opening=False,
    restatement=None,
    second_restatement=None,
    second_expected=None,
    return_readback_ms=None,
    overlap_readback_ms=None,
    clip_returned_readback=False,
    inspect_capture=None,
    should_restate=None,
    expected_first_reply=None,
):
    decoder = RecordedDecoder(model)
    wire = sha256()
    watch_feeds = []
    original_frame = phone_lab.media_frame
    original_decode = bandwidth_speech_host._Call._decode
    start_turn = bandwidth_speech_host._Call._start_turn
    receive_frame = bandwidth_speech_host._Call.receive
    send_to_decoder = bandwidth_speech_host._Call._send_to_decoder
    provisional_capture = None
    primary_cue = None
    captured_final = None
    playback_pcm = bytearray()
    fresh_captures = {}
    admitted = {}
    raw_frames = []
    decoder_chunks = []
    stimulus_start = None
    tail_frames = filtered_tail_frames = 0

    def receive(call, frame):
        nonlocal tail_frames, filtered_tail_frames
        if inspect_capture is not None:
            raw_frames.append(frame)
        capture = call.capture
        tail = (
            capture
            and capture.watch
            and capture.gate.confirmed
            and call.clears
            and capture.finishing_at is None
        )
        filtered_before = call.echo.snapshot()["frames"]
        receive_frame(call, frame)
        if tail:
            tail_frames += 1
            filtered_tail_frames += call.echo.snapshot()["frames"] - filtered_before

    def send(call, capture, frame, size):
        nonlocal provisional_capture
        collect = (
            capture.watch
            and capture.reference
            and (provisional_capture is None or capture is provisional_capture)
        )
        submitted = bytes(capture.buffer[:size]) if collect else None
        if restatement_decoders and capture.awaiting_restatement:
            fresh = fresh_captures.setdefault(
                capture.id, {"first_sample": capture.first_voice_sample, "pcm": bytearray(), "text": None}
            )
            fresh["pcm"].extend(capture.buffer[:size])
        send_to_decoder(call, capture, frame, size)
        if submitted is not None:
            provisional_capture = capture
            playback_pcm.extend(submitted)
            if inspect_capture is not None:
                decoder_chunks.append(submitted)

    def before_stimulus(start):
        nonlocal stimulus_start
        stimulus_start = start * 2  # The capture clock uses 16 kHz samples.

    def frame(sequence, packet):
        wire.update(packet)
        return original_frame(sequence, packet)

    def decode(call, result):
        nonlocal primary_cue, captured_final
        capture = call.capture
        current = capture is not None and call.recognition.current(result)
        watched = current and capture.watch
        original_decode(call, result)
        if current and capture.id in fresh_captures and result.kind == "flush":
            fresh_captures[capture.id]["text"] = " ".join(capture.segments)
        if capture is None or not watched or not (result.text or result.kind == "flush" or result.error):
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
            opening = getattr(capture, "opening", None)
            row.update(
                scores=scores,
                final_text=" ".join(capture.segments),
                readback_reasons={
                    "mixed_echo": capture.needs_repeat,
                    "reply_prefix": echo_prefix(tokens, words(capture.reference)),
                    "low_word_confidence": uncertain_transcript(tokens, scores),
                    "unstable_mixed_opening": bool(capture.playback_mixed and opening and opening.unstable),
                },
            )
            if capture is provisional_capture:
                captured_final = row["final_text"]
        watch_feeds.append(row)
        if (
            provisional_capture is not None
            and capture is provisional_capture
            and result.kind == "feed"
            and primary_cue is None
            and provisional_cue(result.text, set(words(capture.reference)))
        ):
            primary_cue = row

    def admit(call, text, capture, timing, **kwargs):
        turns = call.turns
        start_turn(call, text, capture, timing, **kwargs)
        if text is not None and call.turns == turns + 1:
            admitted[call.session.event_id] = capture.id

    with (
        patch.object(phone_lab, "media_frame", frame),
        patch.object(bandwidth_speech_host._Call, "receive", receive),
        patch.object(bandwidth_speech_host._Call, "_decode", decode),
        patch.object(bandwidth_speech_host._Call, "_start_turn", admit)
        if final_decoders or restatement_decoders
        else nullcontext(),
        nullcontext() if attenuation else patch.object(PhoneEcho, "reduce", lambda _, frame, now: frame),
        patch.object(bandwidth_speech_host._Call, "_send_to_decoder", send)
        if provisional_decoders or final_decoders or restatement_decoders or inspect_capture is not None
        else nullcontext(),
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
            readback_decoder=readback_decoder,
            compare_readback_opening=compare_readback_opening,
            restatement=restatement,
            second_restatement=second_restatement,
            return_readback_ms=return_readback_ms,
            overlap_readback_ms=overlap_readback_ms,
            clip_returned_readback=clip_returned_readback,
            before_stimulus=before_stimulus if inspect_capture is not None else None,
            should_restate=should_restate,
            track_admission=bool(final_decoders or restatement_decoders),
            expected_first_reply=expected_first_reply,
        )
        wall_ms = (perf_counter() - began) * 1000
    steps = tuple(decoder.steps)
    # Include each native packet's boundary and all reset/flush fences.
    native = sha256()
    for method, pcm, _ in steps:
        native.update(method.encode("ascii") + b"\x00")
        if pcm is not None:
            native.update(len(pcm).to_bytes(2, "big") + pcm)
    expected = case.get("expected_words", _EXPECTED.get(case["case"]))
    turns = result["fixture_transcripts"][1:]
    if provisional_capture is not None and provisional_decoders:
        reference = set(words(provisional_capture.reference))
        preroll = provisional_capture.first_voice_sample - provisional_capture.start
        provisional = {
            name: [
                provisional_replay(factory, playback_pcm, reference, expected, preroll, batch_ms)
                for batch_ms in (40, 100)
            ]
            for name, factory in provisional_decoders
        }
        result["provisional_comparison"] = {
            "pcm_sha256": sha256(playback_pcm).hexdigest(),
            "samples": len(playback_pcm) // 2,
            "current_decoder_cue": primary_cue,
            "offline_decoders": provisional,
        }
    event_ids = result.pop("fixture_event_ids", [])
    admitted_capture = admitted.get(event_ids[1]) if len(event_ids) == 2 else None
    if final_decoders:
        # Compare only complete synthetic captures, after the signed call ends.
        result["final_comparison"] = final_comparison(playback_pcm, captured_final, expected, final_decoders)
        if provisional_capture is not None and provisional_capture.id == admitted_capture:
            result["admitted_comparison"] = {"capture": "initial", **result["final_comparison"]}
    if restatement_decoders:
        for attempt, window in enumerate(result["restatement_attempts"], start=1):
            target = second_expected if attempt == 2 and second_expected is not None else expected
            window["expected_transcript"] = " ".join(target) if target else None
            window["captures"] = []
            for capture_id, fresh in fresh_captures.items():
                if not window["first_sample"] <= fresh["first_sample"] < window["end_sample"]:
                    continue
                comparison = final_comparison(fresh["pcm"], fresh["text"], target, restatement_decoders)
                window["captures"].append(comparison | {"admitted": capture_id == admitted_capture})
                if capture_id == admitted_capture:
                    result["admitted_comparison"] = {
                        "capture": "restatement",
                        "attempt": attempt,
                        **comparison,
                    }
        # Retain the single-restatement report used by early replay consumers.
        attempts = result["restatement_attempts"]
        first = next(iter(attempts[0]["captures"]), None) if attempts else None
        result["restatement_comparison"] = first or final_comparison(b"", None, expected, ())
    if inspect_capture is not None:
        result["capture_comparison"] = (
            inspect_capture(
                stimulus_start,
                provisional_capture.start,
                decoder_chunks,
                raw_frames,
                captured_final,
            )
            if provisional_capture is not None and captured_final is not None
            else None
        )
    if second_expected is not None and result.get("admitted_comparison", {}).get("attempt") == 2:
        expected = second_expected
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
        "post_clear_capture_audio": {"frames": tail_frames, "filtered_frames": filtered_tail_frames},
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
    parser.add_argument("--echo-ms", type=int, choices=(480, 640, 800, 1000), default=640)
    parser.add_argument("--echo-gain", type=float, choices=(0.25, 0.29, 0.35, 0.46, 0.55), default=0.35)
    parser.add_argument(
        "--echo-schedule", choices=("steady", "lag-then-catch-up", "jump-then-hold"), default="steady"
    )
    parser.add_argument("--case", action="append", choices=sorted(_EXPECTED.keys() | _CONTROLS))
    parser.add_argument("--bypass-attenuation", action="store_true")
    parser.add_argument(
        "--zipformer-model",
        type=Path,
        action="append",
        default=[],
        help="Replay the first overlapped decoder input offline through this local model",
    )
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    if args.output.exists():
        parser.error("use a new output path")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    provisional_decoders = []
    if args.zipformer_model:
        from probe_streaming_recognizers import Zipformer, transducer

        if len({path.name for path in args.zipformer_model}) != len(args.zipformer_model):
            parser.error("use distinct local Zipformer model directory names")
        provisional_decoders = [
            (path.name, partial(Zipformer, transducer(path))) for path in args.zipformer_model
        ]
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
                        provisional_decoders=provisional_decoders,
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
