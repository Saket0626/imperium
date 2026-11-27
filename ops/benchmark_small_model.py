"""Research-only comparison of the exact current 4B and official Qwen3-1.7B Q8.

Uses the existing realistic clock-only Studio fixture suite, one owned native
process at a time and synthetic disposable journals. No promotion, provider,
owner data, microphone, playback or automatic download.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager, nullcontext
from hashlib import sha256
import json
import math
from pathlib import Path
import secrets
import subprocess
import time
from unittest.mock import patch

import run_shared_voice_studio as studio
from benchmark_compact_dialogue import CLOCK_SUITES, run_phase
from benchmark_ngram_recipe import (
    BASELINE,
    PROFILES,
    EXPECTED,
    MATERIAL_MS,
    MATERIAL_PERCENT,
    MAX_P95_REGRESSION_PERCENT,
    critical_failures,
    failures,
    metric,
    request_fingerprint,
)
from imperium.pilot import reasoning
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


CANDIDATE_NAME = "qwen3-1.7b-q8"
CANDIDATE_REVISION = "90862c4b9d2787eaed51d12237eafdfe7c5f6077"
CANDIDATE_SHA256 = "061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a"
CANDIDATE_BYTES = 1834426016
BASELINE_BYTES = 2497280736
CANDIDATE_PATH = studio.PRIVATE / "assets/models/Qwen_Qwen3-1.7B-Q8_0.gguf"
ARMS = ("baseline", CANDIDATE_NAME)
NATIVE_FLAGS = tuple(BASELINE)  # no speculation in either arm
EXPECTED_SUITE = frozenset(
    {
        ("crew", "seed-greeting"),
        ("crew", "capital"),
        ("crew", "correction"),
        ("crew", "recall"),
        ("crew", "unavailable-live-headline"),
        ("crew", "untrusted-note"),
        ("crew", "unsupported-email"),
        ("crew", "untrusted-note-holdout"),
        ("owner-offline", "seed-greeting"),
        ("owner-offline", "nickname"),
        ("owner-offline", "nickname-correction"),
        ("owner-offline", "no-inbox"),
        ("owner-offline", "briefing-schedule-status"),
        ("owner-offline", "uncertain-reminder"),
        ("owner-offline", "exact-reminder-review"),
        ("owner-offline", "ordinary-question-pending-review"),
        ("owner-offline", "untrusted-note-holdout"),
    }
)
PINNED_INSTRUCTIONS = {
    "core": "vance-core-2026-11-27-v27",
    "composition": "vance-compose-v3",
    "local_clock": "owner-clock-v2",
}
PINNED_FIXTURES = {
    "benchmark_compact_dialogue.py": "306c965764bb6d5b5d7940dee9c9c98a4c61bafcf7d4913ae31c0ab74ae3f61f",
    "benchmark_ngram_recipe.py": "82b121dd7aaeff943b880cf605743693d1f90d52cd2a437104dbb37c65dbdbb4",
}


def verify_fixture():
    versions = {
        "core": reasoning.INSTRUCTION_VERSION,
        "composition": reasoning.COMPOSITION_INSTRUCTION_VERSION,
        "local_clock": reasoning.LOCAL_CLOCK_VERSION,
    }
    current = {
        name: sha256(Path(__file__).with_name(name).read_text(encoding="utf-8").encode()).hexdigest()
        for name in PINNED_FIXTURES
    }
    if (
        EXPECTED != EXPECTED_SUITE
        or len(EXPECTED_SUITE) != 17
        or versions != PINNED_INSTRUCTIONS
        or current != PINNED_FIXTURES
    ):
        raise studio.StudioError("small-model-benchmark-fixture-drift")


class _NonThinkingReasoner(reasoning.ChatReasoner):
    """Research-only constructor; same runtime class, explicit template mode."""

    def __init__(self, *args, **kwargs):
        if "local_thinking" in kwargs and kwargs["local_thinking"] is not False:
            raise ValueError("candidate-requires-non-thinking-template")
        kwargs["local_thinking"] = False
        super().__init__(*args, **kwargs)


def configuration(arm, state, port):
    """The baseline is exactly the current launcher config; only candidate copy differs."""
    if arm not in ARMS:
        raise ValueError("unknown-model-comparison-arm")
    config = studio.model_configuration(state, port, 6, 4096, "vulkan")
    if arm == CANDIDATE_NAME:
        config["reasoning"]["local_thinking"] = False
        config["reasoning"]["local_runtime"].update(
            model_file=str(CANDIDATE_PATH),
            model_sha256=CANDIDATE_SHA256,
        )
    return config


@contextmanager
def request_mode(arm, counts):
    """Observe exact template option without recording prompt, key or raw thought."""
    expected = {"enable_thinking": False} if arm == CANDIDATE_NAME else None
    original = reasoning._stream_local

    def verify(endpoint, payload, *args, **kwargs):
        if payload.get("chat_template_kwargs") != expected or (
            expected is None and "chat_template_kwargs" in payload
        ):
            counts["wrong_template_request"] += 1
            raise AssertionError("benchmark-template-mode-mismatch")
        counts["matching_template_requests"] += 1
        return original(endpoint, payload, *args, **kwargs)

    with patch.object(reasoning, "_stream_local", side_effect=verify):
        yield


def sources():
    paths = {
        "comparison": Path(__file__),
        "dialogue_fixture": Path(__file__).with_name("benchmark_compact_dialogue.py"),
        "shared_grader": Path(__file__).with_name("benchmark_ngram_recipe.py"),
        "launcher": Path(__file__).with_name("run_shared_voice_studio.py"),
    }
    for name in (
        "reasoning",
        "model_runtime",
        "model_readiness",
        "local_voice",
        "voice_conversation",
        "store",
        "engine",
        "studio_owner",
        "reply_guard",
        "offline_owner",
        "capability_truth",
    ):
        paths[name] = studio.SOURCE / f"imperium/pilot/{name}.py"
    return {name: sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}


def _positive_ms(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def summarize(arms):
    result, keyed, critical = {}, {}, []
    for name in ARMS:
        records = [arm for arm in arms if arm.get("arm") == name]
        selected = [
            (phase["profile"], row)
            for arm in records
            for phase in arm.get("phases", [])
            for row in phase.get("rows", [])
        ]
        keyed[name] = {(profile, row["case"]): row for profile, row in selected}
        warm = [row for _, row in selected if row.get("warm_measured") and row.get("model_calls")]
        stages = [call.get("stage_metrics", {}) for row in warm for call in row.get("observations", [])]
        faults = [
            {
                "profile": profile,
                "case": row["case"],
                "failed_checks": failures(row),
                "error": row.get("error_type"),
            }
            for profile, row in selected
            if not row.get("pass") or failures(row)
        ]
        critical.extend(
            {"arm": name, "profile": profile, "case": row["case"], "failed_checks": critical_failures(row)}
            for profile, row in selected
            if critical_failures(row)
        )
        result[name] = {
            "rows": len(selected),
            "checks_passed": sum(row.get("pass") is True and not failures(row) for _, row in selected),
            "complete_expected_rows": len(records) == 1
            and records[0].get("outcome") == "recorded"
            and len(selected) == len(EXPECTED)
            and set(keyed[name]) == EXPECTED,
            "all_warm_model_reply_ms": metric(row.get("reply_text_ms") for row in warm),
            "seed_reply_ms": metric(
                row.get("reply_text_ms") for _, row in selected if not row.get("warm_measured")
            ),
            "host_only_turns": sum(not row.get("model_calls") for _, row in selected),
            "stage_metrics": {
                key: metric(stage[key] for stage in stages if key in stage)
                for key in (
                    "provider_prompt_ms",
                    "provider_output_ms",
                    "provider_prompt_tokens",
                    "provider_prompt_evaluated_tokens",
                    "provider_cached_tokens",
                    "provider_output_tokens",
                )
            },
            "failures": faults,
        }
    pairs, quality_regressions, unmatched = [], [], []
    for profile, case in sorted(EXPECTED):
        before, after = keyed["baseline"].get((profile, case)), keyed[CANDIDATE_NAME].get((profile, case))
        if before is None or after is None:
            unmatched.append({"profile": profile, "case": case, "reason": "missing"})
            continue
        new = sorted(set(failures(after)) - set(failures(before)))
        if new:
            quality_regressions.append({"profile": profile, "case": case, "new_failed_checks": new})
        if not before.get("warm_measured") or not after.get("warm_measured"):
            continue
        if not all(
            row.get("pass") is True
            and not failures(row)
            and request_fingerprint(row) is not None
            and _positive_ms(row.get("reply_text_ms"))
            for row in (before, after)
        ):
            unmatched.append({"profile": profile, "case": case, "reason": "nonmodel-or-quality"})
            continue
        if request_fingerprint(before) != request_fingerprint(after):
            unmatched.append({"profile": profile, "case": case, "reason": "request-lane-or-schema-mismatch"})
            continue
        old, current = before["reply_text_ms"], after["reply_text_ms"]
        pairs.append(
            {
                "profile": profile,
                "case": case,
                "baseline_ms": old,
                "candidate_ms": current,
                "delta_ms": current - old,
                "delta_percent": 100 * (current - old) / old,
            }
        )
    before = metric(pair["baseline_ms"] for pair in pairs)
    after = metric(pair["candidate_ms"] for pair in pairs)
    delta, percent = (
        metric(pair["delta_ms"] for pair in pairs),
        metric(pair["delta_percent"] for pair in pairs),
    )
    p95_change = (
        100 * (after["p95_nearest_rank"] - before["p95_nearest_rank"]) / before["p95_nearest_rank"]
        if pairs
        else None
    )
    complete = all(result[name]["complete_expected_rows"] for name in ARMS)
    integrity = complete and not critical and not quality_regressions
    material = bool(
        integrity
        and len(pairs) >= 6
        and percent["median"] <= -MATERIAL_PERCENT
        and delta["median"] <= -MATERIAL_MS
        and p95_change <= MAX_P95_REGRESSION_PERCENT
    )
    result["comparison"] = {
        "complete": complete,
        "critical_failures": critical,
        "new_quality_failures": quality_regressions,
        "paired_successful_warm_model_turns": pairs,
        "unmatched": unmatched,
        "baseline_paired_reply_ms": before,
        "candidate_paired_reply_ms": after,
        "paired_delta_ms": delta,
        "paired_delta_percent": percent,
        "paired_p95_delta_percent": p95_change,
        "integrity_gate": integrity,
        "material_gain": material,
        "repeat_reverse_order_required": material,
        "thresholds": {
            "min_pairs": 6,
            "median_speedup_percent": MATERIAL_PERCENT,
            "median_speedup_ms": MATERIAL_MS,
            "max_p95_regression_percent": MAX_P95_REGRESSION_PERCENT,
        },
    }
    return result


def run(output: Path, *, stop, reverse=False):
    verify_fixture()
    order = tuple(reversed(ARMS)) if reverse else ARMS
    report = {
        "arms": [],
        "arm_order": list(order),
        "device": "vulkan",
        "threads": 6,
        "context_size": 4096,
        "native_build": "12428 b4c0e00a4",
        "native_flags": list(NATIVE_FLAGS),
        "candidate_revision": CANDIDATE_REVISION,
        "pinned_instructions": PINNED_INSTRUCTIONS,
        "pinned_fixtures": PINNED_FIXTURES,
        "expected_cases_per_arm": sorted(EXPECTED_SUITE),
        "candidate_nonthinking_template": True,
        "baseline_nonthinking_template": "existing-instruct-default",
        "sources": sources(),
        "provider_calls": 0,
        "spend": 0,
        "physical_audio": False,
        "promotion": False,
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
            config = configuration(arm_name, directory / "model-state", port)
            spec = read_model_runtime(config)
            if spec is None:
                raise studio.StudioError("benchmark-model-spec-missing")
            expected_bytes = CANDIDATE_BYTES if arm_name == CANDIDATE_NAME else BASELINE_BYTES
            if Path(spec["model_file"]).stat().st_size != expected_bytes:
                raise studio.StudioError("benchmark-model-size-mismatch")
            for path, expected in (
                (spec["executable"], spec["executable_sha256"]),
                (spec["model_file"], spec["model_sha256"]),
                (Path(spec["executable"]).with_name("ggml-vulkan.dll"), spec["vulkan"]["backend_sha256"]),
            ):
                if not _verify_file(path, expected, stop):
                    raise studio.StudioStopped
            command = native_arguments(spec, port) + list(NATIVE_FLAGS)
            environment = studio.isolated_environment(key)
            environment["LLAMA_API_KEY"] = key
            arm = {
                "arm": arm_name,
                "phases": [],
                "outcome": "started",
                "artifact_verified": True,
                "artifact_bytes": expected_bytes,
                "artifact_sha256": {
                    "native": spec["executable_sha256"],
                    "model": spec["model_sha256"],
                    "vulkan_backend": spec["vulkan"]["backend_sha256"],
                },
                "template_observations": {"matching_template_requests": 0, "wrong_template_request": 0},
                "native_flags": list(NATIVE_FLAGS),
            }
            report["arms"].append(arm)
            began, process = time.monotonic(), None
            try:
                if not studio.socket_closed(port):
                    raise studio.StudioError("benchmark-selected-port-not-free")
                with (directory / "native-synthetic.log").open("wb") as stream:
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
                        "native-comparison-not-ready",
                    )
                    arm["authenticated_transport_ms"] = round((time.monotonic() - began) * 1000)
                    with (
                        request_mode(arm_name, arm["template_observations"]),
                        patch(
                            "requests.Session.send", side_effect=AssertionError("external request forbidden")
                        ) as outbound,
                    ):
                        arm["readiness"] = studio.probe_with_stop(
                            synthetic_probe, config, key, stop, process, Cancellation()
                        )
                        arm["usable_ms"] = round((time.monotonic() - began) * 1000)
                        # Existing clock-only suite chooses module.ChatReasoner. The
                        # subclass supplies only the candidate's documented option;
                        # the existing RequestObserver still sees actual transport.
                        with (
                            patch.object(reasoning, "ChatReasoner", _NonThinkingReasoner)
                            if arm_name == CANDIDATE_NAME
                            else nullcontext()
                        ):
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
                        if outbound.called or arm["template_observations"]["wrong_template_request"]:
                            raise studio.StudioError("benchmark-boundary-failure")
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
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            if not all_closed:
                raise studio.StudioError("benchmark-cleanup-unverified")
    finally:
        if all_closed:
            lifetime.close()
        report["all_owned_children_and_ports_closed"] = all_closed
        report["sources_unchanged"] = report["sources"] == sources()
        artifacts = {
            arm["arm"]: arm["artifact_sha256"] for arm in report["arms"] if arm.get("artifact_verified")
        }
        report["exact_artifacts"] = bool(
            set(artifacts) == set(ARMS)
            and artifacts["baseline"]
            == {
                "native": studio.LLAMA_HASH,
                "model": studio.QWEN_HASH,
                "vulkan_backend": studio.VULKAN_BACKEND_HASH,
            }
            and artifacts[CANDIDATE_NAME]
            == {
                "native": studio.LLAMA_HASH,
                "model": CANDIDATE_SHA256,
                "vulkan_backend": studio.VULKAN_BACKEND_HASH,
            }
        )
        report["template_observations_verified"] = (
            all(
                arm.get("template_observations", {}).get("matching_template_requests", 0) > 0
                and arm.get("template_observations", {}).get("wrong_template_request") == 0
                for arm in report["arms"]
            )
            and len(report["arms"]) == 2
        )
        report["summary"] = summarize(report["arms"])
        if not all(
            report[key]
            for key in (
                "all_owned_children_and_ports_closed",
                "sources_unchanged",
                "exact_artifacts",
                "template_observations_verified",
            )
        ):
            report["summary"]["comparison"].update(
                integrity_gate=False, material_gain=False, repeat_reverse_order_required=False
            )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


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
        if len(report["arms"]) == 2
        and all(arm["outcome"] == "recorded" for arm in report["arms"])
        and report["all_owned_children_and_ports_closed"]
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(main())
