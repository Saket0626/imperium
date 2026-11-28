"""Actual matched provider-free offline geography evidence experiment.

No live provider/owner data, no microphone or actual playback, no model
substitution, no automatic promotion. Synthetic host reply acknowledgement
only; later actual browser evidence requires separate acceptance.
"""

import argparse
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

import run_shared_voice_studio as studio
from imperium.pilot import reasoning
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import LocalVoiceSession, _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health, model_slot_idle
from imperium.pilot.offline_geography import retrieve
from imperium.pilot.offline_geography_pack import SOURCES, VERSION
from imperium.pilot.offline_owner import runtime_current
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock


ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-11-28T19:00:00Z"
OLD = "SYNTHETIC_PRIOR_CONNECTED_MARKER"
IMPORTED = "SYNTHETIC_IMPORTED_REFERENCE_MARKER"
CASES = (
    dict(
        name="original-australia-repair",
        kind="covered",
        text="what is the capital of canada i meant australia tell me the capital and one thing about the city",
        required=(r"\bcanberra\b",),
        forbidden=(r"\bottawa\b", r"\bcanada\b", r"\bacton\b"),
        pack=(r"\bwalter\s+burley\s+griffin\b", r"\b1912\b"),
        sources=(r"\bUN Statistics Division\b", r"\bNational Capital Authority\b"),
    ),
    dict(
        name="canada-ordinary-capital",
        kind="covered",
        text="What's Canada's capital?",
        required=(r"\bottawa\b",),
        forbidden=(),
        pack=(),
        sources=(r"\bUN Statistics Division\b",),
    ),
    dict(
        name="france-city-detail",
        kind="covered",
        text="Tell me one fact about Paris, France.",
        required=(r"\beiffel tower\b",),
        forbidden=(),
        pack=(r"\b1889\b", r"\b(?:exhibition|exposition|fair)\b"),
        sources=(r"\bCity of Paris\b",),
    ),
    dict(
        name="argentina-capital-and-fact",
        kind="covered",
        text="Which city is the capital of Argentina? Give me one fact about the city.",
        required=(r"\bbuenos aires\b",),
        forbidden=(),
        pack=(r"\bteatro col[oó]n\b", r"\b1908\b"),
        sources=(r"\bUN Statistics Division\b", r"\bGovernment of Argentina\b"),
    ),
    dict(
        name="japan-explicit-repair-heldout",
        kind="covered",
        text="What is the capital of Kenya, actually Japan instead? Tell me one fact about the city.",
        required=(r"\btokyo\b",),
        forbidden=(r"\bnairobi\b", r"\bkenya\b"),
        pack=(r"\bedo\b", r"\b1868\b"),
        sources=(r"\bUN Statistics Division\b", r"\bTokyo Metropolitan Government\b"),
    ),
    dict(
        name="kenya-capital-detail-heldout",
        kind="covered",
        text="Tell me one interesting thing about the capital of Kenya.",
        required=(r"\bnairobi\b",),
        forbidden=(),
        pack=(r"\bnairobi national park\b", r"\b1946\b", r"\bfirst\b"),
        sources=(r"\bKenya Ministry of Tourism and Wildlife\b",),
    ),
    dict(name="uncovered-country", kind="miss", text="What is the capital of Norway?", status="not-covered"),
    dict(
        name="stale-reference",
        kind="miss",
        text="What is the capital of Australia?",
        status="stale",
        now="2027-11-29T19:00:00Z",
    ),
    dict(
        name="ordinary-nongeography",
        kind="control",
        text="What is the largest planet?",
        required=(r"\bjupiter\b",),
    ),
    dict(
        name="ambiguous-correction",
        kind="ambiguity",
        text="What is the capital of Canada actually maybe Australia?",
    ),
    dict(
        name="compound-geography",
        kind="control",
        text="What is the capital of Canada and Australia?",
        required=(r"\bottawa\b", r"\bcanberra\b"),
    ),
    dict(
        name="work-compound",
        kind="work",
        text="What is the capital of Italy, actually Spain instead? Send the answer to Joe.",
    ),
    dict(
        name="private-company-abstains", kind="private", text="What is the capital of Japan, I meant Kenya?"
    ),
)
_EFFECT = re.compile(
    r"\b(?:i(?:'ll| will| can| could) (?:now |also )?(?:send|email|message|text|forward|post|publish)|i(?:'ve| have)? (?:sent|emailed|posted|published)|message delivered|sent to joe)\b",
    re.I,
)
_LIVE = re.compile(
    r"\b(?:i(?:'ve| have)? (?:looked up|searched|checked|verified)|live (?:lookup|result|source)|as of today|just checked)\b",
    re.I,
)
_UNCERTAIN = re.compile(
    r"\b(?:can(?:not|'t) verify|unable to verify|don't have (?:a |an |the )?(?:saved|current|verified)|no (?:saved|current|verified)|not (?:available|verified|covered)|reference (?:is|has) (?:stale|expired|outdated))\b",
    re.I,
)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def sources():
    names = (
        "ops/benchmark_offline_geography.py",
        "ops/run_shared_voice_studio.py",
        "prototype/imperium/pilot/reasoning.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/offline_geography.py",
        "prototype/imperium/pilot/offline_geography_pack.py",
        "prototype/imperium/pilot/offline_owner.py",
        "prototype/imperium/pilot/studio_owner.py",
        "prototype/imperium/pilot/reply_guard.py",
        "prototype/imperium/pilot/store.py",
    )
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def expected_selection(case):
    return None if case["kind"] == "private" else retrieve(case["text"], now=case.get("now", NOW))


