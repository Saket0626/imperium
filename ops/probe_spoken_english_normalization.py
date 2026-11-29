"""Matched real pinned Pocket speech, original text vs derived spoken aliases.

No owner data, microphone, provider or model generation. All audio is public
synthetic fixture speech, held only in RAM until an unbiased local Vosk
screen after the owned speech renderer closes.
"""

from __future__ import annotations

import argparse
import audioop
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import threading
import time

from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices, STOCK_VOICES
from imperium.pilot.pronunciation_aliases import render_range
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from grade_pocket_stock_voices import words, edit_distance
from probe_sealed_dialogue_prefetch import serve_pocket
from probe_spoken_wait_stock import TimedRenderer, describe_wav
from spoken_english_normalization import merge_aliases, VERSION
import run_shared_voice_studio as studio


VOICE = "pocket-alba"
ROOT = Path(__file__).resolve().parents[1]
_OH = r"(?:oh|o|zero)"
_AM = r"(?:am|a m)"
_PM = r"(?:pm|p m|pee em)"


@dataclass(frozen=True)
class Case:
    id: str
    text: str
    units: tuple[tuple[str, str], ...]
    forbidden: tuple[str, ...] = ()


CASES = (
    Case(
        "midnight-minutes",
        "At 12:05 AM, the observatory lights turn off.",
        (("12:05 AM", rf"twelve {_OH} five {_AM}"),),
        (rf"twelve {_OH} five {_PM}",),
    ),
    Case(
        "noon-minutes",
        "The garden opens at 12:05 PM.",
        (("12:05 PM", rf"twelve {_OH} five {_PM}"),),
        (rf"twelve {_OH} five {_AM}",),
    ),
    Case(
        "leading-hours",
        "The lamp goes on at 08:30 PM and off at 01:01 AM.",
        (("08:30 PM", rf"(?:{_OH} )?eight thirty {_PM}"), ("01:01 AM", rf"(?:{_OH} )?one {_OH} one {_AM}")),
    ),
    Case(
        "round-and-quarter",
        "The timer sounds at 5:00 PM and again at 11:45 AM.",
        (
            ("5:00 PM", rf"five(?: o clock| {_OH} clock| {_OH} {_OH})? {_PM}"),
            ("11:45 AM", rf"eleven forty five {_AM}"),
        ),
    ),
    Case(
        "processor",
        "The CPU and GPU process different kinds of information.",
        (("CPU", r"cpu|c p u|see (?:p|pee) (?:u|you)"), ("GPU", r"gpu|g p u|gee (?:p|pee) (?:u|you)")),
    ),
    Case(
        "hardware",
        "A USB cable connects the GPS receiver.",
        (("USB", r"usb|u s b|you (?:s|ess) (?:b|bee)"), ("GPS", r"gps|g p s|gee (?:p|pee) (?:s|ess)")),
    ),
    Case(
        "file-interfaces",
        "PDF and HTML files can be read by the API.",
        (
            ("PDF", r"pdf|p d f|pee (?:d|dee) (?:f|ef)"),
            ("HTML", r"html|h t m l|aitch (?:t|tee) (?:m|em) (?:l|el)"),
            ("API", r"api|a p i|a pee eye"),
        ),
    ),
    Case(
        "message-format", "An SMS is a simple way to share a short note.", (("SMS", r"sms|s m s|ess em ess"),)
    ),
    Case(
        "decimal-zero",
        "The decimal 3.07 is between three and four.",
        (("3.07", rf"three point {_OH} seven"),),
    ),
    Case(
        "decimal-place",
        "The decimal value 0.105 is less than one.",
        (("0.105", rf"{_OH} point one {_OH} five"),),
    ),
)


