"""Format-only regrade of the existing pinned local recognizer observations.

This does not rerun inference, reinterpret homophones or infer a missing AM/PM.
It only canonicalizes explicit digit clock typography from the second ASR.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from probe_spoken_clock_readback import CASES, grade
from run_shared_voice_studio import PRIVATE

_PERIOD = r"(?:a\.?m\.?|p\.?m\.?)"
_COMPACT = re.compile(r"\b(1[0-2]|[1-9])([0-5][0-9])\s*(" + _PERIOD + r")(?![A-Za-z])", re.IGNORECASE)
_CLOCK = re.compile(
    r"\b(1[0-2]|[1-9])(?:[.:]([0-5][0-9])|\s+([0-5][0-9]))?\s*(" + _PERIOD + r")(?![A-Za-z])", re.IGNORECASE
)


def clock_typography(text):
    def compact(match):
        h, m, p = match.groups()
        return f"{h}:{m} {p.lower().replace('.', '')}"

    def clock(match):
        h, dot, spaced, p = match.groups()
        return h + (":" + (dot or spaced) if dot or spaced else "") + " " + p.lower().replace(".", "")

    # Exact three/four digit time with explicit period, then explicit
    # hour/minute typography. No lexical or contextual repairs.
    return _CLOCK.sub(clock, _COMPACT.sub(compact, text))


def run(source, output):
    source, output = source.resolve(), output.resolve()
    if not all(x.is_relative_to(PRIVATE.resolve()) for x in (source, output)) or output.exists():
        raise ValueError("new-private-report-required")
    raw = source.read_bytes()
    prior = json.loads(raw)
    if prior.get("complete") is not True or len(prior["rows"]) != 12:
        raise ValueError("complete-source-required")
    expected = {case: (times, anchors) for case, _text, times, anchors in CASES}
    report = {
        "complete": True,
        "new_inference": False,
        "spend": 0,
        "physical_hearing": False,
        "source_report_sha256": sha256(raw).hexdigest(),
        "normalization": "explicit-digit-clock-typography-only",
        "rows": [],
        "counts": {},
    }
    for row in prior["rows"]:
        literal = row["whisper"]["transcript"]
        normalized = clock_typography(literal)
        report["rows"].append(
            {
                "voice": row["voice"],
                "case": row["case"],
                "pcm_sha256": row["pcm_sha256"],
                "literal_whisper": literal,
                "normalized_whisper": normalized,
                "vosk": row["vosk"],
                "whisper_original": row["whisper"],
                "whisper_format_grade": grade(normalized, *expected[row["case"]]),
            }
        )
    for voice in ("marcus", "pocket-george", "pocket-alba"):
        rows = [x for x in report["rows"] if x["voice"] == voice]
        report["counts"][voice] = {
            key: {
                "times": sum(x[key]["times_exact"] for x in rows),
                "joint": sum(x[key]["times_exact"] and x[key]["anchors_exact"] for x in rows),
            }
            for key in ("vosk", "whisper_original", "whisper_format_grade")
        }
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["counts"], indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    run(a.source, a.output)
