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
from imperium.pilot.voice_interruption import opening_comparison, uncertain_transcript, words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import voiced_extent
from probe_phone_date_corrections import whisper_decoder
from probe_phone_echo import mixed
from probe_phone_recognition_repeats import _CONTROLS, _EXPECTED, trace_call
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases


_ECHO = {"steady": (640, 0.35, "steady"), "shifted": (640, 0.46, "jump-then-hold")}
_SUBSTITUTIONS_MS = ((0, 160), (0, 320), (0, 480), (0, 640), (160, 320), (160, 480))
_HELD_OUT = (
    ("quiet-studio-question", "Could you check whether the studio is free?", "David", 0.38, "could you"),
    ("quiet-do-not-cancel", "Please do not cancel my appointment.", "Zira", 0.32, "please do not"),
    ("quiet-keep-thursday", "No, keep the Thursday booking.", "David", 0.36, "no keep"),
    ("quiet-change-to-friday", "Actually, Friday at half past three.", "Zira", 0.36, "actually friday"),
    ("quiet-confirm-time", "Did you say quarter past three?", "David", 0.32, "did you say"),
)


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
    if expected is None:
        return "control-preserved" if result["control_complete"] else "control-interrupted"
    turns = [words(text) for text in result["fixture_transcripts"][1:]]
    if any(turn != expected for turn in turns):
        return "inexact-admitted"
    if len(turns) > 1:
        return "duplicate-admitted"
    if result["transcript_readbacks"]:
        return "exact-after-repeat" if turns and result["restatement_sent"] else "repeat-needed"
    return "exact-first-capture" if turns else "missed"


def compare_openings(result, expected, leading):
    if expected is None:
        return {"decision": "control"}
    if len(result["fixture_transcripts"]) == 1:
        return {"decision": "no-admission"}
    capture = "restatement" if result["restatement_sent"] else "initial"
    values = result["restatement_comparison" if capture == "restatement" else "final_comparison"]
    alternate = values["alternates"].get("whisper")
    turns = [words(text) for text in result["fixture_transcripts"][1:]]
    if not alternate or len(turns) != 1 or words(values["primary_transcript"] or "") != turns[0]:
        return {"decision": "capture-unavailable", "capture": capture}
    primary = turns[0]
    second = words(alternate["final_transcript"] or "")
    decision, shared_suffix = opening_comparison(primary, second)
    if decision == "alternate-empty":
        return {"decision": decision, "capture": capture}
    return {
        "decision": decision,
        "capture": capture,
        "shared_suffix_words": shared_suffix,
        "primary_exact": primary == expected,
        "alternate_exact": second == expected,
        "alternate_leading_words_preserved": second[: len(leading)] == leading if leading else None,
    }


def fixtures(args, synthesize):
    if args.held_out:
        for name, text, voice, gain, leading in _HELD_OUT:
            original = synthesize(
                {"text": text, "voice": {"voice_id": f"sapi:Microsoft {voice} Desktop"}}, Cancellation()
            )
            quiet = mixed(original, b"", gain)
            repeat = original if args.repeat_level == "full" else quiet
            # These fixtures are generated at the phone boundary, already in PCMU.
            case = {
                "case": name,
                "expected_interrupt": True,
                "sha256": None,
                "generated_pcmu_sha256": sha256(original).hexdigest(),
                "caller_gain": gain,
                "voice": voice,
            }
            yield case, quiet, words(text), words(leading), repeat
    else:
        for case, wave in load_cases(args.waveforms):
            if case["case"] in _EXPECTED or (args.include_controls and case["case"] in _CONTROLS):
                stimulus = phone(wave)
                yield (
                    case,
                    stimulus,
                    _EXPECTED.get(case["case"]),
                    None,
                    stimulus if case["case"] == "quiet" else None,
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    corpus = parser.add_mutually_exclusive_group(required=True)
    corpus.add_argument("--waveforms", type=Path)
    corpus.add_argument("--held-out", action="store_true", help="Synthesize fresh quiet phrases locally")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--echo", choices=("dry", *_ECHO), required=True)
    parser.add_argument("--repeat-level", choices=("same", "full"), default="same")
    parser.add_argument("--shadow-whisper", type=Path, help="Compare existing local Whisper offline")
    parser.add_argument(
        "--compare-openings", action="store_true", help="Enable the local phone-host comparison"
    )
    parser.add_argument("--include-controls", action="store_true")
    parser.add_argument("--require-accurate-admission", action="store_true")
    args = parser.parse_args()
    if args.repeat_level != "same" and not args.held_out:
        parser.error("--repeat-level full requires --held-out")
    if args.include_controls and args.held_out:
        parser.error("--include-controls uses the original waveform manifest")
    if args.compare_openings and not args.shadow_whisper:
        parser.error("--compare-openings requires --shadow-whisper")
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    alternate = whisper_decoder(args.shadow_whisper) if args.shadow_whisper else None
    failed = False
    with WindowsPhoneSynthesizer() as synthesize, args.output.open("x", encoding="utf-8") as output:
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for case, stimulus, expected, leading, restatement in fixtures(args, synthesize):
            result = trace_call(
                model,
                synthesize,
                opening,
                case | {"resume_byte": voiced_extent(stimulus)[0], "expected_words": expected},
                stimulus,
                return_echo=False,
                fixed_echo=_ECHO.get(args.echo),
                restatement=restatement,
                final_decoders=(("whisper", alternate),) if alternate else (),
                restatement_decoders=(("whisper", alternate),) if alternate else (),
                readback_decoder=alternate if args.compare_openings else None,
                compare_readback_opening=args.compare_openings,
                inspect_capture=None
                if args.held_out or alternate or expected is None
                else lambda *capture: compare(model, stimulus, expected, *capture),
                should_restate=lambda reply: reply == render_event("transcript_readback", channel="voice"),
            )
            admission = grade_admission(result, expected)
            failed |= admission not in {"exact-first-capture", "exact-after-repeat", "control-preserved"}
            if alternate:
                result["opening_agreement"] = compare_openings(result, expected, leading)
            if leading:
                turns = [words(text) for text in result["fixture_transcripts"][1:]]
                result["expected_leading_words"] = leading
                result["leading_words_preserved"] = (
                    all(turn[: len(leading)] == leading for turn in turns) if turns else None
                )
                result["synthetic_voice"] = case["voice"]
                result["caller_gain"] = case["caller_gain"]
                result["generated_pcmu_sha256"] = case["generated_pcmu_sha256"]
                result["fixture_repeat_level"] = args.repeat_level
            output.write(
                json.dumps({"source": args.source, "echo": args.echo, "admission": admission, **result})
                + "\n"
            )
            output.flush()
    if args.require_accurate_admission and failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