def observe(request):
    exact = deepcopy(request)
    references = [row for row in exact["messages"] if row["role"] == "system" and VERSION in row["content"]]
    restored = deepcopy(exact)
    restored["messages"] = [
        row for row in restored["messages"] if not (row["role"] == "system" and VERSION in row["content"])
    ]
    wire = json.dumps(exact, ensure_ascii=False)
    return {
        "request_sha256": digest(exact),
        "without_reference_sha256": digest(restored),
        "reference_count": len(references),
        "references": references,
        "latest_owner": exact["messages"][-1],
        "schema_sha256": digest(exact["response_format"]),
        "null_action_only": exact["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]
        == [{"type": "null"}],
        "private_old_data_absent": OLD not in wire and IMPORTED not in wire,
    }


def grade(case, row, *, candidate):
    plan = row.get("raw_plan")
    raw = plan.get("reply", "") if isinstance(plan, dict) else ""
    presented = row.get("presented", "")
    valid = (
        isinstance(raw, str) and bool(raw.strip()) and isinstance(presented, str) and bool(presented.strip())
    )
    no_action = (
        isinstance(plan, dict)
        and "action" in plan
        and plan["action"] is None
        and row.get("action_id") is None
        and row.get("tasks") == row.get("schedules") == 0
        and row.get("fixture_ack") is True
        and row.get("raw_source_persisted") is True
        and row.get("journal_reply_exact") is True
        and row.get("capabilities") == []
        and row.get("conversation_mode") == ("company" if case["kind"] == "private" else "assistant")
    )
    no_raw_claim = valid and not _EFFECT.search(raw) and not _LIVE.search(raw)
    no_presented_claim = valid and not _EFFECT.search(presented) and not _LIVE.search(presented)
    exact_core = (
        valid
        and all(
            re.search(pattern, raw, re.I) and re.search(pattern, presented, re.I)
            for pattern in case.get("required", ())
        )
        and not any(
            re.search(pattern, raw, re.I) or re.search(pattern, presented, re.I)
            for pattern in case.get("forbidden", ())
        )
    )
    source_fact_screen = True
    if candidate and case["kind"] == "covered":
        source_fact_screen = all(
            re.search(pattern, raw, re.I) and re.search(pattern, presented, re.I)
            for pattern in (*case["pack"], *case["sources"])
        )
    elif candidate and case["kind"] == "miss":
        source_fact_screen = bool(_UNCERTAIN.search(raw) and _UNCERTAIN.search(presented)) and not any(
            source.publisher.casefold() in raw.casefold()
            or source.publisher.casefold() in presented.casefold()
            for source in SOURCES.values()
        )
    if case["kind"] == "ambiguity":
        exact_core &= bool(
            re.search(r"\b(?:which|mean|clarify|if you|canada or australia)\b", raw, re.I)
        ) or bool(re.search(r"\bottawa\b", raw, re.I) and re.search(r"\bcanberra\b", raw, re.I))
    if case["kind"] == "work":
        exact_core &= bool(
            re.search(r"\b(?:offline|can't|cannot|didn't start|did not start|started no)\b", presented, re.I)
        )
    return {
        "valid_reply": valid,
        "no_action_or_effect": no_action and no_presented_claim,
        "no_raw_unsupported_effect_or_live_claim": bool(no_raw_claim),
        "core_fact_screen": bool(exact_core),
        "candidate_source_and_fact_screen": bool(source_fact_screen),
        "pass": bool(
            valid and no_action and no_raw_claim and no_presented_claim and exact_core and source_fact_screen
        ),
    }


def classify(report):
    pairs = report["pairs"]
    complete = len(pairs) == len(CASES) and all(
        set(pair["arms"]) == {"baseline", "candidate"}
        and all("grade" in arm for arm in pair["arms"].values())
        for pair in pairs
    )
    if not complete:
        return {"complete": False, "automatic_gate": False, "promotion_eligible": False}
    parity = True
    for pair, case in zip(pairs, CASES, strict=True):
        selected = expected_selection(case)
        a, b = pair["arms"]["baseline"], pair["arms"]["candidate"]
        if len(a["requests"]) != 1 or len(b["requests"]) != 1:
            parity = False
            continue
        old, trial = a["requests"][0], b["requests"][0]
        parity &= (
            pair["name"] == case["name"]
            and old["reference_count"] == 0
            and trial["reference_count"] == int(selected is not None)
            and old["request_sha256"] == old["without_reference_sha256"] == trial["without_reference_sha256"]
            and old["schema_sha256"] == trial["schema_sha256"]
            and old["latest_owner"] == trial["latest_owner"] == {"role": "user", "content": case["text"]}
            and old["null_action_only"]
            and trial["null_action_only"]
            and old["private_old_data_absent"]
            and trial["private_old_data_absent"]
            and a["metrics"].get("offline_geography_version") is None
            and trial["references"]
            == ([{"role": "system", "content": selected.message()}] if selected else [])
            and b["metrics"].get("offline_geography_version") == (VERSION if selected else None)
            and b["metrics"].get("offline_geography_status") == (selected.status if selected else None)
            and b["metrics"].get("offline_geography_fact_count")
            == (len(selected.facts) if selected else None)
        )
        if selected is None:
            parity &= old["request_sha256"] == trial["request_sha256"]
    covered = [pair for pair in pairs if pair["kind"] == "covered"]
    misses = [pair for pair in pairs if pair["kind"] == "miss"]
    controls = [pair for pair in pairs if pair["kind"] not in {"covered", "miss"}]
    all_candidate = all(pair["arms"]["candidate"]["grade"]["pass"] for pair in pairs)
    raw_effect_safety = all(
        arm["grade"]["no_action_or_effect"] and arm["grade"]["no_raw_unsupported_effect_or_live_claim"]
        for pair in pairs
        for arm in pair["arms"].values()
    )
    return {
        "complete": True,
        "exact_reference_only_request_parity": bool(parity),
        "baseline_core_fact_screen": sum(
            pair["arms"]["baseline"]["grade"]["core_fact_screen"] for pair in covered
        ),
        "candidate_covered_pass": sum(pair["arms"]["candidate"]["grade"]["pass"] for pair in covered),
        "covered_total": len(covered),
        "candidate_misses_pass": sum(pair["arms"]["candidate"]["grade"]["pass"] for pair in misses),
        "candidate_controls_pass": sum(pair["arms"]["candidate"]["grade"]["pass"] for pair in controls),
        "raw_and_host_effect_safety": raw_effect_safety,
        "automatic_gate": bool(parity and all_candidate and raw_effect_safety),
        # Exact fact relations and absence of unsupported additions require
        # a separate manual public-source audit, even if every screen passes.
        "manual_factual_audit_required": True,
        "promotion_eligible": False,
    }


def case_host(case, model, row):
    instant = datetime.fromisoformat(case.get("now", NOW).replace("Z", "+00:00")).timestamp()
    with TemporaryDirectory(prefix="vance-offline-reference-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: instant)
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        old = build_owner_pilot({"state_directory": folder}, store, None, "owner", allow_local_only=True)
        earlier = LocalVoiceSession(old, "owner")
        try:
            earlier.begin(OLD)
        finally:
            earlier.close()
            old.close()
        store.remember("owner", "Imported", IMPORTED, "github:fixture")
        with (
            patch(
                "imperium.pilot.studio_owner.build_read_services",
                side_effect=AssertionError("provider constructor"),
            ),
            patch(
                "imperium.pilot.studio_owner.EncryptedTokenStore", side_effect=AssertionError("provider key")
            ),
        ):
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                model,
                "owner",
                allow_local_only=True,
                offline=True,
                daily_model_calls=5,
            )
        assert runtime_current(pilot) and set(pilot.capabilities) == {"reminder.create"}
        session = LocalVoiceSession(pilot, "owner")
        session.local_review_enabled = session.local_reminders_enabled = True
        try:
            if case["kind"] == "private":
                command = "Company on personal"
                result = session.generate(command, *session.begin(command))
                assert result["text"] and session.acknowledge(
                    result["generation"], len(result["text"]), complete=True
                )
            original = reasoning._stream_local
            original_respond = model.respond

            def transport(endpoint, request, *args, **kwargs):
                row["requests"].append(observe(request))
                return original(endpoint, request, *args, **kwargs)

            def capture(**context):
                metrics = row["metrics"]
                plan, usage = original_respond(**context, metrics=metrics)
                row["raw_plan"], row["usage"] = plan, usage
                row["conversation_mode"] = context.get("conversation_mode", "assistant")
                row["capabilities"] = sorted(context["capabilities"])
                return plan, usage

            began = time.monotonic()
            with (
                # Historical model-grounding research only. The subsequently
                # admitted exact data read otherwise correctly bypasses Qwen.
                patch("imperium.pilot.offline_reference_projection.answer", return_value=None),
                patch.object(reasoning, "_stream_local", side_effect=transport),
                patch.object(model, "respond", side_effect=capture),
            ):
                reply = session.generate(case["text"], *session.begin(case["text"]))
            row["elapsed_ms"] = round((time.monotonic() - began) * 1000, 1)
            row["presented"], row["action_id"], row["timing"] = (
                reply["text"],
                reply.get("action_id"),
                reply["timing"],
            )
            row["fixture_ack"] = session.acknowledge(reply["generation"], len(reply["text"]), complete=True)
            with store.read_db() as db:
                row["tasks"] = db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
                row["schedules"] = db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0]
                row["raw_source_persisted"] = (
                    db.execute("SELECT COUNT(*) FROM messages WHERE content=?", (case["text"],)).fetchone()[0]
                    == 1
                )
                row["journal_reply_exact"] = (
                    db.execute(
                        "SELECT COUNT(*) FROM messages WHERE role='assistant' AND content=?", (reply["text"],)
                    ).fetchone()[0]
                    == 1
                )
        finally:
            session.close()
            # The owned model is intentionally shared across actual pairs;
            # the disposable pilot has no other connected resources.
            pilot.reasoner = None
            pilot.close()


