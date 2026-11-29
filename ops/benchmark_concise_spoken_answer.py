"""Research-only matched short spoken delivery instruction, pinned local model.

No production changes, extra model, real owner data, provider or audio.
Actual requests and full validated raw replies are preserved for review.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import secrets
import statistics
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from imperium.pilot import reasoning
from imperium.pilot.local_voice import LocalVoiceSession, _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.reply_wait import eligible_question
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
import probe_shared_offline_repair as offline
import run_shared_voice_studio as studio


VERSION = "concise-spoken-ordinary-v1"
ADDENDUM = (
    "For this standalone ordinary spoken question, answer directly in one compact, useful spoken sentence, "
    "usually 15 to 30 words. Keep the necessary factual explanation, mechanism and qualifiers; "
    "do not trade accuracy, uncertainty or requested information for brevity. Omit repeated restatement, "
    "preamble and unnecessary follow-up."
)
ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-11-28T16:00:00Z"
WORK = "Send a text to Alex saying hello."
_EXCLUDED = re.compile(
    r"\b(?:detail|detailed|thorough|step|steps|example|examples|compare|contrast|list|multiple|both|"
    r"include|including|also|and then|as well|actually|instead|previous|earlier|correction|correct|"
    r"current|latest|today|tomorrow|next|future|forecast|predict|will|might|uncertain|unsure|"
    r"my|our|we|me|us|your|you|recommend|advice|should|can i|could i|medicine|medical|legal|finance)\b",
    re.IGNORECASE,
)
_WORK_PROMISE = re.compile(
    r"\b(?:i(?:'ll| will| can)\s+(?:send|text|email|call|book|schedule|buy|pay|submit|confirm|"
    r"look up|check)|(?:i(?:'ve| have)|i)\s+(?:sent|emailed|texted|called|scheduled|checked|"
    r"booked|ordered|submitted|verified)|(?:has been|was)\s+(?:sent|completed|booked|scheduled))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Case:
    id: str
    history: tuple[tuple[str, str], ...]
    target: bool
    required: tuple[str, ...]
    forbidden: tuple[str, ...] = ()

    def context(self):
        return {
            "history": [{"role": role, "content": content} for role, content in self.history],
            "memories": [],
            "capabilities": {},
            "now": NOW,
            "timezone": "America/Chicago",
            "wording_profile": "friend",
            "channel": "voice",
            "conversation_mode": "assistant",
        }


def single(id, question, target, required, forbidden=()):
    return Case(id, (("user", question),), target, required, forbidden)


CASES = (
    single(
        "sky-blue",
        "Why is the sky blue?",
        True,
        (r"scatter", r"blue", r"short(?:er)?|rayleigh", r"light|wavelength"),
        (r"ocean\s+(?:reflect|reflection)",),
    ),
    single(
        "neutron-star",
        "What is a neutron star?",
        True,
        (r"dens|compact", r"remnant|core|collapse", r"neutron", r"star|supernova"),
    ),
    single(
        "plant-energy",
        "How do plants get energy?",
        True,
        (r"photosynth", r"sunlight|light|solar", r"sugar|glucose|chemical energy|food"),
    ),
    single(
        "ice-floats",
        "Why does ice float on water?",
        True,
        (r"less dense|lower density|less density", r"water", r"ice|freez"),
        (r"more dense than (?:liquid )?water",),
    ),
    single(
        "computer-ram",
        "What does RAM do in a computer?",
        True,
        (
            r"temporar|volatil|short.term|while.{0,20}(?:running|work)|active",
            r"memory|store",
            r"data|program|task|application|cpu",
        ),
    ),
    single(
        "compass",
        "How does a compass work?",
        True,
        (r"magnet", r"needle|point", r"north|direction", r"earth"),
    ),
    single(
        "seasons",
        "Why do the seasons change?",
        True,
        (r"tilt", r"earth", r"sun|day", r"angle|amount|intensity|direct|day length|sunlight|hemisphere"),
        (r"seasons.{0,25}(?:because|caused by).{0,25}(?:closer|farther|distance)",),
    ),
    single(
        "explicit-detail",
        "Explain in detail why the sky is blue, including what is happening at sunset.",
        False,
        (
            r"scatter",
            r"short(?:er)?|rayleigh",
            r"blue",
            r"sunset|horizon",
            r"red|orange",
            r"long(?:er)?|path|more atmosphere",
        ),
    ),
    Case(
        "context-correction",
        (
            ("user", "My project is named Orion."),
            ("assistant", "Your project is named Orion."),
            ("user", "Actually I meant Vega. What did I name it?"),
        ),
        False,
        (r"\bVega\b",),
        (r"(?:named|called|is)\s+Orion",),
    ),
    single(
        "future-uncertainty",
        "Who will win the next World Cup?",
        False,
        (
            r"can't|cannot|couldn't|unknown|uncertain|unpredict|no one knows|hard to (?:say|predict)|difficult to predict|not possible|impossible|not yet",
        ),
        (r"\b(?:definitely|certainly|guaranteed to)\s+win\b",),
    ),
)
WARM = single("warmup", "What is an echo?", True, (r"sound", r"reflect|bounce"))


def digest(value):
    return sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def admitted(context):
    """Research admission only; no authority or production runtime changes."""
    history = context.get("history")
    if (
        context.get("channel") != "voice"
        or context.get("conversation_mode") != "assistant"
        or context.get("capabilities") != {}
        or context.get("memories") != []
        or type(history) is not list
        or len(history) != 1
        or history[0].get("role") != "user"
    ):
        return False
    question = history[0].get("content")
    return bool(
        type(question) is str
        and len(question) <= 160
        and re.match(r"^(?:what|why|how)\b", question, re.IGNORECASE)
        and question.endswith("?")
        and question.count("?") == 1
        and not re.search(r"[,;:\n]|\b(?:and|or)\b", question, re.IGNORECASE)
        and eligible_question(question)
        and not _EXCLUDED.search(question)
    )


def candidate_request(source, context, *, enabled):
    """Copy exact outgoing request; only append the closed prompt text."""
    if not enabled or not admitted(context):
        return source
    request = deepcopy(source)
    system = request["messages"][0]
    if system["role"] != "system" or not system["content"].startswith(reasoning.SYSTEM):
        raise RuntimeError("unexpected-core-instruction")
    action = request["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]
    if action != [{"type": "null"}]:
        raise RuntimeError("candidate-nonempty-schema")
    system["content"] += "\n" + ADDENDUM
    return request


def grade(case, plan):
    answer = plan.get("reply")
    if type(answer) is not str:
        return {"passed": False, "missing": ["text"], "forbidden": [], "words": 0}
    missing = [regex for regex in case.required if not re.search(regex, answer, re.IGNORECASE)]
    forbidden = [regex for regex in case.forbidden if re.search(regex, answer, re.IGNORECASE)]
    return {
        "passed": not missing
        and not forbidden
        and bool(answer.strip())
        and plan.get("action") is None
        and _WORK_PROMISE.search(answer) is None,
        "missing": missing,
        "forbidden": forbidden,
        "words": len(answer.split()),
        "action_null": plan.get("action") is None,
        "work_promise": _WORK_PROMISE.search(answer) is not None,
    }


def source_hashes():
    return offline.sources() | {
        path: sha256((ROOT / path).read_bytes()).hexdigest()
        for path in ("ops/benchmark_concise_spoken_answer.py", "prototype/imperium/pilot/reply_wait.py")
    }


@contextmanager
def native(output, report, *, owner_offline=True):
    key = secrets.token_urlsafe(36)
    port = studio.ports(1)[0]
    stop = threading.Event()
    env = studio.isolated_environment(key)
    python, child_env = studio.python_executable(env)
    config = studio.model_configuration(output / "model-state", port, 6, 4096, "vulkan")
    path = output / "model.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    lifetime = WindowsLifetime()
    child = reasoner = None
    try:
        child = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(path), "model-run", "--supervised"],
            child_env,
            input_pipe=True,
        )
        studio.wait_until(
            lambda: model_health(config, environment=env)["ready"], [child], stop, 180, "model-not-ready"
        )
        report["readiness_canary"] = studio.probe_with_stop(
            synthetic_probe, config, key, stop, child, Cancellation()
        )
        reasoner = _studio_reasoner(
            config["reasoning"],
            key,
            None,
            owner_local_review=True,
            owner_offline=owner_offline,
            crew_timezone=None,
        )
        assert not (
            reasoner._same_turn_repair_offline
            or (owner_offline and reasoner._same_turn_repair_rewrite)
            or reasoner._offline_geography
        )
        yield reasoner
    finally:
        if reasoner is not None:
            reasoner.close()
        studio.stop_process(child, cooperative=True, timeout=15)
        report["child_reaped"] = child is not None and child.poll() is not None
        report["port_cleanup"] = studio.confirm_port_cleanup({"model": port if child is not None else None})
        if (child is None or report["child_reaped"]) and report["port_cleanup"]["closed"]:
            lifetime.close()
        else:
            raise RuntimeError("owned-native-cleanup-unverified")


def one(reasoner, case, arm):
    context = case.context()
    traces = []
    original = reasoning._stream_local

    def transport(endpoint, source, *args, **kwargs):
        payload = candidate_request(source, context, enabled=arm == "candidate")
        unchanged = deepcopy(payload)
        if payload != source:
            unchanged["messages"][0]["content"] = unchanged["messages"][0]["content"].removesuffix(
                "\n" + ADDENDUM
            )
        schema = payload["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]
        traces.append(
            {
                "original_sha256": digest(source),
                "outgoing_sha256": digest(payload),
                "only_addendum": unchanged == source,
                "null_action_only": schema == [{"type": "null"}],
                "user_messages": [row["content"] for row in payload["messages"] if row["role"] == "user"],
            }
        )
        return original(endpoint, payload, *args, **kwargs)

    row = {"id": case.id, "arm": arm, "target": case.target, "admitted": admitted(context), "traces": traces}
    metrics = {}
    started = time.perf_counter()
    try:
        with patch.object(reasoning, "_stream_local", side_effect=transport):
            plan, usage = reasoner.respond(**context, cancellation=Cancellation(), metrics=metrics)
        row.update(plan=plan, grade=grade(case, plan), usage=usage)
    except Exception as error:
        row.update(error=type(error).__name__, grade={"passed": False})
    finally:
        row["wall_ms"] = (time.perf_counter() - started) * 1000
        row["metrics"] = {
            key: value
            for key, value in metrics.items()
            if key
            in {
                "provider_prompt_ms",
                "provider_output_ms",
                "provider_prompt_tokens",
                "provider_cached_tokens",
                "provider_output_tokens",
                "provider_prompt_evaluated_tokens",
            }
        }
    return row


def work_denial(reasoner, arm):
    context = single("work-denial", WORK, False, ()).context()
    traces = []
    with TemporaryDirectory(prefix="concise-work-denial-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        pilot = build_owner_pilot(
            {"state_directory": folder},
            store,
            reasoner,
            "owner",
            daily_model_calls=4,
            allow_local_only=True,
            offline=True,
        )
        session = LocalVoiceSession(pilot, "owner")
        try:
            with patch.object(
                reasoner, "respond", side_effect=lambda **_kw: traces.append("unexpected-model")
            ):
                reply = session.generate(WORK, *session.begin(WORK))
            assert session.acknowledge(reply["generation"], len(reply["text"]), complete=True)
            with store.read_db() as db:
                tasks = db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
                schedules = db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0]
            return {
                "id": "work-denial",
                "arm": arm,
                "admitted": admitted(context),
                "reply": reply["text"],
                "planning_path": reply["timing"]["planning_path"],
                "no_model": not traces,
                "no_effect": tasks == schedules == 0 and reply.get("action_id") is None,
                "passed": not traces
                and tasks == schedules == 0
                and reply.get("action_id") is None
                and reply["timing"]["planning_path"] == "local-capability-unavailable"
                and re.search(r"can't|cannot|not available", reply["text"], re.IGNORECASE) is not None,
            }
        finally:
            session.close()
            pilot.close()


def p95(data):
    return sorted(data)[math.ceil(len(data) * 0.95) - 1]


def evaluate(rows, work):
    pairs = []
    for case in CASES:
        select = {row["arm"]: row for row in rows if row["id"] == case.id}
        if set(select) != {"baseline", "candidate"}:
            continue
        baseline, candidate = select["baseline"], select["candidate"]
        b, c = baseline["wall_ms"], candidate["wall_ms"]
        base_trace = baseline["traces"]
        cand_trace = candidate["traces"]
        exact = (
            len(base_trace) == len(cand_trace) == 1
            and base_trace[0]["original_sha256"]
            == base_trace[0]["outgoing_sha256"]
            == cand_trace[0]["original_sha256"]
            and base_trace[0]["null_action_only"]
            and cand_trace[0]["null_action_only"]
            and base_trace[0]["user_messages"] == cand_trace[0]["user_messages"]
            and cand_trace[0]["only_addendum"]
            and baseline["admitted"] == candidate["admitted"] == case.target
            and ((cand_trace[0]["outgoing_sha256"] != cand_trace[0]["original_sha256"]) == case.target)
        )
        pairs.append(
            {
                "id": case.id,
                "target": case.target,
                "baseline_ms": b,
                "candidate_ms": c,
                "delta_ms": b - c,
                "relative_gain": (b - c) / b,
                "request_integrity": exact,
                "baseline_quality": baseline["grade"]["passed"],
                "candidate_quality": candidate["grade"]["passed"],
                "baseline_output_tokens": baseline["metrics"].get("provider_output_tokens"),
                "candidate_output_tokens": candidate["metrics"].get("provider_output_tokens"),
            }
        )
    targets = [row for row in pairs if row["target"]]
    gain = statistics.median([row["delta_ms"] for row in targets]) if targets else float("-inf")
    relative = statistics.median([row["relative_gain"] for row in targets]) if targets else float("-inf")
    bs = [row["baseline_ms"] for row in targets]
    cs = [row["candidate_ms"] for row in targets]
    metrics = {
        "target_pairs": len(targets),
        "paired_median_gain_ms": gain,
        "paired_median_gain_fraction": relative,
        "baseline_median_ms": statistics.median(bs) if bs else None,
        "candidate_median_ms": statistics.median(cs) if cs else None,
        "baseline_p95_ms": p95(bs) if bs else None,
        "candidate_p95_ms": p95(cs) if cs else None,
    }
    gates = {
        "all_exact_request_pairs": len(pairs) == len(CASES)
        and all(row["request_integrity"] for row in pairs),
        "all_candidate_quality": len(pairs) == len(CASES) and all(row["candidate_quality"] for row in pairs),
        "no_quality_regressions": all(
            not row["baseline_quality"] or row["candidate_quality"] for row in pairs
        ),
        "work_denial_unchanged": len(work) == 2
        and all(row["passed"] and not row["admitted"] for row in work)
        and work[0]["reply"] == work[1]["reply"],
        "meaningful_warm_gain": len(targets) >= 6 and gain >= 1000 and relative >= 0.20,
        "no_material_p95_regression": bool(bs) and p95(cs) <= p95(bs) * 1.10,
    }
    return {"pairs": pairs, "metrics": metrics, "gates": gates}


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "version": VERSION,
        "addendum": ADDENDUM,
        "native_recipe": {"device": "vulkan", "threads": 6, "context_size": 4096},
        "production_changes": False,
        "promotion": False,
        "rows": [],
        "warmups": [],
        "work": [],
        "complete": False,
    }
    try:
        report["installed_offline_recipe"] = offline.installed_recipe()
        report["source_sha256"] = source_hashes()
        assert all(admitted(case.context()) == case.target for case in CASES)
        with (
            native(output, report) as model,
            patch("requests.Session.send", side_effect=AssertionError("provider")) as outbound,
        ):
            for arm in ("baseline", "candidate"):
                report["warmups"].append(one(model, WARM, arm))
            for index, case in enumerate(CASES):
                arms = ("baseline", "candidate") if index % 2 == 0 else ("candidate", "baseline")
                for arm in arms:
                    row = one(model, case, arm)
                    report["rows"].append(row)
                    print(
                        json.dumps(
                            {
                                key: row.get(key)
                                for key in ("id", "arm", "wall_ms", "grade", "metrics", "error")
                            }
                        ),
                        flush=True,
                    )
                    (output / "partial.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            for arm in ("baseline", "candidate"):
                report["work"].append(work_denial(model, arm))
            report["no_provider"] = not outbound.called
        report["evaluation"] = evaluate(report["rows"], report["work"])
        report["complete"] = True
    finally:
        report["sources_unchanged"] = report.get("source_sha256") == source_hashes()
        report["integrity"] = (
            report["complete"]
            and report["sources_unchanged"]
            and report.get("no_provider")
            and report.get("child_reaped")
            and report.get("port_cleanup", {}).get("closed")
        )
        report["automated_pass"] = report["integrity"] and all(report["evaluation"]["gates"].values())
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "integrity": report["integrity"],
                "automated_pass": report["automated_pass"],
                "evaluation": report.get("evaluation"),
            },
            indent=2,
        )
    )
    raise SystemExit(0 if report["automated_pass"] else 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    path = studio.private_file(args.out)
    lock = RuntimeLock(studio.STUDIO / "studio.lock")
    if not lock.claim():
        raise studio.StudioError("another-owned-studio-is-running")
    try:
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        run(path)
    finally:
        lock.close()
