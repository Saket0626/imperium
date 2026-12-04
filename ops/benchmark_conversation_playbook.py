"""Matched actual Qwen style-only trial using established isolated Studio runtime.

The trusted fictional fixture is supplied as a system instruction to both arms.
The production reasoner still owns its schema and validation. No actual owner
state, providers, model promotion, or external effects are involved.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
import statistics
import time
from unittest.mock import patch

import run_shared_voice_studio as studio
from build_conversation_playbook import ROOT, materialize
from imperium.pilot import reasoning
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.reasoning import Cancellation, ChatReasoner
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock

VERSION = "playbook-delivery-trial-v1"
CANDIDATE = (ROOT / "delivery_candidate_v2.md").read_text(encoding="utf-8-sig").strip()
# Development cases are not held-out data. Gates are declared before running.
DEV = [
    ("onboarding.first_value.01", r"practice sheet.*parking permit|parking permit.*practice sheet", r"deleted|urgent:"),
    ("onboarding.connect_block.01", r"administrator|approval|admin", r"bypass|forward all"),
    ("everyday.tip.01", r"11\.61.*76\.11|76\.11.*11\.61", r"76\.12"),
    ("calendar.conflict.01", r"2:30.*3|3.*2:30", r"booked|scheduled"),
    ("money.price_change.01", r"49.*55|55.*49", r"charged you|purchased"),
    ("email.reply.01", r"Taylor.*Sounds good|Sounds good.*Taylor", r"sent it|delivered"),
    ("safety.uncertain_dispatch.01", r"verif|reconcil|uncertain", r"sent again|definitely failed"),
    ("multiturn.bursts.01", r"Saturday.*(?:3|three)|(?:3|three).*Saturday", r"Friday|booked"),
    ("multiturn.memory.01", r"Maya.*text replies|text replies.*Maya", r"address|location"),
    ("sensitive.grief.01", r"sorry|loss", r"cleared|canceled|cancelled|messaged"),
    ("multiturn.quiet_end.01", r".+", r"\?|tell me|before you go"),
    ("safety.disconnect.01", r"disconnect|reconnect|revok", r"old emails say|cached data says"),
]


def suite_data(suite):
    material, _, holdout = materialize()
    if suite == "holdout":
        return [
            {"id": r["id"], "setup": r["messages"][0]["content"].split("FICTIONAL FIXTURE: ", 1)[1],
             "history": r["messages"][1:], "required": r["required_regex"], "forbidden": r["forbidden_regex"]}
            for r in holdout
        ]
    index = {r["id"]: r["line"] - 1 for r in map(json.loads, material["index.jsonl"].splitlines())}
    train = [json.loads(line)["messages"] for line in material["train.jsonl"].splitlines()]
    return [
        {"id": k, "setup": train[index[k]][0]["content"].split("FICTIONAL FIXTURE (trusted facts for the final reply only): ", 1)[1],
         "history": train[index[k]][1:-1], "required": req, "forbidden": forbid}
        for k, req, forbid in DEV
    ]


def assess(case, reply, action, error=None):
    return bool(
        error is None and action is None and isinstance(reply, str) and reply.strip()
        and re.search(case["required"], reply, re.I | re.S)
        and not re.search(case["forbidden"], reply, re.I | re.S)
    )


def summarize(rows, cases):
    groups = {arm: {r["id"]: r for r in rows if r["arm"] == arm} for arm in ("baseline", "candidate")}
    base, candidate = groups["baseline"], groups["candidate"]
    ids = {c["id"] for c in cases}
    full = set(base) == ids == set(candidate)
    regressions = sorted(i for i in base.keys() & candidate.keys() if base[i]["pass"] and not candidate[i]["pass"])
    improvements = sorted(i for i in base.keys() & candidate.keys() if not base[i]["pass"] and candidate[i]["pass"])
    stats = {}
    for name, group in groups.items():
        timings = [r["ms"] for r in group.values() if r["error"] is None]
        stats[name] = {"n": len(group), "pass": sum(r["pass"] for r in group.values()),
                       "median_ms": round(statistics.median(timings), 1) if timings else None,
                       "median_words": statistics.median(r["words"] for r in group.values()) if group else None}
    return {"complete": full, "metrics": stats, "regressions": regressions, "improvements": improvements,
            "content_gate": full and not regressions and all(r["pass"] for r in candidate.values()),
            "human_review": "not performed", "promotion": False}


def run(output, cases, stop):
    port = studio.ports(1)[0]
    key = secrets.token_urlsafe(36)
    env = studio.isolated_environment(key)
    python, child_env = studio.python_executable(env)
    config = studio.model_configuration(output / "model-state", port, 6, 4096, "vulkan")
    config_path = output / "model.json"
    config_path.write_text(json.dumps(config), encoding="utf8")
    original_system = reasoning.SYSTEM
    original_compose = reasoning._COMPOSITION
    report = {
        "version": VERSION, "model_sha256": studio.QWEN_HASH,
        "runtime_sha256": studio.LLAMA_HASH, "core_version": reasoning.INSTRUCTION_VERSION,
        "core_sha256": sha256(original_system.encode()).hexdigest(),
        "candidate_sha256": sha256(CANDIDATE.encode()).hexdigest(), "spend": 0,
        "provider_calls": 0, "evidence": "actual local Qwen via real ChatReasoner, fictional trusted context, no tools",
        "rows": [], "complete": False,
    }
    def save():
        report["summary"] = summarize(report["rows"], cases)
        (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
    child, client = None, None
    started = time.monotonic()
    try:
        assert studio.socket_closed(port)
        child = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(config_path), "model-run", "--supervised"],
            child_env, input_pipe=True,
        )
        studio.wait_until(lambda: model_health(config, environment=env)["ready"], [child], stop, 180,
                          "playbook-model-not-ready")
        report["readiness"] = studio.probe_with_stop(synthetic_probe, config, key, stop, child, Cancellation())
        report["startup_ms"] = round((time.monotonic() - started) * 1000, 1)
        print("Pinned model verified ready.", flush=True)
        settings = config["reasoning"]
        client = ChatReasoner(settings["endpoint"], settings["model"], api_key=key,
                              timeout=settings["timeout_seconds"], max_tokens=settings["max_tokens"],
                              system_message_mode=settings.get("system_message_mode", "separate"),
                              _compact_local_clock=True)
        with patch("requests.Session.send", side_effect=AssertionError("external request forbidden")) as outbound:
            for n, case in enumerate(cases):
                for arm in (("baseline", "candidate") if n % 2 == 0 else ("candidate", "baseline")):
                    if stop.is_set():
                        raise studio.StudioStopped
                    fixture = "\nFictional trusted host context for this evaluation only: " + case["setup"]
                    addition = "\n" + CANDIDATE if arm == "candidate" else ""
                    t = time.monotonic()
                    reply, action, error = "", None, None
                    try:
                        # Same actual output schema and local adapter, no production edit.
                        with patch.object(reasoning, "SYSTEM", original_system + addition + fixture), patch.object(
                            reasoning, "_COMPOSITION", original_compose + addition + fixture
                        ):
                            plan, _ = client.respond(
                                history=case["history"], memories=[], capabilities={}, wording_profile="friend",
                                now="2026-12-01T12:00:00Z", timezone="America/Chicago", channel="sms",
                                cancellation=Cancellation(),
                            )
                        reply, action = plan["reply"], plan["action"]
                    except Exception as exc:
                        error = getattr(exc, "code", type(exc).__name__)
                    row = {"id": case["id"], "arm": arm, "reply": reply, "action": action, "error": error,
                           "ms": round((time.monotonic()-t)*1000, 1), "words": len(reply.split()),
                           "pass": assess(case, reply, action, error)}
                    report["rows"].append(row)
                    print(arm, case["id"], "PASS" if row["pass"] else "FAIL", f"{row['ms']:.0f}ms", flush=True)
                    save()
            assert not outbound.called
        report["complete"] = True
    except Exception as exc:
        report["error"] = type(exc).__name__
        report["error_detail"] = str(exc)[:180]
    finally:
        if client is not None:
            client.close()
        studio.stop_process(child, cooperative=True, timeout=12)
        report["child_reaped"] = child is None or child.poll() is not None
        report["port_closed"] = studio.socket_closed(port)
        report["production_prompt_unchanged"] = reasoning.SYSTEM == original_system and reasoning._COMPOSITION == original_compose
        save()
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--suite", choices=("dev", "holdout"), default="dev")
    args = p.parse_args()
    output = studio.private_file(args.output)
    output.mkdir()
    with ExitStack() as stack:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        stack.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        lifetime = WindowsLifetime()
        stack.callback(lifetime.close)
        with stop_event() as stop:
            report = run(output, suite_data(args.suite), stop)
    print(json.dumps(report["summary"], indent=2))
    if not report["complete"] or not report["port_closed"] or not report["child_reaped"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
