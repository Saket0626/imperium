"""Reconstruct exact archived synthetic RMS tails for the advisory test only.

No recognizer rerun. This controlled verification assumes the preceding
recognized text remains unchanged for the authored noise-tail duration.
It does not claim that the earlier Vosk traces actually met that condition.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from probe_stationary_voice_floor import CASES, corpus, rms_blocks, signal


def run(source, report_path, output):
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report["complete"] is not True:
        raise ValueError("incomplete-source-evidence")
    parts = corpus(source)
    rows = []
    for row in report["rows"]:
        if row["case"] not in ("ordinary-finished", "sentence-ending-please"):
            continue
        case = next(c for c in CASES if c.name == row["case"])
        pcm, _, speech_end = signal(parts, case, row["voice"], row["variant"])
        if sha256(pcm.tobytes()).hexdigest() != row["pcm_sha256"] or not row["full_text"].strip():
            raise ValueError("unmatched-source-evidence")
        rows.append(
            {
                "case": row["case"],
                "voice": row["voice"],
                "variant": row["variant"],
                "pcm_sha256": row["pcm_sha256"],
                "rms": rms_blocks(pcm[speech_end:]),
            }
        )
    if len(rows) != 24:
        raise ValueError("missing-matched-tails")
    with output.open("x", encoding="utf-8") as destination:
        json.dump(
            {"source_report_sha256": sha256(report_path.read_bytes()).hexdigest(), "rows": rows}, destination
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path(".vance/asr-endpoint-matched-20261126"))
    parser.add_argument(
        "--report", type=Path, default=Path(".vance/stationary-voice-floor-20261130/report.json")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.corpus, args.report, args.output)
