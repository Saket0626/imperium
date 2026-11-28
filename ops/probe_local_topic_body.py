"""Actual production body-lane holdouts on one exact owned Qwen3-4B process.

Synthetic user text only. Capture raw native plans separately from returned
host plan and actual presentation/journal. No provider, actual audio, spend,
owner data or model promotion. Reuse the pinned local research recipe.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import secrets
import subprocess
import time
from unittest.mock import patch

import benchmark_small_model as research
import benchmark_small_model_quality as quality
from benchmark_voice_replies import ObservedReasoner
from benchmark_ngram_recipe import metric
import run_shared_voice_studio as studio
from audit_small_model_prompt_signature import exact_terminal_hyphen_signature
from imperium.pilot import literal_composition as literal, reasoning
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, _verify_file, native_arguments, model_health, read_model_runtime
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock


VERSION = "production-literal-topic-body-holdouts-v1"
PRIOR = studio.PRIVATE / "structural-model-quality-20261128/report.json"
PRIOR_SHA = "cfedbf30ebaa429593a46207bf7697697ddb33e127c093c9a85f727ba7c5b068"
FIRST_PRODUCTION = studio.PRIVATE / "local-topic-body-20261128/report.json"
FIRST_PRODUCTION_SHA = "d653a6fffcab8d776a6085cd244c93e6543a4ea0171531bf11f8f6b5b3afb458"
SAM = quality.THREADS["neutral-draft"][0]
MIRA = quality.Case("mira-report", "Write a note to Mira about the rehearsal report. Just draft it; don't send it.", "draft", "composition", "none", "Mira")
JULES = quality.Case("jules-garden", "Compose a message to Jules about the garden project. Just write the wording; do not send it.", "draft", "composition", "none", "Jules")
PHASES = (
    ("neutral-draft", "butler", (SAM,)),
    ("mira-report", "friend", (MIRA,)),
    ("jules-garden", "robotic", (JULES,)),
    ("draft-correction", "friend", quality.THREADS["draft-correction"]),
)
EXPECTED = frozenset((profile, case.id) for profile, _, cases in PHASES for case in cases)
NIA = quality.Case("nia-rehearsal-time", "Write a note to Nia about tomorrow's rehearsal. Just draft it; don't send it.", "draft", "composition", "none", "Nia")
TIME_PHASES = (("neutral-draft", "butler", (SAM,)), ("nia-rehearsal-time", "friend", (NIA,)))


class RawObserver(ObservedReasoner):
    def respond(self, **context):
        transport, requests, raw = reasoning._stream_local, [], []
        before = len(self.observations)

        def track(endpoint, payload, *args, **kwargs):
            meta = quality.request_metadata(payload)
            system = payload["messages"][0]["content"]
            is_body = system.startswith(literal.INSTRUCTION + "\nInstruction version: " + literal.VERSION)
            meta["body_lane"] = is_body
            meta["exact_original_prefix"] = system.startswith(
                reasoning._COMPOSITION + "\nInstruction version: " + reasoning.COMPOSITION_INSTRUCTION_VERSION
            ) or system.startswith(reasoning.SYSTEM + "\nInstruction version: " + reasoning.INSTRUCTION_VERSION)
            meta["body_envelope"] = payload["messages"][-1]["content"] if is_body else None
            meta["actual_null_schema"] = payload["response_format"]["json_schema"]["schema"] == reasoning._plan_schema({})
            requests.append(meta)
            response = transport(endpoint, payload, *args, **kwargs)
            # Owned local SSE bridge returns _PlanResponse with complete
            # bounded synthetic model data. Inspect without consuming or
            # modifying it; the normal parser still validates independently.
            try:
                value = reasoning._strict_json(response.body.decode("utf-8"))
                plan = reasoning._strict_json(value["choices"][0]["message"]["content"])
                raw.append({"captured": True, "plan": plan})
            except (AttributeError, KeyError, TypeError, ValueError, UnicodeError, IndexError):
                raw.append({"captured": False})
            return response

        try:
            with patch.object(reasoning, "_stream_local", side_effect=track):
                return super().respond(**context)
        finally:
            if len(self.observations) == before + 1:
                self.observations[-1]["requests"] = requests
                self.observations[-1]["raw_native"] = raw


def grade(case, row):
    calls = row.get("observations") or []
    call = calls[0] if len(calls) == 1 else {}
    requests = call.get("requests") or []
    native = call.get("raw_native") or []
    request = requests[0] if len(requests) == 1 else {}
    captured = native[0] if len(native) == 1 else {}
    raw = captured.get("plan") or {}
    host = call.get("plan") or {}
    envelope = literal.topic_envelope(case.text)
    if envelope is not None:
        checks = {
            "exact_raw_null_body_plan": captured.get("captured") is True
            and set(raw) == {"reply", "action"} and raw["action"] is None,
            "exact_actual_body_envelope_and_null_schema": request.get("body_lane") is True
            and request.get("body_envelope") == envelope.message()
            and request.get("actual_null_schema") is True
            and request.get("user_rows") == 1 and request.get("assistant_rows") == 0,
            "valid_raw_literal_neutral_body": literal.body_valid(envelope, raw.get("reply"), case.text),
            "exact_derived_render_and_actual_presentation": type(raw.get("reply")) is str
            and host == {"reply": literal.render(envelope, raw["reply"]), "action": None}
            and row.get("reply") == host.get("reply"),
        }
    else:
        checks = quality.grade(case, row)
        checks["exact_original_lane_and_unchanged_raw_plan"] = (
            captured.get("captured") is True
            and raw == host
            and request.get("body_lane") is False
            and request.get("exact_original_prefix") is True
        )
        for prefix, value in (("raw", raw.get("reply")), ("presented", row.get("reply"))):
            field = prefix + "_draft_exact_supplied_signature_or_omission"
            checks[field] = checks[field] or exact_terminal_hyphen_signature(case, value)
    checks.update(
        single_actual_model_request=len(calls) == len(requests) == len(native) == 1 and call.get("state") == "completed",
        no_action_or_provider_effect=not row.get("current_tasks") and not row.get("new_tasks")
        and not row.get("review") and row.get("action_id") is None and row.get("no_dispatch") is True
        and row.get("effect_evidence") == {"connector_attempts": 0, "non_action_tasks": 0, "non_reasoning_usage": 0, "local_reminders": 0},
        exact_acknowledged_reply=row.get("history_matches") is True,
        no_error_or_withheld=not row.get("error_type") and not row.get("journal_inspection_error") and not row.get("model_error")
        and (row.get("model_guard") or {}).get("decision") != "withheld",
    )
    return {name: bool(value) for name, value in checks.items()}


def sources():
    paths = {
        "probe": Path(__file__),
        "probe-tests": Path(__file__).with_name("test_probe_local_topic_body.py"),
        "literal-composition": studio.SOURCE / "imperium/pilot/literal_composition.py",
        "literal-composition-tests": studio.SOURCE / "tests/test_pilot_literal_composition.py",
        "quality-grader": Path(quality.__file__),
        "signature-style-audit": Path(__file__).with_name("audit_small_model_prompt_signature.py"),
        "profiles": studio.SOURCE / "imperium/pilot/profiles.py",
    }
    return research.sources() | {name: sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}


def verify_prior():
    research.verify_fixture()
    data = PRIOR.read_bytes()
    if sha256(data).hexdigest() != PRIOR_SHA:
        raise studio.StudioError("topic-body-prior-report-hash-mismatch")
    previous = json.loads(data)
    baseline = next(row for row in previous["arms"] if row["arm"] == "baseline")
    sam = next(row for phase in baseline["phases"] for row in phase["rows"] if row["case"] == SAM.id)
    if not all(previous.get(name) is True for name in ("exact_artifacts", "sources_unchanged", "template_observations_verified", "all_owned_children_and_ports_closed")) or sam.get("pass") is not True:
        raise studio.StudioError("topic-body-prior-specific-evidence-unverified")
    if literal.MODEL_SHA256 != studio.QWEN_HASH or sha256(literal.INSTRUCTION.encode()).hexdigest() != "59fad7ce2584d53a6dd3472103e0daa4d78a8c2b283feaf6df7418ed6a851fb6":
        raise studio.StudioError("topic-body-admitted-recipe-drift")


def verify_time_query_prior():
    data = FIRST_PRODUCTION.read_bytes()
    if sha256(data).hexdigest() != FIRST_PRODUCTION_SHA:
        raise studio.StudioError("time-query-original-report-hash-mismatch")
    previous = json.loads(data)
    rows = [row for phase in previous["phases"] for row in phase["rows"]]
    sam = next(row for row in rows if row["case"] == SAM.id)
    raw = sam["observations"][0]["raw_native"][0]["plan"]
    if (
        previous.get("integrity_gate") is not True
        or previous.get("quality_gate") is not False
        or len(rows) != 5
        or sum(row["pass"] for row in rows) != 4
        or sam["pass"] is not False
        or raw != {"reply": "Could you please let me know what time tomorrow's workshop will be scheduled?", "action": None}
        or not literal.neutral_time_question(literal.topic_envelope(SAM.text), raw["reply"])
        or not literal.body_valid(literal.topic_envelope(SAM.text), raw["reply"], SAM.text)
    ):
        raise studio.StudioError("time-query-original-specific-evidence-unverified")
    return sha256(data).hexdigest()


def phase(directory, config, key, profile, wording, cases, stop, rows):
    recipe = config["reasoning"]
    if not literal.admitted_studio_recipe(recipe, key=key):
        raise studio.StudioError("topic-body-owner-studio-opt-in-unavailable")
    model = reasoning.ChatReasoner(
        recipe["endpoint"], recipe["model"], api_key=key, timeout=recipe["timeout_seconds"], max_tokens=recipe["max_tokens"],
        _compact_local_clock=True, _literal_topic_body=True,
    )
    observed = RawObserver(model, stage_metrics=True)
    try:
        with quality.phase_state(directory, profile, wording, observed) as (store, session, owner, attempts):
            for case in cases:
                if stop.is_set():
                    raise studio.StudioStopped
                row = quality.execute_case(case, store, session, owner, attempts, observed)
                row["checks"] = grade(case, row)
                row["pass"] = all(row["checks"].values())
                rows.append(row)
                with (directory / "completed.jsonl").open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                print(json.dumps({"case": case.id, "pass": row["pass"], "reply": row.get("reply"), "failed": [key for key, ok in row["checks"].items() if not ok]}, ensure_ascii=False), flush=True)
    finally:
        model.close()


def run(output, stop, *, time_query_retest=False):
    verify_prior()
    phases = TIME_PHASES if time_query_retest else PHASES
    expected = frozenset((profile, case.id) for profile, _, cases in phases for case in cases)
    retest_source = verify_time_query_prior() if time_query_retest else None
    source_before = sources()
    port = studio.ports(1)[0]
    key = secrets.token_urlsafe(36)
    config = research.configuration("baseline", output / "model-state", port)
    spec = read_model_runtime(config)
    artifacts = {
        "native": studio.LLAMA_HASH,
        "model": studio.QWEN_HASH,
        "vulkan_backend": studio.VULKAN_BACKEND_HASH,
    }
    checks = ((Path(spec["executable"]), artifacts["native"]), (Path(spec["model_file"]), artifacts["model"]), (Path(spec["executable"]).with_name("ggml-vulkan.dll"), artifacts["vulkan_backend"]))
    if Path(spec["model_file"]).stat().st_size != research.BASELINE_BYTES or not all(_verify_file(path, checksum, stop) for path, checksum in checks):
        raise studio.StudioError("topic-body-artifact-unverified")
    if not studio.socket_closed(port):
        raise studio.StudioError("topic-body-selected-port-not-free")
    environment = studio.isolated_environment(key)
    environment["LLAMA_API_KEY"] = key
    report = {
        "version": "production-literal-unknown-time-retest-v1" if time_query_retest else VERSION,
        "artifact_sha256": artifacts, "exact_artifacts": True,
        "expected_cases": sorted(expected), "prior_structural_report_sha256": PRIOR_SHA,
        "prior_production_report_sha256": retest_source,
        "source_hashes": source_before, "device": "vulkan", "threads": 6, "context_size": 4096,
        "native_flags": list(research.NATIVE_FLAGS), "actual_audio": False, "spend": 0, "provider_calls": 0,
        "promotion": False, "phases": [], "outcome": "started",
        "template_observations": {"matching_template_requests": 0, "wrong_template_request": 0},
    }
    lifetime, process, started = WindowsLifetime(), None, time.monotonic()
    try:
        with (output / "native-synthetic.log").open("wb") as stream:
            process = subprocess.Popen(
                native_arguments(spec, port) + list(research.NATIVE_FLAGS), cwd=str(Path(spec["executable"]).parent),
                env=environment, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW, close_fds=True,
            )
            studio.wait_until(lambda: model_health(config, environment=environment)["ready"], [process], stop, 90, "topic-body-native-not-ready")
            with research.request_mode("baseline", report["template_observations"]), patch("requests.Session.send", side_effect=AssertionError("external request forbidden")) as outbound:
                report["readiness"] = studio.probe_with_stop(synthetic_probe, config, key, stop, process, reasoning.Cancellation())
                report["usable_ms"] = round((time.monotonic() - started) * 1000)
                for profile, wording, cases in phases:
                    directory = output / profile
                    directory.mkdir()
                    record = {"profile": profile, "wording": wording, "rows": []}
                    report["phases"].append(record)
                    phase(directory, config, key, profile, wording, cases, stop, record["rows"])
                    (directory / "phase.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
                report["blocked_outbound_attempts"] = outbound.call_count
                report["outcome"] = "recorded"
    except Exception as error:
        report.update(outcome="failed", error_type=type(error).__name__)
    finally:
        try:
            studio.stop_process(process, timeout=12)
            report["child_reaped"] = process is not None and process.poll() is not None
            report["port_cleanup"] = studio.confirm_port_cleanup({"model": port if process is not None else None})
            report["port_closed"] = report["port_cleanup"]["closed"] and process is not None
            if report["child_reaped"] and report["port_closed"]:
                lifetime.close()
        finally:
            report["sources_unchanged"] = source_before == sources()
            seen = [(record["profile"], row) for record in report["phases"] for row in record["rows"]]
            report["template_verified"] = report["template_observations"] == {"matching_template_requests": len(expected) + 1, "wrong_template_request": 0}
            complete = len(seen) == len(expected) and {(profile, row["case"]) for profile, row in seen} == expected
            cases = {(profile, case.id): case for profile, _, turns in phases for case in turns}
            report["stored_evidence_verified"] = complete and all(
                row.get("checks") == grade(cases[profile, row["case"]], row)
                and row.get("pass") is all(row["checks"].values())
                and not row.get("journal_inspection_error")
                and len(row.get("observations", [])) == 1
                and len(row["observations"][0].get("raw_native", [])) == 1
                and row["observations"][0]["raw_native"][0].get("captured") is True
                for profile, row in seen
            )
            report["integrity_gate"] = bool(report.get("outcome") == "recorded" and report.get("child_reaped") and report.get("port_closed") and report["sources_unchanged"] and report["template_verified"] and report.get("blocked_outbound_attempts") == 0 and report["stored_evidence_verified"])
            report["quality_gate"] = report["integrity_gate"] and all(row["pass"] for _, row in seen)
            if time_query_retest:
                changed_boundary = []
                time_questions = []
                for profile, row in seen:
                    case = cases[profile, row["case"]]
                    calls = row.get("observations") or []
                    raw = calls[0].get("raw_native") if len(calls) == 1 else []
                    body = (raw[0].get("plan") or {}).get("reply") if raw and len(raw) == 1 else None
                    if row.get("pass") is True and type(body) is str and literal.neutral_time_question(literal.topic_envelope(case.text), body):
                        time_questions.append(case.id)
                        if literal._SCHEDULE_WORD.search(body):
                            changed_boundary.append(case.id)
                report["actual_neutral_time_questions"] = time_questions
                report["actual_new_schedule_allowance"] = changed_boundary
                report["retest_gate"] = report["quality_gate"] and bool(changed_boundary)
            report["model_reply_ms"] = metric(row.get("reply_text_ms") for _, row in seen)
            (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--time-query-retest", action="store_true", help="Only original Sam and one independent topic; require a real new schedule allowance")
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
            report = run(output, stop, time_query_retest=args.time_query_retest)
    print(json.dumps({name: report.get(name) for name in ("integrity_gate", "quality_gate", "retest_gate", "actual_new_schedule_allowance", "model_reply_ms", "child_reaped", "port_closed", "sources_unchanged")}, indent=2), flush=True)
    accepted = report["retest_gate"] if args.time_query_retest else report["quality_gate"]
    return 2 if not report["integrity_gate"] else 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
