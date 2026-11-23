"""Score early Vosk control hypotheses on synthetic clips without playback authority."""

import argparse
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter
from typing import Any
import wave

from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.voice_interruption import InterruptionGate, words
from probe_streaming_recognizers import phone_fixture
from probe_voice_interruptions import REPLY, load_cases, stats
from vosk import KaldiRecognizer, Model, SetLogLevel

PAUSE_WORDS = ("wait", "stop", "pause", "actually")
GRAMMAR = json.dumps([*PAUSE_WORDS, "[unk]"])
STEP_MS = 25
PREFIX_POINTS = (200, 250, 300, 350, 400, 500, 600, 750, 900)


def keyword_cases(directory):
    jobs = json.loads((directory / "plan.json").read_text(encoding="utf-8"))["jobs"]
    if not 1 <= len(jobs) <= 32:
        raise ValueError("expected a bounded synthetic keyword fixture plan")
    for job in jobs:
        if job["case"] not in {*PAUSE_WORDS, "friday", "weight", "filler", "quiet"}:
            raise ValueError("unexpected synthetic keyword fixture")
        expected = job["expects"].lower() if job["expects"] else None
        leaf = Path(job["file"])
        if leaf.name != job["file"] or leaf.suffix != ".wav":
            raise ValueError("expected a WAV in the fixture folder")
        with wave.open(str(directory / leaf), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000):
                raise ValueError("expected synthetic mono 16 kHz PCM")
            frames = wav.getnframes()
            if not 1 <= frames <= 16000 * 12:
                raise ValueError("invalid synthetic fixture size")
            audio = wav.readframes(frames)
        if len(audio) != frames * 2:
            raise ValueError("truncated synthetic keyword audio")
        audio = bytes(3200) + audio + bytes(28800)
        label = job["voice"].split()[1].lower() + "-" + job["case"]
        yield label, audio, expected


def corpus(interruption_manifest, keyword_directory):
    basic = [(row, audio) for row, audio in load_cases(interruption_manifest) if not row.get("diagnostic")]
    for row, audio in basic:
        expected = "wait" if row["case"] == "correction" else None
        yield row["case"], audio, expected, REPLY, None
        if row["case"] in {"correction", "quiet", "backchannel", "injected-assistant-echo"}:
            phone, wire = phone_fixture(audio)
            yield f"phone-{row['case']}", phone, expected, REPLY, wire
    for label, audio, expected in keyword_cases(keyword_directory):
        # Separate literal replay controls represent assistant playback of the same
        # phrase. The known reference is independent of the synthetic input.
        yield label, audio, expected, REPLY if expected != "stop" else "We can continue later.", None
        if label.endswith(("-wait", "-weight", "-pause")):
            phone, wire = phone_fixture(audio)
            yield f"phone-{label}", phone, expected, REPLY, wire
        if label.endswith(("-stop", "-wait")):
            echo = f"{expected.capitalize()}. I'll read the rest in a moment."
            yield f"echo-{label}", audio, None, echo, None


def decode_stream(decoder, audio, width, mode, before_decode=None):
    for offset in range(0, len(audio), width):
        chunk = audio[offset : offset + width]
        source_ms = (offset + len(chunk)) / 32
        if before_decode is not None:
            before_decode(source_ms)
        start = perf_counter()
        if mode == "production":
            final, text = decoder.feed(chunk)
        else:
            final = bool(decoder.AcceptWaveform(chunk))
            data = json.loads(decoder.Result() if final else decoder.PartialResult())
            text = data.get("text" if final else "partial", "")
        yield text, final, source_ms, (perf_counter() - start) * 1000


def decode_prefix(model, audio, grammar):
    for point in PREFIX_POINTS:
        size = point * 32
        if size > len(audio):
            break
        start = perf_counter()
        decoder = KaldiRecognizer(model, 16000, GRAMMAR) if grammar else KaldiRecognizer(model, 16000)
        final = decoder.AcceptWaveform(audio[:size])
        data = json.loads(decoder.Result() if final else decoder.FinalResult())
        yield data.get("text", ""), False, point, (perf_counter() - start) * 1000


def measure(model, audio, reply, mode):
    if mode == "production":
        observations = decode_stream(OfflineRecognizer(model), audio, 3200, mode)
    elif mode == "grammar-streaming":
        observations = decode_stream(KaldiRecognizer(model, 16000, GRAMMAR), audio, STEP_MS * 32, mode)
    else:
        observations = decode_prefix(model, audio, grammar=mode == "grammar-prefix")
    gate = InterruptionGate()
    partials: list[dict[str, Any]] = []
    for text, final, source_ms, compute_ms in observations:
        if text and (not partials or text != partials[-1]["hypothesis"]):
            partials.append({"hypothesis": text, "source_ms": source_ms, "compute_ms": compute_ms})
        tokens = words(text)
        if mode != "production" and (not tokens or tokens[0] not in PAUSE_WORDS):
            continue
        result = gate.offer(text, final=final, reply=reply)
        if result:
            return {
                "word": tokens[0],
                "source_ms": source_ms,
                "compute_ms": compute_ms,
                "review_required": result["review_required"],
            }, partials
    return None, partials


def summarize(rows):
    expected = [row for row in rows if row["expected_first_control"]]
    correct = [row["first_decision"] for row in expected if row["control_matches"]]
    false = [row["case"] for row in rows if not row["expected_first_control"] and not row["control_matches"]]
    return {
        "expected_controls": len(expected),
        "correct_controls": len(correct),
        "correct_within_300ms_of_source": sum(result["source_ms"] <= 300 for result in correct),
        "negative_cases": len(rows) - len(expected),
        "false_controls": false,
        "correct_source_ms": stats([result["source_ms"] for result in correct]) if correct else None,
        "correct_decision_compute_ms": stats([result["compute_ms"] for result in correct])
        if correct
        else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asr-model", type=Path, required=True)
    parser.add_argument("--synthetic-interruptions", type=Path, required=True)
    parser.add_argument("--synthetic-keywords", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Select a fresh output path to preserve prior evidence")
    if not args.asr_model.is_dir():
        parser.error("Use the installed local Vosk assets")
    modes = ("production", "grammar-streaming", "full-prefix", "grammar-prefix")
    cases = list(corpus(args.synthetic_interruptions, args.synthetic_keywords))
    SetLogLevel(-1)
    model = Model(str(args.asr_model))
    rows: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "purpose": "offline synthetic replay with no microphone, playback, assistant or provider",
        "vosk_version": version("vosk"),
        "prefix_checkpoints_ms": PREFIX_POINTS,
        "observations": rows,
    }
    for name, audio, expected, reply, wire_hash in cases:
        for mode in modes:
            result, partials = measure(model, audio, reply, mode)
            control = result["word"] if result and result["word"] in PAUSE_WORDS else None
            rows.append(
                {
                    "case": name,
                    "mode": mode,
                    "decoded_pcm_sha256": sha256(audio).hexdigest(),
                    "phone_wire_sha256": wire_hash,
                    "expected_first_control": expected,
                    "control_matches": control == expected,
                    "first_decision": result,
                    "nonempty_hypotheses": partials,
                }
            )
    report["summary"] = {mode: summarize([row for row in rows if row["mode"] == mode]) for mode in modes}
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(f"Measured {len(cases)} synthetic inputs across {len(modes)} methods.")


if __name__ == "__main__":
    main()
