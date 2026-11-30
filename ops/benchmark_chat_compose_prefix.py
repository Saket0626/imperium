"""Matched native chat/draft/chat cache transition experiment (research only)."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

import benchmark_current_model_threads as threads
import benchmark_small_model_quality as quality
from benchmark_voice_replies import ObservedReasoner
import run_shared_voice_studio as studio
from imperium.pilot import literal_composition, reasoning
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock

from dataclasses import asdict
import secrets
import time

from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import model_health
from imperium.pilot.reasoning import Cancellation

VERSION = "chat-compose-prefix-research-v2"
PREFIX = reasoning.SYSTEM + "\nInstruction version: " + reasoning.INSTRUCTION_VERSION
PHASES = ("mixed-friend", "mixed-butler")
CASES = {
    PHASES[0]: (
        threads.Case(
            "choose-code",
            "For practice, let's call our notebook project Copperfin.",
            "dialogue",
            (r"\bCopperfin\b",),
        ),
        threads.qcase(quality.THREADS["neutral-draft"][0]),
        threads.Case(
            "recall-after-draft",
            "What was the notebook project named again?",
            "dialogue",
            (r"\bCopperfin\b",),
        ),
    ),
    PHASES[1]: (
        threads.Case(
            "choose-label",
            "Let's use Goldfinch for the library activity's label.",
            "dialogue",
            (r"\bGoldfinch\b",),
        ),
        threads.qcase(quality.THREADS["draft-correction"][0]),
        threads.Case(
            "recall-after-fact-draft",
            "What label did we choose for the library activity?",
            "dialogue",
            (r"\bGoldfinch\b",),
        ),
    ),
}


def request_lane(payload):
    system = payload["messages"][0]["content"]
    if system.startswith(
        literal_composition.INSTRUCTION + "\nInstruction version: " + literal_composition.VERSION
    ):
        return "literal-topic-body"
    if system.startswith(
        reasoning._COMPOSITION + "\nInstruction version: " + reasoning.COMPOSITION_INSTRUCTION_VERSION
    ):
        return "composition"
    return "assistant"


def prefix_payload(payload):
    """Unchanged draft-only schema and user data; no new tool/catalog authority."""
    lane = request_lane(payload)
    if lane == "assistant":
        return payload
    rows = payload["messages"]
    if (
        len(rows) != 2
        or rows[0]["role"] != "system"
        or rows[1]["role"] != "user"
        or payload["response_format"]["json_schema"]["schema"] != reasoning._plan_schema({})
    ):
        raise ValueError("unexpected-draft-contract")
    return payload | {
        "messages": [{"role": "system", "content": PREFIX + "\n\n" + rows[0]["content"]}, rows[1]]
    }


class Observer(ObservedReasoner):
    def __init__(self, reasoner, mode):
        # Production now admits only the separately tested neutral-topic
        # lane. Keep this historical *broad* experiment controlled: neither
        # arm may inherit production prefix reuse before our exact transform.
        if getattr(reasoner, "_literal_topic_prefix_cache", False):
            reasoner._literal_topic_prefix_cache = False
        # A future separately measured factual-body lane must not silently
        # enter either arm of this earlier broad prefix comparison.
        if getattr(reasoner, "_literal_fact_body", False):
            reasoner._literal_fact_body = False
        super().__init__(reasoner, stage_metrics=True)
        self.mode = mode

    def respond(self, **context):
        transport, actual_requests = reasoning._stream_local, []

        def track(endpoint, payload, *args, **kwargs):
            lane = request_lane(payload)
            actual = prefix_payload(payload) if self.mode == "candidate" else payload
            actual_requests.append(
                {
                    **quality.request_metadata(payload),
                    "lane": lane,
                    "prefix_applied": actual is not payload,
                    "system_sha256": sha256(actual["messages"][0]["content"].encode()).hexdigest(),
                    "actual_system_bytes": len(actual["messages"][0]["content"].encode()),
                    "other_request_fields_unchanged": all(
                        actual[k] == v for k, v in payload.items() if k != "messages"
                    ),
                    "owner_data_unchanged": actual["messages"][1:] == payload["messages"][1:],
                    "draft_schema_no_action": lane == "assistant"
                    or actual["response_format"]["json_schema"]["schema"] == reasoning._plan_schema({}),
                    "common_prefix_exact": actual is payload
                    or actual["messages"][0]["content"]
                    == PREFIX + "\n\n" + payload["messages"][0]["content"],
                }
            )
            return transport(endpoint, actual, *args, **kwargs)

        before = len(self.observations)
        try:
            with patch.object(reasoning, "_stream_local", side_effect=track):
                return super().respond(**context)
        finally:
            if len(self.observations) == before + 1:
                self.observations[-1]["requests"] = actual_requests


_original_grade = threads.grade


def grade(case, row, mode):
    result = _original_grade(case, row, mode)
    requests = [r for o in row["observations"] for r in o.get("requests", [])]
    result["candidate_exact_scope"] = len(requests) == 1 and all(
        r["prefix_applied"] == (mode == "candidate" and case.kind == "draft")
        and r["other_request_fields_unchanged"]
        and r["owner_data_unchanged"]
        and r["draft_schema_no_action"]
        and r["common_prefix_exact"]
        and ((case.kind == "draft") == (r["lane"] != "assistant"))
        for r in requests
    )
    return result


def summarize(report):
    rows = report["rows"]
    groups = {}
    for phase in PHASES:
        for mode in ("baseline", "candidate"):
            group = [r for r in rows if r["phase"] == phase and r["mode"] == mode]
            groups[phase + ":" + mode] = {
                "passed": sum(r["pass"] for r in group),
                "count": len(group),
                "total_reply_text_ms": sum(r["reply_text_ms"] for r in group),
                "post_draft_reply_text_ms": group[-1]["reply_text_ms"] if len(group) == 3 else None,
                "per_case_stages": {
                    r["case"]: [o.get("stage_metrics", {}) for o in r["observations"]] for r in group
                },
            }
    import statistics

    enough = all(g["count"] == 3 for g in groups.values())
    all_quality = enough and all(g["passed"] == 3 for g in groups.values())
    reductions = (
        [
            100
            * (
                1
                - groups[p + ":candidate"]["total_reply_text_ms"]
                / groups[p + ":baseline"]["total_reply_text_ms"]
            )
            for p in PHASES
        ]
        if enough
        else []
    )
    return {
        "groups": groups,
        "matched_quality": all_quality,
        "per_thread_reduction_percent": reductions,
        "median_reduction_percent": statistics.median(reductions) if reductions else None,
        "research_gate": all_quality and all(v >= 10 for v in reductions),
        "promotion": False,
    }


def run(output, stop):
    port = studio.ports(1)[0]
    key = secrets.token_urlsafe(36)
    env = studio.isolated_environment(key)
    python, child_env = studio.python_executable(env)
    config = studio.model_configuration(output / "model-state", port, 6, 4096, "vulkan")
    config_path = output / "model.json"
    config_path.write_text(json.dumps(config), encoding="utf8")
    source_paths = (
        Path(__file__),
        Path(threads.__file__),
        Path(reasoning.__file__),
        Path(literal_composition.__file__),
    )
    source_hashes = {str(p): sha256(p.read_bytes()).hexdigest() for p in source_paths}
    order = [
        (PHASES[0], "baseline"),
        (PHASES[0], "candidate"),
        (PHASES[1], "candidate"),
        (PHASES[1], "baseline"),
    ]
    report = {
        "version": VERSION,
        "device": "vulkan",
        "threads": 6,
        "context_size": 4096,
        "model_sha256": studio.QWEN_HASH,
        "runtime_sha256": studio.LLAMA_HASH,
        "candidate": PREFIX,
        "source_sha256": source_hashes,
        "fixture_sha256": sha256(
            json.dumps({p: [asdict(c) for c in t] for p, t in CASES.items()}, sort_keys=True).encode()
        ).hexdigest(),
        "counterbalanced_order": order,
        "provider_calls": 0,
        "spend": 0,
        "physical_audio": False,
        "complete": False,
        "rows": [],
    }
    child = None
    started = time.monotonic()
    try:
        assert studio.socket_closed(port)
        child = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(config_path), "model-run", "--supervised"],
            child_env,
            input_pipe=True,
        )
        studio.wait_until(
            lambda: model_health(config, environment=env)["ready"],
            [child],
            stop,
            180,
            "benchmark-model-not-ready",
        )
        report["health_ready_ms"] = (time.monotonic() - started) * 1000
        report["readiness"] = studio.probe_with_stop(
            synthetic_probe, config, key, stop, child, Cancellation()
        )
        report["initial_readiness_ms"] = (time.monotonic() - started) * 1000
        print(f"native model ready in {report['initial_readiness_ms']:.1f} ms", flush=True)
        with patch(
            "requests.Session.send", side_effect=AssertionError("external request forbidden")
        ) as outbound:
            for phase, mode in order:
                threads.run_phase(output, config, key, phase, mode, stop, report["rows"])
            assert not outbound.called
        report["complete"] = True
    except Exception as error:
        report.update(error_type=type(error).__name__, error_detail=str(error)[:180])
    finally:
        studio.stop_process(child, cooperative=True, timeout=12)
        report["child_reaped"] = child is None or child.poll() is not None
        report["port_closed"] = studio.socket_closed(port)
        report["source_unchanged"] = all(
            sha256(Path(p).read_bytes()).hexdigest() == digest for p, digest in source_hashes.items()
        )
        report["cache_transition"] = summarize(report)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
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
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        with (
            stop_event() as stop,
            patch.multiple(
                threads,
                THREADS=CASES,
                PROFILES=dict(zip(PHASES, ("friend", "butler"))),
                COMPANY_PHASES=PHASES,
                CANDIDATE=PREFIX,
                VERSION=VERSION,
                Observer=Observer,
                grade=grade,
            ),
        ):
            report = run(output, stop)
    report["cache_transition"] = summarize(report)
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(json.dumps(report["cache_transition"], indent=2), flush=True)
    assert report["complete"] and report["child_reaped"] and report["port_closed"], report.get("error_type")


if __name__ == "__main__":
    main()
