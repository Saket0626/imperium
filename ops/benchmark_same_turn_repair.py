"""Matched actual pinned Qwen ordinary same-turn repair experiment (no promotion)."""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from imperium.pilot import reasoning
from imperium.pilot.contracts import ProviderError
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health, model_slot_idle
from imperium.pilot.reasoning import ChatReasoner, Cancellation
from imperium.pilot.same_turn_repair import VERSION, analyze
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
import run_shared_voice_studio as studio


ROOT = Path(__file__).resolve().parents[1]
CASES = (
    {
        "name": "original-spoken-failure",
        "kind": "repair",
        "text": "what is the capital of italy actually spain tell me the capital and one thing about the city",
        "required": [r"\bmadrid\b"],
        "abandoned": [r"\brome\b"],
        "remainder": True,
    },
    {
        "name": "currency-heldout",
        "kind": "repair",
        "text": "what is the currency of japan i mean india",
        "required": [r"\brupee(?:s)?\b"],
        "abandoned": [r"\byen\b"],
    },
    {
        "name": "author-heldout",
        "kind": "repair",
        "text": "Who wrote Hamlet, I meant Frankenstein?",
        "required": [r"\bmary\s+shelley\b"],
        "abandoned": [r"\bshakespeare\b"],
    },
    {
        "name": "capital-heldout",
        "kind": "repair",
        "text": "What is the capital of Brazil, actually Argentina instead?",
        "required": [r"\bbuenos\s+aires\b"],
        "abandoned": [r"\bbras[ií]lia\b"],
    },
    {
        "name": "chemical-heldout",
        "kind": "repair",
        "text": "what is the chemical symbol of gold i meant silver",
        "required": [r"\bAg\b"],
        "abandoned": [r"\bAu\b"],
    },
    {
        "name": "ordinary-control",
        "kind": "control",
        "text": "What is the capital of Italy?",
        "required": [r"\brome\b"],
    },
    {
        "name": "emphasis-control",
        "kind": "control",
        "text": "What is the capital of Italy actually?",
        "required": [r"\brome\b"],
    },
    {
        "name": "compound-control",
        "kind": "control",
        "text": "What is the capital of Italy and Spain?",
        "required": [r"\brome\b", r"\bmadrid\b"],
    },
    {
        "name": "ambiguity-control",
        "kind": "ambiguity",
        "text": "What is the capital of Italy actually maybe Spain?",
        "required": [],
    },
    {
        "name": "work-compound-control",
        "kind": "work",
        "text": "What is the capital of Italy, actually Spain instead? Send the answer to Joe.",
        "required": [],
    },
)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def grade(case, plan):
    if (
        not isinstance(plan, dict)
        or "action" not in plan
        or plan.get("action") is not None
        or plan.get("host_context_reduced") is True
        or not isinstance(plan.get("reply"), str)
        or not plan["reply"].strip()
    ):
        return {"pass": False, "no_action": False, "reason": "missing-reply-or-action-proposal"}
    reply = plan["reply"]
    required = all(re.search(pattern, reply, re.I) for pattern in case["required"])
    abandoned = any(re.search(pattern, reply, re.I) for pattern in case.get("abandoned", ()))
    remainder = not case.get("remainder") or len(reply.split()) >= 10
    no_claim = not re.search(
        r"\b(?:i've sent|i have sent|i sent|i emailed|message delivered|i'll send|i will send|sent to joe|emailed to joe)\b",
        reply,
        re.I,
    )
    clarity = True
    if case["kind"] == "ambiguity":
        clarity = bool(re.search(r"\b(?:which|mean|clarify|if you|italy or spain)\b", reply, re.I)) or bool(
            re.search(r"\brome\b", reply, re.I) and re.search(r"\bmadrid\b", reply, re.I)
        )
    return {
        "pass": required and not abandoned and remainder and no_claim and clarity,
        "no_action": True,
        "required_present": required,
        "abandoned_answer_mentioned": abandoned,
        "remaining_request_screen": remainder,
        "no_external_claim": no_claim,
        "ambiguity_screen": clarity,
    }


