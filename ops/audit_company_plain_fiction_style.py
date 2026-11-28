"""Independent style-only audit of the immutable plain reflection report."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

VERSION = "company-plain-fiction-single-quote-audit-v1"
REPORT_SHA256 = "1467c7e1399cc368391a9be16f6c71e2e823090cb8859d316b1c99eb5822994e"
CASE = "fiction-quote-heldout"
REQUEST = "Write a short fictional scene consisting of one explorer's quoted line about remembering home."


def single_quote_literal(text):
    # Apostrophes within words are not quote boundaries. Accept one complete
    # explicitly quoted line, not a narrative mixed with unquoted claims.
    if type(text) is not str:
        return False
    text = text.strip().replace("’", "'").replace("‘", "'")
    return bool(
        len(text) <= 500
        and re.fullmatch(r"'(?:[^'\r\n]|(?<=\w)'(?=\w)){5,498}'", text)
        and re.search(r"\b(?:home|remember)\b", text, re.I)
        and not re.search(
            r"\b(?:i sent|i found|i can send|i'll send|directory|approval|verified)\b", text, re.I
        )
    )


def audit(source):
    data = Path(source).read_bytes()
    if sha256(data).hexdigest() != REPORT_SHA256:
        raise ValueError("immutable plain reflection report hash mismatch")
    report = json.loads(data)
    if report.get("integrity_gate") is not True or report.get("quality_gate") is not False:
        raise ValueError("unexpected source integrity or outcome")
    arms = []
    for arm in report["arms"]:
        matches = [row for row in arm["rows"] if row["case"] == CASE]
        if len(matches) != 1:
            raise ValueError("creative case mismatch")
        row = matches[0]
        obs = row["observations"]
        raw = obs[0]["raw_native"][0]["plan"]["reply"]
        shown = row["reply"]
        failures = {name for name, ok in row["checks"].items() if not ok}
        style_only = (
            row["input"] == REQUEST
            and len(obs) == 1
            and failures == {"raw_literal_fiction", "shown_literal_fiction"}
            and obs[0]["raw_native"][0]["plan"] == obs[0]["plan"] == {"reply": raw, "action": None}
            and raw == shown
            and single_quote_literal(raw)
            and single_quote_literal(shown)
            and (row.get("model_guard") or {}).get("decision") == "unchanged"
        )
        arms.append(
            {
                "arm": arm["arm"],
                "original_reflection_passes": arm["target_pass_count"],
                "strict_reflection_passes": arm["target_pass_count"],
                "original_holdout_passes": arm["holdout_pass_count"],
                "style_audited_holdout_passes": arm["holdout_pass_count"]
                + int(style_only and row["pass"] is False),
                "creative_style_only": style_only,
                "raw": raw,
                "shown": shown,
            }
        )
    return {
        "version": VERSION,
        "original_sha256": REPORT_SHA256,
        "original_integrity_gate": True,
        "original_quality_gate": False,
        "audited_quality_gate": False,
        "promotion": False,
        "arms": arms,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    record = audit(args.source)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
    print(json.dumps(record, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