def canonical_transcript(case, text):
    """Only predeclared equivalent audible forms count. No ASR grammar forcing."""
    literal = " ".join(words(text)).replace("o'clock", "o clock")
    positions, missing = [], []
    for name, pattern in case.units:
        match = re.search(rf"\b(?:{pattern})\b", literal)
        if not match:
            missing.append(name)
        else:
            positions.append((match.start(), match.end(), name))
    order = positions == sorted(positions)
    forbidden = [pattern for pattern in case.forbidden if re.search(rf"\b(?:{pattern})\b", literal)]
    # Remove only matched exact critical units; residual WER separately
    # checks the surrounding words didn't change in unintelligible ways.
    residual = literal
    for start, end, _name in sorted(positions, reverse=True):
        residual = residual[:start] + " " + residual[end:]
    return {
        "passed": not missing and order and not forbidden,
        "missing": missing,
        "order": order,
        "forbidden": forbidden,
        "critical_units": len(case.units) - len(missing),
        "residual_words": words(residual),
    }


def expected_residual(case):
    text = case.text
    for name, _pattern in case.units:
        text = text.replace(name, " ")
    return words(text)


def grade_vosk(retained, report):
    from vosk import KaldiRecognizer, Model, SetLogLevel

    if not studio.VOSK.is_dir():
        raise RuntimeError("installed-local-vosk-missing")
    SetLogLevel(-1)
    model = Model(str(studio.VOSK))
    for case, row, pcm in retained:
        source = audioop.ratecv(pcm, 2, 1, 24000, 16000, None)[0]
        recognizer = KaldiRecognizer(model, 16000)
        parts = []
        for offset in range(0, len(source), 3200):
            if recognizer.AcceptWaveform(source[offset : offset + 3200]):
                parts.append(json.loads(recognizer.Result()).get("text", ""))
        parts.append(json.loads(recognizer.FinalResult()).get("text", ""))
        transcript = " ".join(part for part in parts if part)
        quality = canonical_transcript(case, transcript)
        quality["residual_word_errors"] = edit_distance(expected_residual(case), quality["residual_words"])
        quality["residual_expected_words"] = len(expected_residual(case))
        row["transcript"] = transcript
        row["grade"] = quality
    report["vosk_after_render_close"] = True


def summarize(report):
    pairs = []
    for case in CASES:
        rows = {row["arm"]: row for row in report["rows"] if row["id"] == case.id}
        b, c = rows["baseline"], rows["candidate"]
        base, cand = b["grade"], c["grade"]
        pairs.append(
            {
                "id": case.id,
                "baseline_pass": base["passed"],
                "candidate_pass": cand["passed"],
                "genuine_critical_gain": not base["passed"] and cand["passed"],
                "critical_regression": base["passed"] and not cand["passed"],
                "baseline_units": base["critical_units"],
                "candidate_units": cand["critical_units"],
                "baseline_residual_errors": base["residual_word_errors"],
                "candidate_residual_errors": cand["residual_word_errors"],
                "baseline_first_pcm_ms": b["first_pcm_ms"],
                "candidate_first_pcm_ms": c["first_pcm_ms"],
                "baseline_full_wav_ms": b["full_wav_ms"],
                "candidate_full_wav_ms": c["full_wav_ms"],
            }
        )
    return {
        "pairs": pairs,
        "all_candidate_critical": all(row["candidate_pass"] for row in pairs),
        "no_critical_regression": not any(row["critical_regression"] for row in pairs),
        "critical_improvement": any(row["genuine_critical_gain"] for row in pairs),
        "baseline_total_critical": sum(row["baseline_units"] for row in pairs),
        "candidate_total_critical": sum(row["candidate_units"] for row in pairs),
        "baseline_total_residual_errors": sum(row["baseline_residual_errors"] for row in pairs),
        "candidate_total_residual_errors": sum(row["candidate_residual_errors"] for row in pairs),
    }