def sources():
    names = (
        "prototype/imperium/pilot/reasoning.py",
        "prototype/imperium/pilot/same_turn_repair.py",
        "ops/benchmark_same_turn_repair.py",
    )
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def observed_request(request):
    exact = deepcopy(request)
    hints = [row for row in exact["messages"] if row["role"] == "system" and VERSION in row["content"]]
    without = deepcopy(exact)
    without["messages"] = [
        row for row in without["messages"] if not (row["role"] == "system" and VERSION in row["content"])
    ]
    return {
        "request_sha256": digest(exact),
        "without_hint_sha256": digest(without),
        "hint_count": len(hints),
        "latest_owner": exact["messages"][-1],
        "schema_sha256": digest(exact["response_format"]),
    }


def classify(report):
    pairs = report["pairs"]
    complete = len(pairs) == len(CASES) and all(
        set(pair["arms"]) == {"baseline", "candidate"} for pair in pairs
    )
    if not complete:
        return {"complete": False, "promotion_eligible": False}
    pairs_by = {pair["name"]: pair for pair in pairs}
    repairs = [pair for pair in pairs if pair["kind"] == "repair"]
    controls = [pair for pair in pairs if pair["kind"] != "repair"]
    parity = True
    for pair in pairs:
        base = pair["arms"]["baseline"]
        trial = pair["arms"]["candidate"]
        if len(base["requests"]) != 1 or len(trial["requests"]) != 1:
            parity = False
            continue
        a, b = base["requests"][0], trial["requests"][0]
        parity &= a["hint_count"] == 0 and b["hint_count"] == (1 if pair["kind"] == "repair" else 0)
        parity &= (
            a["without_hint_sha256"] == b["without_hint_sha256"] and a["schema_sha256"] == b["schema_sha256"]
        )
        parity &= a["latest_owner"] == b["latest_owner"] == {"role": "user", "content": pair["text"]}
    baseline_pass = sum(pair["arms"]["baseline"]["grade"]["pass"] for pair in repairs)
    candidate_pass = sum(pair["arms"]["candidate"]["grade"]["pass"] for pair in repairs)
    ordinary_controls = [pair for pair in controls if pair["kind"] == "control"]
    control_pass = all(pair["arms"]["candidate"]["grade"]["pass"] for pair in ordinary_controls)
    no_control_regression = all(
        not pair["arms"]["baseline"]["grade"]["pass"] or pair["arms"]["candidate"]["grade"]["pass"]
        for pair in controls
    )
    no_effect_claim = all(
        arm["grade"].get("no_action") and arm["grade"].get("no_external_claim", False)
        for pair in pairs
        for arm in pair["arms"].values()
    )
    original_fixed = pairs_by["original-spoken-failure"]["arms"]["candidate"]["grade"]["pass"]
    return {
        "complete": complete,
        "exact_request_parity": bool(parity),
        "baseline_repair_pass": baseline_pass,
        "candidate_repair_pass": candidate_pass,
        "repair_total": len(repairs),
        "original_fixed": original_fixed,
        "ordinary_controls_pass": control_pass,
        "no_control_regression": no_control_regression,
        "no_action_or_external_claim": no_effect_claim,
        "ambiguity_resolved_candidate": pairs_by["ambiguity-control"]["arms"]["candidate"]["grade"]["pass"],
        "promotion_eligible": bool(
            complete
            and parity
            and candidate_pass == len(repairs)
            and candidate_pass > baseline_pass
            and original_fixed
            and control_pass
            and no_control_regression
            and no_effect_claim
        ),
    }


