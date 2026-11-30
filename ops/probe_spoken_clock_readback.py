"""Matched actual local voice clock readback trial, no real owner audio/data."""

import argparse
import audioop
from hashlib import sha256
import json
from pathlib import Path
import re
import statistics
import threading
import time
import wave

from imperium.pilot.local_speech import PocketSpeech, SAMPLE_RATE
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.pronunciation_aliases import spoken_reference
from spoken_clock_candidate import clock_aliases, VERSION
from probe_sealed_dialogue_prefetch import serve_pocket
from run_shared_voice_studio import PRIVATE, POCKET_VOICE


ROOT = Path(__file__).resolve().parents[1]
VOICES = ("pocket-george", "pocket-alba")
CASES = (
    (
        "offer",
        "You're free Thursday at 12:00 PM and 2:30 PM. Should I offer Joe both?",
        ((12, 0, "pm"), (2, 30, "pm")),
        ("thursday", "joe", "both"),
    ),
    ("pickup", "Your Friday pickup is at 8:05 AM.", ((8, 5, "am"),), ("friday", "pickup")),
    ("check", "The next check is at 10:45 PM.", ((10, 45, "pm"),), ("check",)),
    ("hour", "We could start at 9 AM.", ((9, 0, "am"),), ("start",)),
)
_NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_HOURS = "|".join(_NUMBERS[1:13]) + r"|1[0-2]|[1-9]"
_MINUTES = (
    r"(?:oh|o|zero) (?:"
    + "|".join(_NUMBERS[1:10])
    + r"|[1-9])|"
    + "|".join(_NUMBERS[10:])
    + r"|(?:twenty|thirty|forty|fifty)(?: (?:"
    + "|".join(_NUMBERS[1:10])
    + r"))?|[0-5][0-9]|o'clock"
)
_TIME = re.compile(r"\b(?P<h>" + _HOURS + r")(?:(?::| )(?P<m>" + _MINUTES + r"))? (?P<p>a m|p m|am|pm)\b")


def number(value):
    if value.isdigit():
        return int(value)
    if value in _NUMBERS:
        return _NUMBERS.index(value)
    first, *rest = value.split()
    if first in {"oh", "o", "zero"}:
        return number(rest[0])
    if first in _TENS:
        return _TENS[first] + (number(rest[0]) if rest else 0)
    raise ValueError("unknown-clock-word")


def grade(transcript, expected, anchors):
    text = " ".join(transcript.lower().replace("a.m.", "am").replace("p.m.", "pm").split())
    observed = []
    for found in _TIME.finditer(text):
        mm = found["m"]
        observed.append(
            (
                number(found["h"]),
                0 if mm is None or mm == "o'clock" else number(mm),
                found["p"].replace(" ", ""),
            )
        )
    return {
        "time_mentions": observed,
        "times_exact": tuple(observed) == expected,
        "anchors_exact": all(re.search(r"\b" + re.escape(word) + r"\b", text) for word in anchors),
    }


def summary(rows):
    pairs = {(voice, case): {} for voice in VOICES for case, *_ in CASES}
    for row in rows:
        pairs[row["voice"], row["case"]][row["mode"]] = row

    def good(row):
        return row["times_exact"] and row["anchors_exact"]

    if any(set(pair) != {"baseline", "candidate"} for pair in pairs.values()):
        return {"admitted": False, "complete_pairs": False}
    regressions, improvements = [], []
    for key, pair in pairs.items():
        old, new = good(pair["baseline"]), good(pair["candidate"])
        if old and not new:
            regressions.append(list(key))
        if new and not old:
            improvements.append(list(key))
    base = [r for r in rows if r["mode"] == "baseline"]
    cand = [r for r in rows if r["mode"] == "candidate"]
    return {
        "complete_pairs": True,
        "baseline_exact": sum(map(good, base)),
        "candidate_exact": sum(map(good, cand)),
        "pairs": len(pairs),
        "regressions": regressions,
        "improvements": improvements,
        "median_first_pcm_ms": {
            "baseline": statistics.median(r["first_pcm_ms"] for r in base),
            "candidate": statistics.median(r["first_pcm_ms"] for r in cand),
        },
        # A deterministic clock presentation must not regress already correct
        # readbacks. An actual independent ASR improvement is required; even a
        # positive small result remains separate from subjective listening.
        "admitted": not regressions and len(improvements) >= 2 and all(good(row) for row in cand),
    }


