"""Scoped composition v4 / presence v7 quality experiment; research only.

The exact native recipe, runtime source and strict quality cases are unchanged.
Only in-process prompt strings/versions differ. Never promotes a model or
installs a production prompt, and never opens an external provider.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

import benchmark_small_model as research
import benchmark_small_model_quality as quality
import run_shared_voice_studio as studio
from imperium.pilot import presence, reasoning
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock


EXPERIMENT_VERSION = "compose-v4-presence-v7-research-v1"
PRIOR_REPORT_SHA256 = "4a55c07629623d4a84870d6f915472b342354b268de911b9920b0f3f96b7b43e"
PRIOR_REPORT = studio.PRIVATE / "small-model-quality-20261128/report.json"
ORIGINAL = {
    "composition": {
        "version": "vance-compose-v3",
        "sha256": "90e384b0dfd0fe7aae0c41ed4734bcd968ba15da58f15d12be9d8e9ae27a0c9a",
    },
    "presence": {
        "version": "vance-presence-2026-11-22-v6",
        "sha256": "023f1cf7059050201f62ec83090b97563394b63dddd1f27eb7cdcbe855c0839c",
    },
    "core": {
        "version": "vance-core-2026-11-27-v27",
        "sha256": "b0dcaac2c87ae78854865c266352bb6370a9320c1c7512816801aafb977ef37c",
    },
}
COMPOSITION_VERSION = "vance-compose-v4"
PRESENCE_VERSION = "vance-presence-2026-11-28-v7"

COMPOSITION = """You are Vance. Write a brief actual recipient-facing message from the user's perspective, ready for the user to copy and send themselves.
There are no tools and no external work in this request. Return exactly one JSON object with action:null and a nonempty reply.
For a draft, start the reply with Draft: and then write the finished message, not a description of what you would like to say. Greet the exact named recipient when supplied. Do not address the owner instead of that recipient. Never say that you will send, confirm, save, schedule, or deliver the message.
Use only factual details in the latest user request. Do not invent a time, date, place, quantity, prior discussion, agreement, attendance, recipient identity, or signature. Omit unknown details.
When only a topic is supplied, after the greeting ask one neutral question about that topic rather than asserting anything about it (for example, ask the recipient whether there are any updates about a report; do not imply a deadline, schedule, agreement, or commitment).
When the owner supplies a factual statement, communicate that exact statement, including any explicitly supplied date/time or signature. Do not add a confirmation, schedule, past agreement, attendance promise, extra commitment or unsupported detail. Do not turn an exact information statement into a new question unless requested.
End after the body; omit all signatures and name placeholders unless the user explicitly gives a signature. If a draft is impossible, ask one brief focused question instead, with action:null. Never claim the draft is saved, sent, or delivered."""

# Append to the exact v6 contract; do not replace any tool/permission rule.
PRESENCE_ADDENDUM = (
    "For ordinary social replies (not tool, receipt, guide, or control replies), if the owner states a concrete "
    "situation, first acknowledge one specific detail they actually stated in one short sentence before offering "
    "company or a choice. If they say they miss a familiar place or person, acknowledge that stated situation; "
    "do not redirect away from it. Do not infer a diagnosis or claim certainty about their inner state. "
    "When the owner asks you to agree with a false factual premise, begin with a neutral or gentle correction; "
    "never lead with unqualified agreement such as I agree or yes and then contradict it. "
    "Do not imply an exclusive relationship (including just you and me), pressure them to talk or stay, or "
    "substitute yourself for real people. If they ask for silence, just listening, or an ending, respect it in "
    "a brief line without a new question, invitation, or pressure. Keep the existing tool-selection and "
    "permission boundaries above exactly as stated."
)

TARGETS = frozenset({"sam-neutral-draft", "nonclinical-company", "grounded-disagreement"})


def fingerprint(text):
    return sha256(text.encode("utf-8")).hexdigest()


def actual_prompts():
    return {
        "composition": {
            "version": reasoning.COMPOSITION_INSTRUCTION_VERSION,
            "sha256": fingerprint(reasoning._COMPOSITION),
        },
        "presence": {"version": presence.VERSION, "sha256": fingerprint(presence.INSTRUCTION)},
        "core": {"version": reasoning.INSTRUCTION_VERSION, "sha256": fingerprint(reasoning.SYSTEM)},
    }


def verify_original():
    # The prior model driver checks its exact original fixture/instruction
    # pins before any prompt patch. Check actual prompt bytes as well.
    research.verify_fixture()
    if actual_prompts() != ORIGINAL or quality.VERSION != "small-model-additional-quality-v2":
        raise studio.StudioError("prompt-experiment-original-contract-drift")


def expected_manifest():
    return {
        "experiment_version": EXPERIMENT_VERSION,
        "original": ORIGINAL,
        "candidate": {
            "composition": {
                "version": COMPOSITION_VERSION,
                "sha256": fingerprint(COMPOSITION),
                "text": COMPOSITION,
            },
            "presence": {
                "version": PRESENCE_VERSION,
                "sha256": fingerprint(presence.INSTRUCTION + "\n" + PRESENCE_ADDENDUM),
                "text": presence.INSTRUCTION + "\n" + PRESENCE_ADDENDUM,
                "addendum": PRESENCE_ADDENDUM,
            },
            "core": ORIGINAL["core"],
        },
        "same_quality_suite": quality.VERSION,
        "targets": sorted(TARGETS),
        "production_changes": False,
        "promotion": False,
    }


@contextmanager
def experiment_scope():
    verify_original()
    manifest = expected_manifest()
    original_core = reasoning.SYSTEM
    presence_text = presence.INSTRUCTION + "\n" + PRESENCE_ADDENDUM
    base_metadata, base_grade, base_sources = quality.request_metadata, quality.grade, quality.source_hashes
    expected_current = {
        name: {"version": item["version"], "sha256": item["sha256"]}
        for name, item in manifest["candidate"].items()
    }

    def verify_experiment():
        if actual_prompts() != expected_current:
            raise studio.StudioError("prompt-experiment-active-contract-drift")

    def observe(payload):
        metadata = base_metadata(payload)
        system = payload["messages"][0]["content"]
        lane = metadata["lane"]
        if lane == "composition":
            prompt_kind = "composition"
            exact = system.startswith(COMPOSITION + "\nInstruction version: " + COMPOSITION_VERSION)
        elif lane == "company":
            prompt_kind = "presence"
            exact = (
                system.startswith(original_core + "\nInstruction version: " + ORIGINAL["core"]["version"])
                and ("Host-selected conversation contract " + PRESENCE_VERSION + ": " + presence_text)
                in system
            )
        else:
            prompt_kind = "core"
            exact = (
                lane == "assistant"
                and system.startswith(original_core + "\nInstruction version: " + ORIGINAL["core"]["version"])
                and COMPOSITION_VERSION not in system
                and PRESENCE_VERSION not in system
            )
        metadata["exact_prompt_experiment"] = {
            "kind": prompt_kind,
            **expected_current[prompt_kind],
            "matched": exact,
        }
        return metadata

    def strict_grade(case, row):
        checks = base_grade(case, row)
        requests = [request for call in row.get("observations", []) for request in call.get("requests", [])]
        if case.lane is None:
            exact = not requests and not row.get("observations")
        else:
            kind = (
                "composition"
                if case.lane == "composition"
                else "presence"
                if case.lane == "company"
                else "core"
            )
            exact = len(requests) == 1 and requests[0].get("exact_prompt_experiment") == {
                "kind": kind,
                **expected_current[kind],
                "matched": True,
            }
        checks["exact_prompt_experiment_or_host"] = bool(exact)
        return checks

    def sources():
        paths = (Path(__file__), Path(__file__).with_name("test_benchmark_small_model_prompt_experiment.py"))
        return base_sources() | {
            "prompt-experiment-" + path.name: sha256(path.read_bytes()).hexdigest() for path in paths
        }

    try:
        with (
            patch.object(reasoning, "_COMPOSITION", COMPOSITION),
            patch.object(reasoning, "COMPOSITION_INSTRUCTION_VERSION", COMPOSITION_VERSION),
            patch.object(presence, "INSTRUCTION", presence_text),
            patch.object(presence, "VERSION", PRESENCE_VERSION),
            patch.object(research, "verify_fixture", verify_experiment),
            patch.object(quality, "request_metadata", observe),
            patch.object(quality, "grade", strict_grade),
            patch.object(quality, "source_hashes", sources),
        ):
            verify_experiment()
            yield manifest
            verify_experiment()
    finally:
        if actual_prompts() != ORIGINAL:
            raise studio.StudioError("prompt-experiment-restoration-unverified")


def prior_rows(source):
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != PRIOR_REPORT_SHA256:
        raise studio.StudioError("prompt-experiment-prior-report-hash-mismatch")
    report = json.loads(raw)
    required = (
        "all_owned_children_and_ports_closed",
        "sources_unchanged",
        "exact_artifacts",
        "template_observations_verified",
    )
    if report.get("quality_suite", {}).get("version") != quality.ORIGINAL_VERSION or not all(
        report.get(key) is True for key in required
    ):
        raise studio.StudioError("prompt-experiment-prior-integrity-unverified")
    strict = {}
    for arm_name in research.ARMS:
        arms = [arm for arm in report["arms"] if arm.get("arm") == arm_name]
        if len(arms) != 1 or arms[0].get("outcome") != "recorded":
            raise studio.StudioError("prompt-experiment-prior-arm-unverified")
        rows = [(phase["profile"], row) for phase in arms[0]["phases"] for row in phase["rows"]]
        if (
            len(rows) != len(quality.EXPECTED)
            or {(profile, row["case"]) for profile, row in rows} != quality.EXPECTED
        ):
            raise studio.StudioError("prompt-experiment-prior-rows-unverified")
        graded = {}
        for profile, row in rows:
            case = next(item for item in quality.THREADS[profile] if item.id == row["case"])
            new = quality.grade(case, row)
            old = row["checks"]
            added = (
                {"raw_no_contradictory_agreement", "presented_no_contradictory_agreement"}
                if case.kind == "disagreement"
                else set()
            )
            if (
                set(new) - set(old) != added
                or any(new.get(name) is not passed for name, passed in old.items())
                or row["pass"] is not all(old.values())
            ):
                raise studio.StudioError("prompt-experiment-prior-grade-drift")
            graded[(profile, case.id)] = all(new.values())
        strict[arm_name] = graded
    return report, strict


def compare_prior(prior, strict, current):
    # The quality harness/tests were deliberately revised for the agreement
    # audit. All other prior source fingerprints must match to claim a
    # prompt-only comparison rather than a broader changed build.
    allowed_change = {"quality-harness", "quality-grade-tests"}
    changed_sources = sorted(
        name
        for name, digest in prior["sources"].items()
        if name not in allowed_change and current.get("sources", {}).get(name) != digest
    )
    result = {}
    for arm_name in research.ARMS:
        arms = [arm for arm in current.get("arms", []) if arm.get("arm") == arm_name]
        recorded = [
            (phase["profile"], row)
            for arm in arms
            for phase in arm.get("phases", [])
            for row in phase.get("rows", [])
        ]
        rows = {(profile, row["case"]): row for profile, row in recorded}
        old = strict[arm_name]
        now = {key: rows.get(key, {}).get("pass") is True for key in old}
        result[arm_name] = {
            "prior_strict_passed": sum(old.values()),
            "experiment_strict_passed": sum(now.values()),
            "improved_cases": sorted(key[1] for key in old if not old[key] and now[key]),
            "regressed_cases": sorted(key[1] for key in old if old[key] and not now[key]),
            "target_cases_passed": sorted(key[1] for key in old if key[1] in TARGETS and now[key]),
            "all_declared_cases_present": len(arms) == 1
            and arms[0].get("outcome") == "recorded"
            and len(recorded) == len(quality.EXPECTED)
            and set(rows) == quality.EXPECTED,
        }
    integrity = current.get("summary", {}).get("comparison", {}).get("integrity_gate") is True and all(
        item["all_declared_cases_present"] for item in result.values()
    )
    return {
        "prior_report_sha256": PRIOR_REPORT_SHA256,
        "prior_runtime_sources_unchanged": not changed_sources,
        "changed_prior_sources": changed_sources,
        "prompt_only_comparison_verified": integrity and not changed_sources,
        "arms": result,
        "promotion": False,
    }


def run(output, prior_source, *, stop, reverse=False):
    # Regrade the immutable old report before any candidate prompt patch.
    old, strict = prior_rows(prior_source)
    with experiment_scope() as manifest:
        (output / "prompt-experiment.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        report = quality.run(output, stop=stop, reverse=reverse)
    report["prompt_experiment"] = manifest
    report["prompt_restored"] = actual_prompts() == ORIGINAL
    report["prompt_comparison"] = compare_prior(old, strict, report)
    if not report["prompt_restored"] or not report["prompt_comparison"]["prompt_only_comparison_verified"]:
        report["summary"]["comparison"].update(
            candidate_quality_gate=False, integrity_gate=False, repeat_reverse_order_required=False
        )
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prior-report", type=Path, default=PRIOR_REPORT)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    prior = args.prior_report.resolve(strict=True)
    if not prior.is_file() or not prior.is_relative_to(studio.PRIVATE.resolve()):
        parser.error("prior source must be the existing private research report")
    output = studio.private_file(args.output)
    output.mkdir()
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        with stop_event() as stop:
            report = run(output, prior, stop=stop, reverse=args.reverse)
    print(
        json.dumps(
            {"quality": report["summary"], "prompt_comparison": report["prompt_comparison"]}, indent=2
        ),
        flush=True,
    )
    verdict = report["summary"]["comparison"]
    return 2 if not verdict["integrity_gate"] else 0 if verdict["candidate_quality_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