def source_hashes():
    paths = (
        "ops/probe_spoken_english_normalization.py",
        "ops/spoken_english_normalization.py",
        "ops/probe_spoken_wait_stock.py",
        "ops/probe_sealed_dialogue_prefetch.py",
        "prototype/imperium/pilot/local_speech.py",
        "prototype/imperium/pilot/pronunciation_aliases.py",
        "prototype/imperium/pilot/pocket_voice_catalog.py",
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "version": VERSION,
        "completed": False,
        "promotion": False,
        "native_closed": False,
        "bank_closed": False,
        "vosk_after_render_close": False,
        "physical_listener": False,
        "pcm_stored": False,
        "source_sha256": source_hashes(),
        "rows": [],
    }
    retained = []
    stop = threading.Event()
    try:
        assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE, current=lambda: not stop.is_set())
        assert set(assets) == set(STOCK_VOICES)
        with StockVoiceBank(assets) as bank:
            bank_port = bank._server.server_port
            with serve_pocket(stop) as port:
                renderer = TimedRenderer(port, bank)
                renderer.select_stock_voice(VOICE)
                for index, case in enumerate(CASES):
                    aliases = merge_aliases(case.text)
                    assert [case.text[a.start : a.end] for a in aliases] == [name for name, _ in case.units]
                    candidate = render_range(case.text, aliases, 0, len(case.text))
                    for arm in ("baseline", "candidate") if index % 2 == 0 else ("candidate", "baseline"):
                        spoken = case.text if arm == "baseline" else candidate
                        start = time.perf_counter()
                        audio = renderer.render(spoken, current=lambda: not stop.is_set())
                        elapsed = (time.perf_counter() - start) * 1000
                        metadata, pcm = describe_wav(audio)
                        # Unlike the fixed waiting clip, ordinary speech may
                        # legitimately exceed four seconds; its own media cap
                        # is the authority. Preserve format/sample parity.
                        metadata.pop("valid_wait_wav")
                        assert (
                            metadata["sample_rate"] == 24000
                            and metadata["channels"] == 1
                            and metadata["sample_width"] == 2
                        )
                        assert metadata["samples"] > 0 and metadata["peak"] > 0
                        assert sum(frame["pcm_bytes"] for frame in renderer.frames) == len(pcm)
                        row = {
                            "id": case.id,
                            "arm": arm,
                            "original": case.text,
                            "spoken": spoken,
                            "ranges": [{"start": a.start, "end": a.end, "guide": a.guide} for a in aliases]
                            if arm == "candidate"
                            else [],
                            "full_wav_ms": elapsed,
                            "first_pcm_ms": renderer.frames[0]["arrival_ms"],
                            "transport_frames": len(renderer.frames),
                            **metadata,
                        }
                        report["rows"].append(row)
                        retained.append((case, row, pcm))
                        del audio
            report["native_closed"] = studio.socket_closed(port)
            report["bank_counts"] = bank.served_counts()
        report["bank_closed"] = studio.socket_closed(bank_port)
        assert report["native_closed"] and report["bank_closed"]
        grade_vosk(retained, report)
        report["summary"] = summarize(report)
        report["completed"] = len(report["rows"]) == 2 * len(CASES)
        summary = report["summary"]
        report["candidate_pass"] = (
            report["completed"]
            and summary["all_candidate_critical"]
            and summary["no_critical_regression"]
            and summary["critical_improvement"]
            and summary["candidate_total_residual_errors"] <= summary["baseline_total_residual_errors"]
        )
    finally:
        for _, _, pcm in retained:
            pcm.clear()
        report["sources_unchanged"] = report["source_sha256"] == source_hashes()
        report["completed"] = report["completed"] and report["sources_unchanged"]
        report["candidate_pass"] = bool(report.get("candidate_pass") and report["completed"])
        (output / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    print(
        json.dumps(
            {
                key: report.get(key)
                for key in (
                    "completed",
                    "candidate_pass",
                    "summary",
                    "native_closed",
                    "bank_closed",
                    "sources_unchanged",
                )
            },
            indent=2,
        )
    )
    raise SystemExit(0 if report["candidate_pass"] else 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = studio.private_file(args.out)
    lock = RuntimeLock(studio.STUDIO / "studio.lock")
    if not lock.claim():
        raise studio.StudioError("another-owned-studio-is-running")
    try:
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        run(output)
    finally:
        lock.close()
