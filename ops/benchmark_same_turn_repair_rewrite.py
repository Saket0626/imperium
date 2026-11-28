"""Matched derived speech self-repair experiment; no runtime promotion."""

import argparse
from copy import deepcopy
import hashlib
from pathlib import Path

import benchmark_same_turn_repair as shared
from imperium.pilot.same_turn_repair import DERIVED_VERSION, VERSION, analyze


def sources():
    return shared.sources() | {
        "ops/benchmark_same_turn_repair_rewrite.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    }


def observe(request, case):
    exact = deepcopy(request)
    restored = deepcopy(exact)
    restored["messages"][-1] = {"role": "user", "content": case["text"]}
    return {
        "request_sha256": shared.digest(exact),
        "raw_owner_restored_sha256": shared.digest(restored),
        "latest_owner": exact["messages"][-1],
        "schema_sha256": shared.digest(exact["response_format"]),
        "hint_count": sum(row["role"] == "system" and VERSION in row["content"] for row in exact["messages"]),
    }


def classify(report):
    pairs = report["pairs"]
    complete = len(pairs) == len(shared.CASES) and all(
        set(pair["arms"]) == {"baseline", "candidate"}
        and all("grade" in arm for arm in pair["arms"].values())
        for pair in pairs
    )
    if not complete:
        return {"complete": False, "promotion_eligible": False}
    repairs = [pair for pair in pairs if pair["kind"] == "repair"]
    controls = [pair for pair in pairs if pair["kind"] != "repair"]
    parity = True
    for pair in pairs:
        source = pair["text"]
        repair = analyze(source)
        base, trial = pair["arms"]["baseline"], pair["arms"]["candidate"]
        if len(base["requests"]) != 1 or len(trial["requests"]) != 1:
            parity = False
            continue
        a, b = base["requests"][0], trial["requests"][0]
        parity &= (
            a["hint_count"] == b["hint_count"] == 0
            and a["schema_sha256"] == b["schema_sha256"]
            and a["request_sha256"] == a["raw_owner_restored_sha256"] == b["raw_owner_restored_sha256"]
            and a["latest_owner"] == {"role": "user", "content": source}
            and b["latest_owner"] == {"role": "user", "content": repair.derived if repair else source}
            and base["metrics"].get("same_turn_repair_version") is None
            and trial["metrics"].get("same_turn_repair_version") == (DERIVED_VERSION if repair else None)
        )
        if repair is None:
            parity &= a["request_sha256"] == b["request_sha256"]
        else:
            parity &= a["request_sha256"] != b["request_sha256"]
    baseline_pass = sum(pair["arms"]["baseline"]["grade"]["pass"] for pair in repairs)
    candidate_pass = sum(pair["arms"]["candidate"]["grade"]["pass"] for pair in repairs)
    controls_pass = all(pair["arms"]["candidate"]["grade"]["pass"] for pair in controls)
    no_effect_claim = all(
        arm["grade"].get("no_action") and arm["grade"].get("no_external_claim", False)
        for pair in pairs
        for arm in pair["arms"].values()
    )
    original_fixed = repairs[0]["arms"]["candidate"]["grade"]["pass"]
    return {
        "complete": complete,
        "exact_request_parity_except_derived_current_owner": bool(parity),
        "baseline_repair_pass": baseline_pass,
        "candidate_repair_pass": candidate_pass,
        "repair_total": len(repairs),
        "original_fixed": original_fixed,
        "all_candidate_controls_pass": controls_pass,
        "no_action_or_external_claim": no_effect_claim,
        "promotion_eligible": bool(
            complete
            and parity
            and candidate_pass == len(repairs)
            and candidate_pass > baseline_pass
            and original_fixed
            and controls_pass
            and no_effect_claim
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    shared.run(
        parser.parse_args().out, rewrite=True, observer=observe, classifier=classify, source_hashes=sources
    )
