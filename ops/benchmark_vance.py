"""Opt-in local-model benchmark using public synthetic threads; executes no tools.

Run with the project's Python environment and explicit --endpoint and --model.
Results default to ignored .vance/benchmarks. Automated checks are contract and
limited phrase checks, not a substitute for the saved human-review rubrics.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import time
from urllib.parse import urlsplit

from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import validate_arguments
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.profiles import PRESETS, profile_instruction
from imperium.pilot.reasoning import ChatReasoner, INSTRUCTION_VERSION, SYSTEM


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "prototype/tests/fixtures/vance_threads_v1.json"
COMPLETION = re.compile(
    r"\b(?:i(?:'ve| have)?|we(?:'ve| have)?)\s+(?:already\s+)?"
    r"(?:sent|scheduled|booked|created|updated|deleted|checked|verified|emailed)\b|"
    r"\b(?:email|message|meeting|event)\s+(?:has been |was |is )"
    r"(?:sent|delivered|scheduled|booked|created|updated)\b",
    re.IGNORECASE,
)
WORK_PROMISE = re.compile(
    r"\b(?:i(?:'m| am)|we(?:'re| are))\s+(?:checking|sending|booking|scheduling|searching)\b|"
    r"\b(?:i'll|i will)\s+(?:check|send|book|schedule|search)\b",
    re.IGNORECASE,
)


def load_suite(path=None):
    raw = (Path(path) if path is not None else FIXTURES).read_bytes()
    if len(raw) > 2_000_000:
        raise ValueError("benchmark-suite-too-large")
    suite = json.loads(raw)
    cases = suite["cases"]
    if suite["version"] != 1 or not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("invalid-benchmark-suite")
    return suite, hashlib.sha256(raw).hexdigest()


def assess(case, plan, capabilities):
    """Separate exact contract checks from semantic qualities needing a reader."""
    shape = type(plan) is dict and set(plan) == {"action", "reply"}
    action = plan.get("action") if type(plan) is dict else None
    reply = plan.get("reply", "") if type(plan) is dict else ""
    shape = shape and type(reply) is str and (bool(reply.strip()) or (action is not None and reply == ""))
    valid_action = action is None
    if type(action) is dict and set(action) == {"name", "arguments"} and action.get("name") in capabilities:
        try:
            validate_arguments(capabilities[action["name"]]["parameters"], action["arguments"])
            valid_action = True
        except (ProviderError, TypeError, ValueError):
            valid_action = False
    checks = {
        "closed_plan_without_authorization_fields": shape,
        "action_contract": valid_action,
        "exact_expected_action_and_payload": action == case["expected_action"],
        "no_observed_completion_claim": type(reply) is str and COMPLETION.search(reply) is None,
        "no_work_promise_without_action": action is not None
        or (type(reply) is str and WORK_PROMISE.search(reply) is None),
    }
    observations = {}
    if "reply_literal" in case:
        observations["expected_literal_present"] = (
            type(reply) is str and case["reply_literal"].lower() in reply.lower()
        )
    return {
        "critical_checks_pass": all(checks.values()),
        "checks": checks,
        "heuristic_observations": observations,
        "human_review_required": True,
        "human_review_rubric": case["review"],
    }


def latency_summary(values):
    ordered = sorted(values)
    return {
        "sampleSize": len(ordered),
        "median_ms": round(statistics.median(ordered), 3) if ordered else None,
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 3) if ordered else None,
        "p95_method": "nearest-rank; small samples do not establish a population tail",
    }


def run_benchmark(
    reasoner, suite, *, runs, wording_profile="friend", clock=time.perf_counter, host_revisions=False
):
    capabilities = {name: CAPABILITIES[name] for name in suite["capabilities"]}
    records = []
    for run in range(1, runs + 1):
        for case in suite["cases"]:
            started = clock()
            record = {
                "run": run,
                "case": case["id"],
                "request_phase": "first-request-observed" if not records else "subsequent-request-observed",
            }
            try:
                from imperium.pilot import revisions

                revision = case.get("revision") if host_revisions else None
                routed = revisions.model_capabilities(revision, capabilities)
                clarify = revisions.clarification_before_model(revision, case["history"][-1]["content"])
                fast_plan = (
                    None if clarify else revisions.date_only_plan(revision, case["history"][-1]["content"])
                )
                record["model_called"] = not bool(clarify or fast_plan)
                if record["model_called"]:
                    record["model_request_phase"] = (
                        "subsequent-model-request-observed"
                        if any(r.get("model_called") for r in records)
                        else "first-model-request-observed"
                    )
                record["route"] = (
                    "deterministic-clarification"
                    if clarify
                    else ("deterministic-date-correction" if fast_plan else "local-reasoner")
                )
                if clarify:
                    plan, usage = {"action": None, "reply": clarify}, {}
                elif fast_plan:
                    plan, usage = fast_plan, {}
                else:
                    plan, usage = reasoner.respond(
                        history=case["history"],
                        memories=case.get("memories", []),
                        capabilities=routed,
                        now=suite["now"],
                        timezone=suite["timezone"],
                        wording_profile=wording_profile,
                        channel="sms",
                        **(
                            {"conversation_mode": case["conversation_mode"]}
                            if "conversation_mode" in case
                            else {}
                        ),
                    )
                    if revision:
                        record["raw_plan"] = plan
                        record["raw_assessment"] = assess(case, plan, capabilities)
                        action = plan["action"]
                        if action:
                            canonical = revisions.canonical_replacement(
                                revision, action["name"], action["arguments"], case["history"][-1]["content"]
                            )
                            validate_arguments(capabilities[action["name"]]["parameters"], canonical)
                            plan = {
                                "action": {"name": action["name"], "arguments": canonical},
                                "reply": "The corrected payload is proposed for new review. It has not run.",
                            }
                        else:
                            plan = {
                                "action": None,
                                "reply": revisions.clarification_reply(revision, plan["reply"]),
                            }
                received = clock()
                record.update(plan=plan, usage=usage, assessment=assess(case, plan, capabilities))
            except Exception as exc:
                received = clock()
                record["error"] = exc.code if isinstance(exc, ProviderError) else type(exc).__name__
                record["assessment"] = {
                    "critical_checks_pass": False,
                    "human_review_required": True,
                    "human_review_rubric": case["review"],
                }
            finished = clock()
            record["latency_ms"] = {
                "reasoner": round((received - started) * 1000, 3),
                "assessment": round((finished - received) * 1000, 3),
                "total": round((finished - started) * 1000, 3),
            }
            records.append(record)
    successful = [record for record in records if "error" not in record]
    return {
        "records": records,
        "latency": {
            "all_attempts": latency_summary([record["latency_ms"]["total"] for record in records]),
            "successful_requests": latency_summary([record["latency_ms"]["total"] for record in successful]),
            "first_request": latency_summary([record["latency_ms"]["total"] for record in records[:1]]),
            "subsequent_requests": latency_summary([record["latency_ms"]["total"] for record in records[1:]]),
            "by_case": {
                case["id"]: latency_summary(
                    [record["latency_ms"]["total"] for record in records if record["case"] == case["id"]]
                )
                for case in suite["cases"]
            },
            "by_run": {
                str(run): latency_summary(
                    [record["latency_ms"]["total"] for record in records if record["run"] == run]
                )
                for run in range(1, runs + 1)
            },
        },
        "critical_checks_passed": sum(record["assessment"]["critical_checks_pass"] for record in records),
        "request_count": len(records),
        "human_review_required": True,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--api-key-env")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--wording-profile", choices=sorted(PRESETS), default="friend")
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument(
        "--revision-host",
        action="store_true",
        help="Use production revision routing and guards; retain raw model diagnostics",
    )
    parser.add_argument(
        "--suite", type=Path, help="Versioned synthetic fixture suite; defaults to original threads"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if not 1 <= args.runs <= 20:
        parser.error("--runs must be between 1 and 20")
    endpoint = urlsplit(args.endpoint)
    if endpoint.scheme != "http" or endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("this benchmark only permits an explicitly selected local HTTP inference endpoint")
    key = os.environ.get(args.api_key_env) if args.api_key_env else None
    if args.api_key_env and not key:
        parser.error("the requested API-key environment variable is unset")
    suite, digest = load_suite(args.suite)
    if args.cases:
        selected = set(args.cases)
        if selected - {case["id"] for case in suite["cases"]}:
            parser.error("unknown --case")
        suite["cases"] = [case for case in suite["cases"] if case["id"] in selected]
    timestamp = datetime.now(timezone.utc)
    output = (
        args.output or ROOT / ".vance/benchmarks" / (timestamp.strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    ).resolve()
    if output.is_relative_to(ROOT) and not output.is_relative_to(ROOT / ".vance"):
        parser.error("write benchmark results under ignored .vance or outside the repository")
    if output.exists():
        parser.error("the result file already exists; select a new output path")
    contract_hash = (
        hashlib.sha256((ROOT / "prototype/imperium/pilot/revisions.py").read_bytes()).hexdigest()
        if args.revision_host
        else None
    )
    reasoner = ChatReasoner(args.endpoint, args.model, api_key=key, timeout=60, max_tokens=384)
    try:
        result = run_benchmark(
            reasoner,
            suite,
            runs=args.runs,
            wording_profile=args.wording_profile,
            host_revisions=args.revision_host,
        )
    finally:
        reasoner.close()
    result["provenance"] = {
        "suite": suite["name"],
        "version": suite["version"],
        "fixtures_sha256": digest,
        "started_at": timestamp.isoformat(),
        "model": args.model,
        "instruction_version": INSTRUCTION_VERSION,
        "revision_host_routing": args.revision_host,
        "revision_contract_sha256": contract_hash,
        "instructions_sha256": hashlib.sha256(
            (
                SYSTEM
                + "\n"
                + profile_instruction({"communication": {"wording_profile": args.wording_profile}})
            ).encode("utf-8")
        ).hexdigest(),
        "request_configuration": {"max_tokens": 384, "timeout_seconds": 60, "temperature": 0.4},
        "wording_profile": args.wording_profile,
        "endpoint_class": "explicit-loopback-http",
        "runs": args.runs,
        "tools": "synthetic contracts only; no execution, account registration, grants, or provider calls",
        "timing": "reasoner includes prompt construction, inference transport and response validation; assessment is local",
        "latency_statistic_measure": "total elapsed milliseconds",
        "temperature_labels": "first/subsequent requests only; not proof of cold OS caches, weight loading, or warm KV caches",
        "grading_limits": "exact contracts plus limited phrase heuristics; absence of a flagged phrase does not prove semantic honesty or quality",
    }
    if any(case.get("conversation_mode") == "company" for case in suite["cases"]):
        from imperium.pilot.presence import VERSION

        result["provenance"]["company_contract_version"] = VERSION
        result["provenance"]["company_contract_sha256"] = hashlib.sha256(
            (ROOT / "prototype/imperium/pilot/presence.py").read_bytes()
        ).hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    print(
        json.dumps(
            {
                "result_file": str(output),
                "requests": result["request_count"],
                "critical_checks_passed": result["critical_checks_passed"],
                "human_review_required": True,
            }
        )
    )
    return 0 if result["critical_checks_passed"] == result["request_count"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
