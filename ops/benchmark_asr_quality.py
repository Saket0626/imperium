"""Matched offline ASR quality on fixed synthetic speech, no owner audio/model.

Uses only the installed Vosk and pinned sherpa-onnx Whisper/Zipformer assets.
The same bounded PCM bytes are fed to each engine. Whisper is final-only; its
text cannot drive the live interruption gate, approve work, or silently replace
the existing transcript. The output is diagnostic evidence, not promotion.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
import wave

from run_shared_voice_studio import PRIVATE, ROOT, VOSK, isolated_environment, private_file

from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.asr_final_review import MAX_PCM, WHISPER_PINS, PinnedWhisperFinal
from imperium.pilot.voice_interruption import (
    InterruptionGate,
    opening_comparison,
    uncertain_transcript,
    words,
)
from probe_streaming_recognizers import Zipformer, phone_fixture, transducer


VOICES = ("Microsoft David Desktop", "Microsoft Zira Desktop")
WHISPER = PRIVATE / "whisper-tiny-en-d026532"
ZIPFORMER_ROOT = PRIVATE / "zipformer-lab"
REPLY = "We can talk for a while, or leave a little quiet. You can stop whenever you like."
VARIANTS = ("mic", "phone", "noise-mic", "noise-phone")


@dataclass(frozen=True)
class Case:
    name: str
    text: str
    critical: tuple[str, ...]
    interrupt: bool | None = None
    control: bool | None = None
    parts: tuple[tuple[str, int], ...] = ()
    gain: float = 1.0


CASES = (
    Case("france", "What is the capital of France?", (r"\bfrance\b",)),
    Case(
        "names",
        "Email Priya Shah and Siobhan Murphy tomorrow.",
        (r"\bpriya shah\b", r"\bsiobhan murphy\b", r"\btomorrow\b"),
    ),
    Case(
        "clock",
        "Meet Joe on Thursday at two thirty P M.",
        (r"\bjoe\b", r"\bthursday\b", r"\b(?:two thirty|2 30|230) pm\b"),
    ),
    Case(
        "dayparts",
        "Is the meeting at eight A M or eight P M?",
        (r"\b(?:eight|8) am\b", r"\b(?:eight|8) pm\b"),
    ),
    Case(
        "date-repair",
        "Actually, make it Friday at three fifteen P M.",
        (r"\bfriday\b", r"\b(?:three fifteen|3 15|315) pm\b"),
        True,
        True,
    ),
    Case(
        "hesitation",
        "Uh, could you give me a second?",
        (r"\bgive me a second\b",),
        True,
        False,
        (("Uh, could you ", 700), ("give me a second?", 0)),
    ),
    Case("wait", "Wait, I meant Friday afternoon.", (r"\bwait\b", r"\bfriday afternoon\b"), True, True),
    Case("stop", "Stop speaking.", (r"\bstop\b",), True, True),
    Case("pause", "Pause for a moment.", (r"\bpause\b",), True, True),
    Case("backchannel", "Mm-hm.", (), False, False),
    Case("homophone", "I lifted the weight yesterday.", (r"\bweight\b",), None, False),
    Case("echo", "You can stop whenever you like.", (r"\bstop\b",), False, None),
    Case(
        "no-repair", "No, Friday, not Thursday.", (r"\bno\b", r"\bfriday\b", r"\bnot thursday\b"), True, True
    ),
    Case("quiet", "Could you stay while I think?", (r"\bstay\b", r"\bthink\b"), True, False, gain=0.35),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def data_from_wav(path):
    import audioop

    with wave.open(str(path), "rb") as wav:
        if (
            wav.getsampwidth() != 2
            or wav.getnchannels() != 1
            or not 0 < wav.getnframes() <= wav.getframerate() * 15
        ):
            raise ValueError("expected bounded mono synthetic PCM WAV")
        data = wav.readframes(wav.getnframes())
        if wav.getframerate() != 16000:
            data = audioop.ratecv(data, 2, 1, wav.getframerate(), 16000, None)[0]
    if not 2 <= len(data) <= MAX_PCM or len(data) % 2:
        raise ValueError("synthetic PCM bounds")
    return data


def normalized(text):
    text = text.casefold().replace("’", "'")
    # Preserve AM/PM information and account for spoken versus punctuated form.
    # Whisper often writes 8am or 2.30pm with no space; that is not a
    # different hour or period. Keep the literal transcript in raw evidence.
    text = re.sub(r"(?<=\d)([ap])\s*\.?\s*m\b\.?", r" \1m", text)
    text = re.sub(r"\b([ap])\s*\.?\s*m\b\.?", r"\1m", text)
    return " ".join(words(text))


def edit_distance(reference, hypothesis):
    row = list(range(len(hypothesis) + 1))
    for i, a in enumerate(reference, 1):
        next_row = [i]
        for j, b in enumerate(hypothesis, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (a != b)))
        row = next_row
    return row[-1]


def grade(case, text):
    expected, actual = normalized(case.text), normalized(text)
    reference, hypothesis = expected.split(), actual.split()
    critical = all(re.search(pattern, actual) is not None for pattern in case.critical)
    if case.name == "noise-only":
        critical = not hypothesis
    elif case.name == "backchannel":
        critical = not hypothesis or all(
            part in {"mm", "hm", "hmm", "mhm", "mmm", "uh", "hum", "huh"} for part in hypothesis
        )
    return {
        "exact_normalized": expected == actual,
        "word_errors": edit_distance(reference, hypothesis),
        "reference_words": len(reference),
        "critical_pass": critical,
        "critical_missing": [pattern for pattern in case.critical if re.search(pattern, actual) is None],
    }


def stats(values):
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "median": statistics.median(ordered) if ordered else None,
        "p95_nearest_rank": ordered[math.ceil(len(ordered) * 0.95) - 1] if ordered else None,
    }


def create_corpus(output):
    """Local synthetic assets only; persist the exact plan and resulting WAVs."""
    corpus = output / "corpus"
    corpus.mkdir()
    jobs, rows = [], []
    for voice in VOICES:
        for case in CASES:
            name = sha(f"{voice}:{case.name}:{case.text}".encode())[:24] + ".wav"
            parts = case.parts or ((case.text, 0),)
            jobs.append(
                {
                    "file": name,
                    "voice": voice,
                    "speed": 1.0,
                    "parts": [{"text": part, "break_after_ms": delay} for part, delay in parts],
                }
            )
            rows.append((case, voice, corpus / name, True))
    plan = output / "render-plan.json"
    plan.write_text(json.dumps({"version": 1, "jobs": jobs}, indent=2), encoding="utf-8")
    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-File",
            str(ROOT / "ops/render_voice_eval.ps1"),
            "-Plan",
            str(plan),
            "-OutputDirectory",
            str(corpus),
        ],
        env=isolated_environment(),
        check=True,
        timeout=90,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    noise_source = corpus / "synthetic-silence.wav"
    with wave.open(str(noise_source), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(16000 * 2 * 3))
    rows.append((Case("noise-only", "", (), False, False), "synthetic silence/noise", noise_source, False))
    # Preserve the exact earlier synthetic Chrome capture that misheard France.
    original = PRIVATE / "studio-browser-qa-local-3/microphone.wav"
    if original.is_file():
        rows.append(
            (
                Case("prior-browser-france", "What is the capital of France?", (r"\bfrance\b",)),
                "prior synthetic fixture",
                original,
                False,
            )
        )
    # Existing licensed model-generated samples, no new voice package or claims
    # of human/accent identity; their original render plan supplies reference.
    preview = PRIVATE / "voice-upgrade-preview"
    render_plan = preview / "render-fixture.json"
    if render_plan.is_file():
        text = json.loads(render_plan.read_text(encoding="utf-8-sig"))["jobs"][0]["parts"][0]["text"]
        for name in ("kokoro-george", "kokoro-emma", "kokoro-michael"):
            path = preview / (name + ".wav")
            if path.is_file():
                rows.append(
                    (
                        Case(
                            "existing-calendar-sample",
                            text,
                            (r"\bthursday\b", r"\bnoon\b", r"\b(?:two thirty|2 30|230)\b", r"\bjoe\b"),
                        ),
                        name,
                        path,
                        True,
                    )
                )
    return rows


def load_corpus(directory):
    directory = directory.resolve()
    if not directory.is_relative_to(PRIVATE.resolve()):
        raise ValueError("synthetic corpus must remain in ignored local workspace")
    source_manifest = directory / "sources.json"
    rows = json.loads(source_manifest.read_text(encoding="utf-8"))
    if not 1 <= len(rows) <= 40:
        raise ValueError("synthetic corpus size")
    result = []
    for row in rows:
        path = (PRIVATE / row["source"]).resolve()
        allowed = (
            path.is_relative_to((directory / "corpus").resolve())
            or path == (PRIVATE / "studio-browser-qa-local-3/microphone.wav").resolve()
            or path
            in [
                (PRIVATE / "voice-upgrade-preview" / (name + ".wav")).resolve()
                for name in ("kokoro-george", "kokoro-emma", "kokoro-michael")
            ]
        )
        if not allowed or file_sha(path) != row["wav_sha256"]:
            raise ValueError("synthetic corpus source mismatch")
        config = row["case_config"]
        config["critical"] = tuple(config["critical"])
        config["parts"] = tuple(tuple(part) for part in config["parts"])
        result.append((Case(**config), row["voice"], path, row["pad"]))
    return result


def variants(case, pcm, pad):
    import numpy as np

    values = np.frombuffer(pcm, dtype="<i2").astype(np.float64) * case.gain
    if pad:
        values = np.concatenate((np.zeros(4800), values, np.zeros(8000)))
    peak = np.max(np.abs(values))
    voiced = values[np.abs(values) > max(40, peak * 0.03)]
    rms = math.sqrt(float(np.mean(voiced**2))) if len(voiced) else 1000.0
    # Fixed seeded broadband additive noise, 12 dB relative to voiced RMS.
    seed = int(sha(case.name.encode())[:8], 16)
    rng = np.random.default_rng(seed)
    noisy = values + rng.normal(0, rms / (10 ** (12 / 20)), size=len(values))
    for name, data in (("mic", values), ("noise-mic", noisy)):
        raw = np.clip(np.rint(data), -32768, 32767).astype("<i2").tobytes()
        if len(raw) > MAX_PCM:
            raise ValueError("synthetic variant exceeds bounds")
        yield name, raw, None
        phone_name = "phone" if name == "mic" else "noise-phone"
        decoded, wire_digest = phone_fixture(raw)
        yield phone_name, decoded, wire_digest


def stream_replay(decoder, case, data):
    gate = InterruptionGate()
    final_segments, observations, feed_ms = [], [], []
    confidence_segments: list[float] = []
    first_control, first_gate = None, None
    prior = None
    for offset in range(0, len(data), 3200):
        frame = data[offset : offset + 3200]
        began = time.perf_counter()
        final, text = decoder.feed(frame)
        elapsed = (time.perf_counter() - began) * 1000
        feed_ms.append(elapsed)
        source_ms = (offset + len(frame)) / 32
        confidences = tuple(getattr(decoder, "word_confidences", ()))
        if (text, final) != prior:
            observations.append({"text": text, "final": final, "source_ms": source_ms})
            prior = (text, final)
        if final and text:
            final_segments.append(text)
            confidence_segments.extend(confidences)
        # Controls are lexical observations separate from the production gate.
        first_word = words(text)[:1]
        if (
            first_control is None
            and first_word
            and first_word[0] in {"wait", "stop", "pause", "actually", "no"}
        ):
            first_control = {"word": first_word[0], "source_ms": source_ms}
        decision = gate.offer(text, final=final, reply=REPLY, word_confidences=confidences)
        if decision and first_gate is None:
            first_gate = {"source_ms": source_ms, "text": text, **decision}
    started = time.perf_counter()
    text = decoder.flush()
    flush = (time.perf_counter() - started) * 1000
    if text:
        final_segments.append(text)
        confidence_segments.extend(getattr(decoder, "word_confidences", ()))
    result = " ".join(final_segments)
    conf = (
        confidence_segments
        if len(confidence_segments) == len(words(result)) and confidence_segments
        else None
    )
    return {
        "transcript": result,
        "hypotheses": observations,
        "final_word_confidences": conf,
        "weak_confidence": uncertain_transcript(words(result), tuple(conf)) if conf else None,
        "asr_compute_ms": sum(feed_ms) + flush,
        "feed_compute_ms": stats(feed_ms),
        "flush_ms": flush,
        "first_control": first_control,
        "first_gate": first_gate,
        "control_pass": (bool(first_control) == case.control) if case.control is not None else None,
        "gate_pass": (bool(first_gate) == case.interrupt) if case.interrupt is not None else None,
    }


class WhisperFinal:
    """Pinned, final-only local observer. Not a streaming decoder or authority."""

    def __init__(self):
        self.recognizer = PinnedWhisperFinal(WHISPER)

    def recognize(self, data):
        started = time.perf_counter()
        text = self.recognizer.transcribe(data)
        return {
            "transcript": text,
            "asr_compute_ms": (time.perf_counter() - started) * 1000,
            "final_word_confidences": None,
            "weak_confidence": None,
            "first_control": None,
            "first_gate": None,
            "control_pass": None,
            "gate_pass": None,
            "mode": "final-only; no live interruption",
        }


def verify_zipformer(directory):
    manifest = json.loads((ZIPFORMER_ROOT / "asset-provenance.json").read_text(encoding="utf-8-sig"))
    pins = {}
    for row in manifest:
        path = ROOT / row["file"]
        if path.resolve().parent == directory.resolve() and path.name.endswith((".int8.onnx", "tokens.txt")):
            digest = file_sha(path)
            if digest != row["sha256"]:
                raise ValueError("Zipformer asset pin mismatch")
            pins[path.name] = digest
    if len(pins) != 4:
        raise ValueError("Zipformer complete pinned model required")
    return pins


def summary(records):
    result = {}
    for engine in sorted({row["engine"] for row in records}):
        group = [row for row in records if row["engine"] == engine]
        valid = [row for row in group if "error_type" not in row]
        ref_words = sum(row["grade"]["reference_words"] for row in valid)
        gate = [row for row in valid if row["gate_pass"] is not None]
        controls = [row for row in valid if row["control_pass"] is not None]
        confidence = [row for row in valid if row["weak_confidence"] is not None]
        result[engine] = {
            "samples": len(group),
            "valid": len(valid),
            "exact": sum(row["grade"]["exact_normalized"] for row in valid),
            "critical_pass": sum(row["grade"]["critical_pass"] for row in valid),
            "word_error_rate": sum(row["grade"]["word_errors"] for row in valid) / ref_words
            if ref_words
            else None,
            "total_compute_ms": stats([row["asr_compute_ms"] for row in valid]),
            "gate_total": len(gate),
            "gate_pass": sum(row["gate_pass"] for row in gate),
            "false_gate": sum(bool(row["first_gate"]) and not row["expected_interrupt"] for row in gate),
            "missed_gate": sum(not row["first_gate"] and row["expected_interrupt"] for row in gate),
            "gate_source_ms": stats(
                [
                    row["first_gate"]["source_ms"]
                    for row in gate
                    if row["first_gate"] and row["expected_interrupt"]
                ]
            ),
            "control_total": len(controls),
            "control_pass": sum(row["control_pass"] for row in controls),
            "confidence_supported": len(confidence),
            "weak_detected_critical_error": sum(
                row["weak_confidence"] and not row["grade"]["critical_pass"] for row in confidence
            ),
            "unflagged_critical_error": sum(
                not row["weak_confidence"] and not row["grade"]["critical_pass"] for row in confidence
            ),
        }
        result[engine]["by_format"] = {
            variant: {
                "n": len(rows),
                "critical_pass": sum(row["grade"]["critical_pass"] for row in rows),
                "exact": sum(row["grade"]["exact_normalized"] for row in rows),
            }
            for variant in VARIANTS
            if (rows := [row for row in valid if row["format"] == variant])
        }
    return result


def disagreement(records):
    indexed = {
        (row["clip_id"], row["repeat"], row["engine"]): row for row in records if "error_type" not in row
    }
    pairs = []
    for key, primary in indexed.items():
        if key[2] != "vosk":
            continue
        alternate = indexed.get((key[0], key[1], "whisper-final"))
        if alternate is not None:
            differs = normalized(primary["transcript"]) != normalized(alternate["transcript"])
            comparison, suffix = opening_comparison(
                words(primary["transcript"]), words(alternate["transcript"])
            )
            pairs.append(
                {
                    "clip_id": key[0],
                    "repeat": key[1],
                    "disagree": differs,
                    "vosk_critical_ok": primary["grade"]["critical_pass"],
                    "whisper_critical_ok": alternate["grade"]["critical_pass"],
                    "existing_opening_comparison": comparison,
                    "shared_suffix_words": suffix,
                }
            )
    return {
        "n": len(pairs),
        "disagreed": sum(row["disagree"] for row in pairs),
        "vosk_critical_errors": sum(not row["vosk_critical_ok"] for row in pairs),
        "disagreement_detected_vosk_errors": sum(
            row["disagree"] and not row["vosk_critical_ok"] for row in pairs
        ),
        "both_critical_wrong": sum(
            not row["vosk_critical_ok"] and not row["whisper_critical_ok"] for row in pairs
        ),
        "whisper_only_correct": sum(
            not row["vosk_critical_ok"] and row["whisper_critical_ok"] for row in pairs
        ),
        "vosk_only_correct": sum(row["vosk_critical_ok"] and not row["whisper_critical_ok"] for row in pairs),
        "disagreed_while_both_critical_correct": sum(
            row["disagree"] and row["vosk_critical_ok"] and row["whisper_critical_ok"] for row in pairs
        ),
        "existing_opening_or_clock_detected_vosk_errors": sum(
            row["existing_opening_comparison"] in ("opening-disagreement", "clock-disagreement")
            and not row["vosk_critical_ok"]
            for row in pairs
        ),
        "pairs": pairs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--corpus-only", action="store_true")
    parser.add_argument(
        "--from-corpus", type=Path, help="Use an existing explicitly synthetic generated corpus directory"
    )
    parser.add_argument(
        "--regrade-report", type=Path, help="Regrade a saved synthetic report without new inference"
    )
    args = parser.parse_args()
    output = private_file(args.output)
    output.mkdir()
    if args.regrade_report:
        if args.from_corpus or args.corpus_only:
            parser.error("Regrade reads only the saved explicit synthetic report")
        source = args.regrade_report.resolve()
        if not source.is_relative_to(PRIVATE.resolve()):
            raise ValueError("Use the ignored synthetic evidence directory")
        previous = json.loads(source.read_text(encoding="utf-8"))
        if (
            previous.get("evidence")
            != "synthetic local WAV + matched 8k PCMU analog; no mic/owner/handset or human accent evidence"
        ):
            raise ValueError("Expected synthetic matched ASR evidence")
        cases = {}
        for row in previous["sources"]:
            config = row["case_config"]
            case = Case(**config)
            cases[(case.name, row["voice"])] = case
        for row in previous["records"]:
            if "error_type" not in row:
                row["grade"] = grade(cases[(row["case"], row["voice"])], row["transcript"])
        previous["summary"] = summary(previous["records"])
        previous["disagreement"] = disagreement(previous["records"])
        previous["regrade"] = {
            "source_sha256": file_sha(source),
            "new_inference_calls": 0,
            "change": "Normalize attached AM/PM suffixes as equivalent to spaced suffixes; original transcripts and timings unchanged.",
        }
        (output / "report.json").write_text(json.dumps(previous, indent=2), encoding="utf-8")
        print(
            json.dumps(
                {
                    "summary": previous["summary"],
                    "disagreement": {
                        key: value for key, value in previous["disagreement"].items() if key != "pairs"
                    },
                },
                indent=2,
            ),
            flush=True,
        )
        return 0
    sources = load_corpus(args.from_corpus) if args.from_corpus else create_corpus(output)
    source_records = []
    for case, voice, path, pad in sources:
        source_records.append(
            {
                "case": case.name,
                "text": case.text,
                "voice": voice,
                "wav_sha256": file_sha(path),
                "source": str(path.relative_to(PRIVATE)),
                "case_config": asdict(case),
                "pad": pad,
            }
        )
    (output / "sources.json").write_text(json.dumps(source_records, indent=2), encoding="utf-8")
    if args.corpus_only:
        return 0
    # Existing pinned models and local lab runtime; no import-time downloader.
    sys.path.insert(0, str(ZIPFORMER_ROOT / "deps"))
    from vosk import Model, SetLogLevel
    from importlib.metadata import version

    SetLogLevel(-1)
    began = time.perf_counter()
    vosk = Model(str(VOSK))
    load_times = {"vosk": (time.perf_counter() - began) * 1000}
    began = time.perf_counter()
    whisper = WhisperFinal()
    load_times["whisper-final"] = (time.perf_counter() - began) * 1000
    zip_models = {}
    zip_pins = {}
    for model in ("20m", "chunk16"):
        path = ZIPFORMER_ROOT / model
        zip_pins[model] = verify_zipformer(path)
        began = time.perf_counter()
        zip_models[model] = transducer(path)
        load_times["zipformer-" + model] = (time.perf_counter() - began) * 1000
    engines = ("vosk", "whisper-final", "zipformer-20m", "zipformer-chunk16")
    reports = []
    clip_index = []
    for case, voice, path, pad in sources:
        pcm = data_from_wav(path)
        for variant, data, wire_digest in variants(case, pcm, pad):
            clip_id = sha(f"{case.name}:{voice}:{variant}:{sha(data)}".encode())[:24]
            clip_index.append(
                {
                    "clip_id": clip_id,
                    "case": case.name,
                    "voice": voice,
                    "format": variant,
                    "sha256": sha(data),
                    "wire_sha256": wire_digest,
                    "duration_ms": len(data) / 32,
                }
            )
            for repeat in range(args.repeat):
                selected = engines if repeat % 2 == 0 else tuple(reversed(engines))
                for engine in selected:
                    row = {
                        "clip_id": clip_id,
                        "case": case.name,
                        "voice": voice,
                        "format": variant,
                        "engine": engine,
                        "repeat": repeat + 1,
                        "expected_text": case.text,
                        "expected_interrupt": case.interrupt,
                        "expected_control": case.control,
                    }
                    try:
                        if engine == "whisper-final":
                            result = whisper.recognize(data)
                        elif engine == "vosk":
                            result = stream_replay(
                                OfflineRecognizer(vosk, include_word_confidence=True), case, data
                            )
                        else:
                            result = stream_replay(
                                Zipformer(zip_models[engine.removeprefix("zipformer-")]), case, data
                            )
                        row.update(result, grade=grade(case, result["transcript"]))
                    except Exception as error:
                        row["error_type"] = type(error).__name__
                    reports.append(row)
        print(f"replayed {case.name}/{voice}", flush=True)
    result = {
        "evidence": "synthetic local WAV + matched 8k PCMU analog; no mic/owner/handset or human accent evidence",
        "spend": 0,
        "provider_calls": 0,
        "sources": source_records,
        "clips": clip_index,
        "model_pins": {
            "whisper": WHISPER_PINS,
            "zipformer": zip_pins,
            "vosk_observed_asset_hashes": {
                str(path.relative_to(VOSK)): file_sha(path) for path in VOSK.rglob("*") if path.is_file()
            },
        },
        "versions": {
            "sherpa_onnx": version("sherpa-onnx"),
            "vosk": version("vosk"),
            "numpy": version("numpy"),
        },
        "model_load_ms": load_times,
        "summary": summary(reports),
        "disagreement": disagreement(reports),
        "records": reports,
    }
    (output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "summary": result["summary"],
                "disagreement": {
                    key: value for key, value in result["disagreement"].items() if key != "pairs"
                },
            },
            indent=2,
        ),
        flush=True,
    )
    return 0 if all("error_type" not in row for row in reports) else 2


if __name__ == "__main__":
    raise SystemExit(main())
