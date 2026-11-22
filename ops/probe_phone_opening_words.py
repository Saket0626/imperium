"""Compare synthetic caller speech at the phone decoder before and after echo subtraction."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.audio import Mulaw16k
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.profiles import render_event
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_interruption import uncertain_transcript, words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import voiced_extent
from probe_phone_recognition_repeats import _EXPECTED, trace_call
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases


_ECHO = {"steady": (640, 0.35, "steady"), "shifted": (640, 0.46, "jump-then-hold")}
_SUBSTITUTIONS_MS = ((0, 160), (0, 320), (0, 480), (0, 640), (160, 320), (160, 480))


def raw_span(frames, start, end):
    selected = bytearray()
    cursor = start
    for frame in frames:
        lo = max(frame.start_sample, start)
        hi = min(frame.start_sample + frame.samples, end)
        if lo >= hi:
            continue
        if lo != cursor:
            raise ValueError("incomplete-capture-position")
        selected.extend(frame.pcm[(lo - frame.start_sample) * 2 : (hi - frame.start_sample) * 2])
        cursor = hi
    if cursor != end:
        raise ValueError("incomplete-capture-position")
    return bytes(selected)


def decode(model, pcm, chunks, expected):
    recognizer = OfflineRecognizer(model, include_word_confidence=True)
    segments, scores = [], []
    cursor = 0
    for length in chunks:
        final, text = recognizer.feed(pcm[cursor : cursor + length])
        if final and text:
            segments.append(text)
            scores.extend(recognizer.word_confidences)
        cursor += length
    if tail := recognizer.flush():
        segments.append(tail)
        scores.extend(recognizer.word_confidences)
    text = " ".join(segments)
    return {
        "transcript": text,
        "word_confidences": scores,
        "exact": words(text) == expected,
        "low_confidence": uncertain_transcript(words(text), scores),
    }


def rms_error(first, second):
    observed = struct.iter_unpack("<h", first)
    expected = struct.iter_unpack("<h", second)
    return round(
        (sum((a - b) ** 2 for (a,), (b,) in zip(observed, expected, strict=True)) / (len(first) // 2)) ** 0.5,
        2,
    )


def compare(model, stimulus, expected, stimulus_start, capture_start, chunks, frames, final_text):
    cleaned = b"".join(chunks)
    lengths = [len(chunk) for chunk in chunks]
    capture_end = capture_start + len(cleaned) // 2
    raw = raw_span(frames, capture_start, capture_end)
    caller = b"\xff" * (stimulus_start // 2) + stimulus
    caller = caller.ljust(capture_end // 2 + 2, b"\xff")
    converter = Mulaw16k()
    pcm = converter.feed(caller, source_start=0)
    dry = pcm[capture_start * 2 : capture_end * 2]
    assert len(cleaned) == len(raw) == len(dry)
    decoded = decode(model, cleaned, lengths, expected)
    assert decoded["transcript"] == final_text, "Native decoder transcript could not be reproduced"
    slices = []
    for start_ms, stop_ms in _SUBSTITUTIONS_MS:
        lo = max(0, (stimulus_start + start_ms * 16 - capture_start) * 2)
        hi = min(len(cleaned), (stimulus_start + stop_ms * 16 - capture_start) * 2)
        if hi <= lo:
            continue
        substituted = cleaned[:lo] + dry[lo:hi] + cleaned[hi:]
        slices.append(
            {
                "caller_span_replaced_ms": [start_ms, stop_ms],
                "raw_error_rms": rms_error(raw[lo:hi], dry[lo:hi]),
                "filtered_error_rms": rms_error(cleaned[lo:hi], dry[lo:hi]),
                **decode(model, substituted, lengths, expected),
            }
        )
    return {
        "capture_start_in_stimulus_ms": (capture_start - stimulus_start) / 16,
        "captured_samples": len(cleaned) // 2,
        "decoder_batch_bytes": lengths,
        "filtered_sha256": sha256(cleaned).hexdigest(),
        "filtered": decoded,
        "unfiltered": decode(model, raw, lengths, expected),
        "caller_only": decode(model, dry, lengths, expected),
        "prefix_substitution": slices,
    }


def grade_admission(result, expected):
    turns = [words(text) for text in result["fixture_transcripts"][1:]]
    if any(turn != expected for turn in turns):
        return "inexact-admitted"
    if len(turns) > 1:
        return "duplicate-admitted"
    if result["transcript_readbacks"]:
        return "exact-after-repeat" if turns and result["restatement_sent"] else "repeat-needed"
    return "exact-first-capture" if turns else "missed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--echo", choices=tuple(_ECHO), required=True)
    parser.add_argument("--require-accurate-admission", action="store_true")
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    failed = False
    with WindowsPhoneSynthesizer() as synthesize, args.output.open("x", encoding="utf-8") as output:
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for case, wave in load_cases(args.waveforms):
            if case["case"] not in _EXPECTED:
                continue
            stimulus = phone(wave)
            expected = _EXPECTED[case["case"]]
            result = trace_call(
                model,
                synthesize,
                opening,
                case | {"resume_byte": voiced_extent(stimulus)[0]},
                stimulus,
                return_echo=False,
                fixed_echo=_ECHO[args.echo],
                restatement=stimulus if case["case"] == "quiet" else None,
                inspect_capture=lambda *capture: compare(model, stimulus, expected, *capture),
                should_restate=lambda reply: reply == render_event("transcript_readback", channel="voice"),
            )
            admission = grade_admission(result, expected)
            failed |= admission not in {"exact-first-capture", "exact-after-repeat"}
            output.write(
                json.dumps({"source": args.source, "echo": args.echo, "admission": admission, **result})
                + "\n"
            )
            output.flush()
    if args.require_accurate_admission and failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
