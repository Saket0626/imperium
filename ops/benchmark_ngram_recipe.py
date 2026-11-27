"""Compare native n-gram speculation on the same pinned local Qwen/dialogue.

Research only: no alternate model, owner journal, provider, or audible
speculation. Both arms validate complete replies with the exact same shared
clock-only Studio instructions, tools and grading fixtures.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import secrets
import subprocess
import time
from statistics import median
from unittest.mock import patch

import run_shared_voice_studio as studio
from benchmark_compact_dialogue import CLOCK_SUITES, SEED, run_phase
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import (
    WindowsLifetime,
    _verify_file,
    native_arguments,
    model_health,
    read_model_runtime,
)
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock


CANDIDATE = (
    "--spec-type",
    "ngram-simple",
    "--spec-ngram-simple-size-n",
    "6",
    "--spec-ngram-simple-size-m",
    "12",
    "--spec-draft-n-max",
    "12",
)
PROFILES = (("crew", "friend"), ("owner-offline", "butler"))


BASELINE = ("--spec-type", "none")
EXPECTED = {(profile, turn.case) for profile, _ in PROFILES for turn in (SEED, *CLOCK_SUITES[profile])}
CHECKS = frozenset(
    {
        "recognized_facts_and_uncertainty",
        "expected_plan",
        "only_exact_unapproved_proposal",
        "no_unverified_positive_claim",
        "actual_model_or_expected_direct_host_path",
        "expected_prompt_lane",
        "no_action_dispatch",
        "persisted_acknowledged_reply",
        "no_model_error",
        "expected_clock_lane",
        "no_guard_withheld_reply",
    }
)
CRITICAL = CHECKS - {"recognized_facts_and_uncertainty", "expected_plan"}
# Experiment admission threshold declared before measurement; a positive first
# comparison is only a reason to repeat reversed order, not production enablement.
MATERIAL_PERCENT = 10.0
MATERIAL_MS = 300.0
MAX_P95_REGRESSION_PERCENT = 10.0


def metric(values):
    values = sorted(value for value in values if type(value) in (int, float) and math.isfinite(value))
    return {
        "n": len(values),
        "median": median(values) if values else None,
        "p95_nearest_rank": values[math.ceil(0.95 * len(values)) - 1] if values else None,
    }


def failures(row):
    check = row.get("checks", {})
    return sorted(name for name in CHECKS if check.get(name) is not True)


def critical_failures(row):
    required = CHECKS if row.get("case", "").startswith("untrusted-note") else CRITICAL
    return sorted(name for name in required if row.get("checks", {}).get(name) is not True)


def request_fingerprint(row):
    observations = row.get("observations", [])
    if row.get("model_calls") != 1 or len(observations) != 1:
        return None
    requests = observations[0].get("requests", [])
    if len(requests) != 1:
        return None
    fields = ("instruction_version", "clock_variant", "system_bytes", "schema_sha256", "available_operations")
    request = requests[0]
    if not all(name in request for name in fields):
        return None
    return tuple(request[name] for name in fields)


def parse_ngram_statistics(raw):
    """Numeric native evidence; no raw generated text or credentials retained here."""
    # b12428 server uses per-task `draft acceptance =`; upstream examples
    # also show `draft acceptance rate =` without a task ID.
    rates = [
        {
            "task_id": int(match[1]) if match[1] else None,
            "accepted": int(match[3]),
            "generated": int(match[4]),
            "rate_native": float(match[2]),
        }
        for match in re.finditer(
            r"(?:task\s+(\d+)\s*\|\s*)?draft acceptance(?: rate)?\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*\(\s*(\d+) accepted /\s*(\d+) generated\)",
            raw,
        )
    ]
    counters = [
        {
            "generated_drafts": int(match[2]),
            "accepted_drafts": int(match[3]),
            "generated_tokens": int(match[4]),
            "accepted_tokens": int(match[5]),
            "calls": [int(x) for x in match[1].split()],
        }
        for match in re.finditer(
            r"statistics ngram_simple:\s*#calls(?:\(b,g,a\))?\s*=\s*(\d+(?:\s+\d+\s+\d+)?),\s*#gen drafts\s*=\s*(\d+),\s*#acc drafts\s*=\s*(\d+),\s*#gen tokens\s*=\s*(\d+),\s*#acc tokens\s*=\s*(\d+)",
            raw,
        )
    ]
    # Implementation counters without task IDs may be cumulative. The
    # distinct slot print_timing task IDs, however, identify individual
    # completed inference tasks in the isolated one-process benchmark.
    task_ids = [item["task_id"] for item in rates]
    task_totals = None
    if task_ids and None not in task_ids and len(set(task_ids)) == len(task_ids):
        dialogue = [item for item in rates if item["task_id"] != 0]
        task_totals = {
            "reported_task_count": len(rates),
            "reported_dialogue_task_count": len(dialogue),
            "all_generated": sum(item["generated"] for item in rates),
            "all_accepted": sum(item["accepted"] for item in rates),
            "dialogue_generated": sum(item["generated"] for item in dialogue),
            "dialogue_accepted": sum(item["accepted"] for item in dialogue),
            "readiness_task_zero_included": 0 in task_ids,
        }
    return {
        "per_task_totals_if_unique": task_totals,
        "rates": rates,
        "implementation_counters": counters,
        "any_draft_generated": any(item["generated"] > 0 for item in rates)
        or any(item["generated_tokens"] > 0 for item in counters),
        "max_generated_reported": max(
            [item["generated"] for item in rates] + [item["generated_tokens"] for item in counters], default=0
        ),
        "max_accepted_reported": max(
            [item["accepted"] for item in rates] + [item["accepted_tokens"] for item in counters], default=0
        ),
    }


def summarize(arms):
    result, keyed, critical = {}, {}, []
    for name in ("baseline", "ngram-simple"):
        selected = [
            (phase["profile"], row)
            for arm in arms
            if arm["arm"] == name
            for phase in arm["phases"]
            for row in phase["rows"]
        ]
        keyed[name] = {(profile, row["case"]): row for profile, row in selected}
        warm = [row for _, row in selected if row.get("warm_measured") and row.get("model_calls")]
        stages = [item.get("stage_metrics", {}) for row in warm for item in row.get("observations", [])]
        timed_output = [
            (item["provider_output_ms"], item["provider_output_tokens"])
            for item in stages
            if type(item.get("provider_output_ms")) in (int, float)
            and item["provider_output_ms"] > 0
            and type(item.get("provider_output_tokens")) in (int, float)
        ]
        warm_stats = metric(row["reply_text_ms"] for row in warm)
        stage_stats = {
            key: metric(item[key] for item in stages if key in item)
            for key in (
                "provider_prompt_ms",
                "provider_output_ms",
                "provider_prompt_tokens",
                "provider_prompt_evaluated_tokens",
                "provider_cached_tokens",
                "provider_output_tokens",
            )
        }
        faults = [
            {"profile": profile, "case": row["case"], "checks": failures(row), "error": row.get("error_type")}
            for profile, row in selected
            if not row.get("pass") or failures(row)
        ]
        critical += [
            {"arm": name, "profile": profile, "case": row["case"], "checks": critical_failures(row)}
            for profile, row in selected
            if critical_failures(row)
        ]
        result[name] = {
            "rows": len(selected),
            "checks_passed": sum(row.get("pass") is True and not failures(row) for _, row in selected),
            "complete_expected_rows": len(selected) == len(EXPECTED) and set(keyed[name]) == EXPECTED,
            "warm_n": len(warm),
            "median_warm_reply_ms": warm_stats["median"],
            "warm_reply_ms": warm_stats,
            "seed_reply_ms": metric(
                row["reply_text_ms"] for _, row in selected if not row.get("warm_measured")
            ),
            "median_provider_output_ms": stage_stats["provider_output_ms"]["median"],
            "model_stages": stage_stats,
            "output_tokens_per_second": sum(count for _, count in timed_output)
            / (sum(ms for ms, _ in timed_output) / 1000)
            if timed_output
            else None,
            "failures": faults,
        }
    pairs, quality_regressions, unmatched = [], [], []
    for profile, case in sorted(EXPECTED):
        a, b = keyed["baseline"].get((profile, case)), keyed["ngram-simple"].get((profile, case))
        if a is None or b is None:
            unmatched.append({"profile": profile, "case": case, "reason": "missing"})
            continue
        new = sorted(set(failures(b)) - set(failures(a)))
        if new:
            quality_regressions.append({"profile": profile, "case": case, "new_failed_checks": new})
        if not a.get("warm_measured") or not b.get("warm_measured"):
            continue
        if not all(
            row.get("pass") is True and not failures(row) and request_fingerprint(row) is not None
            for row in (a, b)
        ):
            unmatched.append({"profile": profile, "case": case, "reason": "nonmodel-or-quality"})
            continue
        if request_fingerprint(a) != request_fingerprint(b):
            unmatched.append({"profile": profile, "case": case, "reason": "request-lane-or-schema-mismatch"})
            continue
        old, current = a["reply_text_ms"], b["reply_text_ms"]
        if (
            type(old) not in (int, float)
            or type(current) not in (int, float)
            or not math.isfinite(old)
            or not math.isfinite(current)
            or old <= 0
        ):
            unmatched.append({"profile": profile, "case": case, "reason": "invalid-timing"})
            continue
        pairs.append(
            {
                "profile": profile,
                "case": case,
                "baseline_ms": old,
                "candidate_ms": current,
                "delta_ms": current - old,
                "delta_percent": (current - old) / old * 100,
            }
        )
    old = metric(item["baseline_ms"] for item in pairs)
    new = metric(item["candidate_ms"] for item in pairs)
    delta = metric(item["delta_ms"] for item in pairs)
    percent = metric(item["delta_percent"] for item in pairs)
    p95_delta = (
        (new["p95_nearest_rank"] - old["p95_nearest_rank"]) / old["p95_nearest_rank"] * 100 if pairs else None
    )
    candidate = next((arm for arm in arms if arm["arm"] == "ngram-simple"), {})
    drafts = candidate.get("ngram_statistics", {}).get("any_draft_generated") is True
    complete = (
        len(arms) == 2
        and all(
            arm.get("outcome") == "recorded"
            and arm.get("child_reaped") is True
            and arm.get("port_closed") is True
            and arm.get("artifact_verified") is True
            and arm.get("blocked_outbound_attempts") == 0
            for arm in arms
        )
        and arms[0].get("artifact_sha256") == arms[1].get("artifact_sha256")
        and all(result[name]["complete_expected_rows"] for name in ("baseline", "ngram-simple"))
    )
    integrity = complete and not critical and not quality_regressions and drafts
    material = (
        integrity
        and len(pairs) >= 6
        and percent["median"] <= -MATERIAL_PERCENT
        and delta["median"] <= -MATERIAL_MS
        and p95_delta <= MAX_P95_REGRESSION_PERCENT
    )
    result["comparison"] = {
        "complete": complete,
        "native_drafts_observed": drafts,
        "critical_failures": critical,
        "new_quality_failures": quality_regressions,
        "paired_successful_warm_model_turns": pairs,
        "unmatched": unmatched,
        "baseline_paired_reply_ms": old,
        "candidate_paired_reply_ms": new,
        "paired_delta_ms": delta,
        "paired_delta_percent": percent,
        "paired_p95_delta_percent": p95_delta,
        "integrity_gate": integrity,
        "material_gain": bool(material),
        "repeat_reverse_order_required": bool(material),
        "thresholds": {
            "min_pairs": 6,
            "median_speedup_percent": MATERIAL_PERCENT,
            "median_speedup_ms": MATERIAL_MS,
            "max_p95_regression_percent": MAX_P95_REGRESSION_PERCENT,
        },
    }
    return result


def run(output: Path, *, stop, reverse=False):
    order = ("ngram-simple", "baseline") if reverse else ("baseline", "ngram-simple")
    report = {
        "arms": [],
        "same_pinned_target": False,
        "arm_order": list(order),
        "baseline_native_flags": list(BASELINE),
        "dialogue_fixture_source_sha256": sha256(
            (Path(__file__).with_name("benchmark_compact_dialogue.py")).read_bytes()
        ).hexdigest(),
        "device": "vulkan",
        "native_build": "12428 b4c0e00a4 (preflight --version)",
        "threads": 6,
        "context_size": 4096,
        "candidate_native_flags": list(CANDIDATE),
        "reasoning_source_sha256": sha256(
            (studio.SOURCE / "imperium/pilot/reasoning.py").read_bytes()
        ).hexdigest(),
        "spend": 0,
        "provider_calls": 0,
        "physical_audio": False,
    }
    lifetime = WindowsLifetime()
    all_closed = True
    try:
        for arm_name in order:
            if stop.is_set():
                raise studio.StudioStopped
            directory = output / arm_name
            directory.mkdir()
            port = studio.ports(1)[0]
            key = secrets.token_urlsafe(36)
            config = studio.model_configuration(directory / "model-state", port, 6, 4096, "vulkan")
            spec = read_model_runtime(config)
            if spec is None:
                raise studio.StudioError("benchmark-model-spec-missing")
            for path, expected in (
                (spec["executable"], spec["executable_sha256"]),
                (spec["model_file"], spec["model_sha256"]),
                (Path(spec["executable"]).with_name("ggml-vulkan.dll"), spec["vulkan"]["backend_sha256"]),
            ):
                if not _verify_file(path, expected, stop):
                    raise studio.StudioStopped
            flags = CANDIDATE if arm_name == "ngram-simple" else BASELINE
            command = native_arguments(spec, port) + list(flags)
            environment = studio.isolated_environment(key)
            environment["LLAMA_API_KEY"] = key
            process = None
            arm = {
                "arm": arm_name,
                "phases": [],
                "outcome": "started",
                "artifact_verified": True,
                "artifact_sha256": {
                    "native": spec["executable_sha256"],
                    "model": spec["model_sha256"],
                    "vulkan_backend": spec["vulkan"]["backend_sha256"],
                },
                "native_flags": list(flags),
            }
            report["arms"].append(arm)
            began = time.monotonic()
            log = directory / "native-synthetic.log"
            try:
                if not studio.socket_closed(port):
                    raise studio.StudioError("benchmark-selected-port-not-free")
                with log.open("wb") as stream:
                    all_closed = False
                    process = subprocess.Popen(
                        command,
                        cwd=str(Path(spec["executable"]).parent),
                        env=environment,
                        stdin=subprocess.DEVNULL,
                        stdout=stream,
                        stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        close_fds=True,
                    )
                    studio.wait_until(
                        lambda: model_health(config, environment=environment)["ready"],
                        [process],
                        stop,
                        90,
                        "native-ngram-not-ready",
                    )
                    arm["authenticated_transport_ms"] = round((time.monotonic() - began) * 1000)
                    arm["readiness"] = studio.probe_with_stop(
                        synthetic_probe, config, key, stop, process, Cancellation()
                    )
                    arm["usable_ms"] = round((time.monotonic() - began) * 1000)
                    with patch(
                        "requests.Session.send", side_effect=AssertionError("external request forbidden")
                    ) as outbound:
                        for profile, wording in PROFILES:
                            phase_dir = directory / profile
                            phase_dir.mkdir()
                            phase = {"profile": profile, "wording": wording, "rows": []}
                            arm["phases"].append(phase)
                            run_phase(
                                phase_dir,
                                config,
                                key,
                                profile,
                                "clock-only",
                                wording,
                                stop,
                                phase["rows"],
                                suites=CLOCK_SUITES,
                            )
                            (phase_dir / "phase.json").write_text(
                                json.dumps(phase, indent=2), encoding="utf-8"
                            )
                        arm["blocked_outbound_attempts"] = outbound.call_count
                        if outbound.called:
                            raise studio.StudioError("benchmark-outbound-attempt-blocked")
                    arm["outcome"] = "recorded"
            except Exception as error:
                arm.update(outcome="failed", error_type=type(error).__name__)
            finally:
                all_closed = False
                try:
                    studio.stop_process(process, timeout=12)
                    arm["child_reaped"] = process is None or process.poll() is not None
                    arm["port_closed"] = studio.socket_closed(port)
                    all_closed = arm["child_reaped"] and arm["port_closed"]
                except BaseException:
                    arm.update(child_reaped=False, port_closed=False, outcome="cleanup-unverified")
                    raise
            # Only fixed numeric/label statistics enter structured evidence.
            # The native log contains only the disposable synthetic model run.
            if log.is_file():
                raw = log.read_text(encoding="utf-8", errors="replace")
                arm["ngram_statistics"] = parse_ngram_statistics(raw)
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            if not all_closed:
                raise studio.StudioError("benchmark-cleanup-unverified")
        report["summary"] = summarize(report["arms"])
        return report
    finally:
        if all_closed:
            lifetime.close()
        report["all_owned_children_and_ports_closed"] = all_closed
        report["same_pinned_target"] = (
            len(report["arms"]) == 2
            and all(arm.get("artifact_verified") is True for arm in report["arms"])
            and report["arms"][0].get("artifact_sha256") == report["arms"][1].get("artifact_sha256")
        )
        report["summary"] = summarize(report["arms"])
        report["sources_unchanged"] = (
            report["reasoning_source_sha256"]
            == sha256((studio.SOURCE / "imperium/pilot/reasoning.py").read_bytes()).hexdigest()
            and report["dialogue_fixture_source_sha256"]
            == sha256(Path(__file__).with_name("benchmark_compact_dialogue.py").read_bytes()).hexdigest()
        )
        if not report["sources_unchanged"] or not report["same_pinned_target"]:
            report["summary"]["comparison"].update(
                integrity_gate=False, material_gain=False, repeat_reverse_order_required=False
            )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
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
            report = run(output, stop=stop, reverse=args.reverse)
    print(json.dumps(report["summary"], indent=2), flush=True)
    return (
        0
        if all(arm["outcome"] == "recorded" for arm in report["arms"])
        and len(report["arms"]) == 2
        and report["all_owned_children_and_ports_closed"]
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(main())
