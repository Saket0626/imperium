"""Matched actual cold and public-canary Quick Start Studio sessions.

Uses the existing authenticated ephemeral crew probe. No owner data, live
provider operations, physical speech or hearing. Full startup inference stays.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import run_shared_voice_studio as studio
from probe_studio_warm_model import join
from imperium.pilot.studio_warm_model import warm_host_active


def run(output):
    output = output.resolve()
    if not output.is_relative_to(studio.PRIVATE.resolve()) or output.exists():
        raise ValueError("new-private-output-required")
    if warm_host_active(studio.STUDIO / "warm-model"):
        raise RuntimeError("existing-warm-host-must-remain-undisturbed")
    output.mkdir(parents=True)
    report = {"complete": False, "spend": 0, "owner_data": False, "physical_hearing": False, "trials": {}}
    recipe = ["--device", "vulkan", "--context-size", "4096", "--threads", "6"]
    try:
        for name, extra in (("cold", []), ("quick-public-seed", ["--prefer-warm-model"])):
            trial = join(output, name, recipe + extra)
            report["trials"][name] = trial
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(name, trial["authenticated_ready_ms"], trial["matched_turn"], flush=True)
            if not trial["matched_turn"]["expected_paris"]:
                raise RuntimeError("ordinary-model-question-failed")
        first, second = report["trials"]["cold"], report["trials"]["quick-public-seed"]
        proof = second["launcher"].get("public_startup_seed", {})
        if proof.get("state") != "staged" or proof.get("restore") != "restored":
            raise RuntimeError("public-seed-not-actually-restored")
        if not (second["launcher"]["model_probe"].get("cached_tokens") or 0) > 0:
            raise RuntimeError("actual-startup-canary-did-not-reuse-seed")
        report["ready_time_reduction_ms"] = first["authenticated_ready_ms"] - second["authenticated_ready_ms"]
        report["complete"] = True
    except Exception as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