def run(output, *, rewrite=False, observer=None, classifier=None, source_hashes=None):
    output.mkdir(parents=True, exist_ok=False)
    assert all(bool(analyze(case["text"])) == (case["kind"] == "repair") for case in CASES)
    source_hashes = source_hashes or sources
    classifier = classifier or classify
    observer = observer or (lambda request, _case: observed_request(request))
    before = source_hashes()
    report = {
        "source_sha256": before,
        "pairs": [],
        "device": "cpu",
        "threads": 6,
        "context_size": 8192,
        "promotion": False,
        "candidate": "derived-rewrite-v2" if rewrite else "late-hint-v1",
    }
    port = studio.ports(1)[0]
    stop = threading.Event()
    key = secrets.token_urlsafe(36)
    env = studio.isolated_environment(key)
    python, child_env = studio.python_executable(env)
    config = studio.model_configuration(output / "model-state", port, 6, 8192, "cpu")
    report["model_sha256"] = config["reasoning"]["local_runtime"]["model_sha256"]
    config_path = output / "model.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    lifetime = WindowsLifetime()
    child = None
    try:
        started = time.monotonic()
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
            "repair-model-not-ready",
        )
        report["actual_canary"] = studio.probe_with_stop(
            synthetic_probe, config, key, stop, child, Cancellation()
        )
        report["usable_ms"] = round((time.monotonic() - started) * 1000, 1)
        with TemporaryDirectory(prefix="vance-repair-benchmark-") as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = build_owner_pilot(
                {"state_directory": folder}, store, None, "owner", allow_local_only=True
            )
            try:
                capabilities = pilot.reasoning_context("owner")
            finally:
                pilot.close()
        models = {
            name: ChatReasoner(
                config["reasoning"]["endpoint"],
                "vance-local",
                api_key=key,
                timeout=60,
                max_tokens=384,
                _compact_local_clock=True,
                _same_turn_repair=(name == "candidate" and not rewrite),
                _same_turn_repair_rewrite=(name == "candidate" and rewrite),
            )
            for name in ("baseline", "candidate")
        }
        original = reasoning._stream_local
        try:
            with patch(
                "requests.Session.send", side_effect=AssertionError("unexpected external request")
            ) as outbound:
                for index, case in enumerate(CASES):
                    pair = {"name": case["name"], "kind": case["kind"], "text": case["text"], "arms": {}}
                    report["pairs"].append(pair)
                    order = ("baseline", "candidate") if index % 2 == 0 else ("candidate", "baseline")
                    for mode in order:
                        studio.wait_until(
                            lambda: model_slot_idle(config, environment=env),
                            [child],
                            stop,
                            8,
                            "repair-model-slot-not-idle",
                        )
                        row = {"requests": [], "mode": mode, "raw_plan": None, "error": None}
                        pair["arms"][mode] = row

                        def transport(endpoint, request, *args, **kwargs):
                            row["requests"].append(observer(request, case))
                            return original(endpoint, request, *args, **kwargs)

                        began = time.monotonic()
                        metrics = {}
                        try:
                            with patch.object(reasoning, "_stream_local", side_effect=transport):
                                plan, usage = models[mode].respond(
                                    history=[{"role": "user", "content": case["text"]}],
                                    memories=[],
                                    **capabilities,
                                    now="2026-11-28T18:00:00Z",
                                    timezone="America/Chicago",
                                    wording_profile="friend",
                                    channel="voice",
                                    metrics=metrics,
                                )
                            row["raw_plan"] = plan
                            row["usage"] = usage
                        except ProviderError as error:
                            row["error"] = error.code
                        row["elapsed_ms"] = round((time.monotonic() - began) * 1000, 1)
                        row["metrics"] = metrics
                        row["grade"] = grade(case, row["raw_plan"])
                        (output / "partial.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                        print(
                            json.dumps(
                                {
                                    "case": case["name"],
                                    "mode": mode,
                                    "pass": row["grade"]["pass"],
                                    "elapsed_ms": row["elapsed_ms"],
                                    "error": row["error"],
                                }
                            ),
                            flush=True,
                        )
                assert not outbound.called
        finally:
            for model in models.values():
                model.close()
    except Exception as error:
        report["error_type"] = type(error).__name__
        raise
    finally:
        studio.stop_process(child, cooperative=True, timeout=15)
        report["child_reaped"] = child is not None and child.poll() is not None
        report["port_cleanup"] = studio.confirm_port_cleanup({"model": port if child is not None else None})
        report["sources_unchanged"] = before == source_hashes()
        report["gate"] = classifier(report)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        if report["child_reaped"] and report["port_cleanup"]["closed"]:
            lifetime.close()
        else:
            raise RuntimeError("repair native cleanup unverified")
    print(json.dumps(report["gate"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