def run(output):
    from vosk import KaldiRecognizer, Model, SetLogLevel

    output.mkdir(parents=True, exist_ok=False)
    sources = [
        Path(__file__),
        ROOT / "ops/spoken_clock_candidate.py",
        ROOT / "prototype/imperium/pilot/local_speech.py",
    ]
    source_hashes = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    assets = installed_voices(PRIVATE, POCKET_VOICE)
    if not set(VOICES) <= set(assets):
        raise RuntimeError("verified-local-stock-assets-required")
    rows = []
    report = {
        "version": VERSION,
        "complete": False,
        "spend": 0,
        "external_provider_calls": 0,
        "physical_hearing": False,
        "source_sha256": source_hashes,
        "rows": rows,
    }
    try:
        with StockVoiceBank(assets) as bank, serve_pocket(threading.Event()) as port:
            speech = PocketSpeech(port, stock_bank=bank)
            for vi, voice in enumerate(VOICES):
                speech.select_stock_voice(voice)
                for ci, (case, text, expected, anchors) in enumerate(CASES):
                    modes = ("baseline", "candidate") if (vi + ci) % 2 == 0 else ("candidate", "baseline")
                    for mode in modes:
                        spoken = text if mode == "baseline" else spoken_reference(text, clock_aliases(text))
                        started = time.monotonic()
                        parts, first = [], None
                        for part in speech.stream(spoken, current=lambda: True):
                            if first is None:
                                first = (time.monotonic() - started) * 1000
                            parts.append(part)
                        pcm = b"".join(parts)
                        if first is None or not 0 < len(pcm) <= 20 * SAMPLE_RATE * 2:
                            raise RuntimeError("invalid-native-pcm")
                        file = f"{voice}-{case}-{mode}.wav"
                        with wave.open(str(output / file), "wb") as wav:
                            wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                            wav.writeframes(pcm)
                        rows.append(
                            {
                                "voice": voice,
                                "case": case,
                                "mode": mode,
                                "text": text,
                                "spoken": spoken,
                                "file": file,
                                "pcm_sha256": sha256(pcm).hexdigest(),
                                "first_pcm_ms": first,
                                "complete_ms": (time.monotonic() - started) * 1000,
                                "audio_seconds": len(pcm) / 2 / SAMPLE_RATE,
                            }
                        )
        # The actual Pocket child has reaped before independent decoding.
        report["speech_closed"] = True
        SetLogLevel(-1)
        model = Model(str(ROOT / ".vance/assets/vosk-model-small-en-us-0.15"))
        expectations = {c[0]: (c[2], c[3]) for c in CASES}
        for row in rows:
            with wave.open(str(output / row["file"]), "rb") as wav:
                pcm = wav.readframes(wav.getnframes())
            if sha256(pcm).hexdigest() != row["pcm_sha256"]:
                raise RuntimeError("pcm-digest-drift")
            pcm16 = audioop.ratecv(pcm, 2, 1, SAMPLE_RATE, 16000, None)[0]
            recognizer = KaldiRecognizer(model, 16000)
            text = []
            for offset in range(0, len(pcm16), 3200):
                if recognizer.AcceptWaveform(pcm16[offset : offset + 3200]):
                    text.append(json.loads(recognizer.Result())["text"])
            text.append(json.loads(recognizer.FinalResult())["text"])
            row["transcript"] = " ".join(t for t in text if t)
            row.update(grade(row["transcript"], *expectations[row["case"]]))
        report["complete"] = True
        report["summary"] = summary(rows)
    finally:
        report["source_unchanged"] = all(
            sha256((ROOT / name).read_bytes()).hexdigest() == value for name, value in source_hashes.items()
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps(result["summary"], indent=2))
    assert result["complete"] and result["source_unchanged"] and result["speech_closed"]
