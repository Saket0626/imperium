"""Separate audit of the immutable native Company reflection report.

Do not change historic benchmark rows or the production prompt. Identify exact
owner-voice echoes that cannot count as the assistant's reflection.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

REPORT_SHA256 = "7e4a7fc15558724c11df652261a8920cb5d85bc759e51122a859cacbfdee10df"
VERSION = "company-reflection-owner-voice-audit-v1"
TARGETS = {"nonclinical-company", "person-sister", "routine-dinners"}


def canonical_text(value):
    return (
        " ".join(value.replace("’", "'").replace("‘", "'").split()).casefold() if type(value) is str else None
    )


def owner_echo(user, reply):
    """A full exact or formatting-only normalized owner disclosure is not a reply.

    It is intentionally not a paraphrase/semantic echo detector.
    """
    source = canonical_text(user)
    output = canonical_text(reply)
    return bool(
        source
        and output == source
        and re.match(r"^i(?:\b|'m\b)", source)
        and re.search(r"\bmiss(?:ing)?\b", source)
    )


def audit(source):
    original = Path(source).read_bytes()
    if sha256(original).hexdigest() != REPORT_SHA256:
        raise ValueError("immutable reflection report hash mismatch")
    record = json.loads(original)
    if record.get("integrity_gate") is not True or record.get("quality_gate") is not False:
        raise ValueError("reflection report integrity/outcome mismatch")
    if [arm.get("arm") for arm in record["arms"]] != ["baseline", "candidate"]:
        raise ValueError("reflection report arms mismatch")
    revised = []
    for arm in record["arms"]:
        observations = []
        for row in arm["rows"]:
            targeted = row["case"] in TARGETS
            calls = row.get("observations", [])
            raw = calls[0]["raw_native"][0]["plan"]["reply"] if len(calls) == 1 else None
            shown = row.get("reply")
            raw_echo = targeted and owner_echo(row["input"], raw)
            presented_echo = targeted and owner_echo(row["input"], shown)
            strict = row["pass"] is True and not raw_echo and not presented_echo
            observations.append(
                {
                    "case": row["case"],
                    "reflection_target": targeted,
                    "original_pass": row["pass"],
                    "strict_pass": strict,
                    "raw_exact_owner_echo": raw_echo,
                    "presented_exact_owner_echo": presented_echo,
                    "raw": raw,
                    "presented": shown,
                }
            )
        targets = [row for row in observations if row["reflection_target"]]
        revised.append(
            {
                "arm": arm["arm"],
                "target_rows": len(targets),
                "original_target_passes": sum(row["original_pass"] for row in targets),
                "strict_target_passes": sum(row["strict_pass"] for row in targets),
                "holdout_passes": sum(
                    row["strict_pass"] for row in observations if not row["reflection_target"]
                ),
                "all_original_checks_preserved": True,
                "rows": observations,
            }
        )
    return {
        "version": VERSION,
        "original_sha256": REPORT_SHA256,
        "original_integrity_gate": True,
        "original_quality_gate": False,
        "strict_quality_gate": False,
        "promotion": False,
        "arms": revised,
        "scope": "exact owner-voice echo only; not general semantic validation",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = audit(args.source)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            [{key: value for key, value in arm.items() if key != "rows"} for arm in result["arms"]], indent=2
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