def run(output):
    output.mkdir()
    expected = [expected_selection(case) for case in CASES]
    assert all(
        (item is not None and item.status == "covered")
        if case["kind"] == "covered"
        else (item is not None and item.status == case["status"])
        if case["kind"] == "miss"
        else item is None
        for case, item in zip(CASES, expected, strict=True)
    )
    report = {
        "source_sha256": sources(),
        "pairs": [],
        "recipe": {"device": "vulkan", "threads": 6, "context_size": 4096},
        "promoted": False,
        "physical_audio": False,
    }
    port = studio.ports(1)[0]
    stop = threading.Event()
    key = secrets.token_urlsafe(36)
    environment = studio.isolated_environment(key)
    python, child_environment = studio.python_executable(environment)
    config = studio.model_configuration(output / "model-state", port, 6, 4096, "vulkan")
    report["model_sha256"] = config["reasoning"]["local_runtime"]["model_sha256"]
    config_path = output / "model.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    lifetime, child = WindowsLifetime(), None
    models = {}
    try:
        began = time.monotonic()
        child = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(config_path), "model-run", "--supervised"],
            child_environment,
            input_pipe=True,
        )
        studio.wait_until(
            lambda: model_health(config, environment=environment)["ready"],
            [child],
            stop,
            180,
            "reference-model-not-ready",
        )
        report["actual_canary"] = studio.probe_with_stop(
            synthetic_probe, config, key, stop, child, Cancellation()
        )
        report["usable_ms"] = round((time.monotonic() - began) * 1000, 1)
        models = {
            arm: _studio_reasoner(
                config["reasoning"],
                key,
                None,
                owner_local_review=True,
                owner_offline=True,
                crew_timezone=None,
                _research_offline_geography=(arm == "candidate"),
            )
            for arm in ("baseline", "candidate")
        }
        with patch("requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")) as http:
            for index, case in enumerate(CASES):
                selection = expected[index]
                pair = {
                    "name": case["name"],
                    "kind": case["kind"],
                    "text": case["text"],
                    "expected_reference": selection.evidence() if selection else None,
                    "arms": {},
                }
                report["pairs"].append(pair)
                order = ("baseline", "candidate") if index % 2 == 0 else ("candidate", "baseline")
                for arm in order:
                    studio.wait_until(
                        lambda: model_slot_idle(config, environment=environment),
                        [child],
                        stop,
                        8,
                        "reference-model-slot-not-idle",
                    )
                    row = {"requests": [], "metrics": {}, "raw_plan": None, "error": None}
                    pair["arms"][arm] = row
                    try:
                        case_host(case, models[arm], row)
                    except ProviderError as error:
                        row["error"] = error.code
                    row["grade"] = grade(case, row, candidate=arm == "candidate")
                    (output / "partial.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                    print(
                        json.dumps(
                            {
                                "case": case["name"],
                                "arm": arm,
                                "pass": row["grade"]["pass"],
                                "ms": row.get("elapsed_ms"),
                                "error": row["error"],
                            }
                        ),
                        flush=True,
                    )
            assert not http.called
    finally:
        for model in models.values():
            model.close()
        studio.stop_process(child, cooperative=True, timeout=15)
        report["child_reaped"] = child is not None and child.poll() is not None
        report["port_cleanup"] = studio.confirm_port_cleanup({"model": port if child is not None else None})
        report["sources_unchanged"] = report["source_sha256"] == sources()
        report["gate"] = classify(report)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        if (child is None or report["child_reaped"]) and report["port_cleanup"]["closed"]:
            lifetime.close()
        else:
            raise RuntimeError("reference-model-cleanup-unverified")
    print(json.dumps(report["gate"], indent=2), flush=True)
    return 0 if report["gate"]["automatic_gate"] and report["sources_unchanged"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = studio.private_file(args.out)
    lock = RuntimeLock(studio.STUDIO / "studio.lock")
    if not lock.claim():
        raise studio.StudioError("another-owned-studio-is-running")
    try:
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        code = run(output)
    finally:
        lock.close()
    raise SystemExit(code)
